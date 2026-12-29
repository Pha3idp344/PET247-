# Third-party notices

Pet247 combines original project code, third-party open-source dependencies, public data/images and manufacturer-supplied hardware utilities. This file is a practical notice summary, not a replacement for each upstream licence.

## Open-source runtime and development dependencies

The Python controller pins:

- **aiohttp 3.14.5** — asynchronous local web server/client; Apache-2.0 upstream project.
- **bleak 3.1.0** — Bluetooth Low Energy client; MIT upstream project.
- **pyserial 3.5** — serial-port access; BSD-3-Clause upstream project.

The online project declares development/test dependencies including:

- **@supabase/supabase-js** — Supabase browser client; MIT upstream project.
- **@electric-sql/pglite** — local Postgres used by the private test/demo server; Apache-2.0 upstream project.
- **qrcode-generator** — QR generation; MIT upstream project.

Their full copyright and licence texts are available in their respective upstream packages and installed dependency directories. Dependency directories are not bundled in the clean source ZIP; `requirements.txt`, `package.json` and `package-lock.json` reproduce them.

## Fonts

Local font files are included so the laptop and online interfaces do not depend on a third-party font request:

- **Figtree**, with its SIL Open Font License 1.1 text in `Pet247Control/web/fonts/Figtree-OFL.txt` and `Pet247Online/site/fonts/Figtree-OFL.txt`.
- **Plus Jakarta Sans**, with its SIL Open Font License 1.1 text in `Pet247Control/web/fonts/PlusJakartaSans-OFL.txt` and `Pet247Online/site/fonts/PlusJakartaSans-OFL.txt`.

The OFL license files must remain with redistributed font files.

## Breed data and images

The existing project contains 283 dog breed records and local thumbnail/medium photo sets.

- Breed data source: **dogapi.dog**. The existing project notes that its site describes the code as MIT licensed. Confirm the current terms for the underlying data before commercial redistribution.
- Breed photographs: **Wikimedia Commons** contributors. Individual images retain their own licences and attribution requirements. Some are CC BY-SA. The breed pages/data include source/credit links. Including an image does not relicense it under Pet247's code licence.
- Map display/tiles: **OpenStreetMap** contributors. OpenStreetMap data is under ODbL; the public tile service is intended for light use and has its own usage policy. Production heavy use needs an appropriate tile provider or self-hosting.

## Supplied Windows drivers and manufacturer utility

The following were supplied by the user and are preserved in the package:

- UNISOC/Spreadtrum 4G USB serial INF driver files under `Pet247Control/drivers/unisoc-4g/`.
- `DriversForWin10` installers, INF/CAT/SYS files and supporting DLLs under `Pet247Control/device_tools/DriversForWin10/`.
- 三基同创配置工具 v6.9 test build dated 2023-03-23, its executable, English translation, Qt libraries and serial support under `Pet247Control/device_tools/TrackerConfig/`.

These binaries and driver files remain subject to their original owners' copyright, licence and distribution terms. Their inclusion does not assign those rights to Pet247 or grant a new licence. Qt components retain their respective Qt/LGPL or other applicable upstream terms and notices. Review redistribution permission before selling or publicly redistributing a package containing these manufacturer binaries.

Pet247's batch/Python launchers only locate or start the supplied files. They do not claim authorship of the manufacturer utility, Windows driver, Qt runtime or device firmware. No firmware image is included or flashed by Pet247.

## Online services

Supabase, beaconDB, OpenStreetMap tile infrastructure, python.org, Node.js and browser Bluetooth/Serial implementations are external services or projects with their own terms and availability. Public anonymous/publishable Supabase configuration is not a service-role credential; row-level security remains essential.

## Trademarks

Pet247, Windows, Microsoft Edge, Chrome, Android, Bluetooth, UNISOC, Spreadtrum, Qt, Supabase, Wikimedia and other names belong to their respective owners. Their mention identifies compatibility or provenance and does not imply endorsement.
