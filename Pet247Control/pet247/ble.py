"""Free Bluetooth home detection: the laptop listens for tags on the collar. No SIM, no data cost.

It also reads what tags share, rings tags that can ring, keeps an eye on their batteries and explains what is wrong when something is.
"""
import asyncio
import logging
import statistics
import time
from collections import deque

from bleak import BleakClient, BleakScanner
from bleak.exc import BleakError

from . import beacon

log = logging.getLogger("bluetooth")
GONE_AFTER = 180        # seconds of silence before a tag counts as out of range
STUCK = 60              # no radio traffic at all for this long: the Windows scan has probably died
FRESH = 600             # restart the scan now and then anyway
WEAK = -88
LOW = 20
ALERT_LEVEL, ALERT_SERVICE = "2a06", "1802"
KNOWN = {"2a00": "Name", "2a01": "Type", "2a19": "Battery", "2a23": "System ID", "2a24": "Model", "2a25": "Serial number", "2a26": "Firmware", "2a27": "Hardware",
         "2a28": "Software", "2a29": "Maker", "2a6e": "Temperature", "2a6f": "Humidity", "2a07": "Transmit power", ALERT_LEVEL: "Ring"}


def changes_address(address, random, makers):
    """Phones, watches and AirTags hide behind an address that changes, so they cannot serve as a dog tag."""
    ib = bytes(makers.get(beacon.APPLE, b""))[:2] == b"\x02\x15"        # iBeacon tags use Apple's number but are not Apple devices
    return (beacon.APPLE in makers and not ib) or (random and int(address[:2], 16) >> 6 != 3)


def packet(adv):
    try:
        ev = adv.platform_data[1]
        return ev.adv or ev.scan
    except (AttributeError, IndexError, TypeError):
        return None


def is_random(adv):
    try:
        return packet(adv).bluetooth_address_type.name == "RANDOM"
    except AttributeError:
        return False


def value(code, raw):
    """A characteristic in words."""
    if code == "2a19" and raw:
        return f"{raw[0]}%"
    if code == "2a6e" and len(raw) == 2:
        return f"{beacon.s16(raw) / 100:g} °C"
    if code == "2a6f" and len(raw) == 2:
        return f"{int.from_bytes(raw, 'little') / 100:g}%"
    if code == "2a07" and len(raw) == 1:
        return f"{beacon.s16(raw)} dBm"
    txt = raw.rstrip(b"\0").decode("utf-8", "ignore")
    return txt if txt and txt.isprintable() and len(txt.encode()) == len(raw.rstrip(b"\0")) else raw.hex(" ")


def reason(e):
    """Why a connection failed, and what helps."""
    t = str(e).lower()
    if isinstance(e, (TimeoutError, asyncio.TimeoutError)) or "timeout" in t:
        return "It did not answer in time.", ["Hold it within 1 metre of the laptop.", "Wake it: press its button or move it.", "Disconnect it from any phone. Most tags talk to one device at a time."]
    if "not found" in t or "unreachable" in t:
        return "It is out of range or asleep.", ["Hold it within 1 metre of the laptop and wake it.", "Disconnect it from any phone first."]
    if "denied" in t or "authenti" in t or "protocol error" in t or "pair" in t:
        return "It only talks to a device it is paired with.", ["Use the maker's own app, or remove it from the phone it is paired with."]
    return "The connection failed.", ["Try again close to the laptop.", "If it keeps failing, restart the tag by taking its battery out for 10 seconds."]


class Bluetooth:
    def __init__(self, db):
        self.db, self.heard = db, {}
        self.status, self.since = "starting", None      # since: when listening became continuous
        self.beat = time.time()
        self.packets, self.last_packet, self.restarts, self.error = 0, None, 0, ""
        self.quiet = False      # the last restart was because nothing at all was heard
        self.busy = asyncio.Lock()      # one connection at a time

    # --- listening ---
    def seen(self, dev, adv):
        now = time.time()
        self.packets, self.last_packet, self.quiet = self.packets + 1, now, False
        info = beacon.read(adv.manufacturer_data, adv.service_uuids, adv.service_data)
        changes = changes_address(dev.address, is_random(adv), adv.manufacturer_data) or info["roams"]
        # A tag that hides its address can still be followed when it broadcasts a fixed identity.
        key = info["identity"] if changes and info["identity"] and not info["roams"] else dev.address
        h = self.heard.get(key)
        if not h:
            h = self.heard[key] = {"address": key, "name": "", "first": now, "count": 0, "changes": False, "points": deque(maxlen=60), "label": "", "kind": None,
                                   "battery": None, "estimate": False, "temperature": None, "at1m": None, "connects": None, "rssi": adv.rssi}
        h["dev"], h["last"], h["count"] = dev, now, h["count"] + 1
        h["name"] = adv.local_name or h["name"]
        h["changes"] = h["changes"] or (changes and key == dev.address)
        for k in ("kind", "label", "battery", "temperature", "at1m"):
            if info[k] not in (None, ""):
                h[k] = info[k]
        if info["battery"] is not None:
            h["estimate"] = info["estimate"]
        try:
            h["connects"] = h["connects"] or bool(packet(adv).is_connectable)
        except AttributeError:
            pass
        if -126 <= adv.rssi <= 20:              # Windows reports -127 when it does not know
            h["points"].append((now, adv.rssi))
            h["rssi"] = round(statistics.median([r for t, r in h["points"] if now - t < 8]))

    def trend(self, h):
        """closer / farther / steady, from the last seconds against those before."""
        now = time.time()
        new, old = [r for t, r in h["points"] if now - t <= 3], [r for t, r in h["points"] if 3 < now - t <= 10]
        if len(new) < 2 or len(old) < 2:
            return None
        d = statistics.median(new) - statistics.median(old)
        return "closer" if d >= 4 else "farther" if d <= -4 else "steady"

    def public(self, h):
        """What the page may see: no internal objects."""
        out = {k: h.get(k) for k in ("address", "name", "rssi", "last", "changes", "label", "kind", "battery", "estimate", "temperature", "connects")}
        out.update(metres=beacon.distance(h["rssi"], h.get("at1m")), trend=self.trend(h) if h.get("points") else None)
        return out

    async def run(self):
        care = asyncio.create_task(self.care())
        try:
            while True:
                try:
                    async with BleakScanner(self.seen):
                        now = time.time()
                        # A planned restart takes under a second, so silence before it still counts.
                        if self.status != "on" or self.since is None or now - self.beat > 30:
                            self.since = now
                        self.status, self.error, self.beat, started = "on", "", now, now
                        while time.time() - started < FRESH:
                            await asyncio.sleep(5)
                            self.save()
                            if time.time() - max(started, self.last_packet or 0) > STUCK:
                                self.restarts += 1
                                if not self.quiet:              # only the first time: silence may be a dead scan, not a missing dog
                                    self.quiet, self.since = True, time.time()
                                break
                except (BleakError, OSError) as e:
                    self.failed("off" if "not powered on" in str(e) or "POWERED_OFF" in str(e) else "unavailable", e)
                    await asyncio.sleep(15)
                except Exception as e:          # never let one odd packet or driver fault end Bluetooth for good
                    log.exception("bluetooth")
                    self.failed("unavailable", e)
                    await asyncio.sleep(15)
        finally:
            care.cancel()

    def failed(self, status, e):
        self.status, self.since, self.error = status, None, str(e) or type(e).__name__
        self.restarts += 1
        log.info("bluetooth: %s", e)

    def save(self):
        now = time.time()
        if now - self.beat > 30:
            self.since = now        # the laptop slept, so silence before now means nothing
        self.beat = now
        for a in [a for a, h in self.heard.items() if now - h["last"] > 120]:
            del self.heard[a]
        for t in self.db.all("SELECT address FROM tags"):
            h = self.heard.get(t["address"])
            if h and now - h["last"] < 15:
                self.db.run("UPDATE tags SET last_seen=?, rssi=? WHERE address=?", h["last"], h["rssi"], t["address"])
                self.db.run("INSERT OR REPLACE INTO presence VALUES(?,?,?)", t["address"], int(now / 60), h["rssi"])
                if h.get("battery") is not None:
                    self.battery(t["address"], h["battery"])

    def home(self, pet_id):
        """True: heard recently. False: was heard before, silent now. None: cannot tell."""
        now = time.time()
        if self.status != "on" or self.since is None:
            return None
        times = [t["last_seen"] for t in self.db.all("SELECT last_seen FROM tags WHERE pet_id=?", pet_id) if t["last_seen"]]
        if not times:
            return None
        if now - max(times) < GONE_AFTER:
            return True
        return False if now - self.since > GONE_AFTER else None

    # --- batteries ---
    def battery(self, address, level):
        t = self.db.one("SELECT t.*, p.name pet FROM tags t JOIN pets p ON p.id=t.pet_id WHERE address=?", address)
        if not t:
            return
        self.db.run("UPDATE tags SET battery=?, battery_ts=? WHERE address=?", level, time.time(), address)
        if level <= LOW:
            self.db.alert("tag_battery:" + address, f"The Bluetooth tag of {t['pet']} is at {level}%. Change its battery soon.", "warning", t["pet_id"], quiet=7 * 86400)

    async def care(self):
        """Reads the battery of tags that do not broadcast it: when new, then once a week in the daytime.

        Tags that can ring are left alone after the first time, because many of them beep when a connection ends."""
        while True:
            await asyncio.sleep(20)
            try:
                for t in self.db.all("SELECT * FROM tags"):
                    h, now = self.heard.get(t["address"]), time.time()
                    if not h or now - h["last"] > 20 or not h.get("connects") or h.get("battery") is not None or t["can_ring"]:
                        continue
                    if t["checked"] and (now - t["checked"] < (7 * 86400 if t["battery_ts"] else 3600) or (t["tries"] or 0) >= 3 and now - t["checked"] < 7 * 86400
                                         or not 10 <= time.localtime().tm_hour < 18):
                        continue
                    self.db.run("UPDATE tags SET checked=?, tries=COALESCE(tries,0)+1 WHERE address=?", now, t["address"])
                    if (await self.inspect(t["address"]))["ok"]:
                        self.db.run("UPDATE tags SET tries=0 WHERE address=?", t["address"])
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("tag check")

    # --- connecting ---
    def target(self, address):
        h = self.heard.get(address)
        if not h or time.time() - h["last"] > 60:
            raise ConnectionError("It is not in range right now. Hold it next to the laptop and wait until it appears in the list.")
        return h["dev"]

    async def inspect(self, address):
        """Connect and read everything the device is willing to share. Writes nothing."""
        h, error = self.heard.get(address), None
        dev = self.target(address)
        advert = self.public(h)
        if h.get("connects") is False or h.get("connects") is None and h.get("kind") in ("ibeacon", "altbeacon"):
            return {"ok": False, "advert": advert, "values": [], "why": "It only broadcasts and accepts no connection. That is normal for simple tags, and fine for home detection.", "steps": []}
        async with self.busy:
            for _ in range(2):
                try:
                    async with asyncio.timeout(35):
                        async with BleakClient(self.heard.get(address, h).get("dev", dev), timeout=15) as c:
                            return self.learn(address, advert, await self.read_all(c))
                except (BleakError, OSError, TimeoutError) as e:
                    error = e
                    await asyncio.sleep(1)
        why, steps = reason(error)
        return {"ok": False, "advert": advert, "values": [], "why": why, "steps": steps}

    async def read_all(self, c):
        out = []
        for s in c.services:
            for ch in s.characteristics:
                code = beacon.short(ch.uuid)
                row = {"service": s.description, "in": beacon.short(s.uuid), "name": KNOWN.get(code, ch.description), "code": code, "can": ch.properties, "value": None, "raw": None}
                if "read" in ch.properties and len(out) < 60:
                    try:
                        raw = bytes(await asyncio.wait_for(c.read_gatt_char(ch), 5))
                        row["value"] = value(code, raw)
                        row["raw"] = raw[0] if code == "2a19" and raw and raw[0] <= 100 else None
                    except (BleakError, OSError, TimeoutError):
                        row["value"] = "(refused)"
                out.append(row)
        return out

    def learn(self, address, advert, rows):
        level = next((r["raw"] for r in rows if r["raw"] is not None), None)
        ring = any(r["code"] == ALERT_LEVEL and r["in"] == ALERT_SERVICE for r in rows)
        about = ", ".join(r["value"] for r in rows if r["code"] in ("2a29", "2a24", "2a26") and r["value"] and r["value"] != "(refused)")[:120]
        self.db.run("UPDATE tags SET can_ring=?, about=?, checked=? WHERE address=?", int(ring), about, time.time(), address)
        if level is not None:
            self.battery(address, level)
        for r in rows:
            r.pop("raw")
        return {"ok": True, "advert": advert, "values": rows, "battery": level, "rings": ring, "about": about}

    async def ring(self, address, seconds=8):
        """Makes the dog's own tag beep. Works with tags that have the standard Immediate Alert service."""
        if not self.db.one("SELECT 1 FROM tags WHERE address=?", address):
            raise ConnectionError("Pet247 only rings tags you added yourself.")
        dev = self.target(address)
        async with self.busy:
            try:
                async with asyncio.timeout(30 + seconds):
                    async with BleakClient(dev, timeout=15) as c:
                        ch = next((ch for s in c.services if beacon.short(s.uuid) == ALERT_SERVICE for ch in s.characteristics if beacon.short(ch.uuid) == ALERT_LEVEL), None)
                        self.db.run("UPDATE tags SET can_ring=? WHERE address=?", int(ch is not None), address)
                        if not ch:
                            raise ConnectionError("This tag has no ring that other apps may use.")
                        answer = "write" in ch.properties
                        await c.write_gatt_char(ch, b"\x02", response=answer)
                        await asyncio.sleep(seconds)
                        await c.write_gatt_char(ch, b"\x00", response=answer)
            except ConnectionError:
                raise
            except (BleakError, OSError, TimeoutError) as e:
                why, steps = reason(e)
                raise ConnectionError(" ".join([why, *steps])) from e

    # --- what works and what does not ---
    async def test(self, seconds=8):
        """Checks this laptop's own Bluetooth with real radio traffic."""
        rows, add = [], lambda name, good, text: rows.append({"name": name, "ok": good, "text": text})
        try:
            from winrt.windows.devices.bluetooth import BluetoothAdapter
            a = await BluetoothAdapter.get_default_async()
            add("Bluetooth adapter", bool(a), "Found." if a else "Windows has no Bluetooth adapter. A small USB one solves it.")
            if a:
                add("Low energy (needed for tags)", a.is_low_energy_supported, "Supported." if a.is_low_energy_supported else "Too old for tags. Use a USB adapter with Bluetooth 5.")
                add("Can connect and read tags", a.is_central_role_supported, "Yes." if a.is_central_role_supported else "No, it can only listen.")
        except (ImportError, OSError, AttributeError) as e:
            add("Bluetooth adapter", None, f"Windows did not say ({type(e).__name__}).")
        add("Listening", self.status == "on", {"on": "Yes.", "off": "Bluetooth is switched off in Windows.", "starting": "Still starting. Try again in a few seconds."}.get(self.status, self.error or "Not available."))
        if self.status == "on":
            n, t0 = self.packets, time.time()
            await asyncio.sleep(seconds)
            got, near = self.packets - n, [h for h in self.heard.values() if h["last"] >= t0]
            add("Radio traffic", got > 0, f"{got} signals from {len(near)} devices in {seconds} seconds." if got else "Nothing heard. Hold a tag or phone next to the laptop. If it stays silent, switch Bluetooth off and on in Windows.")
            fit = sum(not h["changes"] for h in near)
            add("Devices that could be a dog tag", True if fit else None, f"{fit} of {len(near)}. The others are phones, watches or tags locked to their maker.")
        return rows

    def tag_check(self, t):
        """-> (state, text, steps) for one tag, from what was really heard."""
        now, minute = time.time(), int(time.time() / 60)
        if self.status != "on":
            return "unknown", "Cannot tell while Bluetooth is not working.", []
        mins = [r["minute"] for r in self.db.all("SELECT minute FROM presence WHERE address=? AND minute>? ORDER BY minute", t["address"], minute - 1440)]
        mean = self.db.one("SELECT AVG(rssi) r FROM presence WHERE address=? AND minute>?", t["address"], minute - 1440)["r"]
        drops = sum(4 <= b - a <= 20 for a, b in zip(mins, mins[1:]))
        silent = now - (t["last_seen"] or 0)
        if t["battery"] is not None and t["battery"] <= LOW:
            return "warn", f"Battery at {t['battery']}%.", ["Change its battery. Most tags use a CR2032 coin battery."]
        if silent > 2 * 86400:
            return "bad", f"Silent for {silent / 86400:.0f} days.", ["Change its battery.", "Hold it next to the laptop. If it does not appear in the list, the tag is broken.", "Check that no phone is connected to it: many tags go silent while connected."]
        if mean is not None and mean < WEAK:
            return "warn", f"Weak signal, {mean:.0f} dBm on average.", ["Move the laptop closer to where the dog sleeps, or away from metal and the TV.", "Check that the tag is not under a thick collar or a wet coat."]
        if drops >= 6:
            return "warn", f"Comes and goes: {drops} short gaps in 24 hours.", ["The dog probably rests at the edge of the range. Move the laptop closer.", "Change the battery if it is older than half a year."]
        if silent > GONE_AFTER:
            return "unknown", f"Not in range now. Last heard {silent / 60:.0f} minutes ago." if silent < 7200 else f"Not in range now. Last heard {silent / 3600:.0f} hours ago.", []
        return "good", f"Heard {len(mins)} of the last {min(1440, minute - mins[0] + 1) if mins else 1} minutes, {t['rssi']} dBm.", []
