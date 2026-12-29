"""Understands what a Bluetooth device broadcasts, without connecting: what it is, whether it can be a dog tag, battery, temperature.

Formats: iBeacon, AltBeacon, Eddystone (UID, URL, TLM, EID), BTHome v2, Battery Service data, Apple Find My, Google Find Hub, Tile, SmartTag.
"""
APPLE, TAIL = 0x004C, "-0000-1000-8000-00805f9b34fb"
MAKERS = {0x004C: "Apple", 0x0075: "Samsung", 0x00C4: "LG", 0x00E0: "Google", 0x0006: "Microsoft", 0x0059: "Nordic Semiconductor", 0x02E5: "Espressif",
          0x0157: "Huami", 0x0087: "Garmin", 0x009E: "Bose", 0x012D: "Sony", 0x0499: "Ruuvi"}
# BTHome object id -> size in bytes. Reading stops at the first unknown one, because its size is unknown too.
BTHOME = {0x00: 1, 0x01: 1, 0x02: 2, 0x03: 2, 0x04: 3, 0x05: 3, 0x0C: 2, 0x10: 1, 0x21: 1, 0x22: 1, 0x2E: 1, 0x3A: 1, 0x45: 2}


def short(uuid):
    u = str(uuid).lower()
    return u[4:8] if u.startswith("0000") and u.endswith(TAIL) else u


def s16(b, order="little"):
    return int.from_bytes(b, order, signed=True)


def coin(mv):
    """Rough charge of a 3 volt coin battery."""
    return max(0, min(100, round((mv - 2000) / 10)))


def read(makers, services, data):
    """-> kind, label, identity (stays the same when the address changes), battery, estimate, temperature, at1m, roams (follows a phone, no use as a tag)."""
    out = {"kind": None, "label": "", "identity": None, "battery": None, "estimate": False, "temperature": None, "at1m": None, "roams": False}
    ids, data = {short(s) for s in services}, {short(k): bytes(v) for k, v in data.items()}

    def be(kind, label, **more):
        if not out["kind"]:
            out.update(kind=kind, label=label)
        out.update(more)

    a = bytes(makers.get(APPLE, b""))
    if len(a) >= 23 and a[:2] == b"\x02\x15":
        be("ibeacon", "iBeacon tag", identity=f"ib-{a[2:18].hex()}-{int.from_bytes(a[18:20], 'big')}-{int.from_bytes(a[20:22], 'big')}", at1m=s16(a[22:23]))
    elif a[:1] == b"\x12":
        be("findmy", "Apple Find My device, such as an AirTag", roams=True)
    elif APPLE in makers:
        be("apple", "Apple device", roams=True)
    for m, v in makers.items():
        v = bytes(v)
        if len(v) >= 24 and v[:2] == b"\xbe\xac":
            be("altbeacon", "AltBeacon tag", identity="ab-" + v[2:22].hex(), at1m=s16(v[22:23]))
    e = data.get("feaa", b"")
    if e:
        if e[0] in (0x40, 0x41):
            be("findhub", "Google Find Hub tag", roams=True)
        elif e[0] == 0x30:
            be("eddystone-eid", "Private Eddystone tag", roams=True)
        else:
            be("eddystone", "Eddystone tag")
            if e[0] == 0x00 and len(e) >= 18:
                out.update(identity="ed-" + e[2:18].hex(), at1m=s16(e[1:2]) - 41)
            if e[0] == 0x20 and len(e) >= 14 and e[1] == 0:
                mv, t = int.from_bytes(e[2:4], "big"), s16(e[4:6], "big")
                if mv:
                    out.update(battery=coin(mv), estimate=True)
                if t != -0x8000:
                    out["temperature"] = round(t / 256, 1)
    b = data.get("fcd2", b"")
    if b:
        be("bthome", "BTHome sensor")
        i = 1
        while not b[0] & 1 and i < len(b) and (n := BTHOME.get(b[i])) and i + 1 + n <= len(b):     # bit 0: encrypted
            v = b[i + 1:i + 1 + n]
            if b[i] == 0x01 and v[0] <= 100:
                out["battery"], out["estimate"] = v[0], False
            elif b[i] == 0x02:
                out["temperature"] = round(s16(v) / 100, 1)
            elif b[i] == 0x45:
                out["temperature"] = round(s16(v) / 10, 1)
            i += 1 + n
    if data.get("180f") and data["180f"][0] <= 100:
        out["battery"], out["estimate"] = data["180f"][0], False
    if ids & {"feed", "feec"} or "feed" in data:
        be("tile", "Tile tracker")
    if "fd5a" in ids or "fd5a" in data:
        be("smarttag", "Samsung SmartTag", roams=True)
    if "1802" in ids:
        be("keyfinder", "Key finder tag")
    if {"fef3", "fcf1", "fe9f"} & (ids | set(data)):
        be("google", "Android phone or Google device", roams=True)
    if not out["kind"]:
        name = next((MAKERS[m] for m in makers if m in MAKERS), "")
        out["label"] = name + " device" if name else ""
    return out


def distance(rssi, at1m):
    """Metres, very rough: walls, bodies and collars change it a lot. Only for tags that say how loud they are."""
    if at1m is None or not -100 <= at1m <= -20:
        return None
    return round(min(50, 10 ** ((at1m - rssi) / 25)), 1)
