"""ReachFar "anytracking" protocol (V1.8_C + V2.0 supplement) for 2G / 3G / 4G trackers.

Message:  [VENDOR*DEVICEID*LEN*COMMAND,data...]   LEN = 4 hex digits, length of what follows it.
The command is separated from its data by a comma, not by '*'.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

HEADER = re.compile(rb"\[([A-Za-z0-9]{2})\*([0-9A-Za-z]{5,20})\*([0-9A-Fa-f]{4})\*")
MAC = re.compile(r"^[0-9a-fA-F]{2}(:[0-9a-fA-F]{2}){5}$")
MAX_BUFFER = 256 * 1024
NETWORKS = {"LTE": "4G", "NR": "5G", "5G": "5G", "WCDMA": "3G", "TDSCDMA": "3G", "CDMA": "CDMA"}


class ProtocolError(Exception):
    pass


@dataclass
class Message:
    vendor: str
    device: str
    command: str
    args: list
    text: str
    size: int


@dataclass
class Position:
    time: datetime
    gps_valid: bool
    lat: float | None
    lon: float | None
    speed: float
    satellites: int
    signal: int
    battery: int
    steps: int
    rolls: int
    accuracy: float | None
    network: str
    alarms: list = field(default_factory=list)
    states: list = field(default_factory=list)
    wifi: list = field(default_factory=list)   # [(mac, rssi, name)]
    cells: list = field(default_factory=list)  # [(mcc, mnc, lac, cell, signal)]


class Framer:
    """Cuts a TCP stream into messages. Keeps partial messages until the rest arrives."""

    def __init__(self):
        self.buf = b""

    def feed(self, data: bytes):
        self.buf += data
        out = []
        while True:
            start = self.buf.find(b"[")
            if start < 0:
                self.buf = b""
                break
            self.buf = self.buf[start:]
            m = HEADER.match(self.buf)
            if not m:
                if len(self.buf) < 40 and self.buf.find(b"[", 1) < 0:
                    break                       # header still arriving
                self.buf = self.buf[1:]
                continue
            end = m.end() + int(m[3], 16)
            if len(self.buf) > end and self.buf[end:end + 1] == b"]":
                pass
            else:
                # Some firmware sends a wrong length. Only trust ']' when a
                # whole message is visibly there; otherwise wait for more.
                close = self.buf.find(b"]", m.end())
                if close < 0 or (len(self.buf) <= end and self.buf[m.end():m.end() + 2] == b"TK"):
                    if len(self.buf) > MAX_BUFFER:
                        raise ProtocolError("message too long")
                    break
                end = close
            body = self.buf[m.end():end]
            text = body.decode("utf-8", "replace")
            parts = text.split(",")
            out.append(Message(m[1].decode(), m[2].decode(), parts[0].strip(), parts[1:], text, end + 1))
            self.buf = self.buf[end + 1:]
        return out


def encode(vendor: str, device: str, content: str) -> bytes:
    body = content.encode("utf-8")
    return f"[{vendor}*{device}*{len(body):04X}*".encode() + body + b"]"


def kind(command: str):
    """'UD_LTE' -> ('UD', '4G').  Returns (command, None) when it is not a position."""
    base, _, net = command.partition("_")
    if base == "A" and net.upper() in NETWORKS:
        base = "AL"                             # the document writes 4G alarms both as AL_LTE and A_LTE
    if base in ("UD", "UD2", "UD3", "AL"):
        # A network word nobody documented is shown as it is, never passed off as 2G.
        return base, NETWORKS.get(net.upper(), net.upper()[:12]) if net else "3G" if base == "UD3" else "2G"
    return command, None


def _num(v, cast=float, default=0):
    try:
        return cast(float(v))
    except (ValueError, TypeError, OverflowError):
        return default


def parse_position(args: list, network: str) -> Position:
    if len(args) < 16:
        raise ProtocolError(f"position has only {len(args)} fields")
    try:
        when = datetime.strptime(args[0] + args[1], "%d%m%y%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError as e:
        raise ProtocolError(f"bad date {args[0]} {args[1]}") from e
    valid = args[2] == "A"
    lat, lon = _num(args[3], default=None), _num(args[5], default=None)
    if lat is not None and args[4] == "S":
        lat = -abs(lat)
    if lon is not None and args[6] == "W":
        lon = -abs(lon)
    if lat is None or lon is None or not (abs(lat) <= 90 and abs(lon) <= 180) or (lat == 0 and lon == 0):
        lat = lon = None
        valid = False
    bits = int(args[15], 16) if re.fullmatch(r"[0-9a-fA-F]{1,8}", args[15]) else 0
    # Appendix I and II give different meanings to bits 21/22.
    table = {16: "sos", 17: "low_battery", 18: "left_fence", 19: "entered_fence", 20: "removed", 22: "fall"}
    if network == "CDMA":
        table.update({21: "fall", 22: "heart_rate"})
    states = {0: "low_battery", 1: "outside_fence", 2: "inside_fence"}
    pos = Position(when, valid, lat, lon, _num(args[7]), _num(args[10], int), _num(args[11], int),
                   max(0, min(100, _num(args[12], int))), max(0, _num(args[13], int)), _num(args[14], int),
                   None, network,
                   [n for b, n in table.items() if bits >> b & 1], [n for b, n in states.items() if bits >> b & 1])
    rest = args[16:]
    count = _num(rest[0], int) if rest else 0
    if count > 0 and network != "CDMA" and len(rest) >= 4 + count * 3:
        mcc, mnc = _num(rest[2], int), _num(rest[3], int)
        for i in range(count):
            lac, cell, sig = rest[4 + i * 3:7 + i * 3]
            pos.cells.append((mcc, mnc, _num(lac, int), _num(cell, int), _num(sig, int)))
    # WiFi names can contain commas, so anchor on the MAC address instead of counting.
    for i, v in enumerate(rest):
        if MAC.match(v.strip()) and i + 1 < len(rest):
            pos.wifi.append((v.strip().lower(), _num(rest[i + 1], int, -100), rest[i - 1] if i else ""))
    if len(rest) > 1 and re.fullmatch(r"\d+(\.\d+)?", rest[-1].strip()):
        pos.accuracy = float(rest[-1])
    return pos


# ---- commands the app may send -------------------------------------------------
# Deliberately absent: MONITOR (silent listening through the microphone), CALL and SMS
# (cost money on the SIM), UPGRADE (can brick the tracker).

def _int(lo, hi):
    def check(v):
        n = int(v)
        if not lo <= n <= hi:
            raise ValueError(f"must be between {lo} and {hi}")
        return str(n)
    return check


def _text(pattern, what):
    def check(v):
        v = str(v).strip()
        if not re.fullmatch(pattern, v):
            raise ValueError(f"{what} is not valid")
        return v
    return check


_switch = _int(0, 1)
_host = _text(r"[A-Za-z0-9.\-]{1,100}", "server address")
_apn = _text(r"[A-Za-z0-9._@\-]{0,60}", "APN value")


def _macs(v):
    macs = [str(m).strip().lower() for m in v] if isinstance(v, list) else []
    if not 1 <= len(macs) <= 3 or not all(MAC.match(m) for m in macs):
        raise ValueError("needs one to three WiFi addresses")
    return ",".join(f"{i},{m}" for i, m in enumerate(macs, 1))


COMMANDS = {
    # name: (wire command, [validators], dangerous)
    "interval": ("UPLOAD", [_int(10, 65535)], False),
    "locate": ("CR", [], False),
    "find": ("FIND", [], False),
    "find_pet": ("BON", [], False),             # V43, the pet model
    "light_sensor": ("LSN", [_switch], False),  # collar lights switch themselves on in the dark
    "status_light": ("LIG", [_switch], False),  # V40 and V43; other models use LED
    "alarm_free": ("MOD", [_int(0, 0)], False), # alarms over the internet only, so no paid texts or calls
    "wifi_fence": ("WIFIFENCE", [_macs], False),
    "block_strangers": ("DND", [_switch], False),   # only numbers in its phone book may call it
    "password": ("PW", [_text(r"(?!123456$)\d{6}", "password (6 digits, not 123456)")], True),
    "status": ("TS", [], False),
    "version": ("VERNO", [], False),
    "led": ("LED", [_switch], False),
    "low_battery_alarm": ("LOWBAT", [_switch], False),
    "removal_alarm": ("REMOVE", [_switch], False),
    "timezone": ("LZ", [_int(0, 1), _text(r"-?\d{1,2}(\.\d{1,2})?", "time zone")], False),
    "restart": ("RESET", [], True),
    "apn": ("APN", [_apn, _apn, _apn, _text(r"\d{5,6}", "network code")], True),
    "server": ("IP", [_host, _int(1, 65535)], True),
    "power_off": ("POWEROFF", [], True),
    "factory_reset": ("FACTORY", [], True),
}


# Some models answer a command with another word: "find" is answered with BON.
ANSWERS = {"BON": ("BON", "FIND")}


def build_command(name: str, args: list) -> tuple[str, str]:
    """Returns (wire command, full content). Raises ValueError on anything not allowed."""
    if name not in COMMANDS:
        raise ValueError("unknown command")
    wire, checks, _ = COMMANDS[name]
    if len(args) != len(checks):
        raise ValueError(f"{name} needs {len(checks)} value(s)")
    return wire, ",".join([wire, *(c(a) for c, a in zip(checks, args))])


def parse_settings(text: str) -> dict:
    """TS reply -> dict, with the SMS password removed."""
    body = text.partition(",")[2]
    out = {}
    for item in re.split(r"[;\r\n]+", body):
        k, sep, v = item.partition(":")
        if sep and k.strip() and k.strip().lower() not in ("pw", "password"):
            out[k.strip()] = v.strip()
    return out
