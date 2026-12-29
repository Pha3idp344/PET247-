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
  // Plain words for the messages a real 4G tracker sends by itself on its "SPRD DIAG" port. Private numbers are never repeated.
  function explain(heard) {
    const last = r => { for (let i = heard.length; i--;) { const m = heard[i].match(r); if (m) return m; } return null; };
    const now = last(/gps:\d+,snr:\d+,agps:\d+,fix:(\d+),.*?\bsim:(\d+),.*?\bbat:(\d+)/); if (!now) return null;
    const card = last(/read_imsi(.*)/), sim = +now[2] || /\d{6}/.test(card?.[1] || ''), goes = last(/creater_put\.ip_url:(?!agps|\d|[\w.-]*remoteupdate)([\w.-]+),port[=:](\d+)/);
    return [['Battery', +now[3] > 20 ? 'good' : 'bad', now[3] + '%'],
      ['SIM card', sim ? 'good' : card ? 'bad' : '', sim ? 'It can read its SIM.' : card ? 'It cannot read a SIM. Switch it off, try the SIM in a phone without a PIN, then put it back until it clicks.' : 'Checking, wait up to 40 seconds.'],
      ['GPS', +now[1] ? 'good' : '', +now[1] ? 'It has a position.' : 'No position yet. Normal indoors.'],
      ['Sends positions to', '', goes ? `${goes[1]}, port ${goes[2]}` : 'Checking, wait up to 40 seconds.']];
  }
  return {cleanCommand, lines, error, device, explain};
})();
