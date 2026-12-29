"""Builds data/breeds.json: online breed list (dogapi.dog) + your own CSVs.

Run again at any time to refresh:  .venv\\Scripts\\python tools\\build_breeds.py
Every breed keeps the links to the sources its figures came from. Where your CSV
and the online figure for weight disagree, the breed is flagged, not averaged.
"""
import csv, json, re, sys, unicodedata, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC, OUT, IMG = ROOT/"tools/source_csv", ROOT/"data/breeds.json", ROOT/"data/breed_images"
API = "https://dogapi.dog/api/v2/breeds?page%5Bnumber%5D={}&page%5Bsize%5D=100"

def get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "breed-list-builder/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def slug(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")

ALIAS = {"german-shepherd-dog": "german-shepherd", "english-bulldog": "bulldog", "doberman-pinscher": "dobermann",
         "doberman": "dobermann"}
def key(s):
    k = slug(s); k = ALIAS.get(k, k)
    return re.sub(r"-dog$", "", k)

def load_online():
    rows, page = [], 1
    while page:
        d = json.loads(get(API.format(page)))
        rows += d["data"]; page = d["meta"]["pagination"].get("next")
    return rows

def image(job):
    url, path = job
    if path.exists(): return True
    try:
        path.write_bytes(get(url)); return True
    except Exception as e:
        print("  no image", path.name, e); return False

def main():
    around = {key(r["Name"]): r for r in csv.DictReader(open(SRC/"around_the_world.csv", encoding="utf-8-sig"))}
    health = {key(r["Breed"]): r for r in csv.DictReader(open(SRC/"dog_breeds.csv", encoding="utf-8-sig"))}
    mine = {key(b["name"]): b for b in json.load(open(SRC/"pet247_breeds.json", encoding="utf-8"))["breeds"]}
    out, jobs, conflicts = [], [], 0
    for row in load_online():
        a = row["attributes"]; names = [a["name"], *(a.get("other_names") or [])]
        def find(d): return next((d[key(n)] for n in names if key(n) in d), None)
        b = {k: a.get(k) for k in ("name", "description", "life", "male_weight", "female_weight", "male_height",
             "female_height", "hypoallergenic", "origin", "coat", "traits", "other_names", "recognized_by", "sources")}
        b["id"] = slug(a["name"]); b["notes"] = []
        w, h, m = find(around), find(health), find(mine)
        if h: b["health_problems"] = [x.strip().capitalize() for x in h["Common Health Problems"].split(",") if x.strip()]
        if m: b["tracking"] = m.get("tracking_profile")
        if w:
            b["unique_feature"] = w["Unique Feature"]
            lows = [b[f"{s}_weight"]["min"] for s in ("male", "female") if (b[f"{s}_weight"] or {}).get("min")]
            highs = [b[f"{s}_weight"]["max"] for s in ("male", "female") if (b[f"{s}_weight"] or {}).get("max")]
            kg = [float(n) for n in re.findall(r"[\d.]+", w["Average Weight (kg)"])]
            if lows and highs and kg:
                avg = sum(kg)/len(kg)
                if not min(lows)*.8 <= avg <= max(highs)*1.2:
                    conflicts += 1
                    b["notes"].append(f"Sources disagree on weight: online breed standards say {min(lows)}-{max(highs)} kg, "
                                      f"your CSV says about {avg:g} kg. Go by the breed standard.")
        im = (a.get("images") or [None])[0]
        if im:
            b["image_credit"] = im.get("attribution")
            for size in ("thumb", "medium"):
                jobs.append((im[size], IMG/f"{b['id']}_{size}.jpg"))
        out.append(b)
    IMG.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(8) as ex: ok = sum(ex.map(image, jobs))
    for b in out: b["image"] = (IMG/f"{b['id']}_thumb.jpg").exists()
    out.sort(key=lambda b: b["name"])
    assert len({b["id"] for b in out}) == len(out), "duplicate breed ids"
    OUT.write_text(json.dumps({"built": date.today().isoformat(), "source": "https://dogapi.dog", "breeds": out},
                              ensure_ascii=False), encoding="utf-8")
    print(f"{len(out)} breeds, {ok}/{len(jobs)} images, {sum('health_problems' in b for b in out)} with health notes "
          f"from your CSV, {conflicts} weight conflicts flagged")
    for f in ("life","male_weight","female_weight","traits","sources"):
        print("  missing", f, sum(not b[f] for b in out))
if __name__ == "__main__": main()
