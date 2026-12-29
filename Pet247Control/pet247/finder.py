"""Decides how a dog is being found: Bluetooth first, then WiFi, then GPS over the SIM.

home   the tag is heard by this laptop           tracker rests (home_interval)
wifi   tracker hears WiFi you taught the app      tracker checks every 5 minutes, because only its own
                                                  reports can show that the dog has left
watch  Bluetooth stopped working while at home    same as wifi, until the tracker's next report settles it
away   neither                                    live GPS (away_interval)
None   not enough information: leave the tracker alone
"""
import json
import time

STRONG = -80            # weaker WiFi can be heard from far outside the house
CHECK = 300


def known_wifi(db, wifi, floor=STRONG):
    """The taught place whose WiFi is heard, or None."""
    votes = {}
    for mac, rssi, _ in wifi:
        r = db.one("SELECT zone_id FROM wifi_places WHERE mac=?", mac) if rssi >= floor else None
        if r:
            votes[r["zone_id"]] = votes.get(r["zone_id"], 0) + 1
    return db.one("SELECT * FROM zones WHERE id=?", max(votes, key=votes.get)) if votes else None


def decide(db, bluetooth, tracker, mode_since=0):
    """bluetooth: True heard, False gone, None cannot tell."""
    if bluetooth:
        return "home"
    tag = db.one("SELECT MAX(last_seen) t FROM tags WHERE pet_id=?", tracker["pet_id"])["t"] or 0
    w = db.one("SELECT * FROM last_wifi WHERE tracker=?", tracker["id"])
    # An old WiFi report says nothing about now, so it must be newer than the last time the tag was heard.
    if w and w["ts"] > tag and time.time() - w["ts"] < 2 * CHECK and known_wifi(db, json.loads(w["seen"])):
        return "wifi"
    if bluetooth is False:
        return "away"
    if tracker["mode"] == "home":
        return "watch"
    if tracker["mode"] in ("wifi", "watch") and w and w["ts"] > mode_since:
        return "away"
    return None


def interval(tracker, mode):
    return {"home": tracker["home_interval"], "wifi": min(CHECK, tracker["home_interval"]), "watch": min(CHECK, tracker["home_interval"]),
            "away": tracker["away_interval"]}[mode]
