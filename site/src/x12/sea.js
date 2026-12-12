// Gerstner swell, the same numbers on the CPU (boat dynamics) and the GPU (water surface, built from WAVES in main.js).
// Waves run mostly toward -x, so the boat heading up the fjord meets them on the bow. Each wave gives 0.1 of the 0.8 steepness budget.
export const G = 9.81;
const DEG = Math.PI / 180;
const SWELL = 1.1; // the long swell 10 % higher than the first cut, steepness unchanged
export const WAVES = [[48, 0.52, 180], [31, 0.36, 160], [22, 0.26, 205], [14, 0.15, 170], [9, 0.09, 195], [6, 0.055, 150], [3.8, 0.032, 215], [2.4, 0.018, 175]]
  .map(([L, A, deg]) => [L, A * (L > 10 ? SWELL : 1), deg])
  .map(([L, A, deg], i) => { const k = 2 * Math.PI / L; return { L, k, A, w: Math.sqrt(G * k), dx: Math.cos(deg * DEG), dz: Math.sin(deg * DEG), Q: 0.8 / (k * A * 8), ph: i * 1.7 }; });
const _wd = { x: 0, y: 0, z: 0 };
export function waveDisp(x, z, t, o = _wd) {
  let dx = 0, dy = 0, dz = 0;
  for (const w of WAVES) { const f = w.k * (w.dx * x + w.dz * z) - w.w * t + w.ph, c = Math.cos(f); dx += w.Q * w.A * w.dx * c; dz += w.Q * w.A * w.dz * c; dy += w.A * Math.sin(f); }
  o.x = dx; o.y = dy; o.z = dz; return o;
}
// the same waves in flat arrays: seaH is called millions of times by the dynamics
const N = WAVES.length, TAB = new Float64Array(N * 6);
WAVES.forEach((w, i) => TAB.set([w.k * w.dx, w.k * w.dz, w.w, w.ph, w.Q * w.A, w.A], i * 6));
const DXS = Float64Array.from(WAVES, w => w.dx), DZS = Float64Array.from(WAVES, w => w.dz);
// sine by table, linear between entries (error under 1e-6): several times quicker here than Math.sin
const SN = 4096, SINT = Float64Array.from({ length: SN + 1 }, (_, i) => Math.sin(i / SN * 2 * Math.PI)), TO_I = SN / (2 * Math.PI);
const sin = a => { const f = a * TO_I, k = Math.floor(f), i = k & (SN - 1); return SINT[i] + (SINT[i + 1] - SINT[i]) * (f - k); };
const ATT = new Map();
const attenuation = d => ATT.get(d) ?? ATT.set(d, Float64Array.from(WAVES, w => Math.exp(-w.k * d))).get(d);
/** Sea surface height at world (x, z): undo the horizontal Gerstner shift first. With `depth`, the height of the pressure a
 *  hull reaching that deep feels: short waves fade quickly below the surface. */
export function seaH(x, z, t, depth = 0) {
  const att = depth ? attenuation(depth) : null;
  let px = x, pz = z;
  for (let it = 0; it < 4; it++) {
    let dx = 0, dz = 0;
    for (let i = 0; i < N; i++) { const o = i * 6, c = TAB[o + 4] * sin(TAB[o] * px + TAB[o + 1] * pz - TAB[o + 2] * t + TAB[o + 3] + Math.PI / 2); dx += c * DXS[i]; dz += c * DZS[i]; }
    px = x - dx; pz = z - dz;
  }
  let y = 0;
  for (let i = 0; i < N; i++) { const o = i * 6; y += (att ? att[i] : 1) * TAB[o + 5] * sin(TAB[o] * px + TAB[o + 1] * pz - TAB[o + 2] * t + TAB[o + 3]); }
  return y;
}
