"""Explains the answer a tracker gives to "pw,123456,ts#", by text message or over the cable. Nothing is stored.

It works before the tracker has ever reached Pet247, which is when people need it most.
"""
import re
import time

from .doctor import ASK, say

ITEM = re.compile(r"\s*(?:\[\w{2}\*\w+\*\w{4}\*)?(?:TS,)?\s*([A-Za-z][A-Za-z0-9_ ]{0,20}?)\s*[:=]\s*(.*?)\s*\]?\s*$", re.S)
KNOWN = {"ver", "id", "imei", "url", "ip_url", "ip", "port", "center", "slave", "sos1", "sos2", "sos3", "upload", "work mode", "bat level", "battery", "bat", "language", "zone", "gps", "gprs", "net", "lte", "led", "pw", "apn"}
PRIVATE = {"id", "imei", "center", "slave", "sos1", "sos2", "sos3", "pw"}
YES, NO = re.compile(r"\bOK\b", re.I), re.compile(r"\bNO\b|\bERR|\bFAIL|\bOFF\b", re.I)


def items(text):
    out = {}
    for part in re.split(r"[;\r\n]+", text.replace("：", ":").replace("；", ";")[:4000]):
        m = ITEM.match(part)
        if m and m[1].lower() in KNOWN:
            out.setdefault(m[1].lower(), m[2].strip())
    return out


def inside(v):
    m = re.search(r"\d+", v or "")
    return int(m[0]) if m else None


def explain(text, host="", port=5247):
    """-> {"verdict", "checks"}. Private values are never repeated in the answer."""
    d = items(text)
    if not set(d) - PRIVATE:
        if re.search(r"error|fail|wrong", text, re.I):
            return {"verdict": "The tracker is alive, but refused the text", "checks": [say("Password", "warn", "It answered with an error.",
                    "Check for spaces or missing commas in your text.", "If somebody changed the password, use the new one in place of 123456.", fix={"sms": ASK}, label="Copy the text")]}
        return {"verdict": "This does not look like a tracker's settings", "checks": [say("Reply", "unknown", "I found no settings in this text.",
                "Paste the whole reply. If it came in several texts, paste them all.", fix={"sms": ASK}, label="Copy the text")]}
    out = [say("Power, SIM and password", "good", "It answered, so all three work.")]
    if "ver" in d:
        model = re.search(r"V(?:26|28|30|32|34|36|38|40|42|43|44|45|46)(?!\d)", d["ver"], re.I)
        out.append(say("Model", "good", d["ver"][:80] + (f". This names model {model[0].upper()}." if model else ". It does not name a model from the maker's list.")))

    data = next((d[k] for k in ("gprs", "net", "lte") if d.get(k)), None)
    if data is None:
        out.append(say("Internet over the SIM", "unknown", "The reply does not mention it."))
    elif NO.search(data):
        out.append(say("Internet over the SIM", "bad", f"Not working (it says {data[:20]}). Without it, no position can reach you.", "Check that the SIM has mobile data and credit.",
                       "Ask the mobile company for the APN name, then send the APN text from the Setup page.", "2G tracker: the SIM's network must still have 2G.", fix={"go": "setup"}, label="Open setup"))
    elif YES.search(data):
        out.append(say("Internet over the SIM", "good", f"Working (it says {data[:20]})."))
    else:
        out.append(say("Internet over the SIM", "unknown", f"It says {data[:20]}, which the document does not explain."))

    goes, p = next((d[k] for k in ("url", "ip_url", "ip") if d.get(k)), ""), inside(d.get("port"))
    goes = goes[:100]
    if not goes:
        out.append(say("Where it sends positions", "unknown", "The reply shows no address."))
    elif not host:
        out.append(say("Where it sends positions", "warn", f"To {goes}, port {p}, not to Pet247 yet.", "Write this address and port down, so you can switch back.", "Pet247 needs an address of its own first. Set one up under Setup.", fix={"go": "setup"}, label="Open setup"))
    elif goes.lower() == host.lower() and p == port:
        out.append(say("Where it sends positions", "good", "To your Pet247."))
    else:
        out.append(say("Where it sends positions", "warn", f"To {goes}, port {p}, not to Pet247 yet.", "Write this address and port down, so you can switch back.", "Then text it the address of your Pet247.",
                       fix={"sms": f"pw,123456,ip,{host},{port}#"}, label="Copy the text"))

    if d.get("gps"):
        n = inside(d["gps"])
        ok = YES.search(d["gps"]) and not NO.search(d["gps"])
        out.append(say("GPS", "good", f"It has a position{f', with {n} satellites' if n else ''}.") if ok else say("GPS", "unknown", "No satellites at that moment. This is normal indoors.", "Test it outside with open sky for 10 minutes."))
    level = next((d[k] for k in ("bat level", "battery", "bat") if d.get(k)), None)
    n = inside(level)
    if n is not None:
        if n > 100:
            out.append(say("Battery", "unknown", f"It says {level[:12]}, which the document does not explain."))
        elif n > 20:
            out.append(say("Battery", "good", f"{n}%."))
        else:
            out.append(say("Battery", "warn", f"It says {n}. That is low if it means percent. Some models count in a few steps instead.", "Charge it fully before the next test."))
    n = inside(d.get("upload"))
    if n:
        out.append(say("How often it reports", "good" if n >= 60 else "warn", f"Every {n} seconds." + ("" if n >= 60 else " That drains the battery and the SIM. Pet247 can slow it down once it is connected.")))
    if d.get("pw") == "123456":
        out.append(say("Password", "warn", "It still has the factory password, which everybody can look up.", "Once it is connected, choose a new one on its page in Pet247."))
    elif d.get("pw"):
        out.append(say("Password", "good", "It is not the factory password. Use your own in place of 123456 in every text."))
    bad, warn = [c["name"] for c in out if c["state"] == "bad"], [c["name"] for c in out if c["state"] == "warn"]
    verdict = "Fix this first: " + bad[0].lower() if bad else "Alive. Next: send its positions to Pet247" if "Where it sends positions" in warn else "Looks good"
    order = {"bad": 0, "warn": 1, "unknown": 2, "good": 3}
    return {"verdict": verdict, "checks": sorted(out, key=lambda c: order[c["state"]])}


STATE = re.compile(r"gps:(\d+),snr:\d+,agps:\d+,fix:(\d+),.*?\bsim:(\d+),.*?\bbat:(\d+)")
SERVER = re.compile(r"creater_put\.ip_url:([\w.-]+),port[=:](\d+)")
MAKER = ("agps", "remoteupdate")                    # the maker's helpers for satellite data and updates, not where positions go


def is_log(lines):
    return any(STATE.search(x) for x in lines)


OWN = "gps.officialpet247.com"                      # a name on Pet247's own domain. Nothing receives there yet: positions come by text message
SETTINGS = "AT:ts#"                                 # the maker's own cable wording, found on a real tracker: AT:<text command without the password>#


def talk(usb, command, wait, done):
    """Send one command and collect the answer until done(lines)."""
    start, end, lines = usb.n, time.time() + wait, []
    usb.send(command)
    while time.time() < end and not done(lines):
        time.sleep(.1)
        lines = [x["text"] for x in list(usb.lines) if x["n"] > start and x["way"] == "in"]
    return lines


def settings(usb, wait=6):
    d = items("\n".join(talk(usb, SETTINGS, wait, lambda x: "port" in items("\n".join(x)))))
    return d if d.get("ip_url") and d.get("port") else {}


def set_address(usb, host, port, wait=6):
    """Change where the tracker sends its positions, over the cable, and read it back. -> {"old", "new"}"""
    if not re.fullmatch(r"(?=.*[A-Za-z0-9])[A-Za-z0-9.-]{4,60}", host) or "." not in host or not 1 <= port <= 65535:
        raise ValueError("That is not a valid address or port.")
    talks = [p for p in usb.ports() if p["tracker"] and "DIAG" in p["name"].upper()]
    if not talks:
        raise ValueError("No tracker found on the cable. Switch it on and plug it in with a data cable.")
    usb.open(talks[0]["device"])
    try:
        old = settings(usb, wait)
        if not old:
            raise ValueError("The tracker did not give its settings, so nothing was changed.")
        talk(usb, f"AT:ip,{host},{port}#", min(wait, 2), lambda x: False)
        new = settings(usb, wait)
        if new.get("ip_url", "").lower() != host.lower() or inside(new.get("port")) != port:
            raise ValueError(f"The tracker did not confirm the new address. Before, it was {old['ip_url']}, port {old['port']}. Read it by cable again.")
        return {"old": [old["ip_url"], inside(old["port"])], "new": [host, port]}
    finally:
        usb.close()


def explain_log(lines, host="", port=5247, d=None):
    """The tracker's running messages on its second USB port, and its settings (d) if it gave them. Says only what they show."""
    d = d or {}
    now = next(m for m in (STATE.search(x) for x in reversed(lines)) if m)
    fix, sim, battery = int(now[2]), int(now[3]), int(now[4])
    card = next((x.partition("read_imsi")[2] for x in reversed(lines) if "read_imsi" in x), None)       # private: only whether it is empty
    number = bool(re.search(r"\d{6}", card or ""))
    goes = next(((m[1], int(m[2])) for m in (SERVER.search(x) for x in reversed(lines)) if m and not any(k in m[1] for k in MAKER)), None)
    if d.get("ip_url"):
        goes = d["ip_url"], inside(d.get("port"))
    out = [say("Power and cable", "good", "It is awake and talking to this laptop.")]
    if number or sim:
        out.append(say("SIM card", "good", "It can read its SIM."))
    elif card is not None:
        out.append(say("SIM card", "bad", "It cannot read a SIM card. Without one it cannot answer texts or send positions.", "Switch the tracker off and take the SIM out.",
                       "Try that SIM in a phone: it must work with no PIN code, and have credit.", "Put it back the way the drawing by the slot shows, and push it until it clicks. A small SIM in an adapter often slips.",
                       "Switch it on, wait 2 minutes and read it by cable again.", "Still not read: try another SIM. If that fails too, the slot is dirty or broken."))
    else:
        out.append(say("SIM card", "warn", "It does not report a SIM card.", "Check that a working SIM without a PIN code is inside, then read it again."))
    if goes and host and goes[0].lower() == host.lower() and goes[1] == port:
        out.append(say("Where it sends positions", "good", "To your Pet247."))
    elif goes and goes[0].lower() == OWN:
        out.append(say("Where it sends positions", "good", f"To Pet247's own address, {OWN}, not to the maker. Nothing receives there yet, so follow this tracker by text message."))
    elif goes:
        out.append(say("Where it sends positions", "warn", f"To {goes[0]}, port {goes[1]}, not to Pet247.", "Write this down, so you can always switch back.", "To stop that, open Connect, USB cable, and press Change address.",
                       "You can still follow it by text message on the Pet247 website."))
    out.append(say("GPS", "good", "It has a position.") if fix else say("GPS", "unknown", "No position yet. This is normal indoors.", "Test it outside with open sky for 10 minutes."))
    out.append(say("Battery", "good" if battery > 20 else "warn", f"{battery}%."))
    every = inside(d.get("upload"))
    if every:
        out.append(say("How often it reports", "good", f"Every {every} seconds."))
    if d.get("ver"):
        out.append(say("Its software", "good", d["ver"][:80]))
    out.append(say("Changing settings by cable", "good", "It gives and takes settings over the cable, even without a SIM.") if d else
               say("Changing settings by cable", "unknown", "It did not give its settings over the cable. Use text messages for that."))
    bad = [c for c in out if c["state"] == "bad"]
    order = {"bad": 0, "warn": 1, "unknown": 2, "good": 3}
    return {"verdict": "Fix this first: the SIM card" if bad else "The tracker is alive", "checks": sorted(out, key=lambda c: order[c["state"]])}


def cable(usb, host="", port=5247, wait=6):
    """One button: finds the tracker on the cable, asks for its settings and explains the answer. Changes nothing on it."""
    chips = usb.chips()
    ports = [p for p in usb.ports() if p["tracker"]]
    if not ports:
        if not chips:
            return {"verdict": "No tracker found on the cable", "checks": [say("Cable", "bad", "Windows sees no tracker.", "Use a cable that carries data. Many charging cables do not.",
                    "Switch the tracker on, then plug it straight into the laptop.", "Clean the metal contacts on the tracker.")]}
        return {"verdict": f"{chips[0]['name']} found, but it cannot be read by cable", "checks": [say("Cable", "warn", "The electronics are alive and it is charging. " + chips[0]["advice"], "Use the text message instead, then paste its reply here.", fix={"sms": ASK}, label="Copy the text")]}
    alive = False
    talks = [p for p in ports if "DIAG" in p["name"].upper()]       # it talks here. The other port never answers
    for p in talks:
        try:
            usb.open(p["device"])
            start, end, lines = usb.n, time.time() + wait * 6, []
            while time.time() < end:
                time.sleep(.1)
                lines = [x["text"] for x in list(usb.lines) if x["n"] > start and x["way"] == "in"]
                if is_log(lines) and any("read_imsi" in x for x in lines) and any(SERVER.search(x) for x in lines):
                    break
                if not lines and time.time() > end - wait * 5:
                    break
            if is_log(lines):
                return explain_log(lines, host, port, settings(usb, wait))
        except (ValueError, OSError):
            continue
        finally:
            usb.close()
    for p in ports:
        if p in talks:
            continue
        try:
            usb.open(p["device"])
            for question in (ASK, "AT"):
                start = usb.n
                usb.send(question)
                end = time.time() + (wait if question == ASK else min(wait, 2))
                while time.time() < end:
                    time.sleep(.1)
                    lines = [x["text"] for x in list(usb.lines) if x["n"] > start and x["way"] == "in"]
                    d = items("\n".join(lines))
                    if d.get("ver") and (d.get("url") or d.get("ip_url")):
                        time.sleep(min(wait, 1))        # let the rest arrive
                        return explain("\n".join(x["text"] for x in list(usb.lines) if x["n"] > start and x["way"] == "in"), host, port)
                    alive = alive or any(x.strip() == "OK" for x in lines)
        except (ValueError, OSError):
            continue
        finally:
            usb.close()
    text = "Its modem answers, but it did not give its settings." if alive else "Windows sees it, but it does not answer questions over the cable."
    return {"verdict": "Found on the cable, but its settings cannot be read this way", "checks": [say("Cable", "warn", text, "Text pw,123456,debug,1# to it, unplug it for 10 seconds and try once more.",
            "Still no answer: use the text message instead, then paste its reply here.", "If this device is a phone and not a tracker, it will never answer.", fix={"sms": ASK}, label="Copy the text")]}
