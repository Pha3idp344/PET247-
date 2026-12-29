'use strict';
const code = new URLSearchParams(location.search).get('c') || '', brand = t => `<div class="brand"><img src="/img/logo.png" alt="Pet247"><span>${esc(t)}</span></div>`, tel = p => 'tel:' + String(p).replace(/[^\d+]/g, '');
const gone = t => page.innerHTML = brand('') + `<div class="card"><h1>${t}</h1></div>`;
async function find() {
  const d = await ask('lost_page', {code}); if (!d) return gone('This dog is not marked as lost any more. Thank you for looking.');
  document.title = `Lost: ${d.name} | Pet247`;
  page.innerHTML = `<div class="sheet poster">${brand('Lost dog')}<h1>LOST DOG</h1><img src="${d.photo ? jpg(d.photo) : breedImg(d.breed, 'medium')}" alt="${esc(d.name)}">${d.photo ? '' : '<small>Breed photo, not the dog itself.</small>'}<h2>${esc(d.name)}</h2><p>${esc([bmap[d.breed]?.name, d.sex].filter(Boolean).join(', '))}</p><p>Missing since ${when(d.since)}</p>${d.info ? `<p>${esc(d.info)}</p>` : ''}${d.phone ? `<p class="phone"><a href="${esc(tel(d.phone))}" style="color:#0b6b43">${esc(d.phone)}</a></p>` : ''}</div>
    <div class="note" style="margin:16px 0"><b>Do not chase.</b> A frightened dog runs. Stay still, talk softly, and tell the owner where you are.</div>
    <form class="card" id="f"><h2>I have seen this dog</h2><label>What did you see, and where?<textarea name="text" rows="3" required minlength="3" maxlength="500"></textarea></label><label>Your phone or email (optional)<input name="contact" maxlength="80"></label>
    <p><button type="button" id="loc">Add my position</button> <span class="small dim" id="lt">Helps most if the dog is near you now.</span></p><button class="main">Send to the owner</button></form>`;
  let at = null; $('#loc').onclick = () => navigator.geolocation?.getCurrentPosition(p => { at = p.coords; $('#lt').textContent = `Position added, within about ${Math.round(at.accuracy)} m.`; }, () => toast('Your phone did not share its position. Describe the place instead.', true), {enableHighAccuracy: true, timeout: 15000});
  $('#f').onsubmit = async e => { e.preventDefault(); const f = new FormData(e.target), b = e.target.querySelector('.main'); b.disabled = true;
    try { await ask('report_sighting', {code, text: f.get('text'), contact: f.get('contact'), lat: at?.latitude ?? null, lon: at?.longitude ?? null}); $('#f').innerHTML = '<h2>Thank you</h2><p>The owner can see your message now.</p>'; } catch (x) { toast(x.message, true); b.disabled = false; } };
}
async function adopt() {
  const d = await ask('adopt_page', {code}); if (!d) return gone('This page is not available.'); document.title = `Adopt from ${d.name} | Pet247`;
  page.innerHTML = `${brand(d.name)}<h1 style="margin-bottom:6px">Dogs looking for a home</h1><p class="dim">${esc(d.name)}${d.phone ? `, <a href="${esc(tel(d.phone))}">${esc(d.phone)}</a>` : ''}</p><div class="stack">${d.dogs.map(p => `<article class="card"><img class="hero" id="p${esc(p.id)}" src="${breedImg(p.breed, 'medium')}" alt="${esc(p.name)}">${p.photo ? '' : '<div class="small dim">Breed photo, not the dog itself.</div>'}<h2 style="margin:12px 0 4px;font-size:20px">${esc(p.name)}</h2><p class="dim">${esc([bmap[p.breed]?.name || 'Mixed breed', p.sex, age(p.born)].filter(Boolean).join(', '))}</p>${p.story ? `<p style="white-space:pre-wrap">${esc(p.story)}</p>` : ''}${bmap[p.breed] ? `<a href="/#breed/${esc(p.breed)}">About the breed</a>` : ''}</article>`).join('') || '<div class="card"><p>No dog is looking for a home right now.</p></div>'}</div>`;
  for (const p of d.dogs.filter(p => p.photo)) ask('adopt_photo', {code, pet: p.id}).then(j => { if (j) $('#p' + CSS.escape(p.id)).src = jpg(j); }).catch(() => {});
}
loadBreeds().then(page.dataset.page === 'find' ? find : adopt).catch(e => gone(esc(e.message)));
