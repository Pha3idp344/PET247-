# Pet247 online

The phone website (Vercel) and its database (Supabase project "Pet247", London). The laptop app stays the place where trackers and Bluetooth tags connect.

- `site/` the website, plain files. `supabase/` the database, already applied. `build.mjs` collects the website and breed photos into `dist/`.
- Test the database rules: `npm install`, then `npm test`
- Test syncing with the laptop app: `..\Pet247Control\.venv\Scripts\python tests\sync_test.py`
- Try the website privately: `node tests/server.mjs`, then open http://localhost:8300 (nothing is kept, nothing leaves the computer)
- Live at https://officialpet247.com (Vercel project `pet247-app`, also https://pet247-app.vercel.app). www redirects to it.
- Publish: `node build.mjs`, then inside `dist`: `npx vercel@latest deploy --prod`
- Emails: words and design are in `emails/make.mjs`; run `node emails/make.mjs`, then `npx supabase@latest config diff` and `config push`. Their links open the website, not Supabase.
- `site/phone.js`: Bluetooth tags paired with a phone (Chrome on Android, page open). `supabase/002_phone_tags.sql` is its database part, already applied.
- Go back to the previous website: `npx vercel@latest domains add officialpet247.com pet247-os-system-ubff --force`

- `site/wired.js` and `wired-core.js`: read a tracker by USB cable in Chrome or Edge. Nothing is uploaded.
- `site/text.js`: trackers followed by text message, with no server or laptop. `supabase/003_text_trackers.sql` is its database part. The tracker's password stays on the owner's device.

Raw trackers cannot talk to Vercel or Supabase directly: they need an open TCP port. That stays on the laptop or the small server.
The adoption and lost pages show only what the owner chose. Positions and alerts are deleted after 90 days.
