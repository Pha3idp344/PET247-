"""What each device can do, what it cannot, and what has really been proven here.

works  this very device has done it       says    the maker lists it, not proven here yet
no     it cannot do it                    unknown nobody has told or shown us
"""
import statistics
import time


def row(name, state, text, cmd=None, args=None, label=None):
    return {"name": name, "state": state, "text": text, "cmd": cmd, "args": args or [], "label": label}


def tracker(db, t):
    tid, four = t["id"], t["network"] == "4G"
    proof = {r["command"]: r for r in db.all("SELECT * FROM proof WHERE tracker=?", tid)}
    answered = lambda *c: any(proof.get(x, {}).get("answered") for x in c)
    silent = lambda *c: any(x in proof for x in c) and not answered(*c) and all(time.time() - proof[x]["sent"] > 60 for x in c if x in proof)
    said = "says" if four else "unknown"
    note = "The maker lists it. Not proven on yours yet." if four else "Not proven on yours yet."
    good = [r["accuracy"] for r in db.all("SELECT accuracy FROM fixes WHERE tracker=? AND source='gps' ORDER BY ts DESC LIMIT 200", tid)]
    acc = [a for a in good if a]
    wifi = db.one("SELECT seen FROM last_wifi WHERE tracker=?", tid)
    saw = lambda kind: db.one("SELECT 1 FROM alerts WHERE tracker=? AND kind=? LIMIT 1", tid, kind)

    def option(name, wires, cmd, args, label, yes, extra="", listed=True):
        if answered(*wires):
            return row(name, "works", yes, cmd, args, label)
        if silent(*wires):
            return row(name, "unknown", "It did not answer when asked. It may be busy, or this model does not have it." + extra, cmd, args, "Try again")
        return row(name, said if listed else "unknown", (note if listed else "Not proven on yours yet.") + extra, cmd, args, label)

    return [
        row("GPS satellites", "works" if good else said, (f"Works. Usually accurate to about {statistics.median(acc):.0f} m. " if acc else "Works. " if good else note + " ") + "Needs open sky; poor indoors.", "locate", [], "Locate now"),
        row("WiFi positioning", "works" if wifi and wifi["seen"] != "[]" else said, ("It hears WiFi around it. " if wifi and wifi["seen"] != "[]" else note + " ") + "Works indoors at places you taught it. It only listens to WiFi."),
        row("Rough position without GPS", "works" if db.one("SELECT 1 FROM fixes WHERE tracker=? AND source='area' LIMIT 1", tid) else "unknown", "From WiFi and phone masts around it, using a free service. It can be some streets or some kilometres off. Switch it on under Setup."),
        row("Mobile network", "works" if t["network"] else "unknown", f"{t['network']}, signal {t['signal']}%. Needs a SIM with data." + (" UK networks start switching 2G off in 2029." if t["network"] == "2G" else "") if t["network"] else "No report yet. Needs a SIM with data."),
        row("Step counter", "works" if t["steps"] else said, "It counts steps." if t["steps"] else note),
        row("Battery level", "works" if t["battery"] is not None else said, f"{t['battery']}% now." if t["battery"] is not None else note),
        row("Low battery alarm", "works", "Pet247 warns you at 20% and 10%.") if t["battery"] is not None else row("Low battery alarm", said, "Pet247 warns you once it reports its battery."),
        option("Ring to find your dog", ("BON", "FIND"), "ring", [], "Ring", "It confirmed the ring. Listen whether you hear it."),
        option("Lights by themselves in the dark", ("LSN",), "light_sensor", [1], "Switch on", "It accepted the setting. Cover it or go into the dark to see the lights."),
        row("Taken-off alarm", "works", "It has reported being taken off.") if saw("removed") else option("Taken-off alarm", ("REMOVE",), "removal_alarm", [1], "Switch on", "It accepted the setting. Take it off once to test it.", " The maker lists this sensor only for models V26, V34 and V44.", False),
        option("Block calls from strangers", ("DND",), "block_strangers", [1], "Switch on", "It accepted the setting. Now only numbers in its own phone book can call it."),
        row("Safe places", "works" if good or wifi else said, "Pet247 checks this itself, with GPS and your home WiFi."),
        row("Route history", "works" if good else said, f"{db.one('SELECT COUNT(*) n FROM fixes WHERE tracker=?', tid)['n']} positions kept, for one year."),
        row("Waterproof", said, ("The maker says IP67. " if four else "") + "Software cannot check this. Keep the charging cover closed."),
        row("Microphone", "no", "Pet247 never uses it, but somebody who knows the SIM number may call the tracker. Block strangers above. Secret listening is against the law in many countries."),
        row("Bluetooth", "no", "Its documents mention none. Put a small Bluetooth tag on the collar next to it."),
        row("Use your WiFi or phone internet", "no", "It cannot join a WiFi network. It needs its own SIM. A Bluetooth tag needs none."),
        row("Heart rate and temperature", "no", "It has no such sensors, so Pet247 shows no such numbers."),
    ]


def tag(ble, t):
    h = ble.heard.get(t["address"])
    r = ble.public(h) if h else {}
    ring = t["can_ring"]
    return [
        row("Home detection", "works" if t["last_seen"] else "unknown", "Range about 10 to 30 m indoors. Needs no SIM."),
        row("Battery level", "works" if t["battery"] is not None else "unknown" if not t["checked"] else "no", (f"{'About ' if r.get('estimate') else ''}{t['battery']}%." if t["battery"] is not None else "Not read yet." if not t["checked"] else "It does not share its battery level.")),
        row("Ring", "works" if ring else "unknown" if ring is None else "no", "It has a standard ring." if ring else "Not read yet. Press Read data." if ring is None else "No ring that other apps may use."),
        *([row("Temperature", "works", f"{r['temperature']} °C at the tag.")] if r.get("temperature") is not None else []),
        row("GPS and steps", "no", "A tag knows neither. With a phone, the phone's GPS is used instead."),
    ]


# The ways to keep track of a dog, for people who are choosing. Same words on the website.
WAYS = [
    {"name": "Bluetooth tag and this laptop", "internet": "None needed. Your home internet shows it on the website.", "monthly": "No SIM", "where": "At home, about 10 to 30 m", "limits": "Only tells you the dog is near the laptop. The laptop must be on."},
    {"name": "Bluetooth tag and a phone", "internet": "The phone's own internet and GPS", "monthly": "No SIM for the dog", "where": "Wherever the dog is near the phone", "limits": "Android phone with Chrome, with Pet247 open on the screen. iPhones do not allow it in the browser."},
    {"name": "Phone only", "internet": "The phone's own internet and GPS", "monthly": "No SIM for the dog", "where": "On walks", "limits": "Records your route, not where the dog runs. Works on iPhone too."},
    {"name": "4G tracker", "internet": "Its own SIM", "monthly": "SIM with a little data", "where": "Anywhere with mobile signal", "limits": "Must be charged. Poor GPS indoors. The only one that finds a dog that ran far away."},
    {"name": "2G tracker", "internet": "Its own SIM", "monthly": "SIM with a little data", "where": "Only where 2G still works", "limits": "Older, but kept the longest for small devices like trackers. Being switched off over the next years. Three UK never had it. Fine for a tracker you already own, not for new customers."},
    {"name": "3G tracker", "internet": "Its own SIM", "monthly": "SIM with a little data", "where": "Almost nowhere now", "limits": "UK networks have already switched 3G off. A 3G tracker falls back to 2G or stops working. Do not buy one."},
    {"name": "5G tracker", "internet": "Its own SIM", "monthly": "SIM with a little data", "where": "None tested with Pet247 yet", "limits": "A position is a tiny message, so 5G speed does not help a dog. 4G trackers are the better choice today."},
]
