"""Finds out what is wrong with a tracker from what it really sent, and says what to do about it.

Each check: state good / warn / bad / unknown, what was seen, and how to fix it.
fix = {"cmd": .., "args": ..} (send it), {"sms": ..} (text it to the SIM) or {"go": page}.
"""
import asyncio
import json
import time

from . import protocol as P
from .insights import battery_hours, sim_forecast

ASK = "pw,123456,ts#"


def say(name, state, text, *steps, fix=None, label=None):
    return {"name": name, "state": state, "text": text, "steps": list(steps), "fix": fix, "label": label}


def minutes(s):
    return "just now" if s < 90 else f"{s / 60:.0f} min ago" if s < 5400 else f"{s / 3600:.0f} h ago" if s < 172800 else f"{s / 86400:.0f} days ago"


def system(srv, ble, chips, tunnel=None):
    """The parts every tracker depends on: this laptop."""
    now, out = time.time(), []
    out.append(say("Tracker server", "good", f"Waiting for trackers on port {srv.port}."))
    if tunnel and tunnel.state != "off":
        out.append({"on": say("Link to your server", "good", f"Connected to {tunnel.host}."), "connecting": say("Link to your server", "unknown", f"Connecting to {tunnel.host}.")}.get(
            tunnel.state, say("Link to your server", "bad", tunnel.text, fix={"go": "setup"}, label="Open setup")))
    if srv.outside:
        out.append(say("Way in from the internet", "good", f"Something outside your home reached Pet247 {minutes(now - srv.outside)}, so trackers can get in."))
    else:
        out.append(say("Way in from the internet", "unknown", "Nothing from the internet has reached Pet247 since it started.",
                       f"In your router, forward TCP port {srv.port} to this laptop. With two routers, do it on both.",
                       "Allow Python through Windows Firewall when Windows asks.", "If your internet provider shares your address (CGNAT), use a small server instead.", fix={"go": "setup"}, label="Open setup"))
    out.append({"on": say("Bluetooth", "good", f"Listening. {len(ble.heard)} devices heard."),
                "off": say("Bluetooth", "bad", "Bluetooth is off on this laptop.", "Open Windows Settings, then Bluetooth & devices, and switch it on."),
                "unavailable": say("Bluetooth", "bad", "Windows offers no usable Bluetooth." + (f" It said: {ble.error}" if ble.error else ""), "Restart the laptop. If it stays like this, a small USB Bluetooth adapter solves it."),
                }.get(ble.status, say("Bluetooth", "unknown", "Starting.")))
    if ble.status == "on" and ble.quiet:
        out[-1] = say("Bluetooth", "warn", "It is on, but hears nothing at all. Pet247 restarts it by itself.", "Hold a phone or tag next to the laptop.", "Still nothing: switch Bluetooth off and on in Windows, then restart the laptop.", fix={"go": "bluetooth"}, label="Test Bluetooth")
    for t in ble.db.all("SELECT t.*, p.name pet FROM tags t JOIN pets p ON p.id=t.pet_id"):
        state, text, steps = ble.tag_check(t)
        out.append(say(f"Bluetooth tag of {t['pet']}", state, text, *steps))
    for c in chips:
        out.append(say(c["name"], "good" if c["ready"] else "warn", "Plugged in and its driver works." if c["ready"] else "Plugged in. " + c["advice"]))
    return out


def tracker(db, srv, t):
    now, tid, out = time.time(), t["id"], []
    online, seen = tid in srv.online, t["last_seen"]
    s = json.loads(t["settings"] or "{}")
    if online:
        out.append(say("Connection", "good", f"Connected. Last message {minutes(now - seen)}." if seen else "Connected."))
    elif not seen:
        out.append(say("Connection", "bad", "It has never reached Pet247.", "Text it to ask for its settings. An answer proves the SIM, signal and password work.",
                       "In its answer, the address and port must be those of your Pet247. If not, use the text under Setup.", "Check that the SIM has internet data and no PIN lock.", fix={"sms": ASK}, label="Copy the text"))
    else:
        why = ["Charge it for an hour. An empty battery is the most common cause." if (t["battery"] or 100) <= 20 else "Check that it is switched on and has light.",
               "Take it outside or to a window for 5 minutes.", "Check the SIM credit and data with the mobile company.", "Text it to ask for its settings. No answer means power, SIM or signal. An answer means the internet part: check its address, port and APN."]
        out.append(say("Connection", "bad", f"Silent. Last message {minutes(now - seen)}{', with ' + str(t['battery']) + '% battery' if t['battery'] is not None else ''}.", *why, fix={"sms": ASK}, label="Copy the text"))
    b = t["battery"]
    if b is None:
        out.append(say("Battery", "unknown", "Not reported yet."))
    else:
        h = battery_hours(db, tid)
        text = f"{b}%" + (f", about {h} hours left at this speed." if h is not None else ".")
        if b <= 20:
            out.append(say("Battery", "bad", text, "Charge it now with the cable that came with it."))
        elif h is not None and h * 100 / b < 24:
            out.append(say("Battery", "warn", text + " A full charge would last less than a day.", "Report less often, or give the dog a Bluetooth tag so the tracker can rest at home.",
                           "If it drains fast even when reporting once an hour, the battery itself is worn out.", fix={"cmd": "interval", "args": [900]}, label="Report every 15 min"))
        else:
            out.append(say("Battery", "good", text))
    if t["signal"] is None:
        out.append(say("Mobile signal", "unknown", "Not reported yet."))
    elif t["signal"] < 25:
        out.append(say("Mobile signal", "warn", f"Weak, {t['signal']}%. Positions may arrive late.", "Try another place. If it is weak everywhere, try a SIM from another network.",
                       *(["This is a 2G connection. Many networks are switching 2G off, so ask yours."] if t["network"] == "2G" else [])))
    else:
        out.append(say("Mobile signal", "good", f"{t['signal']}% on {t['network'] or 'the mobile network'}."))
    report = (db.one("SELECT ts FROM last_wifi WHERE tracker=?", tid) or {}).get("ts")
    gps = db.one("SELECT ts,accuracy FROM fixes WHERE tracker=? AND source='gps' ORDER BY ts DESC LIMIT 1", tid)
    if not report:
        out.append(say("GPS", "unknown", "No position report yet.", *(["Ask it for one."] if online else []), fix={"cmd": "locate", "args": []} if online else None, label="Locate now"))
    elif gps and report - gps["ts"] < 1800:
        out.append(say("GPS", "good", f"Position found {minutes(now - gps['ts'])}{', accurate to about %d m' % gps['accuracy'] if gps['accuracy'] else ''}."))
    else:
        out.append(say("GPS", "warn", f"It reports, but has no satellite position{' since ' + minutes(now - gps['ts']) if gps else ' so far'}.", "This is normal indoors.",
                       *([] if srv.masts.on() else ["For a rough position indoors, switch on Rough position under Setup."]), "Put it outside with open sky for 10 minutes, then press Locate now.", "If it still finds nothing outside, restart it. After that, the GPS part is probably broken.",
                       fix={"cmd": "locate", "args": []} if online else None, label="Locate now"))
    f = sim_forecast(db, tid)
    mb = db.month_bytes(tid) / 1e6
    if (f or mb) > t["data_limit_mb"]:
        out.append(say("SIM data", "warn", f"About {mb:.1f} MB used, heading for {f or mb:.1f} of {t['data_limit_mb']:g} MB this month.", "Switch on Home Saver, or report less often.", fix={"cmd": "interval", "args": [900]}, label="Report every 15 min"))
    else:
        out.append(say("SIM data", "good", f"About {mb:.1f} of {t['data_limit_mb']:g} MB used this month."))
    if not t["version"]:
        out.append(say("Software version", "unknown", "Not read yet.", fix={"cmd": "version", "args": []} if online else None, label="Read it"))
    else:
        out.append(say("Software version", "good", t["version"]))
    if not t["pet_id"]:
        out.append(say("Dog", "warn", "Nobody wears this tracker, so its positions are not linked to a dog.", fix={"edit": tid}, label="Choose a dog"))
    if s:
        out.append(say("Its own settings", "good", ", ".join(f"{k}: {v}" for k, v in list(s.items())[:8])))
    order = {"bad": 0, "warn": 1, "unknown": 2, "good": 3}
    return sorted(out, key=lambda c: order[c["state"]])


async def live_test(db, srv, tid, wait=20):
    """Sends three harmless questions and reports what really came back. Changes no setting."""
    if tid not in srv.online:
        raise ConnectionError("The tracker is not connected, so it cannot be tested live. Follow the steps under Connection first.")
    out = []
    for cmd, title in (("status", "Answers questions"), ("version", "Gives its software version"), ("locate", "Sends a position when asked")):
        wire = P.COMMANDS[cmd][0]
        last = db.one("SELECT COALESCE(MAX(id),0) m FROM log")["m"]
        t0 = time.time()
        try:
            await srv.send(tid, cmd, [])
            ok = False
            while not ok and time.time() - t0 < wait:
                await asyncio.sleep(.1)
                new = [r["text"] for r in db.all("SELECT text FROM log WHERE tracker=? AND direction='in' AND id>?", tid, last)]
                ok = any(x.startswith(("UD", "AL") if cmd == "locate" else wire) for x in new)
        except ConnectionError:
            ok = False
        out.append({"name": title, "ok": ok, "seconds": round(time.time() - t0, 1)})
    good = sum(r["ok"] for r in out)
    verdict = "Works" if good == 3 else "Partly works" if good else "Did not answer"
    note(db, tid, "Live test", f"{verdict}: " + ", ".join(f"{r['name'].lower()} {'yes' if r['ok'] else 'no'}" for r in out))
    return {"verdict": verdict, "results": out}


def note(db, tid, what, text):
    db.run("INSERT INTO repairs(tracker,ts,what,text) VALUES(?,?,?,?)", tid, time.time(), what, text)
