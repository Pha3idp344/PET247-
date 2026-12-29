# Pet247 complete user guide

This guide uses plain English. Read the short `START HERE.txt` first if you only want to open the app.

## 1. What Pet247 is

Pet247 has two main parts:

1. **The laptop controller** connects to supported GPS trackers, Bluetooth tags and serial devices. It stores the main records locally and provides tracking, health, care, walking, shelter, breed and repair tools.
2. **The online system** provides phone access, optional team sharing, text-message trackers, compatible phone Bluetooth tags and local browser cable diagnostics.

The laptop is still required for raw GPS tracker TCP connections. A normal static website cannot directly accept those tracker connections. Optional sync copies selected data between a linked laptop and the online system.

## 2. Install the laptop app

### Requirements

- Windows 10 or 11 for the supplied driver and manufacturer program.
- Python 3.11 or newer from <https://www.python.org/downloads/>.
- Internet on the first start to install `aiohttp`, `bleak` and `pyserial`.
- A modern browser. Microsoft Edge is used as an app window when available.

### Steps

1. Extract the whole ZIP. Do not run files from the ZIP preview.
2. Use a simple writable folder such as `C:\Pet247`.
3. Double-click `Start Pet247.bat` in the package root.
4. Wait for the first dependency installation. Later starts are much faster.
5. Pet247 opens at `http://127.0.0.1:8247`.
6. Keep the controller window open while using tracking.
7. Optionally run `Pet247Control\Put Pet247 on the desktop.bat` for a shortcut.

The local app stores real data in `Pet247Control\data\pet247.db`. That file is created after starting the real app and is intentionally absent from the release ZIP.

### Demo mode

Double-click `Try the demo.bat`. It opens on port `8248`, uses pretend dogs and trackers, and keeps its database separate from real records. Closing and restarting the demo resets its temporary demo database.

## 3. Your first device: the guided Connect screen

Open **Connect** in the laptop app. The flow is:

1. **Choose a connection:** Bluetooth, USB cable, GPS tracker or phone/tablet.
2. **Connect:** scan, open a COM port, approve a tracker or follow the phone instructions.
3. **Assign the device to a dog.** A device should not be an unnamed box in a list.
4. **Test it.** Check signal, battery, position or device replies before relying on it.

The selected connection method is remembered on that browser. Advanced Bluetooth, Trackers, Setup and Repair pages remain available.

## 4. Bluetooth: the normal everyday choice

Bluetooth is the first choice for a compatible low-energy collar tag near the laptop. It can tell Pet247 that the dog is near without using tracker mobile data.

### Laptop Bluetooth steps

1. Charge and wake the tag according to its own manual.
2. Keep it near the laptop.
3. Open **Connect → Bluetooth** and scan.
4. Select a suitable tag, read what it shares, then choose **Use as tag**.
5. Assign it to the correct dog.
6. Walk a short distance and watch signal strength. Test ringing only if the tag supports it.

Pet247 can show names, signal and shared battery/temperature information where the tag provides them. Not every tag supports every feature. A Bluetooth signal is not a precise GPS coordinate.

### Phone Bluetooth

Use current Chrome on Android where Web Bluetooth is supported. Keep the page open while using phone-tag presence. Browser, Android version, tag firmware and permission rules can change behaviour. iPhone/iPad browser support is not assumed.

### If Bluetooth fails

- Charge the tag and move it closer.
- Turn laptop Bluetooth off and on.
- Check that another app is not already connected to the tag.
- Remove old pairings only when the tag manual says to.
- Use **Bluetooth → Test Bluetooth** and **Repair** for an explanation.
- Do not assume that a device visible in a scan supports ringing or battery reads.

## 5. Home Saver and GPS/SIM fallback

Home Saver uses this order:

1. **Bluetooth tag heard:** the dog is treated as near home and the tracker can rest, normally checking every 15 minutes.
2. **Only known home WiFi heard:** Pet247 checks more often, normally every 5 minutes.
3. **Neither Bluetooth nor known WiFi:** live GPS/SIM tracking and alerts are used.

Teach the home WiFi once under WiFi places/Setup. Keep the laptop on for live laptop-based tracking. The tracker maker's protocol can store positions while offline and send them later, depending on the device.

GPS trackers need their own working SIM, mobile plan, APN and server settings. A Bluetooth tag does not replace GPS when the dog is far away.

For a 2G tracker, open **Setup**, then **Save battery and data**, and send those texts. 2G SIM data is slow and often charged by the megabyte, so reporting every 10 minutes and sending alarms over the internet saves money and battery. In the UK, EE and O2 begin switching 2G off in 2029; check your network still has 2G.

## 6. USB cable on a Windows laptop

Some trackers must be configured or diagnosed by wire. Use this path when the device manual says it supports USB serial configuration.

### A. Check the cable and driver

1. Use a known USB **data** cable. A charge-only cable cannot carry serial data.
2. Connect the tracker directly to the laptop; avoid an unpowered hub during diagnosis.
3. Open Windows Device Manager and look for a COM port or an unknown USB device.
4. If no working COM port appears, run `Install 4G USB driver.bat` and accept the UAC prompt.
5. The installer uses Windows `pnputil` with `drivers\unisoc-4g\sprdvcom.inf`.
6. Unplug the device, wait ten seconds and reconnect it.

The complete original `DriversForWin10` pack remains under `device_tools`. Its setup executables can be used manually when appropriate for the exact Windows architecture and device. Pet247 does not silently run every executable in that pack.

### B. Read through Pet247

1. Open **Connect → USB cable**.
2. Refresh the serial port list and select the tracker's COM port.
3. Start at **115200 baud**. Use 38400 or 9600 only when appropriate for the model.
4. Choose **Read by cable**.
5. Inspect battery, SIM, GPS, server address and raw replies where supported.

Only standard baud rates are accepted. A blank reply can mean the wrong port, wrong baud, a charge-only cable, an unsupported model or another program holding the port.

### C. Change where the tracker sends its positions

A new tracker often sends every position to its maker, for example to a server in China. This needs no SIM:

1. Open **Connect → USB cable** and press **Change address**. On the website: **Devices → USB cable**, choose **SPRD DIAG**, then **Change address**.
2. The address offered is `gps.officialpet247.com`, port 5247. Pet247 reads the old address first, changes it, then reads it back to check.
3. The old address is remembered on that computer, so you can go back.

Nothing receives positions at that address yet, so follow the tracker by text message on the website. The change does not stop the tracker's own software from asking its maker for satellite data or updates.

By hand, on the SPRD DIAG port: `AT:ts#` shows the settings and `AT:ip,ADDRESS,PORT#` changes the address. This is a text command without the password. Seen on a tracker with software R36S_RFHZ_V47; other models can differ.

The maker's own settings tool is not needed. Text found inside it suggests that it saves what you type to an online database, so Pet247 no longer opens it.

## 7. USB cable from a phone or browser

Open the online app's **Devices → USB cable**, or `#wired`.

Requirements:

- HTTPS or localhost; ordinary insecure HTTP does not provide Web Serial.
- A compatible current Chrome or Edge browser.
- A device and operating system supported by Web Serial.
- On Android, a suitable OTG adapter and data cable.
- Any driver required by the host operating system.

The page identifies common UNISOC/Spreadtrum (`1782`) and Coolsand (`1E04`) USB vendor IDs when the browser exposes them, and otherwise labels a generic serial device. It supports 115200, 38400 and 9600 baud, a live receive log, log export and explicit preset commands.

Commands such as `AT:ts#` are sent **only after you press the relevant button**. Do not send a command from one tracker brand to another without checking its manual. Cable messages stay in that local page and are not uploaded.

Leaving the wired page closes its port. The Windows driver pack and manufacturer program cannot be installed on Android.

## 8. GPS tracker without laptop sync

The online Text Tracker page helps where the owner communicates by SMS and reads the reply. The tracker password stays on the owner's device. This is a different path from live raw TCP tracking and does not turn a text reply into continuous GPS by itself.

For live tracker connections, use the laptop Trackers and Setup pages. Unknown trackers are ignored until approved. Repair can read a tracker's text reply and explain the next step.

## 9. Online system

### Private demo

Install Node.js 22+, then run `Try online demo.bat`, or:

```sh
cd Pet247Online
npm ci
npm start
```

Open `http://localhost:8300`. This uses a pretend local database and test authentication. It is not the live website and creates no deployment.

### Production source and build

- `site/` is the editable source.
- `dist/` is the ready-to-host static build with breed images.
- `supabase/` contains database and security rules.
- `npm run build` regenerates `dist/` using the sibling `Pet247Control` folder.
- `npm test` runs database security, text-tracker and wired-helper tests.

Publishing `dist/` only updates static hosting. It does **not** apply Supabase migrations, change authentication settings or update the laptop app. Those actions require separate review and authorization.

### Linking a laptop to the existing online service

On the live service, use Team → Link a laptop and copy its code. In the laptop app, open Setup → Pet247 online and paste the code. Without a code, cloud sync does not send the laptop data. Disconnect on the same page to stop it. The generated `data/cloud_key` is local and is never included in this release.

## 10. Records, backup and privacy

Real local records live in `Pet247Control\data\pet247.db`. Setup can save a backup; the app also keeps rotating local backups. To restore, close Pet247, place the backup in `data` as `pet247.db`, and remove stale `pet247.db-wal`/`pet247.db-shm` files if present.

Backups can contain positions, health information and owner records. Keep them private. The release ZIP intentionally excludes real databases and secrets.

The online `site/config.js` contains public website/Supabase publishable configuration. Access control belongs in row-level security, not in hiding that public value. Never put a service-role secret in browser source.

## 11. Safety limits

- Pet care and food guidance is a starting point, not a veterinary diagnosis.
- Do not describe the tracker protocol as encrypted or military-grade. The existing maker protocol has no encryption and no password on its internet link.
- Change a tracker's factory SMS password where supported and block unwanted callers.
- Pet247 deliberately excludes silent microphone listening, calls/SMS from the tracker SIM and remote firmware upgrade.
- Test alerts in a safe place before depending on them for a lost dog.
- No software package can guarantee that a particular battery, SIM, tag, cable, tracker or phone will work without a physical test.

## 12. Troubleshooting map

| Problem | First safe checks |
|---|---|
| App does not start | Extract the ZIP; install Python 3.11+; check internet on first run; read the launcher error |
| Bluetooth tag absent | Charge/wake it; move closer; check laptop Bluetooth and other connected apps |
| GPS tracker absent | Check SIM/data/APN/server; approve unknown tracker; use Repair |
| No COM port | Try a data cable and another USB port; check Device Manager; install the matching driver |
| COM port busy | Close other tracker programs, browser cable pages or the Pet247 USB session; only one program can hold it |
| Garbled/empty serial reply | Confirm model support, port and baud; try 115200 first; inspect raw messages |
| Online wired button absent | Use HTTPS/localhost and a compatible Chrome/Edge browser; browser may not support Web Serial |
| Android cannot see tracker | Check OTG power/data support, browser support and host serial support |
| Online demo fails | Install Node.js 22+; run `npm ci`; check port 8300 is free |
| Want to check installation | Run `Check Pet247.bat`; it changes no settings and sends no device command |

For the exact software checks performed on this package, read `VERIFICATION.md`.
