// Bakes the ConOps film (site/src/conops/main.js) for Blender: the choreography stays in the film, Blender only renders it.
//   node video/conops/bake.js [--force]   -> video/out/work/conops/bake/{scene.json, meshes.bin, frames.bin, puffs.bin, rocks.bin}
// Everything in three.js's frame (Y up, metres); blender/burevestnik/conops_film.py turns it into Blender's (Z up).
//   meshes.bin  per mesh: positions, normals, colours (float32 x3 each), then indices (uint32); offsets in scene.meshes. A mesh
//               hangs on a mover (its nearest moving ancestor) and is baked into that mover's frame; mover -1 stands still
//   frames.bin  float32, scene.frameFloats a frame: see scene.layout
//   puffs.bin   every smoke puff's birth state (14 floats), evaluated in closed form per frame by the Blender script
import { existsSync, mkdirSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
import { createServer } from 'vite';

const here = dirname(fileURLToPath(import.meta.url)), root = resolve(here, '../..');
const out = join(root, 'video/out/work/conops/bake'), FPS = 24;
mkdirSync(out, { recursive: true });
const srcs = ['site/src/conops/main.js', 'site/src/conops/arctic.js', 'site/public/models/burevestnik.glb'].map(f => statSync(join(root, f)).mtimeMs);
const last = join(out, 'frames.bin');
if (existsSync(last) && statSync(last).mtimeMs > Math.max(...srcs) && !process.argv.includes('--force')) { console.log(`bake up to date (${out}); --force to redo it`); process.exit(0); }

const server = await (await createServer({ configFile: join(root, 'vite.config.ts'), logLevel: 'warn', server: { hmr: false, watch: null } })).listen();
const browser = await chromium.launch({ channel: 'chrome', args: ['--ignore-gpu-blocklist', '--enable-gpu', '--use-angle=d3d11'] });
try {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  page.on('pageerror', e => console.error(`[page] ${e.message}`));
  await page.goto(new URL('conops.html?film&overlay', server.resolvedUrls.local[0]).href, { waitUntil: 'load' });
  await page.waitForFunction(() => window.__bake && window.__film, null, { timeout: 120_000 });
  await page.evaluate(() => window.__film.ready);

  const got = await page.evaluate(() => {
    const K = window.__bake, { THREE, V } = K;
    const b64 = a => { let s = ''; const u = new Uint8Array(a.buffer, a.byteOffset, a.byteLength); for (let i = 0; i < u.length; i += 32768) s += String.fromCharCode(...u.subarray(i, i + 32768)); return btoa(s); };
    K.seek(0);
    const movers = { root: V.root, wing_0: V.wings[0], wing_1: V.wings[1], fin: V.fin, stab_0: V.stabs[0], stab_1: V.stabs[1], kicker: V.kicker, srb_0: V.srbs[0], srb_1: V.srbs[1], comp: V.comp, turb: V.turb, cover: K.cover };
    const names = Object.keys(movers), index = new Map(names.map((n, i) => [movers[n], i]));
    const matName = new Map(Object.entries(K.MAT).map(([k, m]) => [m, k]));
    const meshes = [], chunks = [], rocks = []; let bytes = 0;
    const put = a => { chunks.push(new Uint8Array(a.buffer, a.byteOffset, a.byteLength)); bytes += a.byteLength; };
    K.scene.traverse(o => {
      if (!o.isMesh || o.material.isShaderMaterial || !o.geometry.getAttribute('position')) return;
      const key = matName.get(o.material) ?? (o === V.nozGlow ? 'nozGlow' : 'black');
      let a = o; while (a && !index.has(a)) a = a.parent;
      const inner = (() => { for (let p = o; p; p = p.parent) if (p === V.inner) return true; return false; })();
      const g = o.geometry, pos = g.getAttribute('position'), nor = g.getAttribute('normal'), col = g.getAttribute('color'), idx = g.index;
      const base = a ? new THREE.Matrix4().copy(a.matrixWorld).invert().multiply(o.matrixWorld) : o.matrixWorld.clone();
      const inst = o.isInstancedMesh ? o.count : 1;
      if (key === 'rock') { // one unit rock each, scattered by matrices
        const M = [], C = [];
        for (let i = 0; i < inst; i++) { const m = new THREE.Matrix4(), c = new THREE.Color(); o.getMatrixAt(i, m); o.getColorAt(i, c); M.push(...m.elements); C.push(c.r); }
        rocks.push({ count: inst, data: [...M, ...C], mesh: meshes.length });
      }
      const ms = key === 'rock' || !o.isInstancedMesh ? [key === 'rock' ? new THREE.Matrix4() : base] : Array.from({ length: inst }, (_, i) => { const m = new THREE.Matrix4(); o.getMatrixAt(i, m); return base.clone().multiply(m); });
      const n = pos.count, ni = idx ? idx.count : n, P = new Float32Array(n * ms.length * 3), N = new Float32Array(n * ms.length * 3), C = new Float32Array(n * ms.length * 3).fill(1), I = new Uint32Array(ni * ms.length);
      const v = new THREE.Vector3(), nm = new THREE.Matrix3();
      ms.forEach((m, k) => {
        nm.getNormalMatrix(m);
        const flip = m.determinant() < 0;
        for (let i = 0; i < n; i++) {
          v.fromBufferAttribute(pos, i).applyMatrix4(m).toArray(P, (k * n + i) * 3);
          if (nor) v.fromBufferAttribute(nor, i).applyMatrix3(nm).normalize().toArray(N, (k * n + i) * 3);
          if (col) { C[(k * n + i) * 3] = col.getX(i); C[(k * n + i) * 3 + 1] = col.getY(i); C[(k * n + i) * 3 + 2] = col.getZ(i); }
        }
        for (let i = 0; i < ni; i += 3) for (let j = 0; j < 3; j++) { const jj = flip ? 2 - j : j; I[k * ni + i + jj] = (idx ? idx.getX(i + j) : i + j) + k * n; }
      });
      meshes.push({ name: o.name || key, mat: key, mover: a ? index.get(a) : -1, inner, verts: P.length / 3, inds: I.length, offset: bytes });
      put(P); put(N); put(C); put(I);
    });
    const all = new Uint8Array(bytes); let at = 0; for (const c of chunks) { all.set(c, at); at += c.length; }
    const pf = new Float32Array(K.puffs.length * 14);
    K.puffs.forEach((q, i) => pf.set([q.m, ...q.p.toArray(), ...q.v.toArray(), q.tau, q.s0, q.grow, q.life, q.a, q.heat, q.tint], i * 14));
    const colours = Object.fromEntries(Object.entries(K.MAT).map(([k, m]) => [k, { color: m.color.toArray(), rough: m.roughness, metal: m.metalness }]));
    return { movers: names, meshes, colours, puffs: K.puffs.length, wind: K.WIND.toArray(), sun: K.SUN.toArray(), X2: K.X2, E: K.E, rocks: rocks.map(r => ({ count: r.count, mesh: r.mesh })),
      bin: b64(all), pbin: b64(pf), rbin: b64(new Float32Array(rocks.flatMap(r => r.data))) };
  });
  const { bin, pbin, rbin, ...scene } = got;
  for (const [f, d] of [['meshes.bin', bin], ['puffs.bin', pbin], ['rocks.bin', rbin]]) writeFileSync(join(out, f), Buffer.from(d, 'base64'));
  const nm = scene.movers.length;
  Object.assign(scene, { fps: FPS, duration: 180, frames: 180 * FPS,
    layout: { cam: 0, fov: 16, movers: 17, t: 17 + 16 * nm, m: 18 + 16 * nm, pos: 19 + 16 * nm, vel: 22 + 16 * nm, right: 25 + 16 * nm, cut: 28 + 16 * nm, kick: 29 + 16 * nm, srb0: 30 + 16 * nm, srb1: 31 + 16 * nm, jet: 32 + 16 * nm, jetLen: 33 + 16 * nm, glow: 34 + 16 * nm, glowPos: 35 + 16 * nm, fuel: 38 + 16 * nm, nozGlow: 39 + 16 * nm, near: 42 + 16 * nm }, frameFloats: 43 + 16 * nm });
  writeFileSync(join(out, 'scene.json'), JSON.stringify(scene));
  console.log(`${scene.meshes.length} meshes, ${scene.puffs} puffs, ${scene.frames} frames of ${scene.frameFloats} floats`);

  const frames = new Float32Array(scene.frames * scene.frameFloats), CHUNK = 48;
  for (let f0 = 0; f0 < scene.frames; f0 += CHUNK) {
    const n = Math.min(CHUNK, scene.frames - f0);
    const chunk = await page.evaluate(([f0, n, fps]) => {
      const K = window.__bake, { V } = K, o = [];
      const movers = [V.root, ...V.wings, V.fin, ...V.stabs, V.kicker, ...V.srbs, V.comp, V.turb, K.cover];
      for (let f = f0; f < f0 + n; f++) {
        const t = f / fps, { m, S } = K.seek(t);
        o.push(...K.camera.matrixWorld.elements, K.camera.fov);
        for (const x of movers) o.push(...x.matrixWorld.elements);
        // the cutaway plane's distance from the vehicle's axis along its right: everything beyond it is cut away
        o.push(t, m, ...S.pos.toArray(), ...S.vel.toArray(), ...S.R.toArray(), K.clip.constant - S.pos.dot(S.R));
        o.push(K.plKick.U.uInt.value, K.plSrb[0].U.uInt.value, K.plSrb[1].U.uInt.value, K.plJet.U.uInt.value, K.plJet.U.uLen.value, K.plGlow.intensity, ...K.plGlow.position.toArray());
        o.push(K.MAT.fuel.emissiveIntensity, ...V.nozGlow.material.color.toArray(), K.camera.near);
      }
      return o;
    }, [f0, n, FPS]);
    if (chunk.length !== n * scene.frameFloats) throw new Error(`frame layout mismatch: ${chunk.length / n} floats, expected ${scene.frameFloats}`);
    frames.set(chunk, f0 * scene.frameFloats);
    if (f0 % 480 === 0) console.log(`bake ${f0}/${scene.frames}`);
  }
  writeFileSync(last, Buffer.from(frames.buffer));
  console.log(out);
} finally { await browser.close(); await server.close(); }
