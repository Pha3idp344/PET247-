import asyncio
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer as WebServer

from pet247 import finder
from pet247 import protocol as P
from pet247.api import make_app
from pet247.ble import Bluetooth, changes_address
from pet247.db import DB
from pet247.simulator import FakeTracker
from pet247.tracker_server import TrackerServer
from pet247.usb import Usb, parse_chips

# Copied from the manufacturer's document
DOC = "050218,060013,A,43.720963,N,123.2604950,E,0.00,244.2,0.0,19,40,56,0,0,00100008,2,255,460,0,18264,22511,125,18264,22512,115,0,3.4"


class Protocol(unittest.TestCase):
    def test_document_examples(self):
        m, = P.Framer().feed(b"[SG*8800000015*000D*LK,50,100,100]")
        self.assertEqual((m.device, m.command, m.args), ("8800000015", "LK", ["50", "100", "100"]))
        self.assertEqual(P.encode("SG", "8800000015", "LK"), b"[SG*8800000015*0002*LK]")
        self.assertEqual(P.encode("SG", "8800000015", "UPLOAD,10"), b"[SG*8800000015*0009*UPLOAD,10]")

    def test_document_position_with_wrong_length(self):
        m, = P.Framer().feed(f"[3G*2716343644*0083*AL_LTE,{DOC}]".encode())     # the document's own length is wrong
        base, net = P.kind(m.command)
        p = P.parse_position(m.args, net)
        self.assertEqual((base, net, p.lat, p.lon, p.battery, p.accuracy), ("AL", "4G", 43.720963, 123.260495, 56, 3.4))
        self.assertEqual(p.time, datetime(2018, 2, 5, 6, 0, 13, tzinfo=timezone.utc))
        self.assertEqual(p.alarms, ["removed"])
        self.assertEqual(p.cells[1], (460, 0, 18264, 22512, 115))

    def test_split_joined_and_garbage(self):
        a, b = P.encode("3G", "8800000015", "LK"), P.encode("3G", "8800000015", "UD," + DOC)
        stream, f, got = b"\x00junk" + a + b + a, P.Framer(), []
        for i in range(len(stream)):
            got += f.feed(stream[i:i + 1])
        self.assertEqual([m.command for m in got], ["LK", "UD", "LK"])

    def test_south_west_and_wifi_with_comma(self):
        t = "281226,120000,A,33.5,S,70.6,W,0,0,0,9,80,70,5,0,00010000,0,0,460,0,2,My, WiFi,1C:fa:68:13:a5:b4,-61,x,1c:fa:68:13:a5:b5,-87,25.0"
        p = P.parse_position(t.split(","), "2G")
        self.assertEqual((p.lat, p.lon, p.alarms), (-33.5, -70.6, ["sos"]))
        self.assertEqual([w[:2] for w in p.wifi], [("1c:fa:68:13:a5:b4", -61), ("1c:fa:68:13:a5:b5", -87)])

    def test_no_gps_is_never_a_position(self):
        p = P.parse_position(DOC.replace(",A,43.720963,N,123.2604950", ",A,0.0,N,0.0").split(","), "2G")
        self.assertFalse(p.gps_valid)

    def test_commands_reject_injection(self):
        self.assertEqual(P.build_command("interval", ["60"]), ("UPLOAD", "UPLOAD,60"))
        for name, args in (("interval", ["5"]), ("server", ["x]", 1]), ("server", ["a,b", 80]), ("MONITOR", []), ("apn", ["a", "b*", "", "23430"])):
            with self.assertRaises(ValueError):
                P.build_command(name, args)

    def test_password_removed(self):
        self.assertEqual(P.parse_settings("TS,ver:G29;\nupload:30S;\npw:123456;"), {"ver": "G29", "upload": "30S"})


async def until(check, limit=5):
    end = time.time() + limit
    while time.time() < end:
        if check():
            return
        await asyncio.sleep(.02)
    raise AssertionError("condition not reached")


class System(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = DB(Path(self.tmp.name) / "t.db")
        self.srv = TrackerServer(self.db, 0)
        await self.srv.start("127.0.0.1")
        self.ble = Bluetooth(self.db)
        self.web = TestClient(WebServer(make_app(self.db, self.srv, self.ble, Usb())))
        await self.web.start_server()
        self.jobs = []
        self.h = {"X-Pet247": "1"}

    async def asyncTearDown(self):
        for j in self.jobs:
            j.cancel()
        await asyncio.gather(*self.jobs, return_exceptions=True)
        await self.web.close()
        await self.srv.stop()
        self.db.c.close()
        self.tmp.cleanup()

    def tracker(self, net="4G", approve=True):
        t = FakeTracker("8800000015", net, 51.5, -.16, 50, .1)
        if approve:
            self.db.run("INSERT INTO pets(id,name) VALUES(1,'Rex')")
            self.db.run("INSERT INTO trackers(id,name,approved,pet_id) VALUES('8800000015','T',1,1)")
        self.jobs.append(asyncio.create_task(t.run(self.srv.port)))
        return t

    def n(self, table, where="1"):
        return self.db.one(f"SELECT COUNT(*) n FROM {table} WHERE {where}")["n"]

    async def test_unknown_tracker_waits_for_approval(self):
        self.tracker(approve=False)
        await until(lambda: self.n("trackers", "approved=0"))
        await asyncio.sleep(.3)
        self.assertEqual((self.n("fixes"), self.n("log"), self.srv.online), (0, 0, {}))
        r = await self.web.put("/api/trackers/8800000015", json={"name": "Mine"}, headers=self.h)
        self.assertEqual(r.status, 200)
        await until(lambda: self.n("fixes"))

    async def test_4g_and_2g_positions(self):
        for net in ("4G", "2G"):
            with self.subTest(net):
                if net == "4G":
                    self.t = self.tracker(net)
                else:
                    self.t.net = "2G"
                await until(lambda: self.db.one("SELECT network n FROM trackers")["n"] == net)
        await until(lambda: self.n("fixes"))
        s = await (await self.web.get("/api/state")).json()
        self.assertAlmostEqual(s["pets"][0]["fix"]["lat"], 51.5, 1)
        self.assertGreater(s["trackers"][0]["month_mb"], 0)
        self.assertIn("LK", self.t.got)
        await until(lambda: (self.db.one("SELECT SUM(steps) s FROM steps")["s"] or 0) > 0)

    async def test_command_round_trip(self):
        t = self.tracker()
        await until(lambda: self.srv.online)
        post = lambda **b: self.web.post("/api/trackers/8800000015/command", json=b, headers=self.h)
        self.assertEqual((await post(name="status")).status, 200)
        await until(lambda: self.db.one("SELECT settings s FROM trackers")["s"])
        self.assertNotIn("123456", str(self.db.all("SELECT * FROM trackers") + self.db.all("SELECT * FROM log")))
        self.assertEqual((await post(name="power_off")).status, 400)        # needs confirm
        self.assertEqual((await post(name="MONITOR")).status, 400)
        self.assertEqual((await post(name="interval", args=[30])).status, 200)
        await until(lambda: t.interval == 30 and self.n("log", "text LIKE 'UPLOAD%confirmed%'"))

    async def test_wifi_place_without_gps(self):
        t = self.tracker()
        await until(lambda: self.n("last_wifi"))
        z = await (await self.web.post("/api/zones", json={"name": "Home", "lat": 51.5, "lon": -.16, "radius": 400}, headers=self.h)).json()
        r = await self.web.post(f"/api/zones/{z['id']}/learn-wifi", json={"tracker": "8800000015"}, headers=self.h)
        self.assertEqual((await r.json())["count"], 2)
        t.gps = False
        await until(lambda: self.n("fixes", "source='wifi' AND place='Home'"))

    async def test_zone_alert_once(self):
        t = self.tracker()
        self.db.run("INSERT INTO zones(name,lat,lon,radius) VALUES('Home',51.5,-0.16,400)")
        await until(lambda: self.n("zone_state", "inside=1"))
        await asyncio.sleep(1.1)
        t.lat = 51.6
        await until(lambda: self.n("alerts", "kind='zone'"))
        await asyncio.sleep(1.2)
        self.assertEqual([a["text"] for a in self.db.all("SELECT text FROM alerts WHERE kind='zone'")], ["Rex left Home"])

    async def test_alarm_is_acknowledged(self):
        self.tracker()
        await until(lambda: self.srv.online)
        self.jobs[0].cancel()
        t = FakeTracker("8800000015", "4G", 51.5, -.16)
        r, w = await asyncio.open_connection("127.0.0.1", self.srv.port)
        w.write(P.encode("3G", t.device, t.position("AL_LTE", "00100000")))
        self.assertEqual(await asyncio.wait_for(r.readuntil(b"]"), 3), b"[3G*8800000015*0002*AL]")
        await until(lambda: self.n("alerts", "kind='removed'"))
        w.close()

    async def test_bluetooth_then_wifi_then_gps(self):
        t = self.tracker()
        await until(lambda: self.srv.online and self.n("last_wifi"))
        self.db.run("UPDATE trackers SET saver=1, home_interval=900, away_interval=30")
        self.db.run("INSERT INTO zones(id,name,lat,lon,radius) VALUES(1,'Home',51.5,-0.16,400)")
        mode = lambda: self.db.one("SELECT mode m FROM trackers")["m"]
        await self.srv.saver_tick(lambda p: None)
        self.assertEqual((t.interval, mode()), (.1, None))      # nothing set up: leave the tracker alone
        await self.srv.saver_tick(lambda p: True)
        await until(lambda: t.interval == 900)
        self.db.run("INSERT INTO wifi_places VALUES('1c:fa:68:13:a5:b4',1,'HomeWiFi')")
        await self.srv.saver_tick(lambda p: False)              # tag silent but home WiFi still heard: garden
        await until(lambda: t.interval == 300)
        self.assertEqual((mode(), self.n("alerts", "kind='away'")), ("wifi", 0))
        self.db.run("UPDATE last_wifi SET seen='[]', ts=?", time.time() + 1)
        await self.srv.saver_tick(lambda p: False)
        await until(lambda: t.interval == 30 and "CR" in t.got)
        self.assertEqual((mode(), self.n("alerts", "kind='away'")), ("away", 1))

    def test_finder_is_careful(self):
        now, d = time.time(), finder.decide
        self.db.run("INSERT INTO pets(id,name) VALUES(1,'Rex')")
        self.db.run("INSERT INTO zones(id,name,lat,lon,radius) VALUES(1,'Home',51.5,-0.16,400)")
        self.db.run("INSERT INTO wifi_places VALUES('m',1,'x')")
        t = lambda mode: {"id": "T", "pet_id": 1, "mode": mode}
        put = lambda ts, seen: self.db.run("INSERT OR REPLACE INTO last_wifi VALUES('T',?,?)", ts, seen)
        self.assertEqual(d(self.db, None, t("home")), "watch")          # Bluetooth switched off: do not keep resting
        put(now - 700, '[["m",-50,"x"]]')
        self.assertEqual(d(self.db, False, t("home")), "away")          # old WiFi report must not hide an escape
        put(now - 60, '[["m",-50,"x"]]')
        self.assertEqual(d(self.db, None, t("watch"), now - 90), "wifi")
        self.db.run("INSERT INTO tags(address,name,pet_id,last_seen) VALUES('A','t',1,?)", now - 30)
        self.assertEqual(d(self.db, False, t("home")), "away")          # WiFi heard before the tag went silent
        put(now, '[["m",-90,"x"]]')
        self.assertEqual(d(self.db, False, t("wifi")), "away")          # too weak to mean home
        self.assertIsNone(d(self.db, None, t("watch"), now + 5))        # wait for the next report

    def test_bluetooth_presence_logic(self):
        now = time.time()
        self.db.run("INSERT INTO pets(id,name) VALUES(1,'Rex')")
        self.db.run("INSERT INTO tags(address,name,pet_id,last_seen) VALUES('A','t',1,?)", now - 600)
        self.ble.status, self.ble.since = "off", None
        self.assertIsNone(self.ble.home(1))             # radio off must never look like "dog gone"
        self.ble.status, self.ble.since = "on", now - 10
        self.assertIsNone(self.ble.home(1))             # only just started listening
        self.ble.since = now - 600
        self.assertIs(self.ble.home(1), False)
        self.db.run("UPDATE tags SET last_seen=?", now)
        self.assertIs(self.ble.home(1), True)

    async def test_other_websites_blocked(self):
        self.assertEqual((await self.web.post("/api/pets", json={"name": "x"})).status, 403)
        self.assertEqual((await self.web.get("/api/state", headers={"Host": "evil.example"})).status, 403)

    async def test_pet_and_health(self):
        bad = await self.web.post("/api/pets", json={"name": "Rex", "weight": 900}, headers=self.h)
        self.assertEqual(bad.status, 400)
        i = (await (await self.web.post("/api/pets", json={"name": "Rex", "weight": 20}, headers=self.h)).json())["id"]
        await self.web.post(f"/api/pets/{i}/health", json={"kind": "weight", "value": 21.5, "day": "2099-01-01"}, headers=self.h)
        s = await (await self.web.get("/api/state")).json()
        self.assertEqual(s["pets"][0]["weight"], 21.5)
        self.assertEqual((await self.web.delete(f"/api/pets/{i}", headers=self.h)).status, 200)

    async def test_phones_cannot_be_dog_tags(self):
        self.assertTrue(changes_address("58:AC:F0:6C:61:6A", True, {}))
        self.assertTrue(changes_address("F9:F1:0D:15:C7:60", True, {0x004C: b""}))      # Apple
        self.assertFalse(changes_address("FD:EB:64:4F:62:FD", True, {}))
        self.assertFalse(changes_address("20:35:34:DC:E2:B6", False, {}))
        self.db.run("INSERT INTO pets(id,name) VALUES(1,'Rex')")
        for changes, status in ((True, 400), (False, 200)):
            self.ble.heard["A"] = {"address": "A", "name": "", "rssi": -50, "last": time.time(), "changes": changes}
            r = await self.web.post("/api/bluetooth/tags", json={"address": "A", "pet_id": 1, "name": "tag"}, headers=self.h)
            self.assertEqual(r.status, status)

    def test_usb_chip_names(self):
        self.assertEqual(parse_chips(""), [])
        c, = parse_chips('{"id":"USB\\\\VID_1E04&PID_0900\\\\X","ok":false}')
        self.assertIn("2G", c["name"])
        self.assertFalse(c["ready"])

    def test_step_counter_restart(self):
        self.db.run("INSERT INTO pets(id,name) VALUES(1,'Rex')")
        self.db.run("INSERT INTO trackers(id,pet_id) VALUES('T',1)")
        for c in (1000, 1200, 50):
            self.db.add_steps("T", 1, c, time.time())
        self.assertEqual(self.db.one("SELECT steps s FROM steps")["s"], 250)


if __name__ == "__main__":
    unittest.main()
