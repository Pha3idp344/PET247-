<p align="center"><img src="docs/images/banner.png" alt="Pet247 logo" width="100%"></p>

# Pet247

Dog tracking, health and care for owners, dog walkers and shelters. Bluetooth first, WiFi second, GPS and SIM last, so it costs as little as possible to run.

**Live website: [officialpet247.com](https://officialpet247.com)**

![Pet247 on a laptop](docs/images/laptop-home.jpg)

All pictures show made-up dogs in demo mode.

## On the phone

| Today | A dog | Devices | USB cable | Care | Breeds |
|---|---|---|---|---|---|
| ![Today](docs/images/phone-home.jpg) | ![A dog on the map](docs/images/phone-dog.jpg) | ![Devices](docs/images/phone-devices.jpg) | ![USB cable](docs/images/phone-cable.jpg) | ![Care](docs/images/phone-care.jpg) | ![Breeds](docs/images/phone-breeds.jpg) |

## On the laptop

| | |
|---|---|
| **A dog's profile**<br>![Profile](docs/images/laptop-dog.jpg) | **Steps, walks and weight**<br>![Stats](docs/images/laptop-stats.jpg) |
| **Repair a tracker**<br>![Repair](docs/images/laptop-repair.jpg) | **283 breeds**<br>![Breeds](docs/images/laptop-breeds.jpg) |
| **Connect a device, step by step**<br>![Connect](docs/images/laptop-connect.jpg) | **Read a tracker by USB cable**<br>![USB cable](docs/images/laptop-usb.jpg) |
| **Shelter**<br>![Shelter](docs/images/laptop-shelter.jpg) | **Dog walkers**<br>![Walks](docs/images/laptop-walks.jpg) |

## What is inside

| Folder | What it is |
|---|---|
| [Pet247Control](Pet247Control) | The laptop app (Python). Talks to GPS trackers and Bluetooth tags, keeps the records, checks and repairs devices |
| [Pet247Online](Pet247Online) | The website for phones, with its database rules (Supabase) and publishing (Vercel) |
| [START HERE.txt](START%20HERE.txt) and [docs](docs) | Simple start, [complete guide](docs/COMPLETE-GUIDE.md), [how it is built](docs/ARCHITECTURE.md), [what was tested](docs/VERIFICATION.md) |
| [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) | Who made the parts we use |

## Try it on Windows

1. Install [Python 3.11 or newer](https://www.python.org/downloads/).
2. **[Download Pet247](https://github.com/Pha3idp344/PET247-/archive/refs/heads/main.zip)** and unzip it into a simple folder such as `C:\Pet247`.
3. Double-click **Try the demo**. It uses pretend dogs.
4. For the real app, double-click **Start Pet247**, then open **Connect**. It guides you through Bluetooth, USB cable, GPS tracker or phone.

A tracker on a USB cable also needs its maker's Windows driver, which is not in this public copy.

## Which way of finding a dog

| Where the dog is | What to use | SIM |
|---|---|---|
| At home | Bluetooth tag and the laptop | No |
| On a walk | Bluetooth tag and an Android phone with Chrome | No |
| Far away | GPS tracker, asked by text message | Yes |
| Far away, live | GPS tracker and a laptop or server with its own public address | Yes |

## Tested so far

- Automatic tests cover the laptop app, the website's text reader and the database rules that keep each team's data private.
- A real tracker has been read over a USB cable: battery, SIM, GPS state and settings. Its address was changed by cable from the maker's server to our own, without a SIM.
- Not proven yet with real devices: a tracker sending its position to Pet247, and a Bluetooth tag on a collar.

Run the tests: `Pet247Control\.venv\Scripts\python -m unittest discover -s tests` inside `Pet247Control`, and `npm install`, then `npm test` inside `Pet247Online`.

## Privacy

Dogs, positions, backups, keys and passwords are never stored in this repository.

## Credits

Breed facts: [dogapi.dog](https://dogapi.dog). Breed photos: Wikimedia Commons, each with its own licence, credited on the breed's page and in `breeds.json`. Maps: © OpenStreetMap contributors, shown with Leaflet.
No licence has been chosen for the Pet247 code, so all rights are reserved. Breed advice and food amounts are a starting point, not a diagnosis.
