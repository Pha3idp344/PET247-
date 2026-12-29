// Guided connection centre. The advanced Bluetooth, USB and tracker pages remain available.
'use strict';
let connectWay = localStorage.connectWay || 'bluetooth', connectSig = '';

const CONNECTION_WAYS = [
  ['bluetooth', 'Bluetooth tag', 'Everyday home detection. No SIM or monthly cost.', 'Recommended'],
  ['usb', 'USB cable', 'Set up, identify and repair a wired tracker.', 'Laptop'],
  ['tracker', 'GPS tracker', 'Find a dog far away using its SIM and GPS.', 'Backup'],
  ['phone', 'Phone or tablet', 'Use Bluetooth on a phone, or a compatible cable connection.', 'Portable'],
];

const connectionSteps = way => ({
  bluetooth: ['Switch Bluetooth on and wake the tag.', 'Hold it within 1 metre of this laptop.', 'Choose Use as tag and assign it to a dog.', 'Press Test Bluetooth, then keep this laptop awake.'],
  usb: ['Install the supplied 4G driver once.', 'Connect the tracker with a data cable, not a charge-only cable.', 'Read the tracker by cable, or open its serial port.', 'Press Change address if it still sends to its maker.'],
  tracker: ['Put a working SIM in the tracker.', 'Set Pet247\'s public address in Setup.', 'Send the configuration text from your phone.', 'Approve the tracker when it appears, then assign a dog.'],
  phone: ['Android: use Chrome for Bluetooth tags.', 'Keep Pet247 open and the screen awake while monitoring.', 'For a cable, open USB cable in the online app on a supported browser.', 'iPhone: record the phone walk route, or use the laptop for tags.'],
}[way]);

function connectBluetooth(d) {
  const fit = d.heard.filter(h => !h.changes).slice(0, 8), tagged = new Set(d.tags.map(t => t.address));
  return `<div class="wizard-head"><span class="eyebrow">BLUETOOTH FIRST</span><h2>Connect a collar tag</h2><p>This is the normal, free way to know a dog is near this laptop.</p></div>
    ${d.status !== 'on' ? `<div class="note urgent">Bluetooth is not listening. Switch it on in Windows, then press Test Bluetooth.</div>` : ''}
    ${!S.pets.length ? '<div class="note">Add your dog first, then come back to assign the tag.</div><button class="main" data-act="addpet">Add a dog</button>' : ''}
    <div class="section-title">Tags nearby now</div>
    ${fit.map(h => `<div class="device-row"><div><b>${esc(h.name || h.label || 'Unnamed Bluetooth tag')}</b><div class="dim small">${near(h.rssi)} · ${h.rssi} dBm${h.battery != null ? ` · battery ${h.estimate ? 'about ' : ''}${h.battery}%` : ''}</div></div><div class="row"><button data-act="inspect" data-id="${esc(h.address)}">Read data</button>${tagged.has(h.address) ? '<span class="pill good">Assigned</span>' : `<button class="main" data-act="addtag" data-id="${esc(h.address)}" data-name="${esc(h.name)}" ${S.pets.length ? '' : 'disabled'}>Use as tag</button>`}</div></div>`).join('') || '<div class="empty-state"><b>No possible collar tag heard yet.</b><p>Wake the tag and hold it next to the laptop. Disconnect it from its maker\'s phone app if it stays missing.</p></div>'}
    <div class="row"><button data-act="testradio">Test Bluetooth</button><a class="btn" href="#bluetooth">Advanced Bluetooth</a></div>`;
}

function connectUsb(tools, u) {
  if (!u) return '<p class="dim">Checking the cable and driver…</p>';
  const chips = u.chips || [], ports = u.ports || [];
  return `<div class="wizard-head"><span class="eyebrow">WIRED SETUP AND REPAIR</span><h2>Connect by USB</h2><p>Use the cable to identify the tracker, read its status, or change where it sends its positions.</p></div>
    ${!tools.windows ? '<div class="note">The supplied driver and manufacturer tool need Windows 10 or 11. Basic serial ports can still appear on other systems.</div>' : ''}
    <div class="hardware-actions"><button data-act="hardtool" data-do="driver" ${tools.driver && tools.windows ? '' : 'disabled'}>Install 4G USB driver</button><button data-act="hardtool" data-do="drivers" ${tools.windows ? '' : 'disabled'}>Open full driver pack</button></div>
    <p class="dim small">Installing a driver shows a Windows permission prompt. </p>
    ${chips.map(c => `<div class="note ${c.ready ? 'plain' : ''}"><b>${esc(c.name)} detected</b>${c.advice ? `<br>${esc(c.advice)}` : '<br>Windows reports the device is ready.'}</div>`).join('')}
    <div class="row usb-read"><button class="main" data-act="readcable">Read by cable</button><span class="dim small">Checks battery, SIM, GPS and server settings. This can take up to a minute.</span></div>
    <div class="row usb-read"><button data-act="cableaddress">Change address</button><span class="dim small">Stops the tracker sending to its maker, often in China. Works without a SIM.</span></div>
    <div class="section-title">Serial ports</div>
    <div class="row baud-row"><label for="ubaud">Port speed</label><select id="ubaud" aria-label="USB port speed"><option value="115200">115200 (usual)</option><option value="38400">38400</option><option value="9600">9600</option></select></div>
    ${ports.map(p => `<div class="device-row"><div><b>${esc(p.device)}</b><div class="dim small">${esc(p.name)}${p.tracker ? ' · likely tracker' : ''}</div></div>${u.open === p.device ? '<button data-act="usbclose">Close port</button>' : `<button data-act="usbopen" data-id="${esc(p.device)}">Open port</button>`}</div>`).join('') || '<div class="empty-state"><b>No serial port found.</b><p>Try another data cable and USB socket. If Windows detects the chip but no port appears, install the driver above.</p></div>'}
    ${u.error ? `<div class="note urgent">${esc(u.error)}</div>` : ''}
    ${u.lines?.length ? `<div class="section-title">Latest cable messages</div><pre class="logbox">${esc(u.lines.slice(-30).map(l => (l.way === 'out' ? '> ' : '') + l.text).join('\n'))}</pre>` : ''}
    <p class="dim small">Only one program can use a COM port at a time. The maker's own settings tool is not needed any more, and it seems to save what you type to an online database, so Pet247 no longer opens it.</p>`;
}

function connectTracker() {
  return `<div class="wizard-head"><span class="eyebrow">GPS AND SIM BACKUP</span><h2>Connect a GPS tracker</h2><p>GPS is still what finds a dog that runs far away. Bluetooth reduces its work while the dog is home.</p></div>
    <div class="note">A tracker does not normally join Pet247 through USB alone. It calls this laptop over its SIM and mobile data. USB is for setup and repair.</div>
    <div class="action-list"><a class="action-link" href="#setup"><b>1. Set the internet address</b><span>Follow Setup and copy the text commands.</span></a><a class="action-link" href="#trackers"><b>2. Approve and assign</b><span>When the tracker calls in, approve it and choose the dog.</span></a><a class="action-link" href="#repair"><b>3. Test and repair</b><span>Read a text reply or use the cable check.</span></a></div>
    <p class="dim small">Keep a SIM in the tracker even when using Bluetooth. Bluetooth cannot locate a dog that is far away.</p>`;
}

function connectPhone() {
  const serial = 'serial' in navigator, bt = 'bluetooth' in navigator;
  return `<div class="wizard-head"><span class="eyebrow">PHONE AND TABLET</span><h2>Use Pet247 away from the laptop</h2><p>The online app connects supported Bluetooth tags and offers a separate cable diagnostics page on compatible browsers.</p></div>
    <dl class="capability-list"><dt>Bluetooth in this browser</dt><dd><span class="pill ${bt ? 'good' : 'bad'}">${bt ? 'Available' : 'Not available'}</span></dd><dt>Serial cable in this browser</dt><dd><span class="pill ${serial ? 'good' : ''}">${serial ? 'Available' : 'Not offered here'}</span></dd></dl>
    <ol class="ways"><li>Open Pet247 online on the phone and sign in.</li><li>For Bluetooth, open Devices and choose Connect a tag next to the dog.</li><li>For a supported wired device, open Devices, then USB cable. Choose the port and read its messages.</li><li>Allow location only if you want the phone to save the tag\'s position.</li></ol>
    <div class="row"><a class="btn main" href="https://officialpet247.com/#devices" target="_blank" rel="noopener">Open Pet247 online</a><a class="btn" href="#ways">Compare connection methods</a></div>
    <p class="dim small">Chrome on Android supports Bluetooth tags. Cable support depends on the browser, phone, adapter, cable and serial driver. A website cannot monitor reliably while closed or while the phone sleeps.</p>`;
}

Object.assign(pages, {
  async connect() {
    page.innerHTML = `<div class="top"><div><span class="eyebrow">DEVICE SETUP</span><h1>Connect a device</h1><p class="dim">Start with Bluetooth for everyday use. Add GPS for finding a dog far away.</p></div><a class="btn" href="#ways">Which device do I need?</a></div>
      <div class="connect-layout"><aside class="connect-choices" aria-label="Connection method">${CONNECTION_WAYS.map(([id, name, text, badge]) => `<button class="connect-choice" data-act="connectway" data-way="${id}" aria-pressed="${id === connectWay}"><span class="pill">${badge}</span><b>${name}</b><span>${text}</span></button>`).join('')}</aside>
      <section class="card connect-workspace" aria-live="polite"><div id="cw"><p class="dim">Loading connection options…</p></div></section>
      <aside class="stack"><div class="card" id="cs"></div><div class="card"><h2>The money-saving order</h2><ol class="priority-list"><li><b>Bluetooth</b><span>Free presence near the laptop or phone.</span></li><li><b>Home WiFi</b><span>Place the dog at home without GPS.</span></li><li><b>GPS and SIM</b><span>Live position when the dog is away.</span></li></ol><p class="dim small">Home Saver follows this order automatically.</p></div></aside></div>`;
    live = async force => {
      const [bt, tools, usb] = await Promise.all([api('bluetooth'), api('hardware-tools'), connectWay === 'usb' ? api('usb') : Promise.resolve(null)]);
      if (cur !== 'connect' || !$('#cw')) return;
      const sig = JSON.stringify([connectWay, bt.status, bt.heard, bt.tags.length, tools, usb]);
      if (!force && sig === connectSig) return;
      connectSig = sig;
      document.querySelectorAll('.connect-choice').forEach(b => { const on = b.dataset.way === connectWay; b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); });
      $('#cw').innerHTML = `<ol class="setup-steps">${connectionSteps(connectWay).map((s, i) => `<li><span>${i + 1}</span>${esc(s)}</li>`).join('')}</ol>${connectWay === 'bluetooth' ? connectBluetooth(bt) : connectWay === 'usb' ? connectUsb(tools, usb) : connectWay === 'tracker' ? connectTracker() : connectPhone()}`;
      const tags = S.pets.filter(p => p.tag).length, approved = S.trackers.filter(t => t.approved).length, savers = S.trackers.filter(t => t.approved && t.saver).length;
      $('#cs').innerHTML = `<h2>Your connection status</h2><dl class="status-list"><dt>Bluetooth radio</dt><dd><span class="pill ${S.bluetooth.status === 'on' ? 'good' : 'bad'}">${S.bluetooth.status === 'on' ? 'Listening' : 'Not ready'}</span></dd><dt>Dogs with a tag</dt><dd>${tags} of ${S.pets.length}</dd><dt>Approved GPS trackers</dt><dd>${approved}</dd><dt>Home Saver enabled</dt><dd>${savers}</dd></dl>${!S.pets.length ? '<button class="main" data-act="addpet">Add your first dog</button>' : tags < S.pets.length ? '<p class="dim small">Choose Bluetooth to give each dog a collar tag.</p>' : '<p class="small good-text">Every dog has a Bluetooth tag assigned.</p>'}`;
    };
    await live(true);
  },
});

Object.assign(acts, {
  connectway: async d => { connectWay = d.way; localStorage.connectWay = connectWay; connectSig = ''; await live(true); },
  cableaddress: () => {
    const old = JSON.parse(localStorage.cableOld || 'null');
    form('Change where the tracker sends', `<p>Positions sent to <b>gps.officialpet247.com</b> do not reach the maker. Nothing receives them there yet, so follow the tracker by text message on the Pet247 website.</p>
      <div class="two"><label>Address<input name="host" required maxlength="60" value="gps.officialpet247.com"></label><label>Port<input name="port" type="number" min="1" max="65535" required value="5247"></label></div>
      ${old ? `<p class="small dim">Address before: ${esc(old[0])}, port ${esc(old[1])}</p>` : ''}<p class="small dim">The old address is remembered here. This does not stop the tracker's own software from asking its maker for satellite data or updates.</p>`,
      async f => { const r = await api('cable-address', 'POST', {host: f.host, port: +f.port}); if (r.old[0] !== r.new[0]) localStorage.cableOld = JSON.stringify(r.old); toast(`Done and checked. It now sends to ${r.new[0]}.`); }, 'Change it');
  },
  hardtool: async (d, b) => { b.disabled = true; try { const r = await api('hardware-tools', 'POST', {do: d.do}); toast(r.message); connectSig = ''; } finally { b.disabled = false; } },
});
