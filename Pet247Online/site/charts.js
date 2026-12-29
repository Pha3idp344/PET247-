'use strict';
const short = d => `${d.slice(8)}/${d.slice(5, 7)}`;
function bars(rows, key, unit) {
  const val = d => d[key], W = 640, H = 190, max = Math.max(1, ...rows.map(d => val(d) || 0)), top = max * 1.08, w = (W - 50) / rows.length, y = v => H - 24 - v / top * (H - 40), every = Math.ceil(rows.length / 8);
  const step = 10 ** Math.floor(Math.log10(max)), t = max / step > 5 ? step * 2 : max / step > 2 ? step : step / 2, ticks = []; for (let v = 0; v <= max; v += t) ticks.push(v);
  return `<div class="chart"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${unit} per day">${ticks.map(v => `<line x1="46" x2="${W}" y1="${y(v)}" y2="${y(v)}" stroke="#2b3936"/><text x="40" y="${y(v) + 4}" text-anchor="end">${v.toLocaleString()}</text>`).join('')}
  ${rows.map((d, i) => { const x = 50 + i * w, bw = Math.min(24, w - 4), h = H - 24 - y(val(d) || 0), r = Math.min(4, h), px = x + (w - bw) / 2;
    return `<g data-tip="${d.day}: ${val(d) == null ? 'no data' : val(d).toLocaleString() + ' ' + unit}"><rect x="${x}" y="0" width="${w}" height="${H}" fill="transparent"/>${h > 0 ? `<rect class="bar" x="${px}" y="${y(val(d))}" width="${bw}" height="${h}" rx="${r}"/><rect class="bar" x="${px}" y="${H - 24 - Math.min(r, h)}" width="${bw}" height="${Math.min(r, h)}"/>` : ''}${i % every ? '' : `<text x="${x + w / 2}" y="${H - 7}" text-anchor="middle">${short(d.day)}</text>`}</g>`; }).join('')}</svg><div class="tip"></div></div>
  <details class="small"><summary class="dim">Show as table</summary><table>${rows.map(d => `<tr><td>${d.day}</td><td>${val(d)?.toLocaleString() ?? 'no data'}</td></tr>`).join('')}</table></details>`;
}
function weightLine(rows, w) {
  const W = 640, H = 200, t = rows.map(r => +new Date(r.day)), lo0 = Math.min(...rows.map(r => r.value), w ? w.min : 1e9), hi0 = Math.max(...rows.map(r => r.value), w ? w.max : 0), pad = Math.max(.5, (hi0 - lo0) * .15), lo = lo0 - pad, hi = hi0 + pad;
  const x = v => t.length < 2 || t[0] === t.at(-1) ? 340 : 60 + (v - t[0]) / (t.at(-1) - t[0]) * (W - 90), y = v => H - 26 - (v - lo) / (hi - lo) * (H - 40);
  return `<div class="chart"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Weight over time">${w ? `<rect x="50" width="${W - 50}" y="${y(w.max)}" height="${y(w.min) - y(w.max)}" fill="#1e2a27"/><text x="56" y="${y(w.max) + 14}">Breed range ${range(w, 'kg')}</text>` : ''}
    ${[lo0, hi0].filter((v, i, a) => !i || v !== a[0]).map(v => `<text x="44" y="${y(v) + 4}" text-anchor="end">${v}</text>`).join('')}<polyline fill="none" stroke="#2fd085" stroke-width="2" points="${rows.map((r, i) => `${x(t[i])},${y(r.value)}`).join(' ')}"/>
    ${rows.map((r, i) => `<g data-tip="${r.day}: ${r.value} kg"><circle cx="${x(t[i])}" cy="${y(r.value)}" r="14" fill="transparent"/><circle class="dot" cx="${x(t[i])}" cy="${y(r.value)}" r="4.5"/></g>`).join('')}<text x="${x(t[0])}" y="${H - 6}" text-anchor="middle">${short(rows[0].day)}</text>${t[0] !== t.at(-1) ? `<text x="${x(t.at(-1))}" y="${H - 6}" text-anchor="middle">${short(rows.at(-1).day)}</text>` : ''}</svg><div class="tip"></div></div>
    <details class="small"><summary class="dim">Show as table</summary><table>${rows.map(r => `<tr><td>${r.day}</td><td>${r.value} kg</td></tr>`).join('')}</table></details>`;
}
