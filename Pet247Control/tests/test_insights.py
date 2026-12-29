import base64
import json
import sqlite3
import tempfile
import time
import unittest
from datetime import date, timedelta
from pathlib import Path

from pet247 import insights as I
from pet247.db import DB, today
from tests.test_pet247 import System as Base, until

HOME = {"lat": 51.5, "lon": -.16, "radius": 100}
BREED = {"name": "Collie", "life": {"min": 12, "max": 14}, "male_weight": {"min": 18, "max": 22}, "traits": {"exercise_minutes": 60}, "tracking": {"escape_risk": "High"}}


def line(start, n, step, lat, dlat, acc=8, src="gps"):
    return [{"ts": start + k * step, "lat": lat + k * dlat, "lon": -.16, "source": src, "accuracy": acc} for k in range(n)]


def ago(d):
    return (date.today() - timedelta(days=d)).isoformat()


class Pure(unittest.TestCase):
    def test_walk_drive_visit(self):
        walk = line(0, 31, 60, 51.51, .0006)            # 67 m a minute, 4 km/h
        t, = I.trips([HOME], walk)
        self.assertEqual((t["kind"], t["minutes"]), ("walk", 30))
        self.assertAlmostEqual(t["km"], 2.0, 1)
        self.assertEqual(I.trips([HOME], line(0, 31, 60, 51.51, .008))[0]["kind"], "drive")
        wobble = [dict(f, lat=51.51 + (k % 2) * .00005) for k, f in enumerate(line(0, 60, 60, 51.51, 0))]
        self.assertEqual(I.trips([HOME], wobble), [])   # standing still is not a walk
        self.assertEqual(I.trips([HOME], line(0, 31, 60, 51.5, .00001)), [])
        self.assertEqual(I.trips([], walk), [])         # no safe place: unknown, not a guess
        self.assertEqual(len(I.trips([HOME], walk + line(9000, 31, 60, 51.51, .0006))), 2)

    def test_food_matches_the_published_formula(self):
        p = {"weight": 10, "born": ago(5 * 365), "goal": None, "neutered": 1, "food_kcal": 350}
        self.assertEqual(I.food(p, BREED)["kcal"], round(70 * 10 ** .75 * 1.6))        # 630
        self.assertEqual(I.food(p, BREED)["grams"], 180)
        self.assertEqual(I.food({**p, "born": ago(60)}, BREED)["kcal"], round(70 * 10 ** .75 * 3))
        self.assertEqual(I.food({**p, "goal": "loss", "born": ago(200)}, BREED)["why"], "still growing")    # never diet a puppy
        for k, v in (("weight", None), ("born", None), ("neutered", None)):
            self.assertIn("missing", I.food({**p, k: v}, BREED))

    def test_weight_change(self):
        w = lambda *r: [{"day": ago(d), "value": v} for d, v in r]
        self.assertEqual(I.weight_change(w((60, 20), (0, 18))), -10)
        self.assertIsNone(I.weight_change(w((5, 20), (0, 18))))
        self.assertIsNone(I.weight_change([]))

    def test_old_database_is_upgraded(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            f = Path(d) / "old.db"
            c = sqlite3.connect(f)
            c.executescript("CREATE TABLE pets(id INTEGER PRIMARY KEY, name TEXT NOT NULL, breed TEXT, sex TEXT, born TEXT, weight REAL, notes TEXT, created REAL);"
                            "CREATE TABLE health(id INTEGER PRIMARY KEY, pet_id INTEGER, day TEXT, kind TEXT, value REAL, note TEXT, due TEXT);INSERT INTO pets(name) VALUES('Old');")
            c.close()
            for _ in range(2):
                db = DB(f)
                p = db.one("SELECT * FROM pets")
                self.assertEqual((p["name"], p["lost"]), ("Old", None))
                I.build(db, p, None)
                db.backup(Path(d) / "b")
                db.c.close()
            self.assertEqual(len(list((Path(d) / "b").glob("*.db"))), 1)


class Connected(Base):
    def dog(self, **k):
        f = {"id": 1, "name": "Rex", "born": ago(5 * 365), "weight": 20, "neutered": 1, **k}
        self.db.run(f"INSERT INTO pets({','.join(f)}) VALUES({','.join('?' * len(f))})", *f.values())

    def keys(self):
        return [a["key"] for a in I.build(self.db, self.db.one("SELECT * FROM pets"), BREED)["advice"]]

    def test_facts_combine(self):
        self.dog()
        self.assertIn("place", self.keys())
        for d in range(2, 12):
            self.db.run("INSERT INTO steps VALUES(1,?,8000)", ago(d))
        self.db.run("INSERT INTO steps VALUES(1,?,2000)", ago(1))
        self.assertIn("activity", self.keys())
        self.db.run("INSERT INTO health(pet_id,day,kind,note) VALUES(1,?,'symptom','limping')", ago(1))
        self.assertEqual(self.keys()[0], "unwell")              # both together are more serious
        I.remind(self.db, {}); I.remind(self.db, {})
        self.assertEqual(self.n("alerts", "kind='unwell'"), 1)

    def test_no_longer_walks_for_an_unwell_dog(self):
        self.dog()
        self.db.run("INSERT INTO zones(name,lat,lon,radius) VALUES('Home',51.5,-0.16,100)")
        for d in range(1, 8):
            self.db.run("INSERT INTO fixes(tracker,pet_id,ts,lat,lon,source,accuracy) VALUES('T',1,?,51.5,-0.16,'gps',8)", time.time() - d * 86400)
        self.assertIn("walks", self.keys())
        self.db.run("INSERT INTO health(pet_id,day,kind,note) VALUES(1,?,'symptom','limping')", ago(1))
        self.assertNotIn("walks", self.keys())

    def test_forecasts(self):
        self.dog()
        self.db.run("INSERT INTO trackers(id,name,approved,pet_id,last_seen,data_limit_mb) VALUES('T','T',1,1,?,1)", time.time())
        self.assertIsNone(I.battery_hours(self.db, "T"))
        for h, b in ((9, 30), (8, 95), (4, 60), (0, 20)):       # charged 8 hours ago, then 75% in 8 hours
            self.db.run("INSERT INTO fixes(tracker,ts,battery) VALUES('T',?,?)", time.time() - h * 3600, b)
        self.assertEqual(I.battery_hours(self.db, "T"), 2)
        self.assertIsNone(I.sim_forecast(self.db, "T"))
        self.assertIn("battery", self.keys())

    async def test_repeat_reminder(self):
        self.dog()
        await self.web.post("/api/pets/1/health", json={"kind": "medicine", "note": "Tablet", "day": ago(30), "repeat_days": 30}, headers=self.h)
        s = await (await self.web.get("/api/state")).json()
        self.assertEqual(s["due"][0]["due"], today())
        url = f"/api/health/{s['due'][0]['id']}/done"
        r = await (await self.web.post(url, json={}, headers=self.h)).json()
        self.assertEqual(r["next"], (date.today() + timedelta(days=30)).isoformat())
        self.assertEqual((await self.web.post(url, json={}, headers=self.h)).status, 400)       # a double click adds nothing
        self.assertEqual(self.n("health"), 2)

    async def test_lost_mode_and_back(self):
        t = self.tracker()
        await until(lambda: self.srv.online)
        self.db.run("UPDATE trackers SET away_interval=60")
        r = await (await self.web.post("/api/pets/1/lost", json={"on": True}, headers=self.h)).json()
        self.assertTrue(r["tracking"])
        await until(lambda: t.interval == 30 and "CR" in t.got)
        await self.srv.saver_tick(lambda p: True)                # heard at home: tell the owner, keep tracking
        self.assertEqual((t.interval, self.n("alerts", "kind='nearby'")), (30, 1))
        await self.web.post("/api/pets/1/lost", json={"on": False}, headers=self.h)
        await until(lambda: t.interval == 60)
        self.assertIsNone(self.db.one("SELECT mode m FROM trackers")["m"])

    async def test_photo_backup_and_insights(self):
        self.dog()
        put = lambda b: self.web.put("/api/pets/1/photo", json={"jpg": base64.b64encode(b).decode()}, headers=self.h)
        self.assertEqual((await put(b"<script>")).status, 400)
        self.assertEqual((await put(b"\xff\xd8\xff123")).status, 200)
        self.assertEqual(await (await self.web.get("/api/pets/1/photo")).read(), b"\xff\xd8\xff123")
        self.assertTrue((await (await self.web.get("/api/backup")).read()).startswith(b"SQLite format 3"))
        d = json.loads(await (await self.web.get("/api/insights")).text())
        self.assertEqual(len(d["1"]["days"]), 30)
        await self.web.put("/api/pets/1", json={"name": "Rex", "weight": 21, "neutered": "no"}, headers=self.h)
        d = json.loads(await (await self.web.get("/api/insights")).text())       # fresh after a change
        self.assertEqual(d["1"]["weights"][-1]["value"], 21)


# the shared base class has its own tests; do not run them twice
for _n in [n for n in dir(Base) if n.startswith("test_")]:
    setattr(Connected, _n, None)
del Base

if __name__ == "__main__":
    unittest.main()
