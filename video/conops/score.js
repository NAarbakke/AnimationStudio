// The ConOps film's soundtrack, synthesized: slow chords that change with the film's chapters, arctic wind, a soft pulse under
// the engine cutaway and a few high notes. Ambient only, no simulated weapon sounds.
//   node video/conops/score.js [out.wav]     (export.js runs it)
import { writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const SR = 48000, DUR = 180, N = SR * DUR;
const note = n => 440 * 2 ** ((n - 69) / 12);
// [from (s), MIDI notes, brightness]: new chords land on the film's cuts
const CHORDS = [[0, [33, 45, 52, 59, 60], 0.25], [15.5, [29, 41, 53, 57, 64], 0.5], [37, [36, 43, 52, 59, 62], 0.6], [52, [31, 43, 50, 59, 64], 0.55], [66, [33, 45, 52, 60, 67], 0.6], [86, [29, 41, 48, 57, 64], 0.4],
  [104, [26, 38, 50, 57, 65], 0.35], [120, [33, 40, 52, 57, 60], 0.45], [135, [36, 43, 52, 60, 67], 0.65], [150, [31, 43, 50, 57, 62], 0.55], [165, [28, 40, 52, 59, 67], 0.4], [172, [33, 45, 52, 60, 64], 0.25]];
const BELLS = [[4, 76], [9, 71], [13, 72], [24, 77], [31, 76], [41, 79], [48, 74], [56, 71], [62, 74], [71, 76], [79, 79], [90, 77], [97, 72], [109, 74], [116, 77], [125, 76], [131, 72], [138, 79], [144, 76], [152, 74], [158, 71], [167, 71], [175, 76]];
const ss = (a, b, x) => { const u = Math.min(1, Math.max(0, (x - a) / (b - a))); return u * u * (3 - 2 * u); };

export function writeScore(file) {
  let seed = 11; const rnd = () => (seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) / 4294967296;
  const T = 4096, sine = Float32Array.from({ length: T }, (_, i) => Math.sin(i / T * 2 * Math.PI));
  const rich = Float32Array.from({ length: T }, (_, i) => { let s = 0; for (let h = 2; h <= 9; h++) s += Math.sin(i / T * 2 * Math.PI * h) / h ** 1.5; return s; });
  const L = new Float32Array(N), R = new Float32Array(N), send = new Float32Array(N);
  CHORDS.forEach(([t0, notes, bright], c) => {
    const t1 = CHORDS[c + 1]?.[0] ?? DUR, a = Math.max(0, t0 - 1.5), b = Math.min(DUR, t1 + 2.5), i0 = Math.floor(a * SR), i1 = Math.floor(b * SR);
    notes.forEach((n, k) => { for (const det of [-1, 0, 1]) {
      const step = note(n) * 2 ** (det * (3 + k) / 1200) * T / SR, pan = 0.5 + det * 0.32 + (k - 2) * 0.05, gl = Math.cos(pan * Math.PI / 2), gr = Math.sin(pan * Math.PI / 2), amp = 0.05 / (1 + k * 0.28), lfo = 0.05 + rnd() * 0.09, lp = rnd() * 6.3;
      let ph = rnd() * T, e = 0, w = 0;
      for (let i = i0; i < i1; i++) {
        if ((i - i0) % 64 === 0) { const t = i / SR; e = (c ? ss(a, t0 + 2, t) : ss(0, 4, t)) * (t1 < DUR ? 1 - ss(t1 - 1, b, t) : 1) * (0.75 + 0.25 * Math.sin(t * lfo * 6.283 + lp)) * amp; w = bright * (0.5 + 0.5 * Math.sin(t * 0.21 + k + det)) * (0.35 + 0.65 * ss(t0, (t0 + t1) / 2, t)); }
        const j = ph & (T - 1), v = (sine[j] + rich[j] * w) * e; L[i] += v * gl; R[i] += v * gr; send[i] += v * 0.35; ph += step;
      }
    } });
  });
  // wind: two bands of noise breathing on their own, stronger outdoors and low over the ground
  const windAt = t => 0.5 * (1 - ss(12, 22, t)) + 0.22 + 0.25 * ss(133, 140, t) * (1 - ss(168, 178, t));
  for (const [ch, off] of [[L, 0], [R, 40]]) { let lo = 0, bp = 0, g = 0, f = 0; for (let i = 0; i < N; i++) { if (i % 64 === 0) { const t = i / SR + off; g = windAt(i / SR) * (0.55 + 0.45 * Math.sin(t * 0.37) * Math.sin(t * 0.13 + 1)) * 0.20; f = 0.028 + 0.018 * Math.sin(t * 0.23 + 2) * Math.sin(t * 0.09); } const x = rnd() * 2 - 1, hi = x - lo - 0.55 * bp; bp += f * hi; lo += f * bp; ch[i] += (bp * 0.8 + lo * 0.35) * g; } }
  // a slow pulse from the change-over to the cruise
  for (let t = 104; t < 165; t += 60 / 56) { const a = 0.085 * ss(104, 112, t) * (1 - ss(158, 165, t)); let ph = 0; for (let i = 0, o = Math.floor(t * SR); i < SR * 0.6 && o + i < N; i++) { const u = i / SR; ph += (46 + 26 * Math.exp(-u * 22)) * T / SR; const v = sine[ph & (T - 1)] * Math.exp(-u * 7) * Math.min(1, u * 160) * a; L[o + i] += v; R[o + i] += v; } }
  for (const [t, n] of BELLS) { const f = note(n) * T / SR, pan = 0.25 + rnd() * 0.5; let p1 = 0, p2 = 0; for (let i = 0, o = Math.floor(t * SR); i < SR * 5 && o + i < N; i++) { const u = i / SR, v = (sine[p1 & (T - 1)] + 0.25 * sine[p2 & (T - 1)] * Math.exp(-u * 3)) * Math.exp(-u * 1.1) * Math.min(1, u * 40) * 0.022; p1 += f; p2 += f * 3.01; L[o + i] += v * (1 - pan); R[o + i] += v * pan; send[o + i] += v * 1.6; } }
  // room: four damped echoes a side
  for (const [ch, taps] of [[L, [1557, 1949, 2467, 3181]], [R, [1613, 2053, 2539, 3259]]]) for (const d of taps) { const D = d * 2, b = new Float32Array(D); let lp = 0; for (let i = 0; i < N; i++) { const o = b[i % D]; lp += 0.32 * (o - lp); b[i % D] = send[i] + lp * 0.86; ch[i] += o * 0.14; } }
  let peak = 0; for (let i = 0; i < N; i++) { const t = i / SR, g = ss(0, 2.5, t) * (1 - ss(DUR - 5, DUR - 0.2, t)); L[i] *= g; R[i] *= g; peak = Math.max(peak, Math.abs(L[i]), Math.abs(R[i])); }
  const out = Buffer.alloc(44 + N * 4), k = 0.6 / peak * 32767;
  out.write('RIFF', 0); out.writeUInt32LE(36 + N * 4, 4); out.write('WAVEfmt ', 8); out.writeUInt32LE(16, 16); out.writeUInt16LE(1, 20); out.writeUInt16LE(2, 22); out.writeUInt32LE(SR, 24); out.writeUInt32LE(SR * 4, 28); out.writeUInt16LE(4, 32); out.writeUInt16LE(16, 34); out.write('data', 36); out.writeUInt32LE(N * 4, 40);
  for (let i = 0; i < N; i++) { out.writeInt16LE(Math.round(L[i] * k), 44 + i * 4); out.writeInt16LE(Math.round(R[i] * k), 46 + i * 4); }
  writeFileSync(file, out);
  return file;
}
if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) console.log(writeScore(resolve(process.argv[2] ?? 'video/out/conops-score.wav')));
