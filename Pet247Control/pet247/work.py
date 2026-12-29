"""Web API for the repair centre, dog walkers and shelters."""
import asyncio
import csv
import io
import re
import time
from datetime import date

from aiohttp import web

from . import doctor, reply
from . import protocol as P
from .api import Bad, R, create_pet, day, number, ok, pet_fields, words
from .insights import route_km

USES = ("own", "walker", "shelter")


# --- how Pet247 is used, and the name printed on reports ---
@R.put("/api/settings")
async def settings(req):
    b, db = await req.json(), req.app["db"]
    use = [u for u in USES if u in (b.get("use") or [])] or ["own"]
    for k, v in (("use", ",".join(use)), ("org", words(b.get("org"), 80, False)), ("phone", words(b.get("phone"), 40, False)), ("currency", words(b.get("currency") or "£", 4))):
        db.run("INSERT OR REPLACE INTO settings VALUES(?,?)", k, v)
    return ok()


# --- rented server (for shared internet addresses) ---
def tunnel(req):
    if not req.app["tunnel"]:
        raise Bad("Not available in the demo. Open Start Pet247 instead.")
    return req.app["tunnel"]


@R.get("/api/server")
async def server_state(req):
    t = req.app["tunnel"]
    return ok({"state": t.state, "text": t.text, "host": t.host, "since": t.since, "port": t.port} if t else {"state": "demo", "text": "", "host": ""})


@R.get("/api/server/setup")
async def server_setup(req):
    return ok({"command": await asyncio.to_thread(tunnel(req).setup_command)})


@R.post("/api/server")
async def server_do(req):
    b, t, db = await req.json(), tunnel(req), req.app["db"]
    if b.get("do") == "connect":
        t.start(str(b.get("host") or "").strip())
        db.run("INSERT OR REPLACE INTO settings VALUES('server',?)", t.host)
    elif b.get("do") in ("stop", "forget"):
        t.forget() if b["do"] == "forget" else t.stop()
        db.run("DELETE FROM settings WHERE key='server'")
    else:
        raise Bad("unknown action")
    return ok()


@R.post("/api/server/test")
async def server_test(req):
    b, srv = await req.json(), req.app["server"]
    host = P.build_command("server", [str(b.get("host") or "").strip(), b.get("port")])[1].split(",")
    return ok({"works": await srv.test_way_in(host[1], int(host[2]))})


# --- Pet247 online ---
@R.get("/api/cloud")
async def cloud_state(req):
    c = req.app["cloud"]
    return ok({"state": c.state, "text": c.text, "team": c.team, "last": c.last} if c else {"state": "demo"})


@R.post("/api/cloud")
async def cloud_do(req):
    b, c = await req.json(), req.app["cloud"]
    if not c:
        raise Bad("Not available in the demo. Open Start Pet247 instead.")
    if b.get("do") == "connect":
        c.connect(str(b.get("code") or ""))
    elif b.get("do") == "disconnect":
        c.disconnect()
    else:
        raise Bad("unknown action")
    return ok()


# --- repair centre ---
def device(db, tid):
    t = db.one("SELECT * FROM trackers WHERE id=? AND approved=1", tid)
    if not t:
        raise Bad("Unknown tracker.")
    return t


@R.get("/api/doctor")
async def doctor_all(req):
    a, db = req.app, req.app["db"]
    chips = await asyncio.to_thread(a["usb"].chips)
    return ok({"system": doctor.system(a["server"], a["ble"], chips, a["tunnel"]),
               "trackers": {t["id"]: doctor.tracker(db, a["server"], t) for t in db.all("SELECT * FROM trackers WHERE approved=1")}})


def pet247_address(a, b):
    """Where trackers should send to: the rented server, or the address typed under Setup."""
    t = a["tunnel"]
    host = t.host if t and t.host else str(b.get("host") or "").strip()
    return host if re.fullmatch(r"[A-Za-z0-9.-]{1,100}", host) else "", a["server"].port


@R.post("/api/reply")
async def read_reply(req):
    b = await req.json()
    return ok(reply.explain(str(b.get("text") or ""), *pet247_address(req.app, b)))


@R.post("/api/cable")
async def read_cable(req):
    return ok(await asyncio.to_thread(reply.cable, req.app["usb"], *pet247_address(req.app, await req.json())))


@R.post("/api/cable-address")
async def cable_address(req):
    b = await req.json()
    return ok(await asyncio.to_thread(reply.set_address, req.app["usb"], str(b.get("host") or "").strip(), int(number(b.get("port", 5247), 1, 65535, "Port"))))


@R.get("/api/doctor/{id}")
async def repairs(req):
    return ok(req.app["db"].all("SELECT * FROM repairs WHERE tracker=? ORDER BY id DESC LIMIT 100", req.match_info["id"]))


@R.post("/api/doctor/{id}/test")
async def test(req):
    return ok(await doctor.live_test(req.app["db"], req.app["server"], device(req.app["db"], req.match_info["id"])["id"]))


@R.post("/api/doctor/{id}/note")
async def add_note(req):
    b, db = await req.json(), req.app["db"]
    doctor.note(db, device(db, req.match_info["id"])["id"], words(b.get("what"), 60), words(b.get("text"), 500, False))
    return ok()


@R.put("/api/doctor/{id}/device")
async def device_card(req):
    b, db = await req.json(), req.app["db"]
    t = device(db, req.match_info["id"])
    sim = words(b.get("sim"), 25, False)
    if sim and not re.fullmatch(r"\+?[\d ()-]{4,25}", sim):
        raise Bad("The SIM number may only contain digits.")
    state = b.get("condition") if b.get("condition") in ("in use", "spare", "in repair", "broken", "missing") else "in use"
    db.run("UPDATE trackers SET sim=?,model=?,condition=? WHERE id=?", sim, words(b.get("model"), 60, False), state, t["id"])
    if state != (t["condition"] or "in use"):
        doctor.note(db, t["id"], "Condition", state)
    return ok()


# --- walks ---
def walk_view(db, w):
    end = w["end"] or time.time()
    w["dogs"] = db.all("SELECT d.*, p.name, p.breed, p.owner FROM walk_dogs d JOIN pets p ON p.id=d.pet_id WHERE walk_id=? ORDER BY p.name", w["id"])
    for d in w["dogs"]:
        d["track"] = db.all("SELECT ts,lat,lon,accuracy FROM fixes WHERE pet_id=? AND source='gps' AND ts BETWEEN ? AND ? ORDER BY ts", d["pet_id"], w["start"], end)
        d["km"] = route_km(d["track"]) if len(d["track"]) > 1 else None
    w["minutes"] = round((end - w["start"]) / 60)
    return w


@R.get("/api/walks")
async def walks(req):
    db = req.app["db"]
    return ok([walk_view(db, w) for w in db.all("SELECT * FROM walks ORDER BY end IS NOT NULL, start DESC LIMIT 40")])


@R.post("/api/walks")
async def start_walk(req):
    b, db = await req.json(), req.app["db"]
    dogs = sorted({int(i) for i in b.get("dogs") or []})
    if not dogs:
        raise Bad("Choose at least one dog.")
    for i in dogs:
        p = db.one("SELECT name FROM pets WHERE id=?", i)
        if not p:
            raise Bad("Unknown dog.")
        if db.one("SELECT 1 FROM walk_dogs d JOIN walks w ON w.id=d.walk_id WHERE w.end IS NULL AND d.pet_id=?", i):
            raise Bad(f"{p['name']} is already on a walk.")
    c = db.run("INSERT INTO walks(start,walker) VALUES(?,?)", time.time(), words(b.get("walker"), 60, False))
    for i in dogs:
        db.run("INSERT INTO walk_dogs(walk_id,pet_id,price) SELECT ?,id,rate FROM pets WHERE id=?", c.lastrowid, i)
    await req.app["server"].saver_tick(req.app["ble"].home)
    return ok({"id": c.lastrowid})


@R.put("/api/walks/{id:\\d+}/dog/{pet:\\d+}")
async def walk_dog(req):
    b, i, p = await req.json(), int(req.match_info["id"]), int(req.match_info["pet"])
    price = number(b["price"], 0, 10000, "Price") if b.get("price") not in (None, "") else None
    req.app["db"].run("UPDATE walk_dogs SET pee=?,poo=?,water=?,fed=?,note=?,price=? WHERE walk_id=? AND pet_id=?",
                      *(int(bool(b.get(k))) for k in ("pee", "poo", "water", "fed")), words(b.get("note"), 500, False), price, i, p)
    return ok()


@R.post("/api/walks/{id:\\d+}/end")
async def end_walk(req):
    req.app["db"].run("UPDATE walks SET end=? WHERE id=? AND end IS NULL", time.time(), int(req.match_info["id"]))
    await req.app["server"].saver_tick(req.app["ble"].home)
    return ok()


@R.delete("/api/walks/{id:\\d+}")
async def del_walk(req):
    req.app["db"].run("DELETE FROM walks WHERE id=?", int(req.match_info["id"]))
    await req.app["server"].saver_tick(req.app["ble"].home)
    return ok()


@R.get("/api/statement")
async def statement(req):
    """Finished walks of one month, grouped per owner."""
    m = req.query.get("month", "")
    date.fromisoformat(m + "-01")
    rows = req.app["db"].all("""SELECT date(w.start,'unixepoch','localtime') day, round((w.end-w.start)/60) minutes, p.id pet_id, p.name pet, p.owner, p.owner_phone, d.price
        FROM walks w JOIN walk_dogs d ON d.walk_id=w.id JOIN pets p ON p.id=d.pet_id
        WHERE w.end IS NOT NULL AND strftime('%Y-%m',w.start,'unixepoch','localtime')=? ORDER BY w.start""", m)
    groups = {}
    for r in rows:
        key = r["owner"] or "No owner entered"
        g = groups.setdefault(key, {"owner": key, "phone": r["owner_phone"], "rows": [], "total": 0, "unpriced": 0})
        g["rows"].append(r)
        g["total"] = round(g["total"] + (r["price"] or 0), 2)
        g["unpriced"] += r["price"] is None
    return ok(sorted(groups.values(), key=lambda g: g["owner"].lower()))


# --- many dogs at once ---
COLS = ("name", "breed", "sex", "born", "weight", "neutered", "chip", "kennel", "intake", "adoption", "owner", "owner_phone", "notes")


def safe(v):
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in "=+-@\t\r" and not re.fullmatch(r"\+?[\d ()-]+", v) else v      # stops spreadsheets running it as a formula


@R.get("/api/dogs.csv")
async def dogs_csv(req):
    out, breeds = io.StringIO(), req.app["breeds"]
    w = csv.writer(out)
    w.writerow(("kind", *COLS))
    for p in req.app["db"].all("SELECT * FROM pets ORDER BY name"):
        p["breed"] = breeds[p["breed"]]["name"] if p["breed"] in breeds else ""
        p["neutered"] = {1: "yes", 0: "no"}.get(p["neutered"])
        w.writerow([safe(p["kind"] or "own"), *(safe(p[c]) for c in COLS)])
    return web.Response(body=out.getvalue().encode("utf-8-sig"), content_type="text/csv", headers={"Content-Disposition": 'attachment; filename="pet247-dogs.csv"'})


@R.post("/api/import")
async def import_dogs(req):
    """All rows or none, so a mistake in row 40 does not leave 39 dogs behind."""
    b, db = await req.json(), req.app["db"]
    kind = b.get("kind") if b.get("kind") in ("own", "client", "shelter") else "own"
    text = str(b.get("csv") or "").lstrip("\ufeff")
    head = text.split("\n", 1)[0]
    rows = list(csv.DictReader(io.StringIO(text), delimiter=";" if head.count(";") > head.count(",") else ","))
    if not rows or "name" not in [str(k).strip().lower() for k in rows[0]]:
        raise Bad("The first line must hold the column names, and one of them must be: name")
    if len(rows) > 1000:
        raise Bad("At most 1000 dogs at a time.")
    names = {n.lower(): i for i, x in req.app["breeds"].items() for n in (x["name"], *(x.get("other_names") or []), i)}
    ready, unknown = [], set()
    for n, r in enumerate(rows, 2):
        r = {str(k).strip().lower(): (v or "").strip() for k, v in r.items() if isinstance(v, (str, type(None)))}
        if not any(r.values()):
            continue
        breed = r.get("breed", "")
        if breed and breed.lower() not in names:
            unknown.add(breed)
            r["notes"] = f"Breed in the list: {breed}\n{r.get('notes', '')}".strip()
        r["breed"] = names.get(breed.lower())
        r["kind"] = r["kind"] if r.get("kind") in ("own", "client", "shelter") else kind
        for k in ("sex", "neutered", "adoption"):
            r[k] = r.get(k, "").lower()
        try:
            ready.append(pet_fields(r))
        except (Bad, ValueError) as e:
            raise Bad(f"Line {n}: {e} Dates look like 2026-12-31. Nothing was added.") from e
    db.run("BEGIN")
    try:
        for f in ready:
            create_pet(db, f)
        db.run("COMMIT")
    except Exception:
        db.run("ROLLBACK")
        raise
    return ok({"added": len(ready), "unknown_breeds": sorted(unknown)})
