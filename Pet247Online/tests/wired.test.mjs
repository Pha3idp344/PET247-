import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import vm from 'node:vm';
const context = vm.createContext({});
vm.runInContext(await readFile(new URL('../site/wired-core.js', import.meta.url), 'utf8'), context);
const core = context.WiredCore;
assert.equal(core.cleanCommand('AT'), 'AT');
assert.equal(core.cleanCommand('pw,123456,ts#'), 'pw,123456,ts#');
for (const bad of ['', 'AT\n+CSQ', 'x'.repeat(201), 'AT\0']) assert.throws(() => core.cleanCommand(bad));
const heard = [], lines = core.lines(x => heard.push(x));
lines.push('one\r\ntwo\nthree\r'); lines.push('four'); lines.end();
assert.deepEqual(heard, ['one', 'two', 'three', 'four']);
const long = core.lines(x => heard.push(x)); long.push('x'.repeat(501)); assert.equal(heard.at(-1).length, 500);
assert.match(core.device({usbVendorId: 0x1782, usbProductId: 1}), /UNISOC.*1782/);
assert.match(core.device({usbVendorId: 0x1e04, usbProductId: 2}), /Coolsand.*1E04/);
assert.match(core.error({name: 'NotFoundError'}), /No serial device/);
const real = ['gps:0,snr:0,agps:0,fix:0,is_gprs_attached:1,gsm:0,sim:0,signal:100,bat:39,pwon_count:27,upload=600', '--gprs_creater_put.ip_url:a.igps123.com,port=8888.', '--gprs_creater_put.ip_url:agpse.3g-elec.com,port=8089.'];     // from a real tracker
const said = Object.fromEntries(core.explain([...real, 'read_imsi.,']).map(x => [x[0], x]));
assert.equal(said.Battery[2], '39%'); assert.equal(said['SIM card'][1], 'bad'); assert.match(said['Sends positions to'][2], /^a\.igps123\.com, port 8888/); assert.equal(said['Sends positions to'][1], 'bad');
const moved = [...real, 'read_imsi.,', 'imei:861234567890123;', 'ip_url:gps.officialpet247.com;', 'port:5247;', real[1]], after = core.explain(moved).at(-1);
assert.equal(after[1], 'good'); assert.deepEqual([...core.settings(moved)], ['gps.officialpet247.com', '5247']); assert.equal(core.settings(real), null);
assert.equal(core.addressCommand(core.OWN, '5247'), 'AT:ip,gps.officialpet247.com,5247#');
for (const [h, p] of [['x,reset', 1], ['a b.com', 1], ['nodot', 1], ['a.com', 0], ['a.com', 70000], ['', 1]]) assert.throws(() => core.addressCommand(h, p));
assert.equal(core.explain(real)[1][1], '');                        // SIM not checked yet: no false alarm
const withSim = core.explain([...real, 'read_imsi.234150999999999,']); assert.equal(withSim[1][1], 'good'); assert.ok(!JSON.stringify(withSim).includes('234150'));
assert.equal(core.explain(['OK', 'hello']), null);
// The offline copy must really install: every listed file exists and the store is opened before it is filled.
const {readFileSync, existsSync} = await import('node:fs'); const site = new URL('../site', import.meta.url);
const sw = readFileSync(new URL(site.href + '/sw.js'), 'utf8'), shell = [...sw.match(/SHELL = \[([\s\S]*?)\]/)[1].matchAll(/'([^']+)'/g)].map(m => m[1]);
assert.ok(shell.length > 10 && sw.includes('(await caches.open(CACHE)).addAll'));
for (const f of shell) assert.ok(existsSync(new URL(site.href + f)), f);
console.log('All wired cable helper tests passed');
