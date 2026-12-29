"""TCP server the trackers connect to, and everything that happens when one reports."""
import asyncio
import ipaddress
import json
import logging
import secrets
import time

from . import finder
from . import protocol as P
from .db import metres
from .masts import Masts

log = logging.getLogger("tracker")
WALK = 60               # on a walk
APART = 200             # metres from every other dog before a walker is warned
LOST = 30               # seconds between positions while a dog is marked as lost
IDLE = 15 * 60          # trackers send LK every 5 minutes; three missed = gone
MAX_CONNECTIONS = 200
MAX_PENDING = 20        # unknown devices remembered while waiting for approval
OVERHEAD = 80           # TCP/IP headers for one packet and its ACK (estimate, counted in data use)


class TrackerServer:
    def __init__(self, db, port, on_change=lambda: None):
        self.db, self.port = db, port
        self.online = {}        # tracker id -> (vendor, writer)
        self.waiting = {}       # (tracker id, wire command) -> sent time
        self.mode_since = {}    # tracker id -> when Home Saver last changed its mode
        self.outside = 0        # last time anything from the internet reached this port
        self.linked = lambda: False     # True while a rented server passes trackers on to us
        self.masts, self.jobs = Masts(self), set()
        self.probe = None       # (secret, event) while testing the way in
        self.count = 0
        self.server = None

    async def start(self, host="0.0.0.0"):
        self.server = await asyncio.start_server(self.client, host, self.port)
        self.port = self.server.sockets[0].getsockname()[1]

    async def stop(self):
        if self.server:
            self.server.close()
        for _, w in list(self.online.values()):
            w.close()

    async def client(self, reader, writer):
        if self.count >= MAX_CONNECTIONS:
            writer.close()
            return
        self.count += 1
        try:
            if ipaddress.ip_address(writer.get_extra_info("peername")[0]).is_global:
                self.outside = time.time()
        except (TypeError, ValueError):
            pass
        framer, mine = P.Framer(), None
        try:
            while data := await asyncio.wait_for(reader.read(8192), IDLE):
                if self.probe and self.probe[0] in data:
                    self.outside = time.time()
                    self.probe[1].set()
                    return
                for msg in framer.feed(data):
                    # One connection speaks for one tracker.
                    if mine is None:
                        mine = msg.device
                    elif msg.device != mine:
                        raise P.ProtocolError("device ID changed on an open connection")
                    if self.linked():
                        self.outside = time.time()
                    if self.known(msg):
                        self.online[mine] = (msg.vendor, writer)
                        await self.handle(msg)
        except (asyncio.TimeoutError, ConnectionError, P.ProtocolError) as e:
            log.info("closed %s: %s", mine, e or type(e).__name__)
        except Exception:
            log.exception("tracker %s", mine)
        finally:
            self.count -= 1
            if mine in self.online and self.online[mine][1] is writer:
                del self.online[mine]
            writer.close()

    async def test_way_in(self, host, port):
        """Calls the public address like a tracker would and checks that the call arrives here."""
        code, came = secrets.token_hex(16).encode(), asyncio.Event()
        self.probe = (code, came)
        w = None
        try:
            async with asyncio.timeout(12):
                _, w = await asyncio.open_connection(host, port)
                w.write(code)
                await w.drain()
                await came.wait()
            return True
        except (OSError, TimeoutError):
            return False
        finally:
            self.probe = None
            if w:
                w.close()

    def known(self, msg):
        """Unknown devices are only listed for approval: nothing they send is stored."""
        t = self.db.one("SELECT approved FROM trackers WHERE id=?", msg.device)
        if t is None:
            if self.db.one("SELECT COUNT(*) n FROM trackers WHERE approved=0")["n"] >= MAX_PENDING:
                return False
            self.db.run("INSERT INTO trackers(id,vendor,name,last_seen,saver,home_interval) VALUES(?,?,?,?,1,900)",
                        msg.device, msg.vendor, "Tracker " + msg.device[-4:], time.time())
            self.db.alert("new_tracker", f"New tracker {msg.device} is asking to connect", tracker=msg.device)
            return False
        if not t["approved"]:
            self.db.run("UPDATE trackers SET last_seen=? WHERE id=?", time.time(), msg.device)
        return bool(t["approved"])

    async def write(self, tid, content):
        vendor, w = self.online[tid]
        data = P.encode(vendor, tid, content)
        w.write(data)
        await w.drain()
        self.db.add_traffic(tid, down=len(data) + OVERHEAD)

    async def handle(self, m):
        db, tid = self.db, m.device
        db.add_traffic(tid, up=m.size + OVERHEAD, messages=1)
        db.run("UPDATE trackers SET last_seen=?, vendor=? WHERE id=?", time.time(), m.vendor, tid)
        base, network = P.kind(m.command)
        if m.command == "LK":
            await self.write(tid, "LK")         # without this the tracker sends nothing else
            t = db.one("SELECT * FROM trackers WHERE id=?", tid)
            if len(m.args) >= 3 and all(a.strip().isdigit() for a in m.args[:3]):
                db.add_steps(tid, t["pet_id"], int(m.args[0]), time.time())
                self.battery(t, min(100, int(m.args[2])))
        elif network:
            db.add_log(tid, "in", m.text)
            if base == "AL":
                await self.write(tid, "AL")     # otherwise the alarm repeats for ever
            try:
                self.position(tid, P.parse_position(m.args, network))
            except P.ProtocolError as e:
                log.warning("%s: %s", tid, e)
        else:
            text = m.text
            if m.command == "TS":
                s = P.parse_settings(m.text)
                db.run("UPDATE trackers SET settings=? WHERE id=?", json.dumps(s), tid)
                text = "TS (settings received)"
            elif m.command == "VERNO" and m.args:
                db.run("UPDATE trackers SET version=? WHERE id=?", m.args[0][:80], tid)
            done = None
            for wire in P.ANSWERS.get(m.command, (m.command,)):
                if self.waiting.pop((tid, wire), None):
                    done = True
                    db.run("UPDATE proof SET answered=? WHERE tracker=? AND command=?", time.time(), tid, wire)
            db.add_log(tid, "in", text + (" - confirmed by tracker" if done else ""))

    def battery(self, t, level):
        self.db.run("UPDATE trackers SET battery=? WHERE id=?", level, t["id"])
        old = t["battery"]
        for limit in (10, 20):
            if level <= limit and (old is None or old > limit):
                self.db.alert("battery", f"{t['name']} battery is at {level}%", "critical" if limit == 10 else "warning",
                              t["pet_id"], t["id"], quiet=3600)
                break

    def position(self, tid, p):
        db = self.db
        t = db.one("SELECT * FROM trackers WHERE id=?", tid)
        now = time.time()
        ts = p.time.timestamp()
        if ts > now + 300 or ts < now - 90 * 86400:
            ts = now                            # tracker clock is wrong before its first GPS fix
        latest = db.one("SELECT MAX(ts) m FROM fixes WHERE tracker=?", tid)["m"] or 0
        fresh = ts >= latest and now - ts < 1800
        db.run("UPDATE trackers SET network=?, signal=? WHERE id=?", p.network, p.signal, tid)
        if fresh:
            self.battery(t, p.battery)
            db.add_steps(tid, t["pet_id"], p.steps, ts)
        for a in p.alarms:
            text = {"sos": "SOS button pressed", "low_battery": "tracker reports low battery", "removed": "tracker was taken off",
                    "fall": "fall detected", "left_fence": "left the fence set in the tracker",
                    "entered_fence": "entered the fence set in the tracker", "heart_rate": "abnormal heart rate reported"}[a]
            db.alert(a, f"{t['name']}: {text}", "critical" if a in ("sos", "removed", "fall", "heart_rate") else "warning",
                     t["pet_id"], tid, quiet=300)
        if fresh:                               # an empty list matters too: home WiFi is no longer heard
            db.run("INSERT OR REPLACE INTO last_wifi VALUES(?,?,?)", tid, ts, json.dumps(p.wifi))
        # Strong WiFi you taught the app comes first, then GPS, then weaker known WiFi. Never invent a position.
        lat, lon, source, place, acc = p.lat, p.lon, "gps", None, p.accuracy
        z = finder.known_wifi(db, p.wifi) or (None if p.gps_valid else finder.known_wifi(db, p.wifi, -95))
        if not z and not p.gps_valid:
            if fresh and self.masts.on():
                job = asyncio.create_task(self.rough(t, p, ts))
                self.jobs.add(job)
                job.add_done_callback(self.jobs.discard)
            return
        if z:
            lat, lon, source, place, acc = z["lat"], z["lon"], "wifi", z["name"], 50
        db.run("INSERT OR IGNORE INTO fixes(tracker,pet_id,ts,lat,lon,source,accuracy,speed,battery,place) VALUES(?,?,?,?,?,?,?,?,?,?)",
               tid, t["pet_id"], ts, lat, lon, source, acc, p.speed if source == "gps" else None, p.battery, place)
        if fresh:
            self.zones(t, lat, lon, acc or 0)

    async def rough(self, t, p, ts):
        """No GPS and no known WiFi: ask where these routers and masts are. Only fills gaps, and never says a dog left a place."""
        db, real = self.db, "SELECT 1 FROM fixes WHERE tracker=? AND source<>'area' AND ts>?"
        if db.one(real, t["id"], ts - 1800):
            return
        at = await self.masts.find(t["id"], p.network, p.cells, p.wifi)
        if at and not db.one(real, t["id"], ts - 1800) and db.one("SELECT 1 FROM trackers WHERE id=?", t["id"]):
            db.run("INSERT OR IGNORE INTO fixes(tracker,pet_id,ts,lat,lon,source,accuracy,battery) VALUES(?,?,?,?,?,'area',?,?)", t["id"], t["pet_id"], ts, at[0], at[1], at[2], p.battery)

    def zones(self, t, lat, lon, accuracy):
        """Tell the owner once per crossing. The margin stops flapping at the edge."""
        for z in self.db.all("SELECT * FROM zones"):
            d = metres(lat, lon, z["lat"], z["lon"])
            r = self.db.one("SELECT inside FROM zone_state WHERE tracker=? AND zone_id=?", t["id"], z["id"])
            was = r["inside"] if r else None
            margin = min(max(accuracy, 10), 100)
            inside = d <= z["radius"] + (margin if was else 0)
            if was != inside:
                self.db.run("INSERT OR REPLACE INTO zone_state VALUES(?,?,?)", t["id"], z["id"], int(inside))
                if was is not None:
                    who = self.db.one("SELECT name FROM pets WHERE id=?", t["pet_id"]) or t
                    self.db.alert("zone", f"{who['name']} {'arrived at' if inside else 'left'} {z['name']}",
                                  "info" if inside else "critical", t["pet_id"], t["id"])

    async def send(self, tid, name, args):
        wire, content = P.build_command(name, args)
        if tid not in self.online:
            raise ConnectionError("The tracker is not connected right now, so nothing was sent.")
        await self.write(tid, content)
        if wire != "IP":
            self.waiting[(tid, wire)] = time.time()
            self.db.run("INSERT INTO proof VALUES(?,?,?,NULL) ON CONFLICT DO UPDATE SET sent=excluded.sent, answered=NULL", tid, wire, time.time())
        # never keep credentials in the log
        shown = {"apn": f"APN,{args[0]},..." if args else "", "password": "PW,..."}.get(name, content)
        self.db.add_log(tid, "out", shown)
        return shown

    async def ring(self, tid, wait=6):
        """Models ring with different commands. Try the one that worked before, then the other."""
        order = ["find_pet", "find"]
        known = self.db.one("SELECT command FROM proof WHERE tracker=? AND command IN ('BON','FIND') AND answered IS NOT NULL ORDER BY answered DESC", tid)
        if known and known["command"] == "FIND":
            order.reverse()
        for name in order:
            await self.send(tid, name, [])
            wire, t0 = P.COMMANDS[name][0], time.time()
            while time.time() - t0 < wait:
                await asyncio.sleep(.1)
                if (tid, wire) not in self.waiting:
                    return True
        return False

    def together(self):
        """On a group walk, warn when one dog is far from all the others."""
        now = time.time()
        for w in self.db.all("SELECT * FROM walks WHERE end IS NULL"):
            if now - w["start"] > 4 * 3600:
                self.db.alert(f"walk:{w['id']}", "A walk has been running for over 4 hours. End it if you are back.", "warning", quiet=30 * 86400)
            at = []
            for p in self.db.all("SELECT p.id, p.name FROM walk_dogs d JOIN pets p ON p.id=d.pet_id WHERE walk_id=?", w["id"]):
                f = self.db.one("SELECT * FROM fixes WHERE pet_id=? AND source='gps' AND ts>? ORDER BY ts DESC LIMIT 1", p["id"], now - 180)
                if f:
                    at.append((p, f))
            for p, f in at[:1] if len(at) == 2 else at if len(at) > 2 else []:
                far = min(metres(f["lat"], f["lon"], g["lat"], g["lon"]) - (g["accuracy"] or 0) for q, g in at if q["id"] != p["id"]) - (f["accuracy"] or 0)
                if far > APART:
                    other = next(q["name"] for q, _ in at if q["id"] != p["id"]) if len(at) == 2 else "the other dogs"
                    self.db.alert("apart", f"{p['name']} is about {round(far, -1):.0f} m away from {other}", "critical", p["id"], quiet=300)

    async def saver_tick(self, home_now):
        """Bluetooth first, then WiFi, then GPS. home_now(pet_id) -> True / False / None (see finder.py)."""
        self.together()
        for t in self.db.all("""SELECT t.*, p.lost, p.name pet, EXISTS(SELECT 1 FROM walk_dogs d JOIN walks w ON w.id=d.walk_id
                                  WHERE w.end IS NULL AND d.pet_id=t.pet_id) walking FROM trackers t LEFT JOIN pets p ON p.id=t.pet_id
                                WHERE approved=1 AND (p.lost IS NOT NULL OR walking OR t.mode IN ('lost','walk') OR (saver=1 AND t.pet_id IS NOT NULL))"""):
            heard = home_now(t["pet_id"]) if t["pet_id"] else None
            if t["lost"] and heard:
                self.db.alert("nearby", f"Bluetooth hears {t['pet']} near this laptop!", "critical", t["pet_id"], quiet=600)
            if t["id"] not in self.online:
                continue
            if t["lost"]:
                mode, gap = "lost", min(LOST, t["away_interval"])
            elif t["walking"]:
                mode, gap = "walk", min(WALK, t["away_interval"])
            else:
                mode = finder.decide(self.db, heard, t, self.mode_since.get(t["id"], 0)) if t["saver"] and t["pet_id"] else None
                if mode is None and t["mode"] not in ("lost", "walk"):
                    continue
                gap = finder.interval(t, mode) if mode else t["away_interval"]      # found or walk over: back to normal
            if mode == t["mode"]:
                continue
            try:
                await self.send(t["id"], "interval", [gap])
                if mode in ("away", "watch", "lost", "walk"):
                    await self.send(t["id"], "locate", [])
            except (ConnectionError, ValueError) as e:
                log.warning("saver %s: %s", t["id"], e)
                continue
            self.mode_since[t["id"]] = time.time()
            self.db.run("UPDATE trackers SET mode=? WHERE id=?", mode, t["id"])
            if mode == "away" and t["mode"] != "walk":
                self.db.alert("away", f"{t['pet']} is out of Bluetooth and home WiFi range. Live GPS switched on.", "warning",
                              t["pet_id"], t["id"], quiet=600)
