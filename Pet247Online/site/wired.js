// Direct USB / serial diagnostics for compatible Chrome and Edge browsers.
'use strict';
let wiredPort = null, wiredReader = null, wiredLines = [], wiredReading = false;
const wiredSupported = () => window.isSecureContext && 'serial' in navigator;
function wiredDraw() {
  if (!$('#ws')) return;
  $('#ws').innerHTML = `<span class="pill ${wiredPort ? 'good' : ''}">${wiredPort ? 'Port open' : 'Not connected'}</span>`;
  $('#wc').disabled = !wiredSupported() || !!wiredPort;
  $('#wd').disabled = !wiredPort;
  document.querySelectorAll('[data-act="wiredsend"],[data-act="wiredaddress"]').forEach(b => b.disabled = !wiredPort);
}
function wiredLog(text, way = 'in') {
  wiredLines.push({way, text: String(text), ts: new Date().toISOString()});
  wiredLines = wiredLines.slice(-500);
  const says = way === 'in' && $('#wx') && WiredCore.explain(wiredLines.filter(x => x.way === 'in').map(x => x.text));
  if (says) $('#wx').innerHTML = `<div class="card"><h2>What your tracker says</h2><dl>${says.map(([n, s, t]) => `<dt>${n}</dt><dd>${s ? `<span class="pill ${s}">${s === 'good' ? 'OK' : 'Fix this'}</span> ` : ''}${esc(t)}</dd>`).join('')}</dl></div>`;
  const box = $('#wl'); if (box) { box.textContent = wiredLines.map(x => `${x.way === 'out' ? '> ' : ''}${x.text}`).join('\n'); box.scrollTop = box.scrollHeight; }
}
async function wiredClose() {
  const port = wiredPort; wiredPort = null; wiredDraw();
  try { await wiredReader?.cancel(); } catch {}
  wiredReader = null;
  if (port) { try { await port.close(); } catch (e) { wiredLog(WiredCore.error(e), 'error'); } }
  wiredLog('Port closed.', 'status');
}
async function wiredRead(port) {
  if (wiredReading) return; wiredReading = true;
  const decoder = new TextDecoder(), splitter = WiredCore.lines(text => wiredLog(text));
  try {
    while (port.readable && wiredPort === port) {
      const reader = port.readable.getReader(); wiredReader = reader;
      try {
        while (wiredPort === port) {
          const {value, done} = await reader.read();
          if (done) break;
          if (value) splitter.push(decoder.decode(value, {stream: true}));
        }
      } catch (e) { if (wiredPort === port) wiredLog(WiredCore.error(e), 'error'); }
      finally { reader.releaseLock(); wiredReader = null; }
    }
    splitter.end();
  } finally { wiredReading = false; if (wiredPort === port) { wiredPort = null; wiredDraw(); wiredLog('The device closed the connection.', 'status'); } }
}
async function wiredSend(text) {
  if (!wiredPort?.writable) throw Error('Open a serial port first.');
  const command = WiredCore.cleanCommand(text), writer = wiredPort.writable.getWriter();
  try { await writer.write(new TextEncoder().encode(command + '\r\n')); wiredLog(command, 'out'); }
  catch (e) { throw Error(WiredCore.error(e)); }
  finally { writer.releaseLock(); }
}

// Asks for the settings and waits for a fresh answer. -> [address, port]
async function wiredSettings() {
  const t = Date.now(); await wiredSend('AT:ts#');
  for (let i = 0; i < 60; i++) {
    await new Promise(r => setTimeout(r, 100));
    const s = WiredCore.settings(wiredLines.filter(x => x.way === 'in' && Date.parse(x.ts) >= t).map(x => x.text)); if (s) return s;
  }
  throw Error('The tracker did not give its settings. Choose the port named SPRD DIAG and try again.');
}

Object.assign(pages, {
  async wired() {
    wiredLines = [];
    page.innerHTML = `<div class="top"><div><span class="eyebrow">WIRED DIAGNOSTICS</span><h1>USB cable</h1><p class="dim">Read a compatible serial tracker directly from this browser. Nothing is uploaded.</p></div><a class="btn" href="#devices">Back to devices</a></div>
      <div class="split"><div class="stack"><div class="card"><div class="between"><h2>1. Choose and open the port</h2><span id="ws"></span></div>
        <ol class="ways"><li>Connect a data cable. On a phone, use the correct OTG adapter.</li><li>Choose the usual speed, 115200. Try 38400 or 9600 only if the maker says so.</li><li>Press Choose USB device. For a 4G tracker, choose <b>SPRD DIAG</b>: it tells its battery, SIM and GPS by itself.</li></ol>
        <div class="row"><label style="margin:0">Speed<select id="wbaud" style="width:auto"><option value="115200">115200</option><option value="38400">38400</option><option value="9600">9600</option></select></label><button class="main" id="wc" data-act="wiredconnect">Choose USB device</button><button id="wd" data-act="wiredclose">Disconnect</button></div>
        <div id="whelp" style="margin-top:14px"></div></div>
      <div id="wx"></div>
      <div class="card"><div class="between"><h2>2. Read and test</h2><div class="row"><button data-act="wiredclear">Clear</button><button data-act="wiredexport">Save log</button></div></div>
        <p class="dim small">Read settings changes nothing. Change address stops the tracker sending to its maker, often in China. Both work without a SIM. The log can show the tracker's private ID numbers, so do not share it.</p>
        <div class="row"><button class="main" data-act="wiredsend" data-cmd="AT:ts#">Read settings</button><button data-act="wiredaddress">Change address</button></div>
        <div class="section-title">Cable messages</div><pre id="wl" class="logbox wired-log" aria-live="polite"></pre>
        <details><summary>Advanced command</summary><p class="dim small">Changing a password, APN or server can disconnect the tracker. Write down the old settings first.</p><div class="row"><input id="wcommand" maxlength="200" autocomplete="off" aria-label="Advanced serial command" placeholder="For example AT:ts#"><button data-act="wiredsend" data-custom="1">Send command</button></div></details></div></div>
      <div class="stack"><div class="card"><h2>Compatibility</h2><p>This page needs a secure website (HTTPS or localhost), a browser with Web Serial, and a device that exposes a serial port. It is not raw access to every USB device.</p><dl><dt>This browser</dt><dd>${wiredSupported() ? '<span class="pill good">Web Serial available</span>' : '<span class="pill bad">Not available</span>'}</dd><dt>Laptop</dt><dd>Current Chrome or Edge is recommended</dd><dt>Android</dt><dd>Current Chrome, correct OTG adapter and device support</dd><dt>iPhone / iPad</dt><dd>Use the Windows laptop app instead</dd></dl></div>
      <div class="card"><h2>Important</h2><p>Changing the address does not stop the tracker's own software from asking its maker for satellite data or updates. The Windows driver is in the complete Pet247 package.</p><p class="dim small">Only one program may use a port. Close other tracker programs and Pet247's laptop USB port first.</p></div></div></div>`;
    $('#whelp').innerHTML = wiredSupported() ? '<div class="note plain">Your browser offers serial connections. The device and cable still need to be compatible.</div>' : `<div class="note">${!window.isSecureContext ? 'This page is not in a secure context. Open the HTTPS website or localhost.' : 'This browser does not offer Web Serial. Use current Chrome or Edge on a laptop, or a compatible Android setup.'}</div>`;
    wiredDraw(); wiredLog('Ready. No port is open and no command has been sent.', 'status');
  },
});

Object.assign(acts, {
  wiredconnect: async () => {
    if (!wiredSupported()) throw Error('This browser cannot open a serial device. Use current Chrome or Edge.');
    try {
      const port = await navigator.serial.requestPort();
      await port.open({baudRate: +$('#wbaud').value, dataBits: 8, stopBits: 1, parity: 'none', flowControl: 'none'});
      wiredPort = port; wiredLines = []; wiredLog(WiredCore.device(port.getInfo()), 'status'); wiredLog('Port open. Listening for messages.', 'status'); wiredDraw(); wiredRead(port);
    } catch (e) { throw Error(WiredCore.error(e)); }
  },
  wiredclose: () => wiredClose(),
  wiredsend: d => wiredSend(d.custom ? $('#wcommand').value : d.cmd),
  wiredaddress: async (d, b) => {
    b.disabled = true; let old; try { old = await wiredSettings(); } finally { b.disabled = !wiredPort; }
    const before = JSON.parse(localStorage.cableOld || 'null');
    dlg.innerHTML = `<form method="dialog"><h2>Change where it sends</h2><p>Now: <b>${esc(old[0])}</b>, port ${esc(old[1])}</p><p>Positions sent to <b>${WiredCore.OWN}</b> do not reach the maker. Nothing receives them there yet, so follow the tracker by text message on the Devices page.</p>
      <div class="two"><label>Address<input name="host" required maxlength="60" value="${WiredCore.OWN}"></label><label>Port<input name="port" type="number" min="1" max="65535" required value="5247"></label></div>${before ? `<p class="small dim">Address before: ${esc(before[0])}, port ${esc(before[1])}</p>` : ''}
      <div class="row" style="margin-top:16px;justify-content:flex-end"><button type="button" data-act="close">Cancel</button><button class="main">Change it</button></div></form>`;
    dlg.querySelector('form').onsubmit = async e => {
      e.preventDefault(); const f = Object.fromEntries(new FormData(e.target)), go = e.target.querySelector('.main'); go.disabled = true;
      try {
        await wiredSend(WiredCore.addressCommand(f.host, f.port)); await new Promise(r => setTimeout(r, 2000));
        const now = await wiredSettings(); if (now[0].toLowerCase() !== f.host.trim().toLowerCase() || +now[1] !== +f.port) throw Error('The tracker did not confirm the new address. Read its settings again.');
        if (old[0] !== now[0]) localStorage.cableOld = JSON.stringify(old);
        dlg.close(); toast(`Done and checked. It now sends to ${now[0]}.`);
      } catch (x) { toast(x.message, true); } finally { go.disabled = false; }
    };
    if (!dlg.open) dlg.showModal();
  },
  wiredclear: () => { wiredLines = []; wiredLog('Log cleared. The port is unchanged.', 'status'); },
  wiredexport: () => {
    const body = wiredLines.map(x => `${x.ts} ${x.way.toUpperCase()} ${x.text}`).join('\n'), blob = new Blob([body], {type: 'text/plain'}), a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = `pet247-cable-${new Date().toISOString().replace(/[:.]/g, '-')}.log`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  },
});
addEventListener('hashchange', () => { if (location.hash !== '#wired' && wiredPort) wiredClose(); });
