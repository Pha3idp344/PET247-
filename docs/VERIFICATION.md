# Pet247 release verification

> Update, later on 29 December 2026: merged into the main project on Windows 11. All laptop, website, database and sync tests passed there. The supplied Windows programs were compared with the maker's original archives (exact copies) and virus scanned; they were not run. The website part was published to officialpet247.com. The notes below describe the original package.

Verification date: **29 December 2026**.

This file separates software checks from physical-device compatibility. A simulated serial device is useful for testing the page logic, but it is not proof that every real tracker, cable or driver works.

## Automated controller checks

- **72 controller/system tests passed** with Python 3.12 and the pinned dependencies.
- Coverage includes the original tracking behaviour and the added fixed-path hardware tools, driver/tool catalog, non-Windows launch blocking, baud validation, API routes and PWA routes.
- `python -m pet247.checkup` completed successfully:
  - Python supported.
  - `aiohttp`, `bleak` and `pyserial` available.
  - **283 breeds** found.
  - Original INF driver, full driver pack and manufacturer configuration pack all found.
  - No setting changed and no device command sent by the check.

The test environment was Linux, so Windows-only launching was correctly reported as unavailable. The check's presence tests confirmed the files, not Windows driver compatibility.

## Automated online checks

Using Node.js 22:

- All online **database security tests passed**, including team isolation, permissions, lost/adoption visibility and laptop command handling.
- All **text tracker tests passed**.
- All **wired cable helper tests passed**, including printable-command validation, CR/LF packet splitting, long-line limits, device labels and friendly errors.
- All online source and test JavaScript files passed syntax checking.

## Production website build

`npm run build` completed using Node.js 22 and the sibling `Pet247Control` assets.

- `Pet247Online/dist/` was generated from the online source.
- **283 `*_thumb.jpg`** files and **283 `*_medium.jpg`** files were included: **566 breed photos** total.
- `index.html`, `wired.js`, `wired-core.js`, manifest, service worker and local fonts were present.
- All **21 local file references** in the built HTML resolved to real files.
- Figtree and Plus Jakarta Sans OFL notices were present in the production build.

## Clean cold-start checks

A separate verification copy of the assembled controller was started with no existing real database, using alternate ports.

- Local app started successfully.
- Home page, manifest, service worker, Bluetooth API and hardware-tools API answered.
- All three hardware packs were reported present.
- A fresh real SQLite database was created in the **verification copy only**, proving first-run creation; it was not copied into the release.
- The home page returned HTTP 200 with a restrictive content-security policy, `X-Content-Type-Options: nosniff` and `Cache-Control: no-cache`.
- No Bluetooth adapter was available in the test environment; the controller logged that limitation and continued to run.

The private online demo also cold-started with Node.js 22 and its pretend local database at `localhost:8311`. The production `dist/` was separately served and loaded at `localhost:8310`.

The demo server listens on the operating system's `localhost` address, which may resolve to IPv6 `::1`; use the documented `http://localhost:8300` URL rather than assuming an IPv4-only listener.

## Browser checks on the production build

The built `#wired` page was opened in Chromium through localhost.

- Page rendered as **USB cable** with connection, command, compatibility and safety sections.
- Web Serial capability was detected.
- No browser console errors or warnings were recorded in the checked flow.
- A simulated serial device reported USB vendor ID `1782` and product ID `4d00`.
- The page identified **UNISOC / Spreadtrum tracker**.
- Open options were 115200 baud, 8 data bits, 1 stop bit, no parity and no flow control.
- Pressing **AT attention test** sent exactly `AT\r\n`.
- The simulated reply `OK\r\n` was decoded and displayed as `OK`.
- Disconnect completed and displayed **Port closed**.
- At a **375 × 812** viewport, document and body width were both 375px: **no horizontal overflow**.

The mock replied synchronously, so its `OK` appeared before the outgoing `AT` line in the display log. The recorded write was correct. Real hardware normally answers asynchronously.

Earlier responsive checks during development also covered all main controller routes and desktop/mobile screens. The final packaged source passed the automated route tests and the final production wired-page checks above.

## Release hygiene and integrity

The release tree is checked for and deliberately excludes:

- Real or demo SQLite databases, WAL/SHM files and backups.
- `.env` files, cloud keys, private keys and credential files.
- `node_modules`, `.venv`, `.git`, `__pycache__` and `.pyc` files.
- Incomplete earlier output folders.

`release-manifest.json` inventories the payload with file sizes and SHA-256 hashes. `SHA256SUMS.txt` covers every release file except the checksum file itself. The outer ZIP is integrity-tested after creation.

## Physical and deployment boundaries

Not physically tested in this environment:

- A real Bluetooth collar tag and its battery/ring/temperature features.
- A real USB tracker and USB data cable connected to this release.
- Windows 10/11 installation of the supplied UNISOC/Spreadtrum drivers.
- Execution of the supplied manufacturer v6.9 program or original driver installers.
- Android OTG/Web Serial operation with a physical tracker.
- Every tracker model, firmware version, SIM, APN or mobile network.

The existing project records one real 4G tracker USB read on **29 December 2026**. That history does not prove compatibility with every other model. Perform a safe physical test with the exact device before relying on it.

No GitHub push, live website deployment, production Supabase migration or firmware flash was performed. The new online wired page is in this package's source and production build, but it has not been published to the live website by this work.
