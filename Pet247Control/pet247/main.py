import argparse
import asyncio
import json
import logging
import os
import subprocess
import sys
import webbrowser

from aiohttp import web

from .api import ROOT, make_app
from .ble import Bluetooth
from .cloud import Cloud
from .db import DB
from .insights import remind
from .tracker_server import TrackerServer
from .tunnel import Tunnel
from .usb import Usb

log = logging.getLogger("pet247")


def show(url):
    """Open Pet247 in its own window (Edge, part of Windows). Otherwise in the normal browser."""
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        edge = os.path.join(base or "", r"Microsoft\Edge\Application\msedge.exe")
        if base and os.path.isfile(edge):
            subprocess.Popen([edge, f"--app={url}", "--window-size=1320,900"])
            return
    webbrowser.open(url)


async def every(seconds, fn):
    while True:
        await asyncio.sleep(seconds)
        try:
            r = fn()
            if asyncio.iscoroutine(r):
                await r
        except Exception:
            log.exception("background job")


async def main(a):
    url = f"http://127.0.0.1:{a.web}/"
    path = ROOT / "data" / ("demo.db" if a.demo else "pet247.db")
    # Claim both ports before touching the database, so a second copy cannot disturb the first.
    server = TrackerServer(None, a.port)
    try:
        await server.start("127.0.0.1" if a.demo else "0.0.0.0")
    except OSError:
        print(f"Pet247 seems to be running already (port {a.port} is in use). Opening it.")
        if not a.no_browser:
            show(url)
        return 1
    if a.demo:
        for f in path.parent.glob("demo.db*"):
            f.unlink()
    db = DB(path)
    server.db = db
    db.tidy()
    ble, usb = Bluetooth(db), Usb()
    tasks = [asyncio.create_task(ble.run()), asyncio.create_task(every(20, lambda: server.saver_tick(ble.home))),
             asyncio.create_task(every(86400, db.tidy))]
    breeds = {b["id"]: b for b in json.loads((ROOT / "data/breeds.json").read_text("utf8"))["breeds"]}
    tasks.append(asyncio.create_task(every(1800, lambda: remind(db, breeds))))
    if not a.demo:
        def keep_copy():
            try:
                db.backup(ROOT / "data/backups")
            except Exception:
                log.exception("backup")         # a full disk must not stop tracking
        keep_copy()
        tasks.append(asyncio.create_task(every(3600, keep_copy)))
    if a.demo:
        from .simulator import seed
        tasks += [asyncio.create_task(t.run(a.port)) for t in seed(db)]
    tunnel = cloud = None
    if not a.demo:
        cloud = Cloud(db, server, ble, breeds, ROOT / "data")
        cloud.start()
        tunnel = Tunnel(ROOT / "data", a.port)
        server.linked = lambda: tunnel.state == "on"
        saved = db.one("SELECT value FROM settings WHERE key='server'")
        if saved:
            tunnel.start(saved["value"])
    runner = web.AppRunner(make_app(db, server, ble, usb, a.demo, breeds, tunnel, cloud), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", a.web).start()
    print(f"\n  Pet247 {'DEMO ' if a.demo else ''}is running:  {url}\n  Trackers connect to port {a.port}\n  Keep this window open. Close it to stop.\n")
    if not a.no_browser:
        show(url)
    try:
        await asyncio.Event().wait()
    finally:
        for t in tasks:
            t.cancel()
        usb.close()
        if tunnel:
            tunnel.stop()
        if cloud:
            cloud.stop()
        await server.stop()
        await runner.cleanup()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--demo", action="store_true", help="pretend trackers, separate database")
    p.add_argument("--port", type=int, help="port trackers connect to")
    p.add_argument("--web", type=int, help="port of the app page")
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args()
    a.port = a.port or (5248 if a.demo else 5247)
    a.web = a.web or (8248 if a.demo else 8247)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    try:
        sys.exit(asyncio.run(main(a)))
    except KeyboardInterrupt:
        pass
