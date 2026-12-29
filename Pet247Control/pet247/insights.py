"""Joins everything Pet247 knows about a dog. Each fact feeds the others:

positions -> walks -> compared with the breed's exercise need, and "look here first" places if the dog is lost
steps + symptoms -> activity warnings        weight history + breed + age -> weight advice and food amount
battery + data history -> forecasts          due dates -> reminders

It only reports what the data shows. With too little data it says nothing.
Food: RER = 70 x kg^0.75 times a life-stage factor (Merck Veterinary Manual, AAHA 2021 nutrition guidelines).
Senior = last quarter of the expected life span, check-ups every 6 months (AAHA life stage guidelines 2019).
"""
import calendar
import time
from datetime import date, datetime, timedelta

from .db import metres, today

GAP = 20 * 60           # a longer silence ends an outing
FOOD = {"loss": 1.0, "slim": 1.4, "neutered": 1.6, "intact": 1.8, "young": 2.0, "puppy": 3.0}
RANK = {"critical": 0, "warning": 1, "info": 2}


def months(born):
    return (date.today() - date.fromisoformat(born)).days / 30.44 if born else None


def outside(zones, f):
    margin = min(max(f["accuracy"] or 0, 10), 100)
    return f["source"] == "gps" and all(metres(f["lat"], f["lon"], z["lat"], z["lon"]) > z["radius"] + margin for z in zones)


def route_km(fixes):
    """Length of a route, ignoring moves smaller than the GPS error."""
    dist, last = 0, fixes[0]
    for f in fixes[1:]:
        hop = metres(last["lat"], last["lon"], f["lat"], f["lon"])
        if hop >= max(15, f["accuracy"] or 0):
            dist, last = dist + hop, f
    return round(dist / 1000, 2)


def trips(zones, fixes):
    """Outings beyond every safe place. Without a safe place 'out' has no meaning, so there are none."""
    runs, run = [], []
    for f in fixes if zones else []:
        out = outside(zones, f)
        if run and (not out or f["ts"] - run[-1]["ts"] > GAP):
            runs.append(run)
            run = []
        if out:
            run.append(f)
    if run:
        runs.append(run)
    done = []
    for r in runs:
        dist, fastest, last = 0, 0, r[0]
        for f in r[1:]:
            hop = metres(last["lat"], last["lon"], f["lat"], f["lon"])
            if hop >= max(15, f["accuracy"] or 0):      # smaller moves are GPS wobble
                dist += hop
                if f["ts"] - last["ts"] >= 20:
                    fastest = max(fastest, hop / (f["ts"] - last["ts"]) * 3.6)
                last = f
        secs = r[-1]["ts"] - r[0]["ts"]
        if secs < 300 or dist < 200:
            continue
        kmh = dist / secs * 3.6
        done.append({"start": r[0]["ts"], "minutes": round(secs / 60), "km": round(dist / 1000, 2),
                     "kind": "drive" if fastest > 40 or kmh > 14 else "visit" if kmh < 1 else "walk"})
    return done


def haunts(zones, fixes):
    """Spots away from home the dog was at on at least two different days, most visited first."""
    cells = {}
    for f in fixes:
        if outside(zones, f):
            c = cells.setdefault((round(f["lat"], 3), round(f["lon"], 3)), [set(), 0, 0, 0])
            c[0].add(today(f["ts"]))
            c[1] += f["lat"]; c[2] += f["lon"]; c[3] += 1
    out = []
    for days, la, lo, n in sorted(cells.values(), key=lambda c: (-len(c[0]), -c[3])):
        p = {"lat": la / n, "lon": lo / n, "days": len(days)}
        if len(days) > 1 and all(metres(p["lat"], p["lon"], o["lat"], o["lon"]) > 150 for o in out):
            out.append(p)
        if len(out) == 3:
            break
    return out


def battery_hours(db, tracker):
    """Hours left, from how fast it really dropped since the last charge."""
    rows = db.all("SELECT ts,battery b FROM fixes WHERE tracker=? AND battery>0 AND ts>? ORDER BY ts", tracker, time.time() - 3 * 86400)
    start = 0
    for i in range(1, len(rows)):
        if rows[i]["b"] >= rows[i - 1]["b"] + 3:
            start = i
    rows = rows[start:]
    if len(rows) < 2:
        return None
    hours, drop = (rows[-1]["ts"] - rows[0]["ts"]) / 3600, rows[0]["b"] - rows[-1]["b"]
    return round(rows[-1]["b"] / (drop / hours)) if hours >= 3 and drop >= 4 else None


def sim_forecast(db, tracker):
    """MB expected by the end of the month, or None before 3 days of data."""
    now = date.today()
    r = db.one("SELECT COUNT(*) n, SUM(up+down) b FROM traffic WHERE tracker=? AND day>=?", tracker, now.isoformat()[:8] + "01")
    if r["n"] < 3:
        return None
    left = calendar.monthrange(now.year, now.month)[1] - now.day
    return round(r["b"] / 1e6 * (1 + left / r["n"]), 1)


def food(pet, breed):
    if not pet["weight"]:
        return {"missing": "weight"}
    m = months(pet["born"])
    if m is None:
        return {"missing": "birthday"}
    grown = 18 if breed and breed["male_weight"]["max"] > 45 else 12
    if m < 4:
        why, k = "puppy under 4 months", FOOD["puppy"]
    elif m < grown:
        why, k = "still growing", FOOD["young"]
    elif pet["goal"] == "loss":
        why, k = "losing weight", FOOD["loss"]
    elif pet["goal"] == "slim":
        why, k = "gains weight easily", FOOD["slim"]
    elif pet["neutered"] is None:
        return {"missing": "neutered or not"}
    else:
        key = "neutered" if pet["neutered"] else "intact"
        why, k = f"{key} adult", FOOD[key]
    kcal = 70 * pet["weight"] ** .75 * k
    return {"kcal": round(kcal), "why": why, "grams": round(kcal / pet["food_kcal"] * 100) if pet["food_kcal"] else None,
            "treats": round(kcal * .1)}


def weight_change(rows):
    """Percent change against the weight 3 to 13 weeks before the newest one."""
    if len(rows) < 2:
        return None
    end = date.fromisoformat(rows[-1]["day"])
    old = [r for r in rows[:-1] if 21 <= (end - date.fromisoformat(r["day"])).days <= 92]
    return round((rows[-1]["value"] / old[0]["value"] - 1) * 100, 1) if old else None


def build(db, pet, breed, ble_status="on", days=30):
    now, i = time.time(), pet["id"]
    zones = db.all("SELECT * FROM zones")
    fixes = db.all("SELECT ts,lat,lon,source,accuracy FROM fixes WHERE pet_id=? AND source<>'area' AND ts>? ORDER BY ts", i, now - days * 86400)
    outings = trips(zones, fixes)
    steps = {r["day"]: r["steps"] for r in db.all("SELECT day,steps FROM steps WHERE pet_id=?", i)}
    near = {r["d"]: r["n"] for r in db.all("""SELECT date(minute*60,'unixepoch','localtime') d, COUNT(DISTINCT minute) n FROM presence
        WHERE minute>? AND address IN (SELECT address FROM tags WHERE pet_id=?) GROUP BY d""", int(now / 60) - days * 1440, i)}
    seen = {today(f["ts"]) for f in fixes}
    rows = []
    for back in range(days - 1, -1, -1):
        d = (datetime.now() - timedelta(days=back)).strftime("%Y-%m-%d")
        w = [t for t in outings if t["kind"] == "walk" and today(t["start"]) == d]
        known = d in seen and bool(zones)
        rows.append({"day": d, "steps": steps.get(d), "walk": sum(t["minutes"] for t in w) if known else None,
                     "km": round(sum(t["km"] for t in w), 2) if known else None,
                     "bluetooth": round(near[d] / 60, 1) if d in near else None})

    def week(key, a, b):
        v = [r[key] for r in rows[a:b] if r[key] is not None]
        return round(sum(v) / len(v), 1) if len(v) >= 4 else None
    weeks = {k: {"now": week(k, -8, -1), "before": week(k, -15, -8)} for k in ("steps", "walk", "km", "bluetooth")}
    weights = db.all("SELECT day,value FROM health WHERE pet_id=? AND kind='weight' AND value IS NOT NULL ORDER BY day,id", i)
    trackers = [dict(t, hours=battery_hours(db, t["id"]), forecast=sim_forecast(db, t["id"]))
                for t in db.all("SELECT id,name,battery,last_seen,data_limit_mb FROM trackers WHERE pet_id=? AND approved=1", i)]
    out = {"days": rows, "weeks": weeks, "trips": outings[::-1][:30], "haunts": haunts(zones, fixes), "weights": weights,
           "change": weight_change(weights), "food": food(pet, breed), "trackers": trackers,
           "sources": {s: sum(f["source"] == s for f in fixes if f["ts"] > now - 7 * 86400) for s in ("wifi", "gps")}}
    out["advice"] = advise(db, pet, breed, out, zones, ble_status)
    return out


def advise(db, pet, breed, x, zones, ble_status):
    now, i, name, out = time.time(), pet["id"], pet["name"], []

    def say(key, level, text, why, link=None, label=None):
        out.append({"key": key, "level": level, "text": text, "why": why, "link": link, "label": label})
    here, m = f"pet/{i}", months(pet["born"])
    if pet["lost"]:
        say("lost", "critical", f"{name} is marked as lost", "The tracker reports as fast as it safely can.", f"lost/{i}", "Open search")

    # health
    symptoms = db.all("SELECT day,note FROM health WHERE pet_id=? AND kind='symptom' AND day>=? ORDER BY day DESC", i, today(now - 7 * 86400))
    act = db.activity(i)
    if act["note"]:
        if symptoms:
            say("unwell", "critical", f"Call your vet about {name}", f"Far fewer steps yesterday, and you noted a symptom on {symptoms[0]['day']}: {symptoms[0]['note'] or 'no details'}.", f"report/{i}", "Vet report")
        else:
            say("activity", "warning", f"{name} moved much less yesterday", act["note"], here, "See steps")
    elif symptoms:
        say("symptom", "warning", f"Keep an eye on {name}", f"Symptom noted on {symptoms[0]['day']}: {symptoms[0]['note'] or 'no details'}. Steps look normal or are not known.", f"report/{i}", "Vet report")
    for d in db.all("SELECT * FROM health WHERE pet_id=? AND due IS NOT NULL AND due<=? ORDER BY due", i, today(now + 7 * 86400)):
        late = d["due"] < today()
        say(f"due:{d['id']}", "warning" if late or d["due"] == today() else "info", f"{name}: {d['note'] or d['kind']}",
            f"{'Overdue since' if late else 'Due'} {d['due']}", "care", "Open care")
    if x["change"] is not None and abs(x["change"]) >= 5 and m and m >= 18:
        say("weight", "warning", f"{name}'s weight {'went up' if x['change'] > 0 else 'went down'} {abs(x['change'])}%",
            "Within about 3 months. If you did not plan this, ask your vet.", "stats/" + str(i), "See weight")
    last = x["weights"][-1]["day"] if x["weights"] else None
    if not last or (date.today() - date.fromisoformat(last)).days > 60:
        say("weigh", "info", f"Weigh {name}", "The food amount and the weight check need a recent weight.", "care", "Add weight")
    if breed and m and m / 12 >= breed["life"]["min"] * .75:
        visit = db.one("SELECT MAX(day) d FROM health WHERE pet_id=? AND kind='vet visit'", i)["d"]
        if not visit or (date.today() - date.fromisoformat(visit)).days > 183:
            say("senior", "info", f"Book a check-up for {name}", f"{name} is a senior for a {breed['name']}. Vets advise a visit at least every 6 months, and none is recorded in that time.", "care", "Open care")
    need = ((breed or {}).get("traits") or {}).get("exercise_minutes")
    walked = x["weeks"]["walk"]["now"]
    unwell = symptoms or act["note"]         # never push exercise on a dog that may be ill or hurt
    if need and not unwell and walked is not None and m and m >= 12 and walked < need * .5:
        say("walks", "info", f"{name} could use longer walks", f"About {walked:.0f} min a day outside your safe places last week. Typical for the breed: {need} min. Garden play is not counted.", "stats/" + str(i), "See walks")

    # equipment
    for t in x["trackers"]:
        silent = now - (t["last_seen"] or 0)
        if silent > 3600:
            say("silent", "warning", f"{t['name']} is silent", "No contact for over an hour. Check its battery, SIM credit and signal." if t["last_seen"] else "It has never connected.", f"tracker/{t['id']}", "Open tracker")
        elif t["hours"] is not None and t["hours"] < 12:
            say("battery", "warning", f"Charge {t['name']} soon", f"At the current speed it runs out in about {t['hours']} hours.", f"tracker/{t['id']}", "Open tracker")
        if t["forecast"] and t["forecast"] > t["data_limit_mb"]:
            say("sim", "warning", f"{t['name']} may use up its SIM data", f"Heading for about {t['forecast']} MB of {t['data_limit_mb']:g} MB this month. Home Saver or a slower report time lowers it.", f"tracker/{t['id']}", "Lower it")
    if not db.one("SELECT 1 FROM tags WHERE pet_id=?", i):
        say("tag", "info", f"Give {name} a Bluetooth tag", "It is the cheapest way to know your dog is home, and it lets the tracker rest.", "bluetooth", "Add a tag")
    elif ble_status != "on":
        say("radio", "warning", "Bluetooth is off on this laptop", "Pet247 cannot hear the collar tag, so it uses more GPS and SIM data.", "bluetooth", "Fix it")
    risk = ((breed or {}).get("tracking") or {}).get("escape_risk")
    if not zones:
        say("place", "warning" if risk in ("High", "Very High") else "info", "Add your home as a safe place", (f"{breed['name']}s often escape. " if risk in ("High", "Very High") else "") + "It is needed for leaving alerts and to recognise walks.", "places", "Add it")
    return sorted(out, key=lambda a: RANK[a["level"]])


def remind(db, breeds):
    """Turns the important advice into alerts, at most once a day each."""
    for p in db.all("SELECT * FROM pets"):
        for a in build(db, p, breeds.get(p["breed"]))["advice"]:
            if a["level"] != "info" and a["key"].split(":")[0] in ("due", "activity", "unwell", "weight", "sim", "battery"):
                db.alert(a["key"], f"{a['text']}. {a['why']}", a["level"], p["id"], quiet=86400)
