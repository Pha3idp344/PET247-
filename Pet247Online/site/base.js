'use strict';
const $ = s => document.querySelector(s), page = $('#page'), dlg = $('#dlg');
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
let B = [], bmap = {};
let toastT;
function toast(t, bad) { const e = $('#toast'); e.textContent = t; e.className = 'show' + (bad ? ' bad' : ''); clearTimeout(toastT); toastT = setTimeout(() => e.className = '', bad ? 6000 : 3000); }
const ago = ts => { if (!ts) return 'never'; const s = Math.max(0, Date.now() / 1000 - ts); return s < 60 ? 'just now' : s < 3600 ? `${s / 60 | 0} min ago` : s < 86400 ? `${s / 3600 | 0} h ago` : `${s / 86400 | 0} days ago`; };
const when = ts => new Date(ts * 1000).toLocaleString([], {dateStyle: 'medium', timeStyle: 'short'});
const age = b => { if (!b) return ''; const m = Math.floor((Date.now() - new Date(b)) / 2629800000); return m < 24 ? `${m} months` : `${m / 12 | 0} years`; };
const range = (o, u) => o ? (o.min === o.max ? `${o.min} ${u}` : `${o.min}–${o.max} ${u}`) : '–';
const today = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
const breedImg = (id, s = 'thumb') => bmap[id]?.image ? `/breeds/${id}_${s}.jpg` : '/img/icon.png';
const jpg = s => 'data:image/jpeg;base64,' + s;
const loadBreeds = async () => { B = (await (await fetch('/breeds.json')).json()).breeds; bmap = Object.fromEntries(B.map(b => [b.id, b])); };
// Reads public pages without signing in.
async function ask(name, args) {
  let r; try { r = await fetch(`${PET247.url}/rest/v1/rpc/${name}`, {method: 'POST', headers: {apikey: PET247.key, 'Content-Type': 'application/json'}, body: JSON.stringify(args)}); } catch { throw Error('No internet connection.'); }
  const t = await r.text(), d = t ? JSON.parse(t) : null; if (!r.ok) throw Error(d?.message || 'Something went wrong. Please try again.'); return d;
}
