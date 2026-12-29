import asyncio
import base64
import csv
import io
import json
import socket
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

from aiohttp import web
from bleak.exc import BleakError
from serial import SerialException

from . import devices, hardware_tools, insights
from . import protocol as P
from .db import today

ROOT = Path(__file__).resolve().parent.parent
R = web.RouteTableDef()
HEALTH_KINDS = ("weight", "vaccine", "medicine", "vet visit", "symptom", "note")


class Bad(Exception):
    pass


@web.middleware
async def guard(req, handler):
    # Only this laptop's own page may talk to the app: blocks other websites (CSRF / DNS rebinding).
    if req.host.rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
        raise web.HTTPForbidden(text="local use only")
    if req.method != "GET" and req.headers.get("X-Pet247") != "1":
        raise web.HTTPForbidden(text="missing header")
    if req.method != "GET":
        req.app["cache"].clear()
    try:
        res = await handler(req)
    except (Bad, ValueError, KeyError, TypeError, ConnectionError, BleakError, SerialException) as e:
        text = f"Missing: {e}" if isinstance(e, KeyError) else str(e) or type(e).__name__
        return web.json_response({"error": text}, status=400)
    except (asyncio.TimeoutError, TimeoutError):
        return web.json_response({"error": "The device did not answer in time."}, status=400)
    res.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data: https://tile.openstreetmap.org; "
                                              "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
    res.headers["X-Content-Type-Options"] = "nosniff"
    if not req.path.startswith("/breed-img"):
        res.headers["Cache-Control"] = "no-cache"
    return res


def ok(data=None):
    return web.json_response({"ok": True} if data is None else data)


def words(v, limit=80, need=True):
    v = str(v or "").strip()[:limit]
    if need and not v:
        raise Bad("Please fill in the name.")
    return v


def number(v, lo, hi, what):
    n = float(v)
    if not lo <= n <= hi:
        raise Bad(f"{what} must be between {lo:g} and {hi:g}.")
    return n


def day(v, what, need=False):
    if not v:
        if need:
            raise Bad(f"{what} is needed.")
        return None
    time.strptime(v, "%Y-%m-%d")
    return v


@R.get("/")
async def index(req):
    return web.FileResponse(ROOT / "web/index.html")


@R.get("/manifest.webmanifest")
async def manifest(req):
    return web.FileResponse(ROOT / "web/manifest.webmanifest")


@R.get("/sw.js")
async def service_worker(req):
    # The root scope lets the worker cache the application shell, never private API answers.
    return web.FileResponse(ROOT / "web/sw.js", headers={"Service-Worker-Allowed": "/"})


@R.get("/api/hardware-tools")
async def tool_catalog(req):
    return ok(hardware_tools.catalog())


@R.post("/api/hardware-tools")
async def open_tool(req):
    name = (await req.json()).get("do")
    if name == "config":
        req.app["usb"].close()       # release the COM port before the other tool uses it
    message = await asyncio.to_thread(hardware_tools.launch, name)
    return ok({"message": message})


@R.get("/api/state")
async def state(req):
    db, srv, ble = req.app["db"], req.app["server"], req.app["ble"]
    now = time.time()
    trackers = db.all("SELECT * FROM trackers ORDER BY approved, name")
    for t in trackers:
        t["online"] = t["id"] in srv.online
        t["month_mb"] = round(db.month_bytes(t["id"]) / 1e6, 3)
        t["settings"] = json.loads(t["settings"] or "null")
    pets = db.all("SELECT * FROM pets ORDER BY name")
    for p in pets:
        p["fix"] = db.one("SELECT ts,lat,lon,source,accuracy,place,battery FROM fixes WHERE pet_id=? ORDER BY ts DESC LIMIT 1", p["id"])
        p["home"] = ble.home(p["id"])
        p["tag"] = db.one("SELECT last_seen,rssi FROM tags WHERE pet_id=? ORDER BY last_seen DESC", p["id"])
        r = db.one("SELECT steps FROM steps WHERE pet_id=? AND day=?", p["id"], today())
        p["steps"] = r["steps"] if r else None
        r = db.one("SELECT ts FROM photos WHERE pet_id=?", p["id"])
        p["photo"] = r["ts"] if r else None
    return ok({
        "now": now, "demo": req.app["demo"], "port": srv.port, "pets": pets, "trackers": trackers,
        "alerts": db.all("SELECT * FROM alerts ORDER BY id DESC LIMIT 60"),
        "unseen": db.one("SELECT COUNT(*) n FROM alerts WHERE seen=0")["n"],
        "zones": [dict(z, wifi=db.one("SELECT COUNT(*) n FROM wifi_places WHERE zone_id=?", z["id"])["n"]) for z in db.all("SELECT * FROM zones")],
        "due": db.all("SELECT h.*, p.name pet FROM health h JOIN pets p ON p.id=h.pet_id WHERE due IS NOT NULL AND due<=? ORDER BY due", today(now + 14 * 86400)),
        "bluetooth": {"status": ble.status, "count": len(ble.heard)},
        "settings": {r["key"]: r["value"] for r in db.all("SELECT * FROM settings")},
        "walking": [r["pet_id"] for r in db.all("SELECT pet_id FROM walk_dogs d JOIN walks w ON w.id=d.walk_id WHERE w.end IS NULL")],
    })


@R.get("/api/breeds")
async def breeds(req):
    return web.FileResponse(ROOT / "data/breeds.json")


# --- pets ---
def pet_fields(b):
    num = lambda k, lo, hi, what: number(b[k], lo, hi, what) if b.get(k) not in (None, "") else None
    pick = lambda k, *allowed: b.get(k) if b.get(k) in allowed else None
    return {"name": words(b.get("name")), "breed": b.get("breed") or None, "sex": pick("sex", "male", "female"), "born": day(b.get("born"), "Birthday"),
            "weight": num("weight", .2, 150, "Weight"), "notes": words(b.get("notes"), 2000, False), "neutered": {"yes": 1, "no": 0}.get(b.get("neutered")),
            "food_kcal": num("food_kcal", 30, 900, "Food energy"), "goal": pick("goal", "slim", "loss"), "chip": words(b.get("chip"), 30, False),
            "kind": pick("kind", "own", "client", "shelter") or "own", "owner": words(b.get("owner"), 80, False), "owner_phone": words(b.get("owner_phone"), 40, False),
            "rate": num("rate", 0, 10000, "Price"), "kennel": words(b.get("kennel"), 30, False), "intake": day(b.get("intake"), "Arrival date"),
            "adoption": pick("adoption", "not ready", "available", "reserved", "adopted"), "story": words(b.get("story"), 1500, False)}


def create_pet(db, f):
    c = db.run(f"INSERT INTO pets({','.join(f)},created) VALUES({','.join('?' * len(f))},?)", *f.values(), time.time())
    if f["weight"]:
        db.run("INSERT INTO health(pet_id,day,kind,value,note) VALUES(?,?,'weight',?,'')", c.lastrowid, today(), f["weight"])
    return c.lastrowid


@R.post("/api/pets")
async def add_pet(req):
    return ok({"id": create_pet(req.app["db"], pet_fields(await req.json()))})


@R.put("/api/pets/{id:\\d+}")
async def edit_pet(req):
    db, i, f = req.app["db"], int(req.match_info["id"]), pet_fields(await req.json())
    old = db.one("SELECT weight FROM pets WHERE id=?", i)
    db.run(f"UPDATE pets SET {','.join(k + '=?' for k in f)} WHERE id=?", *f.values(), i)
    if old and f["weight"] and f["weight"] != old["weight"]:       # a new weight belongs in the history too
        db.run("INSERT INTO health(pet_id,day,kind,value,note) VALUES(?,?,'weight',?,'')", i, today(), f["weight"])
    return ok()


# --- photo, lost, insights, backup ---
@R.delete("/api/pets/{id:\\d+}")
async def del_pet(req):
    i, db = int(req.match_info["id"]), req.app["db"]
    for table in ("fixes", "steps", "alerts"):
        db.run(f"DELETE FROM {table} WHERE pet_id=?", i)
    db.run("DELETE FROM pets WHERE id=?", i)
    return ok()


@R.put("/api/pets/{id:\\d+}/photo")
async def set_photo(req):
    raw = base64.b64decode(str((await req.json())["jpg"]), validate=True)
    if not raw.startswith(b"\xff\xd8\xff"):
        raise Bad("That is not a JPEG photo.")
    req.app["db"].run("INSERT OR REPLACE INTO photos VALUES(?,?,?)", int(req.match_info["id"]), time.time(), raw)
    return ok()


@R.get("/api/pets/{id:\\d+}/photo")
async def get_photo(req):
    r = req.app["db"].one("SELECT jpg FROM photos WHERE pet_id=?", int(req.match_info["id"]))
    if not r:
        raise web.HTTPNotFound()
    return web.Response(body=r["jpg"], content_type="image/jpeg")


@R.post("/api/pets/{id:\\d+}/lost")
async def lost(req):
    db, srv, i, on = req.app["db"], req.app["server"], int(req.match_info["id"]), bool((await req.json()).get("on"))
    p = db.one("SELECT * FROM pets WHERE id=?", i)
    if not p:
        raise Bad("Unknown dog.")
    if on != bool(p["lost"]):
        db.run("UPDATE pets SET lost=? WHERE id=?", time.time() if on else None, i)
        db.alert("lost", f"{p['name']} is marked as {'lost' if on else 'found'}", "critical" if on else "info", i)
        await srv.saver_tick(req.app["ble"].home)
    return ok({"tracking": any(t["id"] in srv.online for t in db.all("SELECT id FROM trackers WHERE pet_id=? AND approved=1", i))})


@R.get("/api/insights")
async def all_insights(req):
    app, cache = req.app, req.app["cache"]
    if time.time() - cache.get("ts", 0) > 30:
        cache["data"] = {p["id"]: insights.build(app["db"], p, app["breeds"].get(p["breed"]), app["ble"].status)
                         for p in app["db"].all("SELECT * FROM pets")}
        cache["ts"] = time.time()
    return ok(cache["data"])


@R.get("/api/backup")
async def backup(req):
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "copy.db"
        req.app["db"].run("VACUUM INTO ?", str(f))
        body = f.read_bytes()
    return web.Response(body=body, content_type="application/octet-stream",
                        headers={"Content-Disposition": f'attachment; filename="pet247-backup-{today()}.db"'})


@R.get("/api/pets/{id:\\d+}")
async def pet(req):
    i, db = int(req.match_info["id"]), req.app["db"]
    return ok({
        "activity": db.activity(i),
        "track": db.all("SELECT ts,lat,lon,source,place FROM fixes WHERE pet_id=? AND source<>'area' AND ts>? ORDER BY ts", i, time.time() - 86400),
        "health": db.all("SELECT * FROM health WHERE pet_id=? ORDER BY day DESC, id DESC", i)})


@R.get("/api/pets/{id:\\d+}/export.csv")
async def export(req):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["time (local)", "latitude", "longitude", "source", "accuracy m", "speed km/h", "tracker battery %"])
    for f in req.app["db"].all("SELECT * FROM fixes WHERE pet_id=? ORDER BY ts", int(req.match_info["id"])):
        w.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(f["ts"])), f["lat"], f["lon"], f["source"], f["accuracy"], f["speed"], f["battery"]])
    return web.Response(text=out.getvalue(), content_type="text/csv", headers={"Content-Disposition": 'attachment; filename="pet247-positions.csv"'})


@R.post("/api/pets/{id:\\d+}/health")
async def add_health(req):
    b, i, db = await req.json(), int(req.match_info["id"]), req.app["db"]
    if b.get("kind") not in HEALTH_KINDS:
        raise Bad("Choose a type.")
    v = number(b.get("value") or 0, .2, 150, "Weight") if b["kind"] == "weight" else None
    d = day(b.get("day"), "Date", True)
    every = int(number(b["repeat_days"], 1, 1500, "Repeat")) if b.get("repeat_days") else None
    due = day(b.get("due"), "Due date") or (next_due(d, every) if every else None)
    if b["kind"] == "weight":                        # this weighing answers any earlier weight reminder
        db.run("UPDATE health SET due=NULL, repeat_days=NULL WHERE pet_id=? AND kind='weight'", i)
    db.run("INSERT INTO health(pet_id,day,kind,value,note,due,repeat_days) VALUES(?,?,?,?,?,?,?)", i, d, b["kind"], v,
           words(b.get("note"), 500, False), due, every)
    if v:
        db.run("UPDATE pets SET weight=(SELECT value FROM health WHERE pet_id=? AND kind='weight' ORDER BY day DESC,id DESC LIMIT 1) WHERE id=?", i, i)
    return ok()


def next_due(d, days):
    return (date.fromisoformat(d) + timedelta(days=days)).isoformat()


@R.post("/api/health/{id:\\d+}/done")
async def done_health(req):
    """Tick off a reminder: writes today's entry and, if it repeats, sets the next date."""
    db, i = req.app["db"], int(req.match_info["id"])
    h = db.one("SELECT * FROM health WHERE id=? AND due IS NOT NULL", i)
    if not h:
        raise Bad("That reminder is already done.")
    if h["kind"] == "weight":
        raise Bad("Add the new weight instead.")
    due = next_due(today(), h["repeat_days"]) if h["repeat_days"] else None
    db.run("UPDATE health SET due=NULL, repeat_days=NULL WHERE id=?", i)
    db.run("INSERT INTO health(pet_id,day,kind,note,due,repeat_days) VALUES(?,?,?,?,?,?)", h["pet_id"], today(), h["kind"], h["note"], due, h["repeat_days"])
    return ok({"next": due})


@R.delete("/api/health/{id:\\d+}")
async def del_health(req):
    req.app["db"].run("DELETE FROM health WHERE id=?", int(req.match_info["id"]))
    return ok()


# --- trackers ---
@R.put("/api/trackers/{id}")
async def edit_tracker(req):
    b, tid, db = await req.json(), req.match_info["id"], req.app["db"]
    old = db.one("SELECT * FROM trackers WHERE id=?", tid)
    if not old:
        raise Bad("Unknown tracker.")
    pet_id = int(b["pet_id"]) if b.get("pet_id") else None
    db.run("""UPDATE trackers SET approved=1,name=?,pet_id=?,data_limit_mb=?,saver=?,home_interval=?,away_interval=?,mode=CASE WHEN mode IN ('lost','walk') THEN mode END WHERE id=?""",
           words(b.get("name")), pet_id, number(b.get("data_limit_mb", 30), 1, 100000, "Data limit"), int(bool(b.get("saver"))),
           int(number(b.get("home_interval", 900), 60, 65535, "Home interval")), int(number(b.get("away_interval", 60), 10, 65535, "Away interval")), tid)
    if old["pet_id"] != pet_id:
        db.run("DELETE FROM zone_state WHERE tracker=?", tid)
    return ok()


@R.delete("/api/trackers/{id}")
async def del_tracker(req):
    tid, db, srv = req.match_info["id"], req.app["db"], req.app["server"]
    if tid in srv.online:
        srv.online[tid][1].close()
    for table in ("log", "traffic", "last_wifi", "zone_state", "repairs", "proof"):
        db.run(f"DELETE FROM {table} WHERE tracker=?", tid)
    db.run("DELETE FROM trackers WHERE id=?", tid)
    return ok()


@R.get("/api/trackers/{id}")
async def tracker(req):
    db, tid = req.app["db"], req.match_info["id"]
    w = db.one("SELECT * FROM last_wifi WHERE tracker=?", tid)
    return ok({"log": db.all("SELECT * FROM log WHERE tracker=? ORDER BY id DESC LIMIT 60", tid),
               "traffic": db.all("SELECT * FROM traffic WHERE tracker=? ORDER BY day DESC LIMIT 31", tid),
               "wifi": {"ts": w["ts"], "seen": json.loads(w["seen"])} if w else None})


def home_wifi(db, tid):
    """Up to three taught WiFi addresses of the place this tracker hears best, strongest first."""
    w = db.one("SELECT seen FROM last_wifi WHERE tracker=?", tid)
    heard = {m: r for m, r, _ in json.loads(w["seen"])} if w else {}
    places = {}
    for r in db.all("SELECT mac, zone_id FROM wifi_places"):
        places.setdefault(r["zone_id"], []).append(r["mac"])
    if not places:
        raise Bad("First teach Pet247 your home WiFi under Places.")
    best = max(places.values(), key=lambda ms: max(heard.get(m, -200) for m in ms))
    return sorted(best, key=lambda m: -heard.get(m, -200))[:3]


@R.post("/api/trackers/{id}/command")
async def command(req):
    b = await req.json()
    name = b.get("name")
    if name in P.COMMANDS and P.COMMANDS[name][2] and b.get("confirm") is not True:
        raise Bad("This command needs confirmation.")
    if name == "ring":
        if not await req.app["server"].ring(req.match_info["id"]):
            raise Bad("The tracker did not confirm the ring. It may be out of signal, or this model has no speaker.")
        return ok({"sent": "ring", "confirmed": True})
    if name == "wifi_fence":
        return ok({"sent": await req.app["server"].send(req.match_info["id"], name, [home_wifi(req.app["db"], req.match_info["id"])])})
    return ok({"sent": await req.app["server"].send(req.match_info["id"], name, list(b.get("args") or []))})


# --- places ---
@R.post("/api/zones")
async def add_zone(req):
    b, db = await req.json(), req.app["db"]
    c = db.run("INSERT INTO zones(name,lat,lon,radius) VALUES(?,?,?,?)", words(b.get("name")), number(b["lat"], -90, 90, "Latitude"),
               number(b["lon"], -180, 180, "Longitude"), number(b.get("radius", 100), 20, 50000, "Radius"))
    return ok({"id": c.lastrowid})


@R.delete("/api/zones/{id:\\d+}")
async def del_zone(req):
    i, db = int(req.match_info["id"]), req.app["db"]
    db.run("DELETE FROM zone_state WHERE zone_id=?", i)
    db.run("DELETE FROM zones WHERE id=?", i)
    return ok()


@R.post("/api/zones/{id:\\d+}/learn-wifi")
async def learn(req):
    """Remember the WiFi names a tracker hears here, so it can be located here without GPS."""
    db, i, b = req.app["db"], int(req.match_info["id"]), await req.json()
    w = db.one("SELECT * FROM last_wifi WHERE tracker=?", b["tracker"])
    if not w or time.time() - w["ts"] > 1800:
        raise Bad("That tracker has not reported any WiFi in the last 30 minutes.")
    seen = [x for x in json.loads(w["seen"]) if x[1] > -90]
    if not seen:
        raise Bad("The WiFi signals it heard are too weak to use.")
    for mac, _, name in seen:
        db.run("INSERT OR REPLACE INTO wifi_places VALUES(?,?,?)", mac, i, name)
    return ok({"count": len(seen)})


@R.post("/api/alerts/seen")
async def seen(req):
    req.app["db"].run("UPDATE alerts SET seen=1")
    return ok()


@R.put("/api/rough")
async def rough(req):
    on = (await req.json()).get("on") is True
    req.app["db"].run("INSERT OR REPLACE INTO settings VALUES('rough',?)", "1" if on else "0")
    return ok()


@R.get("/api/rough")
async def rough_state(req):
    m = req.app["server"].masts
    return ok({"on": m.on(), "state": m.state})


# --- bluetooth ---
@R.get("/api/bluetooth")
async def bt(req):
    db, ble = req.app["db"], req.app["ble"]
    return ok({"status": ble.status, "error": ble.error, "restarts": ble.restarts, "heard": [ble.public(h) for h in sorted(ble.heard.values(), key=lambda h: -h["rssi"])],
               "tags": [dict(t, check=dict(zip(("state", "text", "steps"), ble.tag_check(t))), card=devices.tag(ble, t), near=t["address"] in ble.heard, hours=round(db.one("SELECT COUNT(*) n FROM presence WHERE address=? AND minute>?", t["address"], int(time.time() / 60) - 1440)["n"] / 60, 1))
                        for t in db.all("SELECT t.*, p.name pet FROM tags t JOIN pets p ON p.id=t.pet_id")]})


@R.post("/api/bluetooth/tags")
async def add_tag(req):
    b, ble = await req.json(), req.app["ble"]
    h = ble.heard.get(b["address"])
    if not h:
        raise Bad("That Bluetooth device is no longer in range.")
    if h["changes"]:
        raise Bad("This device hides behind a changing Bluetooth address, as phones, watches, AirTags and SmartTags do. Pet247 would soon lose it and wrongly say your dog left.")
    req.app["db"].run("INSERT OR REPLACE INTO tags(address,name,pet_id,last_seen,rssi) VALUES(?,?,?,?,?)", b["address"], words(b.get("name")), int(b["pet_id"]), h["last"], h["rssi"])
    return ok()


@R.delete("/api/bluetooth/tags/{a}")
async def del_tag(req):
    req.app["db"].run("DELETE FROM presence WHERE address=?", req.match_info["a"])
    req.app["db"].run("DELETE FROM tags WHERE address=?", req.match_info["a"])
    return ok()


@R.post("/api/bluetooth/inspect")
async def inspect(req):
    return ok(await req.app["ble"].inspect((await req.json())["address"]))


@R.post("/api/bluetooth/ring")
async def ring_tag(req):
    await req.app["ble"].ring((await req.json())["address"])
    return ok()


@R.post("/api/bluetooth/test")
async def test_radio(req):
    return ok({"results": await req.app["ble"].test()})


@R.get("/api/devices")
async def device_cards(req):
    db = req.app["db"]
    return ok({"ways": devices.WAYS, "trackers": {t["id"]: devices.tracker(db, t) for t in db.all("SELECT * FROM trackers WHERE approved=1")}})


# --- usb ---
@R.get("/api/usb")
async def usb(req):
    u = req.app["usb"]
    return ok({"ports": await asyncio.to_thread(u.ports), "chips": await asyncio.to_thread(u.chips), "open": u.name if u.port else None, "error": u.error, "lines": list(u.lines)[-200:]})


@R.post("/api/usb")
async def usb_do(req):
    b, u = await req.json(), req.app["usb"]
    if b.get("do") == "open":
        baud = int(number(b.get("baud", 115200), 300, 1000000, "Port speed"))
        if baud not in (300, 1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600):
            raise Bad("Choose a standard serial port speed.")
        await asyncio.to_thread(u.open, b["port"], baud)
    elif b.get("do") == "close":
        u.close()
    elif b.get("do") == "send":
        await asyncio.to_thread(u.send, b["text"])
    else:
        raise Bad("unknown action")
    return ok()


@R.get("/api/addresses")
async def addresses(req):
    ips = {i[4][0] for i in await asyncio.get_running_loop().getaddrinfo(socket.gethostname(), None, family=socket.AF_INET)}
    return ok({"local": sorted(ips), "port": req.app["server"].port})


def make_app(db, server, ble, usb, demo=False, breeds=None, tunnel=None, cloud=None):
    from . import work      # noqa: F401  adds its routes to R
    app = web.Application(middlewares=[guard], client_max_size=600 * 1024)
    app.update(db=db, server=server, ble=ble, usb=usb, demo=demo, breeds=breeds or {}, cache={}, tunnel=tunnel, cloud=cloud)
    app.add_routes(R)
    app.router.add_static("/web", ROOT / "web")
    app.router.add_static("/breed-img", ROOT / "data/breed_images")
    return app
