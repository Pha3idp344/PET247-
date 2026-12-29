import time
import unittest

from pet247 import doctor
from pet247.db import today
from tests.test_pet247 import System as Base, until


class Work(Base):
    async def call(self, method, path, body=None, status=200):
        r = await self.web.request(method, "/api/" + path, json=body, headers=self.h)
        self.assertEqual(r.status, status, await r.text())
        return await r.json()

    async def test_live_test_uses_real_answers(self):
        t = self.tracker()
        await until(lambda: self.srv.online)
        r = await self.call("POST", "doctor/8800000015/test", {})
        self.assertEqual((r["verdict"], [x["ok"] for x in r["results"]]), ("Works", [True] * 3))
        self.assertEqual(t.got.count("TS"), 1)
        self.assertEqual((await self.call("GET", "doctor/8800000015"))[0]["what"], "Live test")
        t.listen = None                                     # a tracker that connects but never answers
        t.interval = 60
        real = self.srv.write

        async def swallow(tid, content):
            return None
        self.srv.write = swallow
        r = await doctor.live_test(self.db, self.srv, "8800000015", wait=.3)
        self.srv.write = real
        self.assertIn(r["verdict"], ("Did not answer", "Partly works"))
        self.assertFalse(r["results"][0]["ok"])

    async def test_doctor_reads_the_evidence(self):
        self.db.run("INSERT INTO trackers(id,name,approved) VALUES('T','T',1)")
        await self.call("POST", "doctor/T/test", {}, 400)       # not connected: no pretend result
        look = lambda: {c["name"]: c for c in doctor.tracker(self.db, self.srv, self.db.one("SELECT * FROM trackers WHERE id='T'"))}
        self.assertIn("never", look()["Connection"]["text"])
        self.db.run("UPDATE trackers SET last_seen=?, battery=8, signal=10, network='2G'", time.time() - 7200)
        self.db.run("INSERT INTO last_wifi VALUES('T',?,'[]')", time.time() - 7200)
        c = look()
        self.assertEqual([c[k]["state"] for k in ("Connection", "Battery", "Mobile signal", "GPS", "Dog")], ["bad", "bad", "warn", "warn", "warn"])
        self.assertIn("Charge", c["Connection"]["steps"][0])
        await self.call("PUT", "doctor/T/device", {"sim": "+44 7700 900123", "model": "V28", "condition": "in repair"})
        await self.call("PUT", "doctor/T/device", {"sim": "abc"}, 400)
        self.assertEqual((await self.call("GET", "doctor/T"))[0]["text"], "in repair")

    async def test_walk_from_start_to_statement(self):
        t = self.tracker()
        await until(lambda: self.srv.online)
        self.db.run("UPDATE trackers SET away_interval=60")
        await self.call("PUT", "pets/1", {"name": "Rex", "kind": "client", "owner": "Sam", "rate": 12.5})
        w = (await self.call("POST", "walks", {"dogs": [1], "walker": "Ali"}))["id"]
        await until(lambda: t.interval == 60 and "CR" in t.got)
        await self.call("POST", "walks", {"dogs": [1]}, 400)            # already out
        await self.call("POST", "walks", {"dogs": []}, 400)
        await self.call("PUT", f"walks/{w}/dog/1", {"poo": True, "note": "Good boy", "price": 12.5})
        self.db.run("UPDATE walks SET start=start-1800")
        await self.call("POST", f"walks/{w}/end", {})
        x, = await self.call("GET", "walks")
        self.assertEqual((x["minutes"], x["dogs"][0]["poo"]), (30, 1))
        self.assertIsNone(self.db.one("SELECT mode m FROM trackers")["m"])
        g, = await self.call("GET", "statement?month=" + today()[:7])
        self.assertEqual((g["owner"], g["total"], g["unpriced"]), ("Sam", 12.5, 0))
        await self.call("GET", "statement?month=x", status=400)

    async def test_separated_dog(self):
        now = time.time()
        self.db.run("INSERT INTO walks(id,start) VALUES(1,?)", now)
        for i, lat in ((1, 51.5), (2, 51.5002), (3, 51.505)):
            self.db.run("INSERT INTO pets(id,name) VALUES(?,?)", i, f"Dog{i}")
            self.db.run("INSERT INTO walk_dogs(walk_id,pet_id) VALUES(1,?)", i)
            self.db.run("INSERT INTO fixes(tracker,pet_id,ts,lat,lon,source,accuracy) VALUES(?,?,?,?,0,'gps',8)", str(i), i, now, lat)
        self.srv.together(); self.srv.together()
        self.assertEqual([a["pet_id"] for a in self.db.all("SELECT * FROM alerts")], [3])

    async def test_import_is_all_or_nothing(self):
        bad = "name,born,weight\nA,2020-01-01,10\nB,31/12/2020,12\n"
        r = await self.call("POST", "import", {"csv": bad, "kind": "shelter"}, 400)
        self.assertIn("Line 3", r["error"])
        self.assertEqual(self.n("pets"), 0)
        r = await self.call("POST", "import", {"csv": "\ufeffName;Kennel;Breed;Sex\nMax;4B;Space Dog;Male\n;;;\n", "kind": "shelter"})
        self.assertEqual(r, {"added": 1, "unknown_breeds": ["Space Dog"]})
        p = self.db.one("SELECT * FROM pets")
        self.assertEqual((p["kind"], p["kennel"], p["sex"]), ("shelter", "4B", "male"))
        self.db.run("UPDATE pets SET name='=1+1'")
        self.assertIn("'=1+1", await (await self.web.get("/api/dogs.csv")).text())

    async def test_settings(self):
        await self.call("PUT", "settings", {"use": ["shelter", "x"], "org": "Happy Paws"})
        s = (await self.call("GET", "state"))["settings"]
        self.assertEqual((s["use"], s["org"], s["currency"]), ("shelter", "Happy Paws", "£"))


for _n in [n for n in dir(Base) if n.startswith("test_")]:
    setattr(Work, _n, None)
del Base

if __name__ == "__main__":
    unittest.main()
