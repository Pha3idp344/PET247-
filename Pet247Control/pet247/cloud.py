"""Pet247 online: keeps this laptop and the website in step. Only runs after the owner pastes a link code.

Every 20 seconds the laptop sends what changed here and gets what changed online. Dogs and health records can be edited in both
places: each field that changed on one side is copied to the other. If both changed the same field, the laptop's value wins.
Positions, steps, alerts and tracker states only go up. Lost dogs and "Locate now" / "Ring" come down.
"""
import asyncio
import base64
import json
import logging
import os
import re
import time
import uuid

import aiohttp

from . import devices, insights

log = logging.getLogger("cloud")
URL = os.environ.get("PET247_CLOUD_URL", "https://cfyhqudxzneltqtmglby.supabase.co")
KEY = "sb_publishable_YT-sfpmVSSTEhENS2kbKkQ_E4tvW6jf"       # public by design; the link code is the secret
EVERY, BATCH = 20, 300
PET = ("name", "breed", "sex", "born", "weight", "notes", "neutered", "food_kcal", "goal", "chip", "kind", "owner", "owner_phone", "rate", "kennel",
       "intake", "adoption", "story", "lost")
HEALTH = ("day", "kind", "value", "note", "due", "repeat_days")
TEXT = {"notes", "chip", "owner", "owner_phone", "kennel", "story", "note"}
TABLES = """CREATE TABLE IF NOT EXISTS cloud_rows(kind TEXT, uid TEXT, local_id INTEGER, belongs TEXT, snap TEXT, photo_ts REAL, photo_rev INTEGER DEFAULT 0,
  PRIMARY KEY(kind, uid), UNIQUE(kind, local_id));
CREATE TABLE IF NOT EXISTS cloud_state(key TEXT PRIMARY KEY, value INTEGER);"""


class Refused(Exception):
    pass


def plain(row, fields):
    """A row as the website stores it: empty text is '', other empty values are None, 'lost' in whole seconds."""
    out = {}
    for k in fields:
        v = row.get(k)
        out[k] = (v or "") if k in TEXT else None if v in (None, "") else int(v) if k == "lost" else v
    return out


class Cloud:
    def __init__(self, db, server, ble, breeds, folder):
        self.db, self.server, self.ble, self.breeds, self.file = db, server, ble, breeds, folder / "cloud_key"
        self.state, self.text, self.team, self.last = "off", "", "", None      # off / connecting / on / trouble
        self.task, self.http, self.done, self.sent_steps, self.sent = None, None, [], {}, {}
        self.advice, self.advice_at = {}, 0
        db.c.executescript(TABLES)

    # --- on and off ---
    def connect(self, code):
        code = code.strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", code):
            raise ValueError("That is not a link code. On the website open Team and press Link a laptop.")
        self.disconnect()
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text(code)
        self.start()

    def start(self):
        if self.file.exists() and not self.task:
            self.state = "connecting"
            self.task = asyncio.create_task(self.run(self.file.read_text().strip()))

    def stop(self):
        if self.task:
            self.task.cancel()
        self.task = None

    def disconnect(self):
        """Forget the website. The dogs stay here and online."""
        self.stop()
        self.file.unlink(missing_ok=True)
        self.db.run("DELETE FROM cloud_rows")
        self.db.run("DELETE FROM cloud_state")
        self.state, self.text, self.team, self.last, self.done, self.sent_steps, self.sent = "off", "", "", None, [], {}, {}

    async def run(self, token):
        wait = EVERY
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=40), headers={"apikey": KEY}) as self.http:
            while True:
                try:
                    more = await self.sync(token)
                    self.state, self.text, self.last, wait = "on", "", time.time(), .3 if more else EVERY
                except Refused as e:
                    self.state, self.text, wait = "trouble", str(e), 300
                except (aiohttp.ClientError, OSError, TimeoutError):
                    self.state, self.text, wait = "trouble", "The website cannot be reached. Pet247 keeps trying, and nothing is lost.", min(300, max(wait, 10) * 2)
                except Exception:
                    log.exception("sync")
                    self.state, self.text, wait = "trouble", "Something went wrong. Pet247 keeps trying, and nothing is lost.", min(300, max(wait, 10) * 2)
                await asyncio.sleep(wait)

    async def call(self, name, **args):
        async with self.http.post(f"{URL}/rest/v1/rpc/{name}", json=args) as r:
            body = await r.json(content_type=None)
            if r.status != 200:
                log.warning("%s: %s %s", name, r.status, str(body)[:300])
                raise aiohttp.ClientError(f"answer {r.status}")
        if isinstance(body, dict) and body.get("error") == "unknown":
            raise Refused("The website does not know this laptop any more. Disconnect, then link it again with a new code.")
        return body

    # --- what is here ---
    def get(self, key):
        r = self.db.one("SELECT value FROM cloud_state WHERE key=?", key)
        return r["value"] if r else None

    def put(self, key, value):
        self.db.run("INSERT OR REPLACE INTO cloud_state VALUES(?,?)", key, value)

    def uids(self):
        return {r["local_id"]: r["uid"] for r in self.db.all("SELECT uid,local_id FROM cloud_rows WHERE kind='pets' AND local_id IS NOT NULL AND snap IS NOT NULL")}

    def changes(self, kind, fields, belongs):
        """Compares each row with what the website had last time. Returns (changed rows, their values now, deleted ids)."""
        db, push, now = self.db, [], {}
        rows = {r["id"]: r for r in db.all(f"SELECT * FROM {kind}")}
        for m in db.all("SELECT * FROM cloud_rows WHERE kind=? AND local_id IS NOT NULL", kind):
            r = rows.get(m["local_id"])
            if not r or belongs(r) != m["belongs"]:        # deleted, or its number was reused for another one
                db.run("UPDATE cloud_rows SET local_id=NULL WHERE kind=? AND uid=?", kind, m["uid"])
        known = {m["local_id"]: m for m in db.all("SELECT * FROM cloud_rows WHERE kind=? AND local_id IS NOT NULL", kind)}
        for i, r in rows.items():
            if len(push) >= BATCH:
                break
            m, v = known.get(i), plain(r, fields)
            if belongs(r) is None:
                continue
            if not m:
                m = {"uid": str(uuid.uuid4()), "snap": None}
                db.run("INSERT INTO cloud_rows(kind,uid,local_id,belongs) VALUES(?,?,?,?)", kind, m["uid"], i, belongs(r))
            old = json.loads(m["snap"]) if m["snap"] else {}
            diff = {k: x for k, x in v.items() if k not in old or old[k] != x}
            now[m["uid"]] = v
            if diff:
                push.append({"uid": m["uid"], "set": diff, **({"pet": belongs(r)} if kind == "health" else {})})
        return push, now, [m["uid"] for m in db.all("SELECT uid FROM cloud_rows WHERE kind=? AND local_id IS NULL LIMIT 500", kind)]

    def info(self, uids):
        if time.time() - self.advice_at > 600:
            self.advice_at, skip = time.time(), ("lost", "place", "tag", "radio", "silent")      # these are about this laptop's own pages
            self.advice = {uids[p["id"]]: [{k: a[k] for k in ("level", "text", "why")} for a in insights.build(self.db, p, self.breeds.get(p["breed"]))["advice"] if a["key"] not in skip]
                           for p in self.db.all("SELECT * FROM pets LIMIT 60") if p["id"] in uids}
        home = {u: self.ble.home(i) for i, u in uids.items()}
        tags = [{"pet": uids[t["pet_id"]], "name": t["name"], "battery": t["battery"], "rings": t["can_ring"]} for t in self.db.all("SELECT * FROM tags") if t["pet_id"] in uids]
        return {"tags": tags, "zones": self.db.all("SELECT name,lat,lon,radius FROM zones"), "home": {u: h for u, h in home.items() if h is not None},
                "advice": {u: a for u, a in self.advice.items() if a and u in uids.values()}}

    def trackers(self, uids):
        return [{"id": t["id"], "pet": uids.get(t["pet_id"]), "data": {"name": t["name"], "battery": t["battery"], "network": t["network"], "can": [[r["name"], r["state"]] for r in devices.tracker(self.db, t)], "online": t["id"] in self.server.online,
                 "last_seen": t["last_seen"] and int(t["last_seen"] // 60 * 60)}} for t in self.db.all("SELECT * FROM trackers WHERE approved=1")]

    def after(self, table, key, days):
        """Where to continue in a growing table. Starts a few days back the first time."""
        top = self.db.one(f"SELECT COALESCE(MAX(id),0) n FROM {table}")["n"]
        at = self.get(key)
        if at is None:
            at = self.db.one(f"SELECT COALESCE(MIN(id)-1,?) n FROM {table} WHERE ts>?", top, time.time() - days * 86400)["n"]
        return min(at, top)

    def photos(self, uids):
        """At most one photo per round, because they are large."""
        for r in self.db.all("SELECT p.pet_id,p.ts,c.photo_ts FROM photos p JOIN cloud_rows c ON c.kind='pets' AND c.local_id=p.pet_id WHERE c.photo_ts IS NULL OR c.photo_ts<>p.ts LIMIT 20"):
            if r["pet_id"] in uids:
                raw = self.db.one("SELECT jpg FROM photos WHERE pet_id=?", r["pet_id"])["jpg"]
                return [{"pet": uids[r["pet_id"]], "jpg": base64.b64encode(raw).decode()}], r["ts"]
        return [], None

    # --- one round ---
    async def sync(self, token):
        db, since = self.db, self.get("rev")
        if since is None:                   # first contact: only look, so that dogs that exist on both sides are matched, not doubled
            res = await self.call("laptop_sync", token=token, body={"since": 0})
            await self.apply(token, res, {}, {})
            self.put("rev", res["rev"])
            return True
        pets, pets_now, gone_pets = self.changes("pets", PET, lambda r: str(r["created"]))
        every = {r["local_id"]: r["uid"] for r in db.all("SELECT uid,local_id FROM cloud_rows WHERE kind='pets' AND local_id IS NOT NULL")}
        health, health_now, gone_health = self.changes("health", HEALTH, lambda r: every.get(r["pet_id"]))
        uids = self.uids()                  # dogs the website already knows; the rest follows next round
        body = {"since": since, "pets": pets, "health": health, "gone_pets": gone_pets, "gone_health": gone_health, "done": self.done[:]}
        info, trackers = self.info(uids), self.trackers(uids)
        for key, value in (("info", info), ("trackers", trackers)):
            if self.sent.get(key) != value:
                body[key] = value
        fix_from, alert_from = self.after("fixes", "fixes", 30), self.after("alerts", "alerts", 7)
        fixes = [] if pets else db.all("SELECT * FROM fixes WHERE id>? ORDER BY id LIMIT ?", fix_from, BATCH)
        alerts = [] if pets else db.all("SELECT * FROM alerts WHERE id>? ORDER BY id LIMIT ?", alert_from, BATCH)
        body["fixes"] = [[uids[f["pet_id"]], f["ts"], f["lat"], f["lon"], f["source"], f["accuracy"], f["place"]] for f in fixes if f["pet_id"] in uids]
        body["alerts"] = [[a["ts"], a["level"], a["kind"], uids.get(a["pet_id"]), a["text"]] for a in alerts if a["kind"] != "cloud-lost"]
        days = 30 if not self.sent_steps else 2
        steps = [s for s in db.all("SELECT * FROM steps WHERE day>=date('now',?)", f"-{days} days") if s["pet_id"] in uids and self.sent_steps.get((s["pet_id"], s["day"])) != s["steps"]][:BATCH]
        body["steps"] = [[uids[s["pet_id"]], s["day"], s["steps"]] for s in steps]
        body["photos"], photo_ts = self.photos(uids)

        res = await self.call("laptop_sync", token=token, body=body)

        self.team = res["team"]
        self.done = [d for d in self.done if d not in body["done"]]
        self.sent.update({"info": info, "trackers": trackers})
        self.sent_steps.update({(s["pet_id"], s["day"]): s["steps"] for s in steps})
        for kind, gone in (("pets", gone_pets), ("health", gone_health)):
            for u in gone:
                db.run("DELETE FROM cloud_rows WHERE kind=? AND uid=? AND local_id IS NULL", kind, u)
        if body["photos"]:
            u = body["photos"][0]["pet"]
            rev = next((p["photo_rev"] for p in res["pets"] if p["uid"] == u), None) or 0
            db.run("UPDATE cloud_rows SET photo_ts=?, photo_rev=? WHERE kind='pets' AND uid=?", photo_ts, rev, u)
        if not pets:
            self.put("fixes", fixes[-1]["id"] if fixes else fix_from)
            self.put("alerts", alerts[-1]["id"] if alerts else alert_from)
        await self.apply(token, res, pets_now, health_now)
        self.put("rev", res["rev"])
        for c in res["commands"]:
            if c["id"] not in [d[0] for d in self.done]:
                try:
                    if c["name"] not in ("locate", "find"):
                        raise ValueError(c["name"])
                    if c["name"] == "locate":
                        await self.server.send(c["tracker"], "locate", [])
                    elif not await self.server.ring(c["tracker"], 4):
                        raise ConnectionError("the ring was not confirmed")
                    self.done.append([c["id"], "sent"])
                except Exception as e:
                    log.info("%s for %s: %s", c["name"], c["tracker"], e)
                    self.done.append([c["id"], "failed"])
        came = {r["uid"] for r in res["pets"] + res["health"]}
        return bool(any(r["uid"] in came for r in pets + health) or self.done or body["photos"] or len(fixes) == BATCH or len(alerts) == BATCH or len(steps) == BATCH)

    async def apply(self, token, res, pets_now, health_now):
        db, lost = self.db, False
        for p in res["pets"]:
            m = db.one("SELECT * FROM cloud_rows WHERE kind='pets' AND uid=?", p["uid"])
            if p["deleted"]:
                if m and m["local_id"]:
                    for table in ("fixes", "steps", "alerts"):
                        db.run(f"DELETE FROM {table} WHERE pet_id=?", m["local_id"])
                    db.run("DELETE FROM pets WHERE id=?", m["local_id"])
                db.run("DELETE FROM cloud_rows WHERE kind='pets' AND uid=?", p["uid"])
                continue
            new = {k: p["data"].get(k) for k in PET}
            if m and not m["local_id"]:
                continue                     # deleted here a moment ago
            if not m:
                twin = db.one("""SELECT * FROM pets WHERE lower(name)=lower(?) AND breed IS ? AND id NOT IN (SELECT local_id FROM cloud_rows WHERE kind='pets' AND local_id IS NOT NULL)""", new["name"], new["breed"])
                if twin:                     # the same dog on both sides: fill the gaps here, keep what is filled in
                    mine = plain(twin, PET)
                    fill = {k: v for k, v in new.items() if mine[k] in (None, "") and v not in (None, "")}
                    i, belongs = twin["id"], str(twin["created"])
                    self.write("pets", i, fill)
                else:
                    now = time.time()
                    i = db.run("INSERT INTO pets(name,created) VALUES(?,?)", new["name"], now).lastrowid
                    belongs = str(db.one("SELECT created FROM pets WHERE id=?", i)["created"])
                    self.write("pets", i, new)
                db.run("INSERT INTO cloud_rows(kind,uid,local_id,belongs,snap) VALUES('pets',?,?,?,?)", p["uid"], i, belongs, json.dumps(new))
            else:
                i, now = m["local_id"], db.one("SELECT * FROM pets WHERE id=?", m["local_id"])
                if not now:
                    continue
                here, sent = plain(now, PET), pets_now.get(p["uid"], {})
                take = {k: v for k, v in new.items() if here[k] != v and here[k] == sent.get(k, here[k])}       # not edited here meanwhile
                self.write("pets", i, take)
                db.run("UPDATE cloud_rows SET snap=? WHERE kind='pets' AND uid=?", json.dumps(new), p["uid"])
                if "lost" in take:
                    lost = True
                    db.alert("cloud-lost", f"{new['name']} is marked as {'lost' if new['lost'] else 'found'} on the website", "critical" if new["lost"] else "info", i)
            have = db.one("SELECT photo_rev,photo_ts FROM cloud_rows WHERE kind='pets' AND uid=?", p["uid"])
            if (p["photo_rev"] or 0) > (have["photo_rev"] or 0):
                mine = db.one("SELECT ts FROM photos WHERE pet_id=?", i)
                if not mine or mine["ts"] == have["photo_ts"]:       # a newer photo made here goes up instead
                    raw = base64.b64decode(await self.call("laptop_photo", token=token, pet=p["uid"]) or "")
                    if raw.startswith(b"\xff\xd8\xff") and db.one("SELECT 1 FROM pets WHERE id=?", i):
                        ts = time.time()
                        db.run("INSERT OR REPLACE INTO photos VALUES(?,?,?)", i, ts, raw)
                        db.run("UPDATE cloud_rows SET photo_ts=(SELECT ts FROM photos WHERE pet_id=?), photo_rev=? WHERE kind='pets' AND uid=?", i, p["photo_rev"], p["uid"])
        for h in res["health"]:
            m = db.one("SELECT * FROM cloud_rows WHERE kind='health' AND uid=?", h["uid"])
            if h["deleted"]:
                if m and m["local_id"]:
                    db.run("DELETE FROM health WHERE id=?", m["local_id"])
                db.run("DELETE FROM cloud_rows WHERE kind='health' AND uid=?", h["uid"])
                continue
            pet = db.one("SELECT local_id FROM cloud_rows WHERE kind='pets' AND uid=?", h["pet"])
            if not pet or not pet["local_id"] or not db.one("SELECT 1 FROM pets WHERE id=?", pet["local_id"]) or (m and not m["local_id"]):
                continue
            new = {k: h["data"].get(k) for k in HEALTH}
            if not m:
                twin = db.one("""SELECT id FROM health WHERE pet_id=? AND day=? AND kind=? AND value IS ? AND COALESCE(note,'')=? AND id NOT IN
                  (SELECT local_id FROM cloud_rows WHERE kind='health' AND local_id IS NOT NULL)""", pet["local_id"], new["day"], new["kind"], new["value"], new["note"])
                i = twin["id"] if twin else db.run("INSERT INTO health(pet_id,day,kind) VALUES(?,?,?)", pet["local_id"], new["day"], new["kind"]).lastrowid
                if not twin:
                    self.write("health", i, new)
                db.run("INSERT INTO cloud_rows(kind,uid,local_id,belongs,snap) VALUES('health',?,?,?,?)", h["uid"], i, h["pet"], json.dumps(new))
            else:
                now = db.one("SELECT * FROM health WHERE id=?", m["local_id"])
                if now:
                    here, sent = plain(now, HEALTH), health_now.get(h["uid"], {})
                    self.write("health", m["local_id"], {k: v for k, v in new.items() if here[k] != v and here[k] == sent.get(k, here[k])})
                    db.run("UPDATE cloud_rows SET snap=? WHERE kind='health' AND uid=?", json.dumps(new), h["uid"])
        if lost:
            await self.server.saver_tick(self.ble.home)

    def write(self, table, i, values):
        if values:
            self.db.run(f"UPDATE {table} SET {','.join(k + '=?' for k in values)} WHERE id=?", *values.values(), i)
