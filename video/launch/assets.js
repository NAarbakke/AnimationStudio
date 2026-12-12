// Fetches the assets the Blender launch film uses into video/out/launch-work/assets/ (files already on disk are kept):
//   node video/launch/assets.js
// Earth from altitude: Solar System Scope's 8k day, night-lights and cloud maps (CC BY 4.0, credit "Solar System Scope",
// solarsystemscope.com/textures), built on NASA Blue Marble / Black Marble imagery. Near the pad: Poly Haven scans (CC0).
import { createWriteStream, existsSync, mkdirSync, renameSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const dir = join(root, 'video/out/launch-work/assets');
mkdirSync(dir, { recursive: true });

const EARTH = ['8k_earth_daymap.jpg', '8k_earth_nightmap.jpg', '8k_earth_clouds.jpg'];
const TEXTURES = [
  { id: 'concrete_floor_worn_001', res: '4k', maps: ['Diffuse', 'nor_gl', 'Rough'] },  // the pad apron and mount
  { id: 'aerial_grass_rock', res: '4k', maps: ['Diffuse', 'nor_gl', 'Rough'] },        // coastal scrub round the pad
  { id: 'coast_sand_01', res: '4k', maps: ['Diffuse', 'nor_gl', 'Rough'] },            // the beach east of the pad
];

const UA = { 'User-Agent': 'launch-film-asset-fetch' };
async function get(url, file) {
  if (existsSync(file)) return;
  const r = await fetch(url, { headers: UA }); if (!r.ok) throw new Error(`${url}: ${r.status}`);
  await pipeline(Readable.fromWeb(r.body), createWriteStream(file + '.part'));
  renameSync(file + '.part', file);
  console.log(`  ${file}`);
}
for (const f of EARTH) await get(`https://www.solarsystemscope.com/textures/download/${f}`, join(dir, f));
for (const t of TEXTURES) {
  const r = await fetch(`https://api.polyhaven.com/files/${t.id}`, { headers: UA }); if (!r.ok) throw new Error(`${t.id}: ${r.status}`);
  const f = await r.json();
  for (const m of t.maps) {
    const e = f[m][t.res], fmt = e.jpg ? 'jpg' : 'png';
    await get(e[fmt].url, join(dir, `${t.id}_${m.toLowerCase()}_${t.res}.${fmt}`));
  }
}
console.log(`assets in ${dir}`);
