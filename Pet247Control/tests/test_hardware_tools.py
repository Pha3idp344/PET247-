import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiohttp.test_utils import TestClient, TestServer as WebServer

from pet247 import hardware_tools
from pet247.api import make_app
from pet247.ble import Bluetooth
from pet247.checkup import report
from pet247.db import DB
from pet247.tracker_server import TrackerServer
from pet247.usb import Usb


PACKS = all(v for k, v in hardware_tools.catalog().items() if k != "windows")
NEEDS = "the maker's drivers and tool are not in the GitHub copy"


class Packs(unittest.TestCase):
    @unittest.skipUnless(PACKS, NEEDS)
    def test_every_supplied_pack_is_present(self):
        c = hardware_tools.catalog()
        self.assertTrue(c["driver"])
        self.assertTrue(c["driver_pack"])
        self.assertTrue(c["config"])
        r = report()
        self.assertGreaterEqual(r["breeds"], 283)
        self.assertTrue(r["python_supported"])

    @unittest.skipIf(__import__("os").name == "nt", "non-Windows guard")
    def test_windows_programs_never_launch_on_other_systems(self):
        with self.assertRaisesRegex(ValueError, "Windows 10 or 11"):
            hardware_tools.launch("config")

    @unittest.skipUnless(PACKS, NEEDS)
    def test_configuration_tool_has_a_fixed_allowlisted_path(self):
        with mock.patch.object(hardware_tools.os, "name", "nt"), mock.patch("pet247.hardware_tools.subprocess.Popen") as opened:
            message = hardware_tools.launch("config")
        self.assertIn("manufacturer tool opened", message)
        args, kwargs = opened.call_args
        self.assertEqual(args[0], [str(hardware_tools.CONFIG_EXE)])
        self.assertEqual(kwargs["cwd"], str(hardware_tools.CONFIG_DIR))
        with mock.patch.object(hardware_tools.os, "name", "nt"):
            with self.assertRaisesRegex(ValueError, "Unknown"):
                hardware_tools.launch("delete-anything")


class ConnectionApi(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = DB(Path(self.tmp.name) / "t.db")
        self.srv = TrackerServer(self.db, 0)
        await self.srv.start("127.0.0.1")
        self.web = TestClient(WebServer(make_app(self.db, self.srv, Bluetooth(self.db), Usb())))
        await self.web.start_server()
        self.h = {"X-Pet247": "1"}

    async def asyncTearDown(self):
        await self.web.close()
        await self.srv.stop()
        self.db.c.close()
        self.tmp.cleanup()

    async def test_hardware_catalog_and_launch_route(self):
        r = await self.web.get("/api/hardware-tools")
        self.assertEqual(r.status, 200)
        data = await r.json()
        self.assertEqual(set(data), {"windows", "driver", "driver_pack", "config"})
        with mock.patch("pet247.api.hardware_tools.launch", return_value="Opened safely") as launch:
            r = await self.web.post("/api/hardware-tools", json={"do": "config"}, headers=self.h)
            self.assertEqual((await r.json())["message"], "Opened safely")
            launch.assert_called_once_with("config")

    async def test_serial_speed_is_validated_before_opening(self):
        r = await self.web.post("/api/usb", json={"do": "open", "port": "NOT-A-PORT", "baud": 12345}, headers=self.h)
        self.assertEqual(r.status, 400)
        self.assertIn("standard serial", (await r.json())["error"])

    async def test_installable_app_shell_is_served(self):
        for path in ("/manifest.webmanifest", "/sw.js", "/web/connect.js", "/web/fonts/fonts.css"):
            with self.subTest(path=path):
                r = await self.web.get(path)
                self.assertEqual(r.status, 200)
                self.assertNotEqual((await r.read()).__len__(), 0)


if __name__ == "__main__":
    unittest.main()
