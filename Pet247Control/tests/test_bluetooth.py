"""Bluetooth decoding and fault finding, ringing, device cards. Standard example packets, no radio needed."""
import asyncio
import json
import sys
import time
import unittest
from collections import namedtuple
from pathlib import Path
from types import SimpleNamespace as O
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aiohttp.test_utils import TestClient, TestServer as WebServer

from pet247 import beacon, ble as B, devices, doctor, protocol as P
from pet247.api import make_app
from pet247.db import DB
from pet247.simulator import FakeTracker
from pet247.tracker_server import TrackerServer
from pet247.usb import Usb

U = lambda x: f"0000{x}-0000-1000-8000-00805f9b34fb"
IB = bytes.fromhex("0215" + "f7826da64fa24e988024bc5b71e0893e" + "0001" + "0002" + "c5")


def advert(rssi=-60, name=None, makers=None, services=(), data=None, random=False, connects=True):
    kind = O(name="RANDOM" if random else "PUBLIC")
    return O(rssi=rssi, local_name=name, manufacturer_data=makers or {}, service_uuids=list(services), service_data=data or {}, tx_power=None,
             platform_data=(None, O(adv=O(bluetooth_address_type=kind, is_connectable=connects), scan=None)))


class Decode(unittest.TestCase):
    def test_formats(self):
        r = beacon.read({0x4C: IB}, [], {})
        self.assertEqual((r["kind"], r["identity"], r["at1m"], r["roams"]), ("ibeacon", "ib-f7826da64fa24e988024bc5b71e0893e-1-2", -59, False))
        r = beacon.read({}, [U("feaa")], {U("feaa"): bytes.fromhex("20000bb8158000000001000000ff")})     # 3000 mV, 21.5 C
        self.assertEqual((r["battery"], r["estimate"], r["temperature"]), (100, True, 21.5))
        r = beacon.read({}, [], {U("feaa"): bytes.fromhex("20000000800000000001000000ff")})              # neither known
        self.assertEqual((r["battery"], r["temperature"]), (None, None))
        r = beacon.read({}, [], {U("fcd2"): bytes.fromhex("40" "0161" "02ca09")})                        # BTHome's own example values
        self.assertEqual((r["battery"], r["temperature"]), (97, 25.1))
        self.assertIsNone(beacon.read({}, [], {U("fcd2"): bytes.fromhex("41" "0161")})["battery"])       # encrypted: do not guess
        self.assertEqual(beacon.read({}, [], {U("180f"): b"\x32"})["battery"], 50)
        for makers, ids in (({0x4C: bytes.fromhex("121910")}, []), ({}, [U("fd5a")]), ({}, [U("fef3")]), ({0x4C: b"\x10\x06"}, [])):
            self.assertTrue(beacon.read(makers, ids, {})["roams"])
        self.assertEqual(beacon.read({}, [U("1802")], {})["kind"], "keyfinder")

    def test_broken_packets_never_crash(self):
        for n in range(30):
            for lead in ("0215", "12", "20", "00", "30", "40", "beac", ""):
                raw = (bytes.fromhex(lead) + b"\xff" * 30)[:n]
                beacon.read({0x4C: raw, 0x118: raw}, [], {U("feaa"): raw, U("fcd2"): raw, U("180f"): raw or b"\x01"})

    def test_distance(self):
        self.assertEqual(beacon.distance(-59, -59), 1)
        self.assertIsNone(beacon.distance(-59, None))
        self.assertGreater(beacon.distance(-85, -59), beacon.distance(-70, -59))

    def test_values_in_words(self):
        self.assertEqual([B.value("2a19", b"\x42"), B.value("2a6e", b"\xca\x09"), B.value("2a00", b"iTag \0"), B.value("ffe1", b"\x01\x02")], ["66%", "25.06 °C", "iTag ", "01 02"])


class Radio(unittest.TestCase):
    def setUp(self):
        self.db = DB(":memory:")
        self.ble = B.Bluetooth(self.db)
        self.ble.status, self.ble.since = "on", time.time() - 9999
        self.db.run("INSERT INTO pets(id,name) VALUES(1,'Rex')")
        self.db.run("INSERT INTO tags(address,name,pet_id) VALUES('AA','tag',1)")

    def hear(self, address="AA", **k):
        self.ble.seen(O(address=address), advert(**k))
        return self.ble.heard

    def tag(self):
        return self.db.one("SELECT * FROM tags WHERE address='AA'")

    def test_one_bad_reading_does_not_move_it(self):
        for r in (-60, -61, -59, -60, -99, -60, -127):
            self.hear(rssi=r)
        self.assertEqual(self.ble.heard["AA"]["rssi"], -60)
        json.dumps(self.ble.public(self.ble.heard["AA"]))

    def test_trend(self):
        h, now = self.hear()["AA"], time.time()
        h["points"].clear()
        h["points"].extend([(now - 8, -80), (now - 6, -80), (now - 2, -60), (now - 1, -60)])
        self.assertEqual(self.ble.trend(h), "closer")

    def test_beacon_that_changes_address_stays_one_tag(self):
        self.hear("58:AC:F0:6C:61:6A", makers={0x4C: IB}, random=True)
        self.hear("4F:11:F0:6C:61:6B", makers={0x4C: IB}, random=True)
        (key, h), = self.ble.heard.items()
        self.assertTrue(key.startswith("ib-"))
        self.assertFalse(h["changes"])
        self.hear("58:AC:F0:6C:61:6C", random=True)
        self.assertTrue(self.ble.heard["58:AC:F0:6C:61:6C"]["changes"])

    def test_battery_in_the_broadcast_and_one_warning(self):
        self.hear(data={U("180f"): b"\x0f"})
        self.ble.save()
        self.ble.save()
        self.assertEqual(self.tag()["battery"], 15)
        self.assertEqual(self.db.one("SELECT COUNT(*) n FROM alerts")["n"], 1)
        self.assertEqual(self.ble.tag_check(self.tag())[0], "warn")

    def test_faults(self):
        minute = int(time.time() / 60)
        check = lambda **k: self.ble.tag_check(dict(self.tag(), rssi=-60, **k))
        self.assertEqual(check(last_seen=time.time() - 3 * 86400)[0], "bad")
        for m in range(0, 100):
            self.db.run("INSERT INTO presence VALUES('AA',?,-60)", minute - m)
        self.assertEqual(check(last_seen=time.time())[0], "good")
        self.db.run("DELETE FROM presence WHERE minute%10<5")
        self.assertIn("Comes and goes", check(last_seen=time.time())[1])
        self.db.run("UPDATE presence SET rssi=-93")
        self.assertIn("Weak", check(last_seen=time.time())[1])
        self.ble.status = "off"
        self.assertEqual(check(last_seen=1)[0], "unknown")     # radio off: do not blame the tag
        names = [c["name"] for c in doctor.system(O(port=1, outside=None), self.ble, [])]
        self.assertIn("Bluetooth tag of Rex", names)


class Char:
    def __init__(self, code, data, props):
        self.uuid, self.data, self.properties, self.description = U(code), data, props, code


class FakeClient:
    """A key finder: battery 80%, standard ring. The first connection fails, as they often do."""
    fails, writes = 1, []

    def __init__(self, dev, timeout=0):
        self.services = [O(uuid=U("180f"), description="Battery", characteristics=[Char("2a19", b"\x50", ["read"])]),
                         O(uuid=U("1802"), description="Alert", characteristics=[Char("2a06", b"", ["write-without-response"])])]

    async def __aenter__(self):
        if FakeClient.fails:
            FakeClient.fails -= 1
            raise B.BleakError("Device with address AA was not found.")
        return self

    async def __aexit__(self, *a):
        pass

    async def read_gatt_char(self, ch):
        return ch.data

    async def write_gatt_char(self, ch, data, response=None):
        FakeClient.writes.append((data, response))


class Connected(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = DB(":memory:")
        self.srv, self.ble = TrackerServer(self.db, 0), B.Bluetooth(self.db)
        await self.srv.start("127.0.0.1")
        self.port = self.srv.port
        self.ble.status = "on"
        self.db.run("INSERT INTO pets(id,name) VALUES(1,'Rex')")
        self.db.run("INSERT INTO tags(address,name,pet_id) VALUES('AA','tag',1)")
        self.ble.seen(O(address="AA"), advert())
        self.web = TestClient(WebServer(make_app(self.db, self.srv, self.ble, Usb())))
        await self.web.start_server()
        self.h = {"X-Pet247": "1"}

    async def asyncTearDown(self):
        await self.web.close()
        await self.srv.stop()

    async def post(self, url, body):
        r = await self.web.post(url, json=body, headers=self.h)
        return r.status, await r.json()

    async def test_read_and_ring_a_tag(self):
        FakeClient.fails, FakeClient.writes = 1, []
        with mock.patch.object(B, "BleakClient", FakeClient):
            s, r = await self.post("/api/bluetooth/inspect", {"address": "AA"})
            self.assertEqual((s, r["ok"], r["battery"], r["rings"]), (200, True, 80, True))
            t = (await (await self.web.get("/api/bluetooth")).json())["tags"][0]
            self.assertEqual((t["battery"], t["can_ring"], [c["state"] for c in t["card"] if c["name"] == "Ring"]), (80, 1, ["works"]))
            await self.ble.ring("AA", .01)
            self.assertEqual(FakeClient.writes, [(b"\x02", False), (b"\x00", False)])
            with self.assertRaises(ConnectionError):
                await self.ble.ring("BB")
            FakeClient.fails = 9
            s, r = await self.post("/api/bluetooth/inspect", {"address": "AA"})
            self.assertFalse(r["ok"])
            self.assertIn("out of range", r["why"])
            self.assertTrue(r["steps"])
            FakeClient.fails = 0

    async def fake(self, net):
        d = "88" + net[0] * 8
        self.db.run("INSERT INTO trackers(id,vendor,name,pet_id,approved) VALUES(?,'3G','T',1,1)", d)
        f = FakeTracker(d, net, 51.5, -.1)
        task = asyncio.create_task(f.run(self.port))
        self.addAsyncCleanup(self.stop, task)
        for _ in range(100):
            if d in self.srv.online and self.db.one("SELECT network FROM trackers WHERE id=?", d)["network"]:
                break
            await asyncio.sleep(.05)
        return d, f

    async def stop(self, task):
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    async def test_ring_finds_the_command_that_works(self):
        for net, wire in (("4G", "BON"), ("2G", "FIND")):
            d, f = await self.fake(net)
            self.assertTrue(await self.srv.ring(d, 1))
            self.assertEqual([x for x in f.got if x in ("BON", "FIND")][-1], wire)
            f.got.clear()
            self.assertTrue(await self.srv.ring(d, 1))          # remembered: no detour the second time
            self.assertEqual([x for x in f.got if x in ("BON", "FIND")], [wire])
            f.deaf = {"BON", "FIND"}
            self.assertFalse(await self.srv.ring(d, .3))        # never claims a ring that was not confirmed

    async def test_cards_show_only_what_was_proven(self):
        d, f = await self.fake("4G")
        card = lambda: {r["name"]: r["state"] for r in devices.tracker(self.db, self.db.one("SELECT * FROM trackers WHERE id=?", d))}
        c = card()
        self.assertEqual((c["GPS satellites"], c["Ring to find your dog"], c["Lights by themselves in the dark"], c["Bluetooth"], c["Heart rate and temperature"]), ("works", "says", "says", "no", "no"))
        self.assertEqual((await self.post(f"/api/trackers/{d}/command", {"name": "light_sensor", "args": [1]}))[0], 200)
        await asyncio.sleep(.3)
        self.assertEqual(card()["Lights by themselves in the dark"], "works")
        r = await (await self.web.get("/api/devices")).json()
        self.assertEqual(len(r["ways"]), 7)        # laptop, phone, phone-only, 4G, 2G, 3G, 5G
        self.assertIn(d, r["trackers"])

    async def test_home_wifi_fence(self):
        d, f = await self.fake("4G")
        self.assertEqual((await self.post(f"/api/trackers/{d}/command", {"name": "wifi_fence", "args": []}))[0], 400)
        self.db.run("INSERT INTO zones(id,name,lat,lon,radius) VALUES(1,'Home',51,0,100)")
        self.db.run("INSERT INTO wifi_places(mac,zone_id) VALUES('1c:fa:68:13:a5:b4',1)")
        self.assertEqual((await self.post(f"/api/trackers/{d}/command", {"name": "wifi_fence", "args": []}))[0], 200)
        await asyncio.sleep(.2)
        self.assertIn("WIFIFENCE,1,1c:fa:68:13:a5:b4", f.got)


class Alarm(unittest.TestCase):
    def test_both_spellings_of_a_4g_alarm(self):
        for c in ("AL_LTE", "A_LTE"):
            self.assertEqual(P.kind(c), ("AL", "4G"))
        self.assertEqual(P.kind("A_B"), ("A_B", None))


if __name__ == "__main__":
    unittest.main()
