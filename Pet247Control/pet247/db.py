import math
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS pets(id INTEGER PRIMARY KEY, name TEXT NOT NULL, breed TEXT, sex TEXT, born TEXT,
  weight REAL, notes TEXT DEFAULT '', created REAL);
CREATE TABLE IF NOT EXISTS trackers(id TEXT PRIMARY KEY, vendor TEXT, name TEXT, pet_id INTEGER REFERENCES pets(id) ON DELETE SET NULL,
  approved INTEGER DEFAULT 0, network TEXT, battery INTEGER, signal INTEGER, steps INTEGER, last_seen REAL,
  settings TEXT, version TEXT, data_limit_mb REAL DEFAULT 30, saver INTEGER DEFAULT 0,
  home_interval INTEGER DEFAULT 3600, away_interval INTEGER DEFAULT 60, mode TEXT);
CREATE TABLE IF NOT EXISTS fixes(id INTEGER PRIMARY KEY, tracker TEXT, pet_id INTEGER, ts REAL, lat REAL, lon REAL, source TEXT,
  accuracy REAL, speed REAL, battery INTEGER, place TEXT, UNIQUE(tracker, ts, source));
CREATE INDEX IF NOT EXISTS fixes_pet ON fixes(pet_id, ts);
CREATE TABLE IF NOT EXISTS steps(pet_id INTEGER, day TEXT, steps INTEGER, PRIMARY KEY(pet_id, day));
CREATE TABLE IF NOT EXISTS traffic(tracker TEXT, day TEXT, up INTEGER DEFAULT 0, down INTEGER DEFAULT 0, messages INTEGER DEFAULT 0,
  PRIMARY KEY(tracker, day));
CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY, ts REAL, level TEXT, kind TEXT, pet_id INTEGER, tracker TEXT, text TEXT, seen INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY, ts REAL, tracker TEXT, direction TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS tags(address TEXT PRIMARY KEY, name TEXT, pet_id INTEGER REFERENCES pets(id) ON DELETE CASCADE, last_seen REAL,
  rssi INTEGER, battery INTEGER);
CREATE TABLE IF NOT EXISTS proof(tracker TEXT, command TEXT, sent REAL, answered REAL, PRIMARY KEY(tracker, command));
CREATE TABLE IF NOT EXISTS presence(address TEXT, minute INTEGER, rssi INTEGER, PRIMARY KEY(address, minute));
CREATE TABLE IF NOT EXISTS zones(id INTEGER PRIMARY KEY, name TEXT, lat REAL, lon REAL, radius REAL, home INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS zone_state(tracker TEXT, zone_id INTEGER, inside INTEGER, PRIMARY KEY(tracker, zone_id));
CREATE TABLE IF NOT EXISTS wifi_places(mac TEXT PRIMARY KEY, zone_id INTEGER REFERENCES zones(id) ON DELETE CASCADE, name TEXT);
CREATE TABLE IF NOT EXISTS last_wifi(tracker TEXT PRIMARY KEY, ts REAL, seen TEXT);
CREATE TABLE IF NOT EXISTS health(id INTEGER PRIMARY KEY, pet_id INTEGER REFERENCES pets(id) ON DELETE CASCADE, day TEXT, kind TEXT, value REAL, note TEXT, due TEXT);
CREATE TABLE IF NOT EXISTS photos(pet_id INTEGER PRIMARY KEY REFERENCES pets(id) ON DELETE CASCADE, ts REAL, jpg BLOB);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS repairs(id INTEGER PRIMARY KEY, tracker TEXT, ts REAL, what TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS walks(id INTEGER PRIMARY KEY, start REAL, end REAL, walker TEXT);
CREATE TABLE IF NOT EXISTS walk_dogs(walk_id INTEGER REFERENCES walks(id) ON DELETE CASCADE, pet_id INTEGER REFERENCES pets(id) ON DELETE CASCADE,
  pee INTEGER DEFAULT 0, poo INTEGER DEFAULT 0, water INTEGER DEFAULT 0, fed INTEGER DEFAULT 0, note TEXT DEFAULT '', price REAL, PRIMARY KEY(walk_id, pet_id));
"""
# Added after the first version; older databases get these on start.
NEW_COLUMNS = (("pets", "neutered", "INTEGER"), ("pets", "food_kcal", "REAL"), ("pets", "goal", "TEXT"), ("pets", "lost", "REAL"),
               ("health", "repeat_days", "INTEGER"), ("pets", "kind", "TEXT DEFAULT 'own'"), ("pets", "chip", "TEXT"),
               ("pets", "owner", "TEXT"), ("pets", "owner_phone", "TEXT"), ("pets", "rate", "REAL"), ("pets", "kennel", "TEXT"),
               ("pets", "intake", "TEXT"), ("pets", "adoption", "TEXT"), ("pets", "story", "TEXT"),
               ("tags", "battery_ts", "REAL"), ("tags", "checked", "REAL"), ("tags", "can_ring", "INTEGER"), ("tags", "about", "TEXT"), ("tags", "tries", "INTEGER DEFAULT 0"),
               ("trackers", "sim", "TEXT"), ("trackers", "model", "TEXT"), ("trackers", "condition", "TEXT"))


def metres(a, b, c, d):
    r = math.radians
    h = math.sin(r(c - a) / 2) ** 2 + math.cos(r(a)) * math.cos(r(c)) * math.sin(r(d - b) / 2) ** 2
    return 12742000 * math.asin(math.sqrt(min(1, h)))


def today(ts=None):
    return datetime.fromtimestamp(ts if ts else time.time()).strftime("%Y-%m-%d")


class DB:
    def __init__(self, path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.c = sqlite3.connect(path, isolation_level=None)
        self.c.row_factory = sqlite3.Row
        self.c.execute("PRAGMA journal_mode=WAL")
        self.c.execute("PRAGMA synchronous=NORMAL")
        self.c.execute("PRAGMA foreign_keys=ON")
        self.c.executescript(SCHEMA)
        for table, col, kind in NEW_COLUMNS:
            if col not in [r["name"] for r in self.all(f"PRAGMA table_info({table})")]:
                self.c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {kind}")

    def all(self, q, *a):
        return [dict(r) for r in self.c.execute(q, a)]

    def one(self, q, *a):
        r = self.c.execute(q, a).fetchone()
        return dict(r) if r else None

    def run(self, q, *a):
        return self.c.execute(q, a)

    def tidy(self):
        """Keep the file small: raw logs 30 days, positions and Bluetooth history one year."""
        now = time.time()
        self.run("DELETE FROM log WHERE ts<?", now - 30 * 86400)
        self.run("DELETE FROM fixes WHERE ts<?", now - 365 * 86400)
        self.run("DELETE FROM presence WHERE minute<?", int(now / 60) - 365 * 1440)

    def backup(self, folder, keep=7):
        """One copy a day, newest week kept."""
        folder.mkdir(parents=True, exist_ok=True)
        f = folder / f"pet247-{today()}.db"
        if not f.exists():
            self.c.execute("VACUUM INTO ?", (str(f),))
        for old in sorted(folder.glob("pet247-????-??-??.db"))[:-keep]:
            old.unlink()

    def alert(self, kind, text, level="info", pet_id=None, tracker=None, quiet=0):
        """quiet: skip if the same kind fired for this tracker/pet within that many seconds."""
        if quiet and self.one("SELECT 1 FROM alerts WHERE kind=? AND pet_id IS ? AND tracker IS ? AND ts>?",
                              kind, pet_id, tracker, time.time() - quiet):
            return False
        self.run("INSERT INTO alerts(ts,level,kind,pet_id,tracker,text) VALUES(?,?,?,?,?,?)",
                 time.time(), level, kind, pet_id, tracker, text)
        return True

    def add_log(self, tracker, direction, text):
        self.run("INSERT INTO log(ts,tracker,direction,text) VALUES(?,?,?,?)", time.time(), tracker, direction, text[:600])

    def add_traffic(self, tracker, up=0, down=0, messages=0):
        self.run("""INSERT INTO traffic VALUES(?,?,?,?,?) ON CONFLICT(tracker,day) DO UPDATE SET
          up=up+excluded.up, down=down+excluded.down, messages=messages+excluded.messages""",
                 tracker, today(), up, down, messages)

    def month_bytes(self, tracker):
        return self.one("SELECT COALESCE(SUM(up+down),0) b FROM traffic WHERE tracker=? AND day>=?",
                        tracker, today()[:8] + "01")["b"]

    def add_steps(self, tracker, pet_id, counter, ts):
        """The tracker sends a running counter that restarts; store the difference per day."""
        old = self.one("SELECT steps FROM trackers WHERE id=?", tracker)["steps"]
        self.run("UPDATE trackers SET steps=? WHERE id=?", counter, tracker)
        if old is None or pet_id is None:
            return
        delta = counter - old if counter >= old else counter
        if 0 < delta < 50000:
            self.run("INSERT INTO steps VALUES(?,?,?) ON CONFLICT DO UPDATE SET steps=steps+excluded.steps",
                     pet_id, today(ts), delta)

    def activity(self, pet_id, days=14):
        got = {r["day"]: r["steps"] for r in self.all("SELECT day,steps FROM steps WHERE pet_id=?", pet_id)}
        d0 = datetime.now()
        rows = [(d0 - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days - 1, -1, -1)]
        out = [{"day": d, "steps": got.get(d)} for d in rows]
        past = sorted(v["steps"] for v in out[:-1] if v["steps"])
        usual = past[len(past) // 2] if len(past) >= 5 else None     # needs 5 days before it means anything
        y = out[-2]["steps"]
        note = None
        if usual and y is not None and y < usual * 0.6:
            note = f"Yesterday was {round(100 - 100 * y / usual)}% below the usual {usual} steps. If it continues or your dog seems unwell, ask a vet."
        return {"days": out, "usual": usual, "note": note}


