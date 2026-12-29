# Pet247

Runs on your laptop. Your data stays in `data/pet247.db` on this computer.

* **Start Pet247** – the real app: http://127.0.0.1:8247
* **Try the demo** – pretend dogs and trackers, separate database: http://127.0.0.1:8248

## Install on a computer

1. Windows 10 or 11 with Python 3.11 or newer (https://www.python.org/downloads/).
2. Unzip into a simple folder such as `C:\Pet247`. Do not run it from inside the ZIP.
3. Double-click **Start Pet247**. The first start downloads three small Python parts. Pet247 opens in its own window.
4. Optional: double-click **Put Pet247 on the desktop** for an icon.

To move to another computer, or go back to an older copy: close Pet247, then put your backup file in the `data` folder with the
name `pet247.db`. Delete `pet247.db-wal` and `pet247.db-shm` if they are there. Pet247 keeps the last 7 days in `data\backups`,
and Setup has a button to save one yourself. Backups hold positions and health records, so keep them private.

## What it does

| Part | What you get |
|---|---|
| Trackers | Speaks the ReachFar protocol from the maker's document (2G, 3G, 4G). Position, battery, steps, alarms, remote commands, SIM data counter |
| Bluetooth | Hears a tag on the collar and knows the dog is home, free of charge. Names what it hears, reads battery and temperature where shared, rings tags that can ring, guides you by signal, and explains faults (Test Bluetooth) |
| Rough position | No GPS and no known WiFi: estimates the area from routers and masts through the free beaconDB service. Off until switched on under Setup |
| Device cards | For every tracker and tag: what works, what the maker only claims, and what it cannot do. Compare devices shows which one a customer needs |
| Home Saver | 1. Bluetooth tag heard: tracker rests (every 15 min). 2. Only home WiFi heard: checks every 5 min. 3. Neither: live GPS and an alert |
| WiFi places | Teach it the WiFi at home once; the dog is then placed there without GPS |
| Dogs | Profile, health record, steps, due dates, CSV export |
| Today | One list of what to do now, made from all data together: steps, symptoms, weight, breed, battery, SIM data, due dates |
| Stats | Steps, walks, distance, weight, time near the laptop, outings, battery and SIM forecasts |
| Care | Repeating reminders, food amount, symptoms, vet report to print |
| Connect | One guided page for Bluetooth tags, USB cables, GPS trackers and phones |
| Lost dog | Position every 30 seconds, favourite spots, poster to print |
| Repair | Checks each device from its real messages, live test, step-by-step guides, repair history |
| Dog walkers | Group walks, warning when a dog gets far from the others, walk reports, monthly statements |
| Shelters | Kennel list, days in care, adoption cards, import and export of dog lists |
| Breeds | 283 breeds with photos and links to the sources |

## Saving money

Estimated SIM data for one tracker (about 280 bytes per position including network overhead, plus the
5-minute "I am here" message the maker's protocol requires):

| Reporting | Per month |
|---|---|
| Every 60 seconds all day | about 14 MB |
| Resting at home, every 15 minutes | about 3 MB |

Bluetooth only works near the laptop. If the laptop sleeps while the dog is resting at home, it cannot speed the tracker up again, so keep it awake.
GPS is still what finds a lost dog, so keep a SIM in the tracker.

## Connecting a real tracker

The tracker calls your laptop over the mobile network, so it needs a public address. Choose one:

1. **Router port forwarding (free).** Forward TCP port 5247 to this laptop. With two routers in a row, do it on both.
   A free dynamic DNS name keeps the address stable. Some providers that share addresses give you your own once you add such a rule, or when you ask.
2. **Small rented server.** For shared addresses (CGNAT). On the Setup page press Copy command, paste it once in the console of an
   Ubuntu server, type the server's address and press Connect. Pet247 keeps an encrypted SSH link open and repairs it by itself.
   The server only passes messages on and stores nothing. Its key can open that one port and nothing else.

To check either way, open `http://YOUR-ADDRESS:5247` on a phone with WiFi off. The page stays empty, but Repair, This laptop, then shows
that something from outside arrived.

Allow Python through Windows Firewall when Windows asks. Then follow the **Setup** page. The laptop must be on for live
tracking; the maker's document says trackers store positions while offline and send them later.

## USB driver for the 4G tracker

Open **Connect**, then **USB cable**, then **Install 4G USB driver**. The driver is signed by Microsoft. The maker's own settings tool is not needed. Text found inside it suggests that it saves what you type to an online database, so Pet247 no longer opens it. The copy on GitHub includes neither the driver nor that tool. By hand, in PowerShell (Windows asks for permission; change `C:\Pet247` to your folder):

    Start-Process pnputil -Verb RunAs -ArgumentList '/add-driver C:\Pet247\drivers\unisoc-4g\sprdvcom.inf /install'

Then open Repair and choose **Read by cable**. It shows the battery, whether the SIM can be read, GPS, and the address the tracker connects to. Tried with a real tracker on 29 December 2026. **Change address** on the Connect page stops the tracker sending to its maker, without a SIM.

## Where the advice comes from

Food: 70 x kg^0.75 times a life-stage factor (Merck Veterinary Manual; AAHA 2021 nutrition guidelines). Senior check-ups: AAHA 2019
life stage guidelines. It is a starting point and not a diagnosis. A walk is any outing beyond your safe places that is not too fast for a dog.

## Safety

* The app page only answers this laptop. Only the tracker port is reachable from outside.
* Unknown trackers are ignored until you approve them.
* The maker's protocol has **no encryption and no password** on the internet link. Someone who knows a tracker's ID
  could send false positions, and the mobile/internet path can be read. Do not sell this as "secure" or "military-grade".
* Change the tracker's factory SMS password (123456) on its page, under Protection, and block calls from strangers there.
* Not connected yet? Repair, then "Read its text reply", explains what the tracker answered and what to do next.
* Not included on purpose: silent microphone listening, calls and SMS from the SIM, and remote firmware upgrade.

## For developers

    .venv\Scripts\python -m unittest discover -s tests
    .venv\Scripts\python tools\build_breeds.py      (refresh breed data)

`protocol.py` message format, `tracker_server.py` tracker connections, `ble.py` Bluetooth, `beacon.py` what a broadcast means, `devices.py` abilities and limits, `reply.py` reads a tracker's text or cable answer, `masts.py` rough position, `usb.py` cable,
`finder.py` Bluetooth/WiFi/GPS order, `insights.py` joins all data into advice, `doctor.py` device checks,
`api.py` and `work.py` web API, `db.py` storage, `web/` the screens.

Breed data: dogapi.dog (its site says the code is MIT licensed; confirm terms for the data before selling). Photos: Wikimedia Commons, each with its own
licence, credited on the breed page. Some are CC BY-SA. Maps: OpenStreetMap, whose public tile server is meant for light use.

## Pet247 online (optional)

Shows your dogs on your phone and lets a team work together. On https://officialpet247.com open Team, press Link a laptop and copy the code. In this app open Setup,
find Pet247 online and paste it. From then on dogs and health records are copied both ways; safe places, positions, steps and alerts go to the website.
Without a code nothing is sent. Disconnect on the same page stops it. The code is kept in `data/cloud_key` and is never part of a backup.
