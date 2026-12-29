// Devices: what each one can do, and Bluetooth tags paired with this phone. The phone lends its own internet and GPS, so the dog needs no SIM.
'use strict';
const TAGS = new Map(), CAN = {works: 'Works', says: 'Maker says yes', no: 'No', unknown: 'Not known'};
const WAYS = [
  ['Bluetooth tag and a phone', 'The phone\'s own internet and GPS', 'No SIM for the dog', 'Wherever the dog is near the phone', 'Android phone with Chrome, with Pet247 open on the screen. iPhones do not allow it in the browser.'],
  ['Bluetooth tag and a laptop', 'Your home internet', 'No SIM for the dog', 'At home, about 10 to 30 m', 'Only tells you the dog is near the laptop. The laptop must be on.'],
  ['Phone only', 'The phone\'s own internet and GPS', 'No SIM for the dog', 'On walks', 'Records your route, not where the dog runs. Works on iPhone too.'],
  ['4G tracker', 'Its own SIM', 'SIM with a little data', 'Anywhere with mobile signal', 'Must be charged. Poor GPS indoors. The only one that finds a dog that ran far away. Works by text message without a laptop.'],
  ['2G tracker', 'Its own SIM', 'SIM with a little data', 'Only where 2G still works', 'In the UK, EE and O2 start switching 2G off in 2029, Vodafone in 2030. Three has none.'],
  ['5G tracker', 'Its own SIM', 'SIM with a little data', 'None tested with Pet247 yet', 'A position is a tiny message, so 5G speed does not help a dog. 4G trackers are the better choice today.']];
const pill = (s, t = CAN[s]) => `<span class="pill ${s === 'works' ? 'good' : ''}">${esc(t)}</span>`;
const canRow = (name, state, text = '') => `<div class="alert"><div class="between"><span>${esc(name)}</span>${pill(state)}</div>${text ? `<div class="dim small">${esc(text)}</div>` : ''}</div>`;
const waysHtml = () => `<div class="pairs">${WAYS.map(w => `<div class="card"><h2>${esc(w[0])}</h2><dl><dt>Internet</dt><dd>${esc(w[1])}</dd><dt>Every month</dt><dd>${esc(w[2])}</dd><dt>Works</dt><dd>${esc(w[3])}</dd></dl><p class="dim small" style="margin-top:10px">${esc(w[4])}</p></div>`).join('')}</div>`;

// --- the phone's own position, only while a tag is connected ---
let here = null, watching = null, awake = null;
function watchHere() { const need = [...TAGS.values()].some(g => g.near);
  if (need && watching == null && navigator.geolocation) watching = navigator.geolocation.watchPosition(p => { here = {lat: p.coords.latitude, lon: p.coords.longitude, acc: p.coords.accuracy, t: Date.now()}; for (const g of TAGS.values()) if (g.near) { g.at = here; tell(g); } }, e => { if (e.code === 1) { here = {denied: true}; live && live(); } }, {enableHighAccuracy: true, maximumAge: 10000});
  if (!need && watching != null) { navigator.geolocation.clearWatch(watching); watching = null; here = null; }
  if (need && !awake) navigator.wakeLock?.request('screen').then(l => { awake = l; l.onrelease = () => awake = null; }).catch(() => {}); if (!need) { awake?.release().catch(() => {}); awake = null; } }
// Saves at most every 15 seconds when moving, and once a minute when still.
async function tell(g, force) { const now = Date.now(), at = g.at && now - g.at.t < 120000 && g.at.acc <= 200 ? g.at : null, moved = at && (!g.told?.at || metres([g.told.at.lat, g.told.at.lon], [at.lat, at.lon]) > Math.max(25, at.acc)), first = at && !g.told?.at;
  if (!force && !first && g.told && now - g.told.t < (moved ? 15000 : 60000) || g.telling) return; g.telling = true;
  try { await api('phone_tag', {pet: g.pet, near: g.near, tag: g.name, battery: g.battery, rings: g.rings, lat: at?.lat ?? null, lon: at?.lon ?? null, accuracy: at?.acc ?? null}); g.told = {t: now, at: at || g.told?.at}; g.error = ''; } catch (e) { g.error = e.message; } finally { g.telling = false; } if (g.near && !g.error && g.at && !g.told?.at) tell(g); }     // the first position goes out at once
setInterval(() => { for (const g of TAGS.values()) if (g.near) tell(g); else if (g.unsaid) tell(g, true).then(() => g.unsaid = !!g.error); }, 10000);

// --- the tag ---
const btError = e => ({NotFoundError: 'No tag was chosen.', SecurityError: 'This browser blocks Bluetooth on this page.', NotAllowedError: 'Bluetooth is not allowed for this site. Allow it in the browser settings.', NetworkError: 'The tag did not answer. Hold it close, press its button, and disconnect it from its own app or any other phone.', InvalidStateError: 'Bluetooth is off. Switch it on.', TimeoutError: 'The tag did not answer in time. Hold it close and try again.'})[e.name] || e.message;
const within = (p, ms) => Promise.race([p, new Promise((_, no) => setTimeout(() => no(Object.assign(Error('time'), {name: 'TimeoutError'})), ms))]);
async function attach(g) { const s = await within(g.dev.gatt.connect(), 20000); if (g.off) { g.dev.gatt.disconnect(); return; }
  try { const c = await (await s.getPrimaryService('battery_service')).getCharacteristic('battery_level'), take = v => { const n = v.getUint8(0); if (n <= 100) { if (n <= 20 && !(g.battery <= 20)) toast(`The tag of ${g.dog} is at ${n}%. Change its battery soon.`, true); g.battery = n; live && live(); } }; take(await within(c.readValue(), 5000));
    if (c.properties.notify) { c.addEventListener('characteristicvaluechanged', e => take(e.target.value)); await within(c.startNotifications(), 5000); } } catch { g.battery ??= null; }
  try { g.bell = await (await s.getPrimaryService('immediate_alert')).getCharacteristic('alert_level'); g.rings = true; } catch { g.bell = null; g.rings = false; }
  if (!g.dev.gatt.connected) throw Object.assign(Error('gone'), {name: 'NetworkError'}); g.near = true; g.alarmed = false; g.unsaid = false; watchHere(); await tell(g, true); live && live(); }
// A short gap is normal, so the alarm waits 20 seconds while it keeps trying to reach the tag.
async function gone(g) { if (g.off || g.chasing) return; g.chasing = true; g.near = false; const since = Date.now(); watchHere(); live && live();
  const alarm = setTimeout(() => { if (g.off || g.near) return; g.alarmed = true; g.unsaid = true; tell(g, true).then(() => g.unsaid = !!g.error); toast(`${g.dog} is out of reach!`, true); navigator.vibrate?.([400, 200, 400, 200, 800]); beep();
    if ('Notification' in window && Notification.permission === 'granted') try { new Notification('Pet247', {body: `${g.dog} is out of reach`, icon: '/img/icon.png'}); } catch {} live && live(); }, 20000);
  while (!g.off && !g.near) { try { await attach(g); } catch { await new Promise(r => setTimeout(r, Date.now() - since < 60000 ? 1500 : 6000)); } }
  clearTimeout(alarm); if (!g.off && Date.now() - since > 20000) toast(`${g.dog} is back in reach`); g.chasing = false; if (!g.off && !g.dev.gatt.connected) gone(g); }
let sound = null;
function beep() { try { for (let i = 0; i < 6; i++) { const o = sound.createOscillator(), v = sound.createGain(), t = sound.currentTime + i * .4; o.frequency.value = i % 2 ? 880 : 660; v.gain.value = .25; o.connect(v).connect(sound.destination); o.start(t); o.stop(t + .25); } } catch {} }
function letGo(g) { g.off = true; g.near = false; TAGS.delete(g.pet); try { g.dev.gatt.disconnect(); } catch {} watchHere(); }
function dropTags() { for (const g of [...TAGS.values()]) letGo(g); }

// --- what this phone can do ---
async function phoneCan() { const bt = navigator.bluetooth, on = bt ? await bt.getAvailability?.().catch(() => true) ?? true : false, apple = /iPhone|iPad/.test(navigator.userAgent) || /Mac/.test(navigator.userAgent) && navigator.maxTouchPoints > 1, ok = b => b ? 'works' : 'no', mine = await navigator.getBattery?.().catch(() => null);
  return {bt: !!bt && on, rows: [['Pair Bluetooth tags', ok(bt && on), bt ? on ? '' : 'This browser cannot reach Bluetooth. Switch Bluetooth on, open Pet247 in Chrome or Edge, then reload.' : apple ? 'Apple does not allow this in the browser. Use an Android phone with Chrome, or the laptop.' : 'This browser cannot. Use Chrome or Edge.'],
    ['Its own GPS', navigator.geolocation ? here?.denied ? 'no' : here ? 'works' : 'unknown' : 'no', here?.denied ? 'You did not allow location for this site. Allow it in the browser settings.' : navigator.geolocation ? 'Press Test this phone to measure it.' : ''], ['Its own internet', ok(navigator.onLine), navigator.connection?.effectiveType ? `Speed class ${navigator.connection.effectiveType}` : ''],
    ['Keep the screen on', ok('wakeLock' in navigator), 'wakeLock' in navigator ? '' : 'Set the screen to stay on by hand.'], ['Vibrate as alarm', ok('vibrate' in navigator && navigator.maxTouchPoints > 0)], ['Work while closed or in your pocket', 'no', 'A website stops when the screen is off. Keep Pet247 open.'], ...(mine ? [['This device\'s battery', 'works', Math.round(mine.level * 100) + '%']] : [])]}; }

pages.compare = () => { page.innerHTML = `<div class="top"><h1>Which device do I need?</h1></div>${waysHtml()}`; };
pages.devices = async () => { page.innerHTML = '<div class="top"><h1>Devices</h1><a class="btn" href="#compare">Compare devices</a></div><div id="dn"></div><div class="split"><div class="stack"><div class="card"><h2>Tags on this phone</h2><p class="dim">Clip a Bluetooth tag to the collar and connect it here. Your phone\'s own internet and GPS do the rest. GPS trackers with a SIM do not connect here: use Trackers below.</p><div id="dt"></div></div><div class="card"><h2>Trackers</h2><div id="dk"></div></div></div><div class="stack"><div class="card"><div class="between"><h2>This phone</h2><button data-act="testphone">Test this phone</button></div><div id="dp"></div></div></div></div>'; let can = await phoneCan(); if (!$('#dp')) return;
  const cap = async () => { can = await phoneCan(); if ($('#dp')) $('#dp').innerHTML = can.rows.map(r => canRow(...r)).join(''); }; await cap(); let sig = '';
  live = () => { if (!$('#dt')) return; const lost = [...TAGS.values()].filter(g => g.alarmed && !g.near), any = [...TAGS.values()].some(g => g.near);
    $('#dn').innerHTML = lost.map(g => `<div class="note urgent"><b>${esc(g.dog)} is out of reach.</b> Pet247 keeps trying. ${g.at ? 'The last place is on the map.' : ''} <a class="btn" href="#pet/${g.pet}">Open</a></div>`).join('') + (any ? `<div class="note plain">${here?.denied ? 'Connected, but this phone does not share its position. Allow location for this site.' : 'Keep Pet247 open and the screen on.'}</div>` : '');
    $('#dt').innerHTML = S.pets.filter(p => p.adoption !== 'adopted').map(p => { const g = TAGS.get(p.uid), k = S.tags.find(t => t.pet === p.uid), lap = S.laptops.flatMap(l => l.tags || []).find(t => t.pet === p.uid);
      return `<div class="alert"><div class="between"><b>${esc(p.name)}</b>${g ? `<span class="pill ${g.near ? 'good' : 'bad'}">${g.near ? 'Connected' : 'Looking for it'}</span>` : ''}</div><div class="dim small">${g ? `${esc(g.name)}${g.battery != null ? `, battery ${g.battery}%` : ', does not share its battery'}${g.rings ? '' : ', cannot ring'}${g.at ? `, position accurate to about ${Math.round(g.at.acc)} m` : ''}${g.error ? `. Not saved: ${esc(g.error)}` : ''}` : k ? `${k.near && Date.now() / 1000 - k.seen < 180 ? 'With' : 'Last with'} ${k.phone ? esc(k.phone) + '\'s' : 'a'} phone, ${ago(k.seen)}${k.battery != null ? `, battery ${k.battery}%` : ''}` : lap ? `Tag heard by your laptop${lap.battery != null ? `, battery ${lap.battery}%` : ''}` : 'No tag yet'}</div>
        <div class="row" style="margin-top:8px">${g ? `${g.rings ? `<button data-act="ringtag" data-id="${p.uid}" ${g.near ? '' : 'disabled'}>Ring</button>` : ''}<button data-act="droptag" data-id="${p.uid}">Disconnect</button>` : `<button class="${k ? '' : 'main'}" data-act="pairtag" data-id="${p.uid}" ${can.bt ? '' : 'disabled'}>${k ? 'Connect again' : 'Connect a tag'}</button>${k ? `<button data-act="forgettag" data-id="${p.uid}">Forget</button>` : ''}`}</div></div>`; }).join('') || '<button class="main" data-act="addpet">Add a dog first</button>';
    const now = JSON.stringify([S.trackers, S.texts, S.pets.map(p => [p.name, p.adoption])]); if (now !== sig) { sig = now; $('#dk').innerHTML = S.trackers.map(t => `${trackerRow(t)}${t.can ? `<details><summary>What it can and cannot do</summary>${t.can.map(c => canRow(c[0], c[1])).join('')}</details>` : ''}`).join('') + S.pets.filter(p => p.adoption !== 'adopted').map(p => `<div class="alert"><b>${esc(p.name)}</b>${textRow(p)}</div>`).join(''); } }; live(); pages.devices.cap = cap; };

Object.assign(acts, {
  pairtag: async d => { const p = pet(d.id); if (!navigator.bluetooth) throw Error('This browser cannot use Bluetooth. Use Chrome on Android.'); sound ??= new (window.AudioContext || window.webkitAudioContext)(); sound.resume?.(); let dev;
    try { dev = await navigator.bluetooth.requestDevice({acceptAllDevices: true, optionalServices: ['battery_service', 'immediate_alert', 'link_loss', 'device_information']}); } catch (e) { throw Error(btError(e)); }
    const other = [...TAGS.values()].find(g => g.dev.id === dev.id); if (other) throw Error(`That tag already belongs to ${other.dog}.`);
    const g = {dev, pet: p.uid, dog: p.name, name: (dev.name || 'Bluetooth tag').slice(0, 60), near: false, battery: null, rings: null}; toast('Connecting');
    try { await attach(g); } catch (e) { g.off = true; watchHere(); try { dev.gatt.disconnect(); } catch {} throw Error(btError(e)); }
    TAGS.set(p.uid, g); dev.addEventListener('gattserverdisconnected', () => gone(g)); if (!dev.gatt.connected) gone(g); watchHere(); toast(`${p.name}'s tag is connected`); await refresh(); live && live(); },
  ringtag: async d => { const g = TAGS.get(d.id); try { await g.bell.writeValueWithoutResponse(new Uint8Array([2])); await new Promise(r => setTimeout(r, 6000)); await g.bell.writeValueWithoutResponse(new Uint8Array([0])); } catch (e) { throw Error(btError(e)); } },
  droptag: async d => { const g = TAGS.get(d.id); if (g) letGo(g); await refresh(); live && live(); }, forgettag: d => sure('Forget this tag?', 'You can connect it again at any time.', () => api('forget_tag', {pet: d.id}), 'Forget'),
  testphone: async () => { const rows = [], t0 = performance.now(); try { await api('my_state', {t: team}); rows.push(['Internet', 'works', `Pet247 answered in ${Math.round(performance.now() - t0)} ms.`]); } catch (e) { rows.push(['Internet', 'no', e.message]); }
    toast('Measuring your position, up to 20 seconds'); const at = await new Promise(r => navigator.geolocation ? navigator.geolocation.getCurrentPosition(p => r(p.coords), r, {enableHighAccuracy: true, timeout: 20000, maximumAge: 0}) : r({code: 0}));
    rows.push(at.latitude != null ? ['Position', at.accuracy <= 50 ? 'works' : 'unknown', `Accurate to about ${Math.round(at.accuracy)} m.${at.accuracy > 50 ? ' That is rough. Go outside, or use a phone with GPS.' : ''}`] : ['Position', 'no', at.code === 1 ? 'Not allowed. Allow location for this site in the browser settings.' : 'No position found. Go outside and try again.']);
    const c = await phoneCan(); rows.push(c.rows[0]); info('Test of this phone', rows.map(r => canRow(...r)).join('')); }
});
document.addEventListener('visibilitychange', () => { if (!document.hidden && TAGS.size) { awake = null; watchHere(); } });
