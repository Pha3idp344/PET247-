// Collects everything the website needs into dist/
import {cp, rm, readdir, mkdir} from 'node:fs/promises';
await mkdir('dist', {recursive: true});
for (const f of await readdir('dist')) if (f !== '.vercel') await rm('dist/' + f, {recursive: true, force: true});     // .vercel remembers which project to publish to
await cp('site', 'dist', {recursive: true}); await mkdir('dist/breeds'); let n = 0;
for (const f of await readdir('../Pet247Control/data/breed_images')) if (/_(thumb|medium)\.jpg$/.test(f)) { await cp('../Pet247Control/data/breed_images/' + f, 'dist/breeds/' + f); n++; }
console.log(n + ' breed photos, website ready in dist');
