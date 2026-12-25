// Fetches the CC0 assets the Blender field film uses from Poly Haven (polyhaven.com, public domain) into video/out/work/skyfall/assets/.
//   node video/skyfall/field/assets.js        files already on disk are kept
// The sky is a photographed HDRI (sun and fair-weather cumulus, ground removed); the soil scan dresses the field close up.
import { createWriteStream, existsSync, mkdirSync, renameSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const dir = join(root, 'video/out/work/skyfall/assets');
mkdirSync(dir, { recursive: true });

const HDRI = { id: 'kloofendal_38d_partly_cloudy_puresky', res: '8k' };
const TEXTURES = [
  { id: 'brown_mud_dry', res: '4k', maps: ['Diffuse', 'nor_gl', 'Rough'] },  // 1.3 m tile: dry crumbly soil between the rows
];

const UA = { 'User-Agent': 'field-film-asset-fetch' };
async function files(id) { const r = await fetch(`https://api.polyhaven.com/files/${id}`, { headers: UA }); if (!r.ok) throw new Error(`${id}: ${r.status}`); return r.json(); }
async function get(url, file) {
  if (existsSync(file)) return;
  const r = await fetch(url, { headers: UA }); if (!r.ok) throw new Error(`${url}: ${r.status}`);
  await pipeline(Readable.fromWeb(r.body), createWriteStream(file + '.part'));
  renameSync(file + '.part', file);
  console.log(`  ${file}`);
}

const h = await files(HDRI.id);
await get(h.hdri[HDRI.res].hdr.url, join(dir, `${HDRI.id}_${HDRI.res}.hdr`));
for (const t of TEXTURES) {
  const f = await files(t.id);
  for (const m of t.maps) {
    const e = f[m][t.res], fmt = e.jpg ? 'jpg' : 'png';
    await get(e[fmt].url, join(dir, `${t.id}_${m.toLowerCase()}_${t.res}.${fmt}`));
  }
}
console.log(`assets in ${dir}`);
