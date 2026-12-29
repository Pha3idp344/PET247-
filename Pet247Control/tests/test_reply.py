"""Reading a tracker's answer before it has ever connected, over text or cable."""
import asyncio
import sys
import time
import unittest
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pet247 import devices, protocol as P, reply
from pet247.db import DB
from pet247.simulator import FakeTracker
from pet247.tracker_server import TrackerServer

# The example printed in the maker's document, with test phone numbers added.
DOC = """[SG*5678901234*00FC*TS,ver:G29_BASE_V1.00_2014.04.24_09.47.23;
ID:SG*5678901234;
imei:1234SG*56789012345;
url:113.81.229.9;
port:5900;
center:07700900123;
slave:;
upload:30S;
work mode:1;
bat level:3;
language:1;
zone:8.00;
GPS:NO(0);
GPRS:OK(89);
LED:OFF;
pw:123456;]"""


class Read(unittest.TestCase):
    def states(self, text, *a):
        r = reply.explain(text, *a)
        return r, {c["name"]: c for c in r["checks"]}

    def test_document_example(self):
        r, c = self.states(DOC, "my.example", 5247)
        self.assertEqual({k: v["state"] for k, v in c.items()}, {"Power, SIM and password": "good", "Model": "good", "Internet over the SIM": "good",
            "Where it sends positions": "warn", "GPS": "unknown", "Battery": "warn", "How often it reports": "warn", "Password": "warn"})
        self.assertEqual(c["Where it sends positions"]["fix"], {"sms": "pw,123456,ip,my.example,5247#"})
        self.assertIn("113.81.229.9, port 5900", c["Where it sends positions"]["text"])
        for secret in ("07700900123", "5678901234", "56789012345"):
            self.assertNotIn(secret, str(r))

    def test_text_message_forms(self):
        r, c = self.states("ver:RF-V43_LTE_1.2;ip_url:my.example;port:5247;upload:600S;bat level:87;GPS:OK(7);NET:NO(0);pw:654321;", "my.example", 5247)
        self.assertEqual((c["Internet over the SIM"]["state"], c["Where it sends positions"]["state"], c["Battery"]["text"], c["GPS"]["state"]), ("bad", "good", "87%.", "good"))
        self.assertIn("V43", c["Model"]["text"].split("model")[1])
        self.assertNotIn("654321", str(r))
        self.assertTrue(r["verdict"].startswith("Fix this first"))
        self.assertEqual(self.states(DOC)[1]["Where it sends positions"]["fix"], {"go": "setup"})      # no Pet247 address yet

    def test_other_texts(self):
        self.assertIn("refused", self.states("Error! password")[0]["verdict"])
        for junk in ("", "Hello, see you at 5", "pw:123456", "http://x.example/a:b", "x" * 9000):
            self.assertIn("not look like", self.states(junk)[0]["verdict"], junk[:20])


class FakeUsb:
    def __init__(self, answer, tracker=True, chips=()):
        self.answer, self.t, self.c, self.lines, self.n, self.asked, self.closed = answer, tracker, list(chips), deque(), 0, [], 0

    chips = lambda self: self.c
    ports = lambda self: [{"device": "COM9", "name": "x", "tracker": self.t}]

    def open(self, d):
        if self.answer is None:
            raise ValueError("busy")

    def send(self, t):
        self.asked.append(t)
        for x in self.answer.get(t, []):
            self.n += 1
            self.lines.append({"n": self.n, "ts": time.time(), "way": "in", "text": x})

    def close(self):
        self.closed += 1


class Cable(unittest.TestCase):
    def test_cable(self):
        u = FakeUsb({reply.ASK: DOC.split("\n")})
        self.assertIn("Alive", reply.cable(u, "my.example", 5247, .3)["verdict"])
        self.assertEqual(u.closed, 1)
        for answer, word in (({"AT": ["OK"]}, "modem"), ({}, "does not answer"), (None, "does not answer")):
            u = FakeUsb(answer)
            self.assertIn(word, reply.cable(u, wait=.2)["checks"][0]["text"])
        other = FakeUsb({}, tracker=False)
        self.assertIn("No tracker", reply.cable(other, wait=.2)["verdict"])
        self.assertEqual(other.asked, [])                       # never writes to a port that is something else
        self.assertIn("cannot be read", reply.cable(FakeUsb({}, False, [{"name": "2G tracker", "ready": False, "advice": "Text it."}]))["verdict"])


LOG = """gps:0,snr:0,agps:0,fix:0,is_gprs_attached:1,gsm:0,sim:0,signal:100,bat:39,pwon_count:27,upload=600
--gprs_creater_put.ip_url:a.igps123.com,port=8888.
--gprs_creater_put.ip_url:agpse.3g-elec.com,port=8089.
read_imsi.,""".split("\n")                              # from a real tracker


TS = """ver:R36S_RFHZ_V47_V1.0_2023.11.01_19.47.31;
ID:1412345678;
imei:861234567890123;
ip_url:%s;
port:%s;
center:;
upload:600S;
bat level:99;
NET:NO(100);"""                                            # from the same tracker, its numbers made up


class Log(unittest.TestCase):
    def test_real_messages(self):
        r = reply.explain_log(LOG, "my.example")
        c = {x["name"]: x for x in r["checks"]}
        self.assertEqual((c["SIM card"]["state"], c["Battery"]["text"], c["GPS"]["state"]), ("bad", "39%.", "unknown"))
        self.assertIn("a.igps123.com, port 8888", c["Where it sends positions"]["text"])
        self.assertIn("SIM", r["verdict"])

    def test_sim_number_stays_private(self):
        r = reply.explain_log([LOG[0], "read_imsi.234150999999999,", "--gprs_creater_put.ip_url:my.example,port=5247."], "my.example")
        self.assertEqual({c["name"]: c["state"] for c in r["checks"]}["SIM card"], "good")
        self.assertIn("To your Pet247", str(r))
        self.assertNotIn("234150", str(r))
        self.assertEqual({c["name"]: c["state"] for c in reply.explain_log(LOG[:1])["checks"]}["SIM card"], "warn")

    def test_second_port_is_only_listened_to(self):
        u = FakeUsb({})
        u.ports = lambda: [{"device": "COM8", "name": "SPRD AT (COM8)", "tracker": True}, {"device": "COM9", "name": "SPRD DIAG (COM9)", "tracker": True}]
        opened = []
        def start(d):
            opened.append(d)
            if d == "COM9":
                u.answer = {"go": LOG}
                import threading
                threading.Timer(.05, lambda: (u.send("go"), u.asked.clear())).start()
        u.open = start
        self.assertIn("SIM", reply.cable(u, wait=.3)["verdict"])
        self.assertEqual((opened, u.asked), (["COM9"], [reply.SETTINGS]))       # it only asks, it changes nothing

    def test_settings_by_cable(self):
        r = reply.explain_log(LOG, "", 5247, reply.items(TS % (reply.OWN, 5247)))
        c = {x["name"]: x for x in r["checks"]}
        self.assertEqual((c["Where it sends positions"]["state"], c["Changing settings by cable"]["state"]), ("good", "good"))
        self.assertIn("600 seconds", c["How often it reports"]["text"])
        self.assertNotIn("861234", str(r))

    def test_change_address(self):
        class Tracker(FakeUsb):
            now, deaf = ("a.igps123.com", 8888), False
            ports = lambda self: [{"device": "COM9", "name": "SPRD DIAG (COM9)", "tracker": True}]
            def send(self, t):
                if t.startswith("AT:ip,") and not self.deaf:
                    _, h, p = t[3:-1].split(",")
                    self.now = h, int(p)
                self.answer = {t: (TS % self.now).split("\n")} if t == reply.SETTINGS else {}
                super().send(t)
        u = Tracker({})
        self.assertEqual(reply.set_address(u, reply.OWN, 5247, .3), {"old": ["a.igps123.com", 8888], "new": [reply.OWN, 5247]})
        self.assertEqual(u.closed, 1)
        u = Tracker({})
        u.deaf = True
        with self.assertRaisesRegex(ValueError, "did not confirm.*a.igps123.com"):
            reply.set_address(u, reply.OWN, 5247, .3)
        for bad in ("x,reset", "a b.com", "", "nodot"):
            u = Tracker({})
            with self.assertRaises(ValueError):
                reply.set_address(u, bad, 5247, .3)
            self.assertEqual(u.asked, [])


class Protect(unittest.IsolatedAsyncioTestCase):
    async def test_password_and_strangers(self):
        for bad in ("123456", "12345", "abcdef", "12345,"):
            with self.assertRaises(ValueError):
                P.build_command("password", [bad])
        self.assertTrue(P.COMMANDS["password"][2])
        db = DB(":memory:")
        srv = TrackerServer(db, 0)
        await srv.start("127.0.0.1")
        db.run("INSERT INTO trackers(id,name,approved,network) VALUES('8800000043','T',1,'4G')")
        task = asyncio.create_task(FakeTracker("8800000043", "4G", 51.5, -.1).run(srv.port))
        try:
            for _ in range(80):
                if "8800000043" in srv.online:
                    break
                await asyncio.sleep(.05)
            card = lambda: {r["name"]: r["state"] for r in devices.tracker(db, db.one("SELECT * FROM trackers"))}
            self.assertEqual((card()["Taken-off alarm"], card()["Block calls from strangers"]), ("unknown", "says"))
            self.assertEqual(await srv.send("8800000043", "password", ["908172"]), "PW,...")
            await srv.send("8800000043", "block_strangers", [1])
            await asyncio.sleep(.5)
            self.assertEqual(card()["Block calls from strangers"], "works")
            self.assertNotIn("908172", str(db.all("SELECT * FROM log")))
        finally:
            task.cancel()
            await srv.stop()


if __name__ == "__main__":
    unittest.main()
