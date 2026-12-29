// Direct USB / serial diagnostics for compatible Chrome and Edge browsers.
'use strict';
let wiredPort = null, wiredReader = null, wiredLines = [], wiredReading = false;
const wiredSupported = () => window.isSecureContext && 'serial' in navigator;
function wiredDraw() {
  if (!$('#ws')) return;
  $('#ws').innerHTML = `<span class="pill ${wiredPort ? 'good' : ''}">${wiredPort ? 'Port open' : 'Not connected'}</span>`;
  $('#wc').disabled = !wiredSupported() || !!wiredPort;
  $('#wd').disabled = !wiredPort;
  document.querySelectorAll('[data-act="wiredsend"]').forEach(b => b.disabled = !wiredPort);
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
        <p class="dim small">Only use commands from the tracker maker. Pet247 sends nothing until you press a command button.</p>
        <div class="row"><button data-act="wiredsend" data-cmd="AT">AT attention test</button><button data-act="wiredsend" data-cmd="AT+CSQ">Signal quality</button><button data-act="wiredsend" data-cmd="AT+CCID">Read SIM ID</button><button data-act="wiredsend" data-cmd="pw,123456,ts#">ReachFar status</button></div>
        <div class="section-title">Cable messages</div><pre id="wl" class="logbox wired-log" aria-live="polite"></pre>
        <details><summary>Advanced command</summary><p class="dim small">Changing a password, APN or server can disconnect the tracker. Write down the old settings first.</p><div class="row"><input id="wcommand" maxlength="200" autocomplete="off" aria-label="Advanced serial command" placeholder="Printable command, up to 200 characters"><button data-act="wiredsend" data-custom="1">Send command</button></div></details></div></div>
      <div class="stack"><div class="card"><h2>Compatibility</h2><p>This page needs a secure website (HTTPS or localhost), a browser with Web Serial, and a device that exposes a serial port. It is not raw access to every USB device.</p><dl><dt>This browser</dt><dd>${wiredSupported() ? '<span class="pill good">Web Serial available</span>' : '<span class="pill bad">Not available</span>'}</dd><dt>Laptop</dt><dd>Current Chrome or Edge is recommended</dd><dt>Android</dt><dd>Current Chrome, correct OTG adapter and device support</dd><dt>iPhone / iPad</dt><dd>Use the Windows laptop app instead</dd></dl></div>
      <div class="card"><h2>Important</h2><p>The supplied Windows UNISOC driver and manufacturer tool are in the complete Pet247 package. A phone cannot install that Windows driver.</p><p class="dim small">Only one program may use a port. Close the manufacturer tool, other terminal programs and Pet247's laptop USB port first.</p></div></div></div>`;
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
  wiredclear: () => { wiredLines = []; wiredLog('Log cleared. The port is unchanged.', 'status'); },
  wiredexport: () => {
    const body = wiredLines.map(x => `${x.ts} ${x.way.toUpperCase()} ${x.text}`).join('\n'), blob = new Blob([body], {type: 'text/plain'}), a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = `pet247-cable-${new Date().toISOString().replace(/[:.]/g, '-')}.log`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  },
});
addEventListener('hashchange', () => { if (location.hash !== '#wired' && wiredPort) wiredClose(); });
