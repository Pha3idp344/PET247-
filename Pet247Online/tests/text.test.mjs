// What Pet247 reads from a tracker's text, and what it must refuse to guess.
import assert from 'node:assert/strict'; import vm from 'node:vm'; import {readFileSync} from 'node:fs';
const kept = {}, box = vm.createContext({acts: {}, store: {get: k => kept[k] ?? null}, S: {texts: []}, URL}); vm.runInContext(readFileSync(new URL('../site/text.js', import.meta.url), 'utf8') + ';this.r = readText; this.t = texts; this.l = smsLink;', box);
const at = t => { const r = box.r(t); return r.lat == null ? null : [r.lat, r.lon]; };
for (const [t, want] of [
  ['http://maps.google.com/maps?q=22.571234,113.861234', [22.571234, 113.861234]], ['https://maps.google.com/?q=N51.50610,W0.12550 Bat:80%', [51.5061, -.1255]], ['http://maps.google.com/maps?q=loc:51.5061,-0.1255&z=17', [51.5061, -.1255]],
  ['http://maps.google.com/maps?f=q&q=51.5061N,0.1255W&z=16', [51.5061, -.1255]], ['https://www.google.com/maps/@51.5061,-0.1255,17z', [51.5061, -.1255]], ['https://www.google.com/maps/place/51.5061,-0.1255', [51.5061, -.1255]], ['q=1 http://x/?q=51.5061%2C-0.1255', [51.5061, -.1255]],
  ['Lat:N51.5061 Lon:W0.1255 2026-12-29 12:00:00', [51.5061, -.1255]], ['lat:-33.86000, long:151.20900', [-33.86, 151.209]], ['Latitude = 51.5061 Longitude = -0.1255', [51.5061, -.1255]],
  ['NO DATA!', null], ['', null], ['Call me on 07700 900123, 12.345 pounds', null], ['2026.12.29,12.0000', null], ['http://maps.google.com/?q=95.12345,10.12345', null], ['http://maps.google.com/?q=0.00000,0.00000', null], ['https://goo.gl/maps/abc', null], ['x'.repeat(50000), null]]) assert.deepEqual(at(t), want, t.slice(0, 60));
assert.equal(box.r('https://goo.gl/maps/abc').short, true); assert.equal(box.r('NO DATA!').none, true); assert.equal(box.r('LBS http://maps.google.com/?q=51.5061,-0.1255').rough, true);
const s = box.r('ver:G29;ID:1;url:1.2.3.4;port:5;bat level:87;GPS:NO(0);GPRS:OK(89);pw:123456;'); assert.deepEqual([s.settings, s.battery, s.net, s.lat], [true, 87, true, undefined]); assert.equal(box.r('ver:x;bat level:3;NET:NO(0)').battery, undefined); assert.equal(box.r('ver:x;NET:NO(0)').net, false);
assert.equal(box.t('a').where, 'pw,123456,url#'); kept['trackerpw.a'] = ''; assert.equal(box.t('a').where, 'url#'); kept['trackerpw.a'] = '777777'; assert.equal(box.t('a').ring, 'pw,777777,find#');
assert.equal(box.l('+447700900123', 'pw,123456,url#'), 'sms:+447700900123?&body=pw%2C123456%2Curl%23');
console.log('All text reading tests passed');
