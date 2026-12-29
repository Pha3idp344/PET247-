"""Rough position without GPS, from the WiFi routers and phone masts a tracker hears. Off until the owner switches it on.

Asks beaconDB (https://beacondb.net), a free volunteer service. Sent: router and mast numbers. Never sent: names, dog, owner, tracker ID.
"""
import asyncio
import logging
import time

import aiohttp

from .protocol import MAC

log = logging.getLogger("masts")
URL = "https://api.beacondb.net/v1/geolocate"
AGENT = {"User-Agent": "HomePetLocator/1.0"}
RADIO = {"2G": "gsm", "3G": "wcdma", "4G": "lte"}      # the service names no 5G masts
KEEP = 86400            # the same surroundings are not asked again for a day
EVERY = 300             # at most one question per tracker in 5 minutes
WORST = 20000           # metres; rougher than this helps nobody


def question(network, cells, wifi):
    """The request, or None when there is too little to ask with."""
    routers = []
    for mac, rssi, name in sorted(wifi, key=lambda w: -w[1]):
        # Bit 2 of the first byte: a made-up address, such as a phone hotspot. "_nomap": its owner said no.
        if MAC.match(mac) and not int(mac[1], 16) & 2 and name.strip() and not name.strip().lower().endswith("_nomap"):
            routers.append({"macAddress": mac, **({"signalStrength": rssi} if -110 <= rssi <= -10 else {})})
    masts = [{"radioType": RADIO[network], "mobileCountryCode": c, "mobileNetworkCode": n, "locationAreaCode": area, "cellId": cell}
             for c, n, area, cell, _ in cells if c and area > 0 and cell > 0] if network in RADIO else []
    if len(routers) < 2 and not masts:
        return None
    return {"considerIp": False, "fallbacks": {"ipf": False, "lacf": True}, **({"wifiAccessPoints": routers[:12]} if len(routers) > 1 else {}), **({"cellTowers": masts[:7]} if masts else {})}


def read(d):
    """-> (lat, lon, accuracy) or None. A guess from the laptop's internet address is refused: it is not where the dog is."""
    try:
        lat, lon, acc = float(d["location"]["lat"]), float(d["location"]["lng"]), float(d["accuracy"])
    except (KeyError, TypeError, ValueError):
        return None
    if d.get("fallback") == "ipf" or not (abs(lat) <= 90 and abs(lon) <= 180 and 0 < acc <= WORST) or (lat == 0 and lon == 0):
        return None
    return lat, lon, max(acc, 30)


class Masts:
    def __init__(self, server):
        self.server, self.known, self.asked = server, {}, {}      # the server gets its database only after it has started
        self.state, self.pause = "", 0

    def on(self):
        r = self.server.db.one("SELECT value FROM settings WHERE key='rough'")
        return bool(r and r["value"] == "1")

    async def ask(self, body):
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15), headers=AGENT) as s, s.post(URL, json=body) as r:
            return r.status, (await r.json(content_type=None) if r.status in (200, 404) else {})

    async def find(self, tracker, network, cells, wifi):
        now, body = time.time(), question(network, cells, wifi) if self.on() else None
        if not body:
            return None
        key = (tuple(sorted(w["macAddress"] for w in body.get("wifiAccessPoints", [])[:4])), tuple((c["mobileNetworkCode"], c["cellId"]) for c in body.get("cellTowers", [])[:1]))
        if key in self.known and now - self.known[key][0] < KEEP:
            return self.known[key][1]
        if now < self.pause or now - self.asked.get(tracker, 0) < EVERY:
            return None
        self.asked[tracker] = now
        try:
            status, d = await self.ask(body)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, OSError):
            self.state, self.pause = "The free position service cannot be reached right now.", now + EVERY
            return None
        if status not in (200, 404):
            self.state, self.pause = f"The free position service refused (code {status}). Pet247 waits an hour.", now + 3600
            return None
        at = read(d) if status == 200 else None
        self.state = f"Last answer: accurate to about {at[2]:.0f} m." if at else "Last answer: it does not know the WiFi and masts there."
        if len(self.known) > 2000:
            self.known.clear()
        self.known[key] = (now, at)
        return at
