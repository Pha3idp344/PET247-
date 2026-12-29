"""Rough position from masts and WiFi. The service is replaced by a pretend one: nothing leaves the computer."""
import asyncio
import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pet247 import devices, masts as M, protocol as P
from pet247.db import DB
from pet247.tracker_server import TrackerServer

CELLS = [(234, 30, 18264, 22511, 125)]
WIFI = [("1c:fa:68:13:a5:b4", -55, "Shop"), ("1c:fa:68:13:a5:b5", -71, "Cafe")]
OK = {"location": {"lat": 51.5, "lng": -.1}, "accuracy": 120.0}


class Ask(unittest.TestCase):
    def test_what_is_sent(self):
        q = M.question("4G", CELLS, WIFI)
        self.assertEqual(q["cellTowers"], [{"radioType": "lte", "mobileCountryCode": 234, "mobileNetworkCode": 30, "locationAreaCode": 18264, "cellId": 22511}])
        self.assertEqual((len(q["wifiAccessPoints"]), q["fallbacks"]["ipf"], q["considerIp"]), (2, False, False))
        self.assertNotIn("Shop", str(q))
        private = [("1c:fa:68:13:a5:b4", -55, "Shop_nomap"), ("1e:fa:68:13:a5:b5", -60, "Phone"), ("1c:fa:68:13:a5:b6", -60, ""), WIFI[0]]
        self.assertNotIn("wifiAccessPoints", M.question("4G", CELLS, private))
        self.assertIsNone(M.question("4G", [], WIFI[:1]))
        self.assertIsNone(M.question("5G", CELLS, []))

    def test_bad_answers_are_refused(self):
        self.assertEqual(M.read(OK), (51.5, -.1, 120))
        for d in ({}, {"location": None}, dict(OK, fallback="ipf"), dict(OK, accuracy=600000), {"location": {"lat": 0, "lng": 0}, "accuracy": 9}, dict(OK, location={"lat": 95, "lng": 0})):
            self.assertIsNone(M.read(d))

    def test_networks(self):
        self.assertEqual([P.kind(c)[1] for c in ("UD", "UD3", "UD_LTE", "UD_WCDMA", "UD_NR", "UD_NBIOT")], ["2G", "3G", "4G", "3G", "5G", "NBIOT"])


class Use(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = DB(":memory:")
        self.srv, self.asked, self.answer = TrackerServer(None, 0), 0, (200, OK)
        self.srv.db = self.db               # the app starts it this way round
        self.db.run("INSERT INTO pets(id,name) VALUES(1,'Rex')")
        self.db.run("INSERT INTO trackers(id,name,approved,pet_id) VALUES('T','T',1,1)")
        self.db.run("INSERT INTO zones(name,lat,lon,radius) VALUES('Home',40,0,50)")

        async def ask(body):
            self.asked += 1
            return self.answer
        self.srv.masts.ask = ask

    async def report(self, back=0, gps=False, cell=22511):
        t = datetime.fromtimestamp(time.time() - back, timezone.utc)
        args = f"{t:%d%m%y},{t:%H%M%S},{'A' if gps else 'V'},51.6,N,0.1,W,0,0,0,9,60,80,5,0,00000000,1,255,234,30,18264,{cell},125,0,8.5".split(",")
        self.srv.position("T", P.parse_position(args, "4G"))
        await asyncio.sleep(.02)
        return [(f["source"], f["lat"]) for f in self.db.all("SELECT * FROM fixes ORDER BY ts")]

    def switch(self, v="1"):
        self.db.run("INSERT OR REPLACE INTO settings VALUES('rough',?)", v)

    async def test_off_until_switched_on(self):
        self.assertEqual((await self.report(), self.asked), ([], 0))

    async def test_fills_the_gap_and_asks_once(self):
        self.switch()
        self.assertEqual(await self.report(100), [("area", 51.5)])
        await self.report(50)
        self.assertEqual(self.asked, 1)                 # same masts: answer remembered
        await self.report(20, cell=9)
        self.assertEqual(self.asked, 1)                 # new masts, but within 5 minutes
        self.assertEqual(self.db.one("SELECT COUNT(*) n FROM alerts WHERE kind IN ('leave','enter')")["n"], 0)
        self.assertEqual({r["name"]: r["state"] for r in devices.tracker(self.db, self.db.one("SELECT * FROM trackers"))}["Rough position without GPS"], "works")

    async def test_real_position_wins(self):
        self.switch()
        await self.report(100, gps=True)
        self.assertEqual((await self.report(), self.asked), ([("gps", 51.6)], 0))

    async def test_service_trouble(self):
        self.switch()
        self.answer = (429, {})
        self.assertEqual(await self.report(100), [])
        self.srv.masts.asked.clear()
        await self.report(50, cell=7)
        self.assertEqual(self.asked, 1)                 # told to stop: waits
        self.assertIn("429", self.srv.masts.state)


if __name__ == "__main__":
    unittest.main()
