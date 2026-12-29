// Pure helpers for the browser cable page. No data leaves the device.
var WiredCore = (() => {
  'use strict';
  function cleanCommand(value) {
    const text = String(value ?? '');
    if (!text.trim()) throw Error('Type a command first.');
    if (text.length > 200 || !/^[\x20-\x7e]+$/.test(text)) throw Error('Use up to 200 printable ASCII characters, with no line breaks.');
    return text;
  }
  function lines(emit) {
    let buffer = '';
    const send = text => { if (text.trim()) emit(text.slice(0, 500)); };
    return {
      push(chunk) {
        buffer += chunk;
        const parts = buffer.split(/\r\n|\r|\n/); buffer = parts.pop();
        parts.forEach(send);
        if (buffer.length > 500) { send(buffer); buffer = ''; }
      },
      end() { send(buffer); buffer = ''; },
    };
  }
  function error(e) {
    return ({NotFoundError: 'No serial device was chosen.', SecurityError: 'This browser blocks serial devices on this page. Use HTTPS or localhost and allow serial access.', NotAllowedError: 'Serial access was not allowed. Check the browser site permissions.', InvalidStateError: 'The port is already open, or the device is no longer available. Disconnect it and try again.', NetworkError: 'The cable device disconnected or could not be read.'})[e?.name] || e?.message || 'The cable connection failed.';
  }
  function device(info) {
    const vid = info?.usbVendorId, pid = info?.usbProductId;
    if (vid == null) return 'Serial device (USB IDs not shared)';
    const hex = n => n.toString(16).toUpperCase().padStart(4, '0');
    const maker = vid === 0x1782 ? 'UNISOC / Spreadtrum tracker' : vid === 0x1e04 ? 'Coolsand 2G tracker or factory port' : 'USB serial device';
    return `${maker} · VID ${hex(vid)} · PID ${hex(pid ?? 0)}`;
  }
  const OWN = 'gps.officialpet247.com';       // on Pet247's own domain. Nothing receives there yet: positions come by text message
  // The address and port from the last answer to AT:ts#
  function settings(heard) {
    for (let i = heard.length - 1; i > 0; i--) { const p = heard[i].match(/^\s*port:(\d+);/), h = p && heard[i - 1].match(/^\s*ip_url:([\w.-]+);/); if (h) return [h[1], p[1]]; }
    return null;
  }
  function addressCommand(host, port) {
    host = String(host).trim(); port = +port;
    if (!/^[A-Za-z0-9.-]{4,60}$/.test(host) || !/[A-Za-z0-9]\.[A-Za-z0-9]/.test(host) || !Number.isInteger(port) || port < 1 || port > 65535) throw Error('That is not a valid address or port.');
    return `AT:ip,${host},${port}#`;
  }
  // Plain words for the messages a real 4G tracker sends by itself on its "SPRD DIAG" port. Private numbers are never repeated.
  function explain(heard) {
    const last = r => { for (let i = heard.length; i--;) { const m = heard[i].match(r); if (m) return m; } return null; };
    const now = last(/gps:\d+,snr:\d+,agps:\d+,fix:(\d+),.*?\bsim:(\d+),.*?\bbat:(\d+)/); if (!now) return null;
    const card = last(/read_imsi(.*)/), sim = +now[2] || /\d{6}/.test(card?.[1] || ''), set = settings(heard), log = last(/creater_put\.ip_url:(?!agps|\d|[\w.-]*remoteupdate)([\w.-]+),port[=:](\d+)/), goes = set ? ['', ...set] : log, own = goes?.[1] === OWN;
    return [['Battery', +now[3] > 20 ? 'good' : 'bad', now[3] + '%'],
      ['SIM card', sim ? 'good' : card ? 'bad' : '', sim ? 'It can read its SIM.' : card ? 'It cannot read a SIM. Switch it off, try the SIM in a phone without a PIN, then put it back until it clicks.' : 'Checking, wait up to 40 seconds.'],
      ['GPS', +now[1] ? 'good' : '', +now[1] ? 'It has a position.' : 'No position yet. Normal indoors.'],
      ['Sends positions to', own ? 'good' : goes ? 'bad' : '', goes ? `${goes[1]}, port ${goes[2]}${own ? '. Not to the maker. Follow it by text message.' : '. This is not Pet247. Press Change address below.'}` : 'Checking, wait up to 40 seconds.']];
  }
  return {cleanCommand, lines, error, device, explain, settings, addressCommand, OWN};
})();
