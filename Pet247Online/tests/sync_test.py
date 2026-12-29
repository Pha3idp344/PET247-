"""Laptop app <-> online database, both on this computer. Run with the laptop app's Python."""
import asyncio, os, subprocess, sys, tempfile, time
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE.parent.parent / "Pet247Control"))
PORT = 8301; os.environ["PET247_CLOUD_URL"] = f"http://localhost:{PORT}"
import aiohttp
from pet247.cloud import Cloud
from pet247.db import DB, today
JPG = b"\xff\xd8\xff" + b"photo-one-" * 30; JPG2 = b"\xff\xd8\xff" + b"photo-two-" * 30
class Srv:
    def __init__(s): s.online, s.got, s.ticks = {"88": 1}, [], 0
    async def send(s, t, n, a):
        if t not in s.online: raise ConnectionError("off")
        s.got.append((t, n))
    async def ring(s, t, wait=6): await s.send(t, "find", []); return True
    async def saver_tick(s, home): s.ticks += 1
class Ble:
    status = "on"
    def home(s, i): return True if i == 1 else None
def laptop(d, name):
    f = Path(d) / name; db = DB(f / "t.db"); return db, Cloud(db, Srv(), Ble(), {}, f)
async def main():
    async with aiohttp.ClientSession() as h:
        async def post(path, body, tok=None):
            async with h.post(f"http://localhost:{PORT}{path}", json=body, headers={"authorization": "Bearer " + tok} if tok else {}) as r:
                j = await r.json(); assert r.status == 200, j; return j
        for _ in range(100):
            try: tok = (await post("/auth/v1/signup", {"email": "a@example.test", "password": "local-test-only"}))["access_token"]; break
            except aiohttp.ClientError: await asyncio.sleep(.2)
        rpc = lambda n, **a: post("/rest/v1/rpc/" + n, a, tok)
        team = await rpc("create_team", name="Home", kind="own", my_name="Ann"); state = lambda: rpc("my_state", t=team)
        async def rounds(c, key, n=12):
            async with aiohttp.ClientSession(headers={"apikey": "x"}) as c.http:
                for i in range(n):
                    if not await c.sync(key): return i + 1
            raise AssertionError("never settles")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            db, c = laptop(d, "one"); key = await rpc("new_laptop", team=team, name="L1"); now = time.time()
            # already online: Bella, and Rex with a chip number
            await rpc("save_pet", team=team, pet=None, changes={"name": "rex", "breed": "beagle", "chip": "C1", "notes": "web note"}); await rpc("save_pet", team=team, pet=None, changes={"name": "Bella", "weight": 9, "today": today()})
            db.run("INSERT INTO pets(id,name,breed,notes,created,weight) VALUES(1,'Rex','beagle','laptop note',?,12.5)", now); db.run("INSERT INTO health(pet_id,day,kind,value,note) VALUES(1,?,'weight',12.5,'')", today())
            db.run("INSERT INTO trackers(id,name,approved,pet_id,battery,last_seen) VALUES('88','T',1,1,70,?)", now); db.run("INSERT INTO zones(name,lat,lon,radius) VALUES('Home',51,0,100)"); db.run("INSERT INTO photos VALUES(1,?,?)", now, JPG)
            db.c.executemany("INSERT INTO fixes(tracker,pet_id,ts,lat,lon,source) VALUES('88',1,?,51.5,-.1,'gps')", [(now - 60 * i,) for i in range(700)]); db.run("INSERT INTO fixes(tracker,pet_id,ts,lat,lon,source) VALUES('88',1,?,51.5,-.1,'gps')", now - 60 * 86400)
            db.run("INSERT INTO steps VALUES(1,?,500)", today()); db.alert("leave", "Rex left Home", "warning", 1)
            n = await rounds(c, key); s = await state(); rex = next(p for p in s["pets"] if p["name"].lower() == "rex"); online = await post("/rest/v1/rpc/pet_detail", {"p": rex["uid"], "hours": 24}, tok)
            assert len(s["pets"]) == 2, s["pets"]; assert (rex["name"], rex["notes"], rex["chip"], rex["weight"]) == ("Rex", "laptop note", "C1", 12.5); assert db.one("SELECT COUNT(*) n FROM pets")["n"] == 2; assert db.one("SELECT chip FROM pets WHERE id=1")["chip"] == "C1"
            assert len(online["track"]) == 700, len(online["track"]); assert rex["steps"]["n"] == 500 and s["alerts"][0]["text"] == "Rex left Home" and s["trackers"][0]["online"] and s["laptops"][0]["home"] == {rex["uid"]: True} and rex["photo"]
            print(f"ok   first link matches the same dog, joins both sides, sends the last 30 days ({n} rounds)")
            assert await rounds(c, key) == 1; print("ok   nothing to do means one short round")
            # both sides edit different fields; same field: the laptop wins
            await rpc("save_pet", team=team, pet=rex["uid"], changes={"owner": "Zoe", "kennel": "web", "today": today()}); db.run("UPDATE pets SET notes='new',kennel='laptop',lost=NULL WHERE id=1"); await rounds(c, key)
            p = db.one("SELECT * FROM pets WHERE id=1"); w = next(x for x in (await state())["pets"] if x["uid"] == rex["uid"]); assert (p["owner"], p["notes"], p["kennel"]) == ("Zoe", "new", "laptop") == (w["owner"], w["notes"], w["kennel"]), (p, w); print("ok   edits on both sides are joined field by field")
            await rpc("save_health", pet=rex["uid"], entry={"kind": "medicine", "day": today(), "note": "Worms", "repeat_days": 28}); await rpc("save_health", pet=rex["uid"], entry={"kind": "weight", "day": today(), "value": 13}); await rounds(c, key)
            m = db.one("SELECT * FROM health WHERE kind='medicine'"); assert m["repeat_days"] == 28 and m["due"]; assert db.one("SELECT weight FROM pets WHERE id=1")["weight"] == 13
            db.run("DELETE FROM health WHERE id=?", m["id"]); db.run("INSERT INTO health(id,pet_id,day,kind,note) VALUES(?,2,?,'note','reused number')", m["id"], today()); await rounds(c, key)
            bella = next(x["uid"] for x in (await state())["pets"] if x["name"] == "Bella"); r = await rpc("pet_detail", p=rex["uid"], hours=1); b = await rpc("pet_detail", p=bella, hours=1); assert not [x for x in r["health"] if x["kind"] == "medicine"]; assert [x["note"] for x in b["health"] if x["kind"] == "note"] == ["reused number"]; print("ok   health records and deletions go both ways")
            import base64; await rpc("set_photo", pet=rex["uid"], jpg=base64.b64encode(JPG2).decode()); await rounds(c, key); assert db.one("SELECT jpg FROM photos WHERE pet_id=1")["jpg"] == JPG2; assert await rounds(c, key) == 1; print("ok   photos go both ways and do not bounce")
            await rpc("set_lost", pet=rex["uid"], on_=True, phone="1", info=""); await rpc("send_command", laptop=s["laptops"][0]["id"], tracker="88", name="find"); await rounds(c, key); assert db.one("SELECT lost FROM pets WHERE id=1")["lost"] and c.server.ticks == 1 and c.server.got == [("88", "find")]
            await rounds(c, key); assert c.server.got == [("88", "find")]; assert len([a for a in (await state())["alerts"] if "lost" in a["text"]]) == 1; db.run("UPDATE pets SET lost=NULL WHERE id=1"); await rounds(c, key); assert not next(x for x in (await state())["pets"] if x["uid"] == rex["uid"])["lost_code"]; print("ok   lost, found and Ring reach the laptop once")
            # a second laptop joins, then deletions
            db2, c2 = laptop(d, "two"); key2 = await rpc("new_laptop", team=team, name="L2"); await rounds(c2, key2); assert sorted(x["name"] for x in db2.all("SELECT name FROM pets")) == ["Bella", "Rex"]; assert db2.one("SELECT COUNT(*) n FROM photos")["n"] == 1
            db2.run("DELETE FROM pets WHERE name='Bella'"); db2.run("INSERT INTO pets(name,created) VALUES('Max',?)", time.time()); await rounds(c2, key2); await rounds(c, key); assert sorted(x["name"] for x in db.all("SELECT name FROM pets")) == ["Max", "Rex"]; print("ok   a second laptop gets the dogs; adding and deleting reaches the first")
            await rpc("delete_pet", pet=rex["uid"]); await rounds(c, key); assert [x["name"] for x in db.all("SELECT name FROM pets")] == ["Max"] and not db.one("SELECT 1 FROM fixes WHERE pet_id=1")
            await rpc("remove_laptop", laptop=s["laptops"][0]["id"])
            try: await rounds(c, key); raise AssertionError("still accepted")
            except Exception as e: assert "does not know this laptop" in str(e), e
            assert db.one("SELECT COUNT(*) n FROM pets")["n"] == 1; print("ok   a removed laptop is refused and keeps its own dogs")
            c.connect(key2); await asyncio.sleep(3); assert c.state == "on" and c.team == "Home", (c.state, c.text); c.stop(); db.c.close(); db2.c.close(); print("ok   linking by code works")
node = subprocess.Popen(["node", str(HERE / "server.mjs")], env={**os.environ, "PORT": str(PORT)}, stdout=subprocess.DEVNULL)
try: asyncio.run(asyncio.wait_for(main(), 80)); print("All sync tests passed")
finally: node.kill()
