// Boat dynamics: heave, pitch, roll and surge of a rigid planing hull, integrated through the sea. The heading is given.
// The hull is a grid of columns under the keel and tubes. A wet column pushes up with buoyancy, planing lift (with speed
// squared) and water impact (with entry speed squared), and never pulls down, so off a crest the boat flies under gravity.
import { G } from './sea.js';

const RHO = 1025, MASS = 5500, I_PITCH = MASS * 12, I_ROLL = MASS * 1.3;
const CL = 1.6, C_SLAM = 0.25, C_DAMP = 4, TAB = 0.03;  // planing lift slope, impact, damping, built-in trim of the after hull
const TRIM = 0.065, TRIM_K = 200000, TRIM_D = 150000;   // the autopilot's trim control holding the attitude, in the air too (stiff enough to keep a 90 kn hull flat)
const LIFT_AREA = 3;                                     // m^2
export const SMITH = 2;                                  // m: the depth whose wave pressure the hull feels; the sea is drawn so near the hull
const ADDED = 0.9;                                          // added mass of a wet hull, as a fraction of its own
const T_MAX = 250000, C_FRIC = 2.2, PROP = [-6.2, -0.8]; // N; N per (m/s)^2 per m^2 wetted; propeller (x, y) in the boat
const NX = 20, X_AFT = -5.6, X_FWD = 5.8, DX = (X_FWD - X_AFT) / NX;
const ZS = [-1.45, -0.87, -0.29, 0.29, 0.87, 1.45], DZ = 0.58, Z_OUT = 1.45;
const DECK_MID = 0.95;
const deckY = x => DECK_MID + 0.45 * Math.max(0, (x - 1.5) / 4.3);   // the raised bow collar: reserve buoyancy when it buries
const keelY = x => -0.45 + 0.75 * Math.max(0, (x - 1.5) / 4.3) ** 2;

const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const CELLS = [];
for (let i = 0; i < NX; i++) {
  const x = X_AFT + (i + 0.5) * DX, rise = Math.atan((keelY(x + 0.1) - keelY(x - 0.1)) / 0.2);
  for (const z of ZS) CELLS.push({ i, x, z, y: keelY(x) + 0.36 * Math.abs(z), top: deckY(x), rise: Math.min(rise, 0.25) });
}
/** Centre of gravity: over the centre of buoyancy at rest, so the boat floats level. */
const XG = (() => { let m = 0, v = 0; for (const c of CELLS) { const d = Math.max(0, -c.y); v += d; m += d * c.x; } return m / v; })();

/**
 * @param {object} o
 * @param {(x:number, z:number, t:number) => number} o.seaH  sea height
 * @param {(t:number) => number} o.speed                     commanded speed, m/s
 * @param {(s:number, t:number) => {x:number, z:number, yaw:number}} o.track  position and heading after s metres
 * @returns samples every dt from t = 0: x, y (hull origin), z, yaw, pitch, roll, v, wet (0 airborne .. 1), slam (g), prop (wet)
 */
export function simulate({ seaH, speed, track, n, dt }) {
  const P = { x: new Float64Array(n), z: new Float64Array(n) };
  for (const k of ['y', 'yaw', 'pitch', 'roll', 'v', 'wet', 'slam', 'prop']) P[k] = new Float32Array(n);
  const SUB = 4, h = dt / SUB, PRE = 8;                  // PRE seconds of run-up before t = 0
  const prev = new Float64Array(CELLS.length).fill(NaN), eta = new Float64Array(NX * 3);
  let yc = 0, vy = 0, th = 0, q = 0, ph = 0, p = 0, u = 7, thrust = 0, drag = 8000;
  let s = 0, sn = 0;                                     // distance run, and the distance the commanded speed would have run
  const cmd = t => t < 0 ? 7 + (speed(0) - 7) * clamp((t + PRE - 2) / 4, 0, 1) : speed(t);
  for (let k = -Math.round(PRE / h); k < 0; k++) sn -= cmd(k * h) * h;
  s = sn;
  for (let k = -Math.round(PRE / h); k < n * SUB; k++) {
    const t = k * h, a = track(s, t), c = Math.cos(a.yaw), si = Math.sin(a.yaw);
    for (let i = 0; i < NX; i++) {
      const x = X_AFT + (i + 0.5) * DX;
      for (let j = 0; j < 3; j++) { const z = (j - 1) * Z_OUT; eta[i * 3 + j] = seaH(a.x + c * x - si * z, a.z + si * x + c * z, t, SMITH); }
    }
    let F = 0, Mth = 0, Mph = 0, Fimp = 0, D = 0, area = 0, L = 0, Lx = 0, Lz = 0;
    const sth = Math.sin(th), cth = Math.cos(th), sph = Math.sin(ph);
    for (let m = 0; m < CELLS.length; m++) {
      const cell = CELLS[m], j = 1 + cell.z / Z_OUT, j0 = j < 1 ? 0 : 1, f = j - j0;
      const water = eta[cell.i * 3 + j0] * (1 - f) + eta[cell.i * 3 + j0 + 1] * f;
      const depth = water - (yc + (cell.x - XG) * sth + cell.y * cth - cell.z * sph);
      const rate = Number.isNaN(prev[m]) ? 0 : clamp((depth - prev[m]) / h, -4, 4);
      prev[m] = depth;
      if (depth <= 0) continue;
      const dA = DX * DZ, wet = Math.min(1, depth / 0.12), alpha = clamp(th + cell.rise + TAB + rate / Math.max(u, 6), -0.08, 0.16);
      const buoy = RHO * G * dA * Math.min(depth, cell.top - cell.y);
      const lift = 0.5 * RHO * u * u * CL * dA * Math.sin(alpha) * wet * 0.25;
      const imp = RHO * dA * C_SLAM * Math.max(rate, 0) ** 2 * wet;
      const f_ = Math.max(0, buoy + imp + RHO * dA * C_DAMP * rate * wet);
      F += f_; Mth += f_ * (cell.x - XG); Mph -= f_ * cell.z;
      Fimp += imp; area += dA * wet; L += lift; Lx += lift * (cell.x - XG); Lz += lift * cell.z; D += Math.max(lift, 0) * Math.max(alpha, 0);
    }
    // planing lift comes from the front of the wetted patch: a longer wet hull does not carry more
    const sat = Math.min(1, LIFT_AREA / Math.max(area, 1e-3));
    F = clamp(F + L * sat, 0, 5 * MASS * G);                 // a hull that size does not see more than 5 g Mth += Lx * sat; Mph -= Lz * sat; D *= sat;
    const stern = seaH(a.x + c * PROP[0], a.z + si * PROP[0], t);
    const prop = clamp((stern - (yc + (PROP[0] - XG) * sth + PROP[1] * cth)) / 0.35, 0, 1);
    D += C_FRIC * area * u * u + 0.2 * Fimp;
    // the autopilot: hold the commanded speed and make up lost ground
    drag += (D - drag) * Math.min(1, h / 0.8);
    const want = clamp(drag + MASS * (1.2 * (cmd(t) - u) + 0.08 * (sn - s)), 0, T_MAX);
    thrust += (want - thrust) * Math.min(1, h / 0.25);
    const T = thrust * prop;
    const yr = (track(s + u * 0.1, t + 0.1).yaw - a.yaw) / 0.1;

    const inertia = 1 + ADDED * Math.min(1, area / 8);      // a wet hull drags water with it; in the air it does not
    vy += (F - MASS * G) / (MASS * inertia) * h; yc += vy * h;
    q += (Mth + T * 0.35 - TRIM_K * (th - TRIM) - TRIM_D * q) / (I_PITCH * inertia) * h; th += q * h;
    p += (Mph - yr * u * MASS * 0.35 - 14000 * ph - 9000 * p) / I_ROLL * h; ph += p * h;
    u = Math.max(0, u + (T - D) / MASS * h); s += u * h; sn += cmd(t) * h;

    if (k >= 0 && k % SUB === 0) {
      const i = k / SUB;
      P.x[i] = a.x; P.z[i] = a.z; P.yaw[i] = a.yaw; P.y[i] = yc - XG * Math.sin(th); P.pitch[i] = th; P.roll[i] = ph; P.v[i] = u;
      P.wet[i] = Math.min(1, area / 4); P.slam[i] = Fimp / (MASS * G); P.prop[i] = prop;
    }
  }
  return P;
}
