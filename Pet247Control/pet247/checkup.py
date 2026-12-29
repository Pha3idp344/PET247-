"""Local installation and hardware-pack check, safe to run without starting Pet247."""
import importlib
import json
import os
import platform
import sys
from pathlib import Path

from . import hardware_tools
from .usb import Usb

ROOT = Path(__file__).resolve().parent.parent


def report():
    modules = {}
    for name in ("aiohttp", "bleak", "serial"):
        try:
            m = importlib.import_module(name)
            modules[name] = {"ok": True, "version": getattr(m, "__version__", "installed")}
        except Exception as e:
            modules[name] = {"ok": False, "error": str(e)}
    breeds = ROOT / "data" / "breeds.json"
    try:
        breed_count = len(json.loads(breeds.read_text("utf8"))["breeds"])
    except Exception:
        breed_count = 0
    ports = []
    try:
        ports = Usb().ports()
    except Exception as e:
        ports = [{"error": str(e)}]
    return {
        "pet247_root": str(ROOT),
        "python": sys.version.split()[0],
        "python_supported": sys.version_info >= (3, 11),
        "system": platform.platform(),
        "modules": modules,
        "breeds": breed_count,
        "hardware_tools": hardware_tools.catalog(),
        "serial_ports": ports,
        "database_present": (ROOT / "data" / "pet247.db").is_file(),
        "windows": os.name == "nt",
    }


def main():
    r = report()
    print("PET247 SYSTEM CHECK")
    print("=" * 60)
    print(f"Folder:  {r['pet247_root']}")
    print(f"System:  {r['system']}")
    print(f"Python:  {r['python']} ({'OK' if r['python_supported'] else 'NEEDS 3.11 OR NEWER'})")
    print(f"Breeds:  {r['breeds']}")
    for name, state in r["modules"].items():
        print(f"{name:12} {'OK ' + state['version'] if state['ok'] else 'MISSING: ' + state['error']}")
    print("\nSupplied hardware tools:")
    for name, present in r["hardware_tools"].items():
        print(f"  {name:14} {'ready' if present else 'not available'}")
    print("\nSerial ports:")
    for p in r["serial_ports"]:
        print("  " + (f"{p['device']}: {p['name']}" if "device" in p else p["error"]))
    if not r["serial_ports"]:
        print("  None found. Connect the tracker and install its driver if needed.")
    print("\nNo settings were changed and no device command was sent.")
    return 0 if r["python_supported"] and all(x["ok"] for x in r["modules"].values()) and r["breeds"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
