"""USB cable link. The trackers' chipset shows up in Windows as "SPRD ..." COM ports once its driver is installed."""
import json
import subprocess
import threading
import time
from collections import deque

import serial
from serial.tools import list_ports

# Tracker chips by USB maker ID. They appear here even when Windows has no driver for them.
CHIPS = {
    "1E04": ("2G tracker (Coolsand chip)", "Windows has no driver for this chip, and the DriversForWin10 pack is for a different one. "
             "Its USB plug is a factory test port and charger, so set this tracker up by text message instead."),
    "1782": ("4G tracker (Spreadtrum/Unisoc chip)", "It needs its USB driver. See \"USB driver for the 4G tracker\" in the README, then unplug it and plug it in again."),
}
LIST = ("Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match '^USB.VID_(1E04|1782)' } | "
        "ForEach-Object { [pscustomobject]@{ id = $_.InstanceId; ok = ($_.Status -eq 'OK') } } | ConvertTo-Json -Compress")


def parse_chips(text):
    rows = json.loads(text) if text.strip() else []
    out = {}
    for r in rows if isinstance(rows, list) else [rows]:
        maker = r["id"].upper().partition("VID_")[2][:4]
        if maker in CHIPS:
            name, advice = CHIPS[maker]
            ready = r["ok"] and out.get(maker, {"ready": True})["ready"]
            out[maker] = {"name": name, "ready": ready, "advice": "" if ready else advice}
    return list(out.values())


class Usb:
    def __init__(self):
        self.port = self.name = self.error = None
        self.lines = deque(maxlen=500)
        self.n = 0
        self.found, self.checked = [], 0

    def ports(self):
        return [{"device": p.device, "name": p.description,
                 "tracker": any(k in f"{p.description} {p.manufacturer}".upper() for k in ("SPRD", "SPREADTRUM", "UNISOC", "RDA"))}
                for p in list_ports.comports()]

    def chips(self):
        """Tracker chips on the cable. Asking Windows takes a second or two, so remember the answer briefly."""
        if time.time() - self.checked > 8:
            try:
                r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", LIST], capture_output=True, text=True,
                                   timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                self.found = parse_chips(r.stdout)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                self.found = []
            self.checked = time.time()
        return self.found

    def open(self, device, baud=115200):
        self.close()
        if device not in [p["device"] for p in self.ports()]:
            raise ValueError("that port is not there any more")
        for attempt in range(3):            # a port that has only just appeared can refuse the first try
            try:
                self.port = serial.Serial(device, baud, timeout=.3, write_timeout=2)
                break
            except serial.SerialException as e:
                if attempt == 2:
                    raise ValueError("The port would not open. Close any other tracker tool, or unplug the tracker and plug it in again.") from e
                time.sleep(1)
        self.name, self.error = device, None
        threading.Thread(target=self.reader, args=(self.port,), daemon=True).start()

    def add(self, way, text):
        self.n += 1
        self.lines.append({"n": self.n, "ts": time.time(), "way": way, "text": text})

    def reader(self, port):
        buf = b""
        try:
            while self.port is port:
                buf += port.read(max(1, port.in_waiting))
                *full, buf = buf.replace(b"\r", b"\n").split(b"\n")
                if len(buf) > 400:
                    full.append(buf)
                    buf = b""
                for line in full:
                    if line.strip():
                        text = line.decode("utf-8", "replace")
                        self.add("in", text if sum(c.isprintable() for c in text) > len(text) * .7 else line[:80].hex(" "))
        except (serial.SerialException, OSError, TypeError) as e:
            if self.port is port:
                self.error, self.port = f"Cable disconnected ({e})", None

    def send(self, text):
        if not self.port:
            raise ValueError("no USB port is open")
        if not text.isprintable() or len(text) > 200:
            raise ValueError("text not valid")
        try:
            self.port.write(text.encode() + b"\r\n")
        except serial.SerialTimeoutException as e:
            raise ValueError("The tracker is not answering. Unplug it, wait 10 seconds and plug it in again.") from e
        self.add("out", text)

    def close(self):
        p, self.port, self.name = self.port, None, None
        if p:
            p.close()
