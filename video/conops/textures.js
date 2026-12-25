// Packs the Poly Haven scans the Cycles ConOps film uses (CC0) for the browser film: site/public/textures/conops/.
//   node video/x12/assets.js && node video/launch/assets.js     # the originals, git-ignored
//   node video/conops/textures.js
// sky.jpg is the upper half of the HDRI, turned so its sun stands in the middle column, stored as (radiance / peak)^(1/2.2);
// site/src/conops/sky.json has the peak, the sun's elevation and the light the sky gives, which the page needs to light the scene to match.
import { spawnSync } from 'node:child_process';
import { mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import ffmpeg from 'ffmpeg-static';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..'), out = join(root, 'site/public/textures/conops');
const X12 = join(root, 'video/out/work/x12/assets'), LAUNCH = join(root, 'video/out/work/launch/assets');
const PEAK = 6; // radiance kept in the picture, in units of the horizon's; the sun itself is drawn by the page
mkdirSync(out, { recursive: true });
const run = (args, input) => { const r = spawnSync(ffmpeg, ['-y', '-loglevel', 'error', ...args], { input, stdio: [input ? 'pipe' : 'ignore', 'inherit', 'inherit'], maxBuffer: 1 << 30 }); if (r.status !== 0) throw new Error('ffmpeg failed'); };

/** Radiance .hdr with run-length coded scanlines -> { w, h, px: Float32Array rgb } */
function readHDR(file) {
  const b = readFileSync(file); let at = 0;
  const line = () => { const e = b.indexOf(10, at), s = b.toString('latin1', at, e); at = e + 1; return s; };
  while (line() !== '');
  const [, h, , w] = line().split(' ').map(Number), px = new Float32Array(w * h * 3), row = new Uint8Array(w * 4);
  for (let y = 0; y < h; y++) {
    if (b[at] !== 2 || b[at + 1] !== 2) throw new Error('not a run-length coded HDR');
    at += 4;
    for (let c = 0; c < 4; c++) for (let x = 0; x < w;) { let n = b[at++]; if (n > 128) { n -= 128; row.fill(b[at++], c * w + x, c * w + x + n); } else { row.set(b.subarray(at, at + n), c * w + x); at += n; } x += n; }
    for (let x = 0; x < w; x++) { const f = 2 ** (row[3 * w + x] - 136), i = (y * w + x) * 3; px[i] = row[x] * f; px[i + 1] = row[w + x] * f; px[i + 2] = row[2 * w + x] * f; }
  }
  return { w, h, px };
}

const { w, h, px } = readHDR(join(X12, 'table_mountain_1_puresky_8k.hdr')), half = h / 2;
const lum = i => 0.2126 * px[i] + 0.7152 * px[i + 1] + 0.0722 * px[i + 2];
let best = 0, sun = 0; for (let i = 0; i < w * half; i++) if (lum(i * 3) > best) { best = lum(i * 3); sun = i; }
const su = sun % w, elevation = (0.5 - (Math.floor(sun / w) + 0.5) / h) * Math.PI;
// the horizon's radiance is the unit; the sky's and the sun's shares of the light falling on level ground
const horizon = [0, 0, 0]; let n = 0;
for (let y = Math.floor(h * 0.455); y < h * 0.495; y++) for (let x = 0; x < w; x += 4) { const off = Math.abs(((x - su + 1.5 * w) % w) - w / 2) / w; if (off < 0.12) continue; const i = (y * w + x) * 3; for (let c = 0; c < 3; c++) horizon[c] += px[i + c]; n++; }
const unit = (0.2126 * horizon[0] + 0.7152 * horizon[1] + 0.0722 * horizon[2]) / n;
const skyE = [0, 0, 0], sunE = [0, 0, 0], ds = (2 * Math.PI / w) * (Math.PI / h);
for (let y = 0; y < half; y++) { const el = (0.5 - (y + 0.5) / h) * Math.PI, k = ds * Math.cos(el); for (let x = 0; x < w; x++) { const i = (y * w + x) * 3; for (let c = 0; c < 3; c++) { const v = px[i + c] / unit, keep = Math.min(v, PEAK); skyE[c] += keep * k * Math.sin(el); sunE[c] += (v - keep) * k; } } }
const enc = Buffer.alloc(w * half * 3);
for (let y = 0; y < half; y++) for (let x = 0; x < w; x++) { const s = (y * w + (x + su + w / 2) % w) * 3, d = (y * w + x) * 3; for (let c = 0; c < 3; c++) enc[d + c] = 255 * (Math.min(px[s + c] / unit, PEAK) / PEAK) ** (1 / 2.2) + 0.5; }
run(['-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', `${w}x${half}`, '-i', '-', '-pix_fmt', 'yuvj444p', '-q:v', '3', join(out, 'sky.jpg')], enc);
const r3 = a => a.map(v => +v.toFixed(4));
writeFileSync(join(root, 'site/src/conops/sky.json'), JSON.stringify({ peak: PEAK, elevation: +elevation.toFixed(5), horizon: r3(horizon.map(v => v / n / unit)), skyIrradiance: r3(skyE), sunIrradiance: r3(sunE) }, null, 1) + '\n');

for (const [dir, id, size, name] of [[X12, 'aerial_rocks_04', 2048, 'rocks'], [X12, 'rock_face_03', 1024, 'face'], [X12, 'aerial_grass_rock', 2048, 'tundra'], [LAUNCH, 'concrete_floor_worn_001', 1024, 'concrete']])
  run(['-i', join(dir, `${id}_diffuse_4k.jpg`), '-vf', `scale=${size}:${size}:flags=lanczos`, '-q:v', '4', join(out, `${name}.jpg`)]);
for (const f of ['sky', 'rocks', 'face', 'tundra', 'concrete']) console.log(`${f}.jpg ${(statSync(join(out, `${f}.jpg`)).size / 1e6).toFixed(2)} MB`);
console.log(readFileSync(join(root, 'site/src/conops/sky.json'), 'utf8'));
