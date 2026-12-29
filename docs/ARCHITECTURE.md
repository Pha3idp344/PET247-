# Pet247 architecture

## System shape

```text
Bluetooth collar tag ──BLE──┐
                            │
USB/serial tracker ──COM────┤
                            ▼
ReachFar GPS/SIM tracker ──TCP──> Pet247 laptop controller
                                   ├─ aiohttp localhost UI/API
                                   ├─ SQLite local records/backups
                                   ├─ Bluetooth + WiFi + GPS Home Saver
                                   ├─ USB serial reader/diagnostics
                                   ├─ fixed-path hardware-tool launchers
                                   └─ optional owner-linked online sync
                                                │
                                                ▼
                                      Supabase + online static app
                                      ├─ phone/team views
                                      ├─ text tracker helper
                                      ├─ Web Bluetooth phone tags
                                      └─ local Web Serial diagnostics
```

A static website does not receive a raw tracker's TCP connection directly. The laptop controller (or a separately deployed relay) remains that protocol endpoint.

## Laptop controller

`Pet247Control/pet247/` contains the existing implementation:

- `main.py`: process startup, tracker listener, local web listener and background jobs.
- `api.py` / `work.py`: localhost web API, CSRF/origin protections and page data.
- `tracker_server.py` / `protocol.py`: ReachFar tracker ingestion and commands.
- `ble.py` / `beacon.py`: BLE scanning and interpretation of broadcasts.
- `usb.py` / `reply.py`: serial reading and explanation of device replies.
- `finder.py`: Bluetooth → WiFi → GPS/SIM presence order.
- `devices.py` / `doctor.py`: device capabilities and repair checks.
- `insights.py`: joined care and tracking advice.
- `db.py`: SQLite persistence and backups.
- `hardware_tools.py`: fixed-path, allow-listed driver/tool catalog and launch actions.
- `checkup.py`: read-only installation and hardware-pack report.

`Pet247Control/web/` is the local browser UI. `connect.js` adds the guided connection workflow without replacing the advanced screens. The manifest, icons and service worker provide an installable shell; the Python controller must still run.

### Hardware-tool boundary

Only three logical actions are allowed: the Pet247 INF driver installer, the manufacturer configuration program and the original driver-pack installer. Paths are fixed inside the package. Browser-supplied paths or arbitrary commands are not executed. Launching is blocked on non-Windows systems.

Opening the manufacturer tool through Pet247 closes Pet247's USB port first. The supplied executables are external manufacturer software, not newly written Pet247 firmware tools.

## Online application

`Pet247Online/site/` contains the static application:

- `phone.js`: compatible Web Bluetooth phone-tag flow.
- `text.js`: SMS/text tracker workflow.
- `wired-core.js`: pure command validation, packet splitting, device labels and friendly errors.
- `wired.js`: Web Serial port request, read loop, explicit writes, disconnect and log export.
- `start.js`: routing and guest access, including local wired diagnostics.
- `sw.js` / `manifest.webmanifest`: installable static shell with fresh HTML/API behaviour.
- `config.js`: public website/Supabase publishable configuration only.

The Web Serial page never uploads its serial log. Leaving `#wired` closes the port. Advanced commands are limited to 1–200 printable ASCII characters and are CRLF-terminated on an explicit button press.

`Pet247Online/supabase/` is the database schema/security source. Publishing static files and migrating a production database are separate operations.

## Build and test

Controller: Python 3.11+, dependencies pinned in `requirements.txt`, standard `unittest` discovery.

Online: Node.js 22+, `npm ci`, `npm test`, `npm run build`. The build copies `site/` into `dist/` and adds every `*_thumb.jpg` and `*_medium.jpg` from the sibling controller's breed image set.

The local online demo (`tests/server.mjs`) uses PGlite and test authentication. It is deliberately separate from production Supabase.

## Data and secret boundaries

The clean release contains source, public client configuration and assets, but no runtime database, backup, `.env`, cloud key, private key, dependency directory or Python cache. Runtime files are created only after the owner starts/configures the system.

See `VERIFICATION.md` for automated, cold-start, browser and physical-device boundaries.
