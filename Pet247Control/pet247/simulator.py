"""Pretend trackers that speak the real protocol over a real TCP connection. Used by the demo and the tests."""
import asyncio
import math
import random
from datetime import datetime, timezone

from .protocol import Framer, encode

WIFI = "2,HomeWiFi,1c:fa:68:13:a5:b4,-55,Neighbour,1c:fa:68:13:a5:b5,-71"


class FakeTracker:
    def __init__(self, device, net, lat, lon, battery=90, interval=10):
        self.device, self.net, self.lat, self.lon = device, net, lat, lon
        self.battery, self.interval, self.steps, self.angle = battery, interval, 100, random.random() * 6
        self.got, self.gps = [], True
        self.deaf = {"FIND"} if net == "4G" else {"BON", "LSN"}     # each model leaves some commands unanswered

    def position(self, command=None, status="00000000"):
        now = datetime.now(timezone.utc)
        self.angle += .25
        self.steps += random.randint(5, 30)
        self.battery = max(1, self.battery - .02)
        la, lo = self.lat + .0012 * math.sin(self.angle), self.lon + .002 * math.cos(self.angle)
        cmd = command or ("UD_LTE" if self.net == "4G" else "UD")
        return (f"{cmd},{now:%d%m%y},{now:%H%M%S},{'A' if self.gps else 'V'},{abs(la):.6f},{'N' if la >= 0 else 'S'},{abs(lo):.7f},{'E' if lo >= 0 else 'W'},"
                f"3.10,244.2,0.0,9,{random.randint(60, 95)},{int(self.battery)},{self.steps},0,{status},1,255,234,30,18264,22511,125,{WIFI},8.5")

    async def run(self, port, host="127.0.0.1"):
        while True:
            try:
                r, w = await asyncio.open_connection(host, port)
                reader = asyncio.create_task(self.listen(r, w))
                try:
                    while not reader.done():
                        w.write(encode("3G", self.device, f"LK,{self.steps},0,{int(self.battery)}"))
                        w.write(encode("3G", self.device, self.position()))
                        await w.drain()
                        await asyncio.wait([reader], timeout=min(self.interval, 60))
                finally:
                    reader.cancel()
                    w.close()
            except OSError:
                pass
            await asyncio.sleep(3)

    async def listen(self, r, w):
        f = Framer()
        while data := await r.read(4096):
            for m in f.feed(data):
                self.got.append(m.text)
                if m.command in self.deaf:
                    continue
                if m.command == "UPLOAD":
                    self.interval = int(m.args[0])
                if m.command == "TS":
                    w.write(encode("3G", self.device, f"TS,ver:DEMO_{self.net}_V1.0;\r\nID:{self.device};\r\nupload:{self.interval}S;\r\nbat level:{int(self.battery)};\r\nzone:0.00;\r\nGPS:OK(9);\r\npw:123456;"))
                elif m.command == "VERNO":
                    w.write(encode("3G", self.device, f"VERNO,DEMO_{self.net}_V1.0"))
                elif m.command not in ("LK", "AL"):
                    w.write(encode("3G", self.device, m.command))


def seed(db):
    """Example household for the demo database only."""
    import time
    now = time.time()
    day = lambda back: time.strftime("%Y-%m-%d", time.localtime(now - back * 86400))
    for i, (name, breed, sex, born, kg, was, kcal) in enumerate((("Buddy", "golden-retriever", "male", "2021-05-02", 31, 30.6, 365), ("Luna", "border-collie", "female", "2015-09-14", 17.5, 18.9, 350)), 1):
        db.run("INSERT INTO pets(name,breed,sex,born,weight,created,neutered,food_kcal) VALUES(?,?,?,?,?,?,1,?)", name, breed, sex, born, kg, now, kcal)
        for back, w in ((84, was), (56, was * .6 + kg * .4), (28, was * .3 + kg * .7), (2, kg)):
            db.run("INSERT INTO health(pet_id,day,kind,value,note) VALUES(?,?,'weight',?,'')", i, day(back), round(w, 1))
        # two weeks of walks around the lake; Luna's are short
        for d in range(1, 15):
            start, pts = now - d * 86400, 45 if i == 1 else 18
            for k in range(pts):
                a = k / pts * 6.283
                db.run("INSERT INTO fixes(tracker,pet_id,ts,lat,lon,source,accuracy,speed,battery) VALUES(?,?,?,?,?,'gps',8,4,80)", "88000000" + ("15" if i == 1 else "22"), i,
                       start + k * 60, 51.5073 + .0055 + .0018 * math.sin(a) + random.random() * .0002, -.1657 - .009 + (.0055 if i == 1 else .0025) * math.cos(a))
    db.run("INSERT INTO health(pet_id,day,kind,note) VALUES(2,?,'symptom','Limping a little on the back left leg')", day(1))
    db.run("INSERT INTO health(pet_id,day,kind,note,due,repeat_days) VALUES(1,?,'medicine','Flea and tick tablet',?,30)", day(30), day(0))
    db.run("INSERT INTO zones(name,lat,lon,radius) VALUES('Home',51.5073,-0.1657,350)")
    for i, (dev, name) in enumerate((("8800000015", "Buddy's 4G tracker"), ("8800000022", "Luna's 2G tracker")), 1):
        db.run("INSERT INTO trackers(id,vendor,name,pet_id,approved,saver,home_interval) VALUES(?,?,?,?,1,1,900)", dev, "3G", name, i)
        for d in range(1, 14):
            t = time.localtime(time.time() - d * 86400)
            db.run("INSERT INTO steps VALUES(?,?,?)", i, time.strftime("%Y-%m-%d", t), 3200 if (i, d) == (2, 1) else random.randint(7500, 11500))
        db.run("INSERT INTO health(pet_id,day,kind,note,due) VALUES(?,?,'vaccine','Yearly booster',?)", i, time.strftime("%Y-%m-%d"), time.strftime("%Y-%m-%d", time.localtime(time.time() + 86400 * 9 * i)))
    # one shelter dog, one customer's dog and a finished walk, so every page has something to show
    db.run("INSERT INTO settings VALUES('use','own,walker,shelter')")
    db.run("UPDATE pets SET kind='client', owner='Sam Example', rate=12 WHERE id=2")
    db.run("INSERT INTO pets(name,breed,sex,born,weight,created,neutered,kind,kennel,intake,adoption,story) VALUES('Rocky','beagle','male','2022-03-01',12,?,1,'shelter','A3',?,'available','Rocky loves long sniffing walks and sleeps like a rock afterwards.')", now, day(41))
    db.run("INSERT INTO walks(id,start,end,walker) VALUES(1,?,?,'Alex')", now - 86400, now - 86400 + 45 * 60)
    db.run("INSERT INTO walk_dogs(walk_id,pet_id,poo,pee,note,price) VALUES(1,1,1,1,'Played with a Labrador.',NULL),(1,2,0,1,'Limped a little on the way back.',12)")
    return [FakeTracker("8800000015", "4G", 51.5073, -.1657, 86), FakeTracker("8800000022", "2G", 51.5080, -.1640, 24)]
