// The ConOps film's smoke: camera-facing puffs, each a pure function of mission time, so any frame draws on its own.
// The sun reaches a puff through the ones in front of it (summed on a grid seen from the sun), the flame lights those near it.
import * as THREE from 'three';
import { NOISE } from '../shared/stage';

const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const sstep = (a, b, x) => { const u = clamp((x - a) / (b - a), 0, 1); return u * u * (3 - 2 * u); };
const GRID = 160;

/**
 * @param {object} o
 * @param {Array} o.puffs   { m, p, v, tau, s0, grow, life, a, heat, tint, thin?, cloud? }: birth time and place, how it slows and
 *   swells. thin: opacity in the browser only, for trails laid down densely. cloud: shades and is shaded by the others
 * @param {object} o.wall   the blast wall behind the launcher, facing +x: { x, half (width in z), top }
 * @param {object} o.shared uniforms of world.js, with its GLSL
 */
export function createSmoke({ scene, puffs, shared, GLSL, groundH, wind, sun, wall }) {
  const MAX = puffs.length, geo = new THREE.InstancedBufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute([-1, -1, 0, 1, -1, 0, 1, 1, 0, -1, 1, 0], 3)); geo.setIndex([0, 1, 2, 0, 2, 3]);
  const buf = n => { const a = new THREE.InstancedBufferAttribute(new Float32Array(MAX * n), n); a.setUsage(THREE.DynamicDrawUsage); return a; };
  const iPos = buf(4), iP = buf(4), iQ = buf(4);
  geo.setAttribute('iPos', iPos); geo.setAttribute('iP', iP); geo.setAttribute('iQ', iQ); // xyz + seed; size, alpha, heat, tint; sun depth, age, ground height, -
  const U = { ...shared, uFlame: { value: new THREE.Vector4(0, 0, 0, 0) }, uWall: { value: new THREE.Vector3(wall.x, wall.half, wall.top) } };
  const mesh = new THREE.Mesh(geo, new THREE.ShaderMaterial({
    uniforms: U, transparent: true, depthWrite: false,
    vertexShader: `attribute vec4 iPos, iP, iQ; varying vec2 vUv, vRot; varying vec4 vP, vQ; varying vec3 vR, vUp, vW; varying float vSeed;
      void main(){
        vec3 r = vec3(viewMatrix[0][0], viewMatrix[1][0], viewMatrix[2][0]), u = vec3(viewMatrix[0][1], viewMatrix[1][1], viewMatrix[2][1]);
        float a = iPos.w*6.2831853; vRot = vec2(cos(a), sin(a)); vSeed = iPos.w*97.0;
        vec3 w = iPos.xyz + (r*position.x + u*position.y)*iP.x;
        vUv = position.xy; vP = iP; vQ = iQ; vR = r; vUp = u; vW = w;
        gl_Position = projectionMatrix*viewMatrix*vec4(w, 1.0);
      }`,
    fragmentShader: NOISE + GLSL + `uniform vec4 uFlame; uniform vec3 uWall; varying vec2 vUv, vRot; varying vec4 vP, vQ; varying vec3 vR, vUp, vW; varying float vSeed;
      void main(){
        float r2 = dot(vUv, vUv); if (r2 > 1.0) discard;
        vec2 q = mat2(vRot.x, -vRot.y, vRot.y, vRot.x)*vUv;
        float n1 = snoise(vec3(q*1.5, vSeed + vQ.y*0.10)), n2 = snoise(vec3(q*3.6 + 5.0, vSeed*1.7 + vQ.y*0.22)), n3 = snoise(vec3(q*8.0, vSeed*2.3 + vQ.y*0.4));
        float n = n1*0.52 + n2*0.30 + n3*0.16;
        float dens = smoothstep(0.02, 0.75, (1.0 - r2)*1.15 - 0.30 + n*0.62*smoothstep(0.0, 0.35, r2 + 0.12));
        float alpha = dens*vP.y*smoothstep(0.0, 0.30*vP.x, vW.y - vQ.z);
        if (vW.y < uWall.z && abs(vW.z) < uWall.y && abs(vW.x - uWall.x) < 6.0) alpha *= smoothstep(0.0, 0.45*vP.x, vW.x - uWall.x);
        if (alpha < 0.003) discard;
        vec3 toCam = normalize(cameraPosition - vW), N = normalize(vR*vUv.x + vUp*vUv.y + toCam*sqrt(1.0 - r2) + (vR*n1 + vUp*n2)*0.55);
        // sunlight: through the smoke in front of the puff, round its own side, and forward through thin edges
        float side = dot(N, uSun)*0.5 + 0.5, through = exp(-vQ.x*0.55), mu = max(dot(-toCam, uSun), 0.0);
        vec3 dirt = mix(vec3(0.80, 0.79, 0.77), vec3(0.42, 0.34, 0.27), clamp(vP.w, 0.0, 1.0));
        vec3 lit = SUNL*(0.10 + 0.52*side*side)*through*(1.0 + 1.6*pow(mu, 5.0)*(1.0 - dens*0.7)) + SKYL*(0.55 + 0.35*N.y)*(0.55 + 0.45*through) + SUNL*0.035;
        vec3 col = dirt*lit;
        vec3 fl = uFlame.xyz - vW; float fd = dot(fl, fl);
        col += dirt*vec3(1.0, 0.52, 0.20)*uFlame.w*(0.35 + 0.65*max(dot(N, normalize(fl)), 0.0))/(1.0 + fd*0.16);
        col += vec3(2.6, 1.15, 0.34)*vP.z*(1.0 - r2)*(0.7 + 0.5*n);                    // incandescent at the nozzle
        if (vP.w > 1.2) { col = vec3(0.50, 0.30, 1.05)*(0.75 + 0.35*side); }            // activation-gas wake, a diagram colour
        gl_FragColor = vec4(fogged(col, vW, cameraPosition), alpha);
      }`,
  }));
  mesh.frustumCulled = false; mesh.renderOrder = 5; scene.add(mesh);

  const ground = puffs.map(() => NaN), seed = puffs.map((_, i) => (Math.sin(i * 12.9898) * 43758.5453) % 1).map(v => Math.abs(v));
  const pos = new Float32Array(MAX * 3), prm = new Float32Array(MAX * 7), id = new Uint32Array(MAX), depth = new Float32Array(MAX), p = new THREE.Vector3(), grid = new Float32Array(GRID * GRID);
  const A = new THREE.Vector3(-sun.z, 0, sun.x).normalize(), B = new THREE.Vector3().crossVectors(sun, A);
  /** Optical depth between the sun and each cloud puff: nearest the sun first, each reads the grid, then adds itself. */
  function shade(n) {
    const c = []; for (let i = 0; i < n; i++) if (puffs[id[i]].cloud) c.push(i); if (!c.length) return;
    const a = c.map(i => pos[i * 3] * A.x + pos[i * 3 + 2] * A.z), b = c.map(i => pos[i * 3] * B.x + pos[i * 3 + 1] * B.y + pos[i * 3 + 2] * B.z), s = c.map(i => pos[i * 3] * sun.x + pos[i * 3 + 1] * sun.y + pos[i * 3 + 2] * sun.z);
    let a0 = 1e9, a1 = -1e9, b0 = 1e9, b1 = -1e9; c.forEach((i, k) => { a0 = Math.min(a0, a[k]); a1 = Math.max(a1, a[k]); b0 = Math.min(b0, b[k]); b1 = Math.max(b1, b[k]); });
    const cell = Math.max(a1 - a0, b1 - b0, 10) * 1.02 / (GRID - 1); grid.fill(0);
    for (const k of c.map((_, k) => k).sort((x, y) => s[y] - s[x])) {
      const i = c[k], u = (a[k] - a0) / cell, v = (b[k] - b0) / cell, R = Math.max(0.7, prm[i * 7] * 0.62 / cell), tau = -Math.log(1 - Math.min(prm[i * 7 + 1], 0.95)) * 0.55;
      prm[i * 7 + 4] = grid[clamp(Math.round(v), 0, GRID - 1) * GRID + clamp(Math.round(u), 0, GRID - 1)];
      for (let y = Math.max(0, Math.ceil(v - R)); y <= Math.min(GRID - 1, v + R); y++) for (let x = Math.max(0, Math.ceil(u - R)); x <= Math.min(GRID - 1, u + R); x++) { const d = ((x - u) ** 2 + (y - v) ** 2) / (R * R); if (d < 1) grid[y * GRID + x] += tau * (1 - d) * 1.5; }
    }
  }
  return {
    mesh, flame: U.uFlame.value,
    /** Mission time m, seen from `eye`; `near` drops puffs the camera is inside of. */
    update(m, eye) {
      let n = 0;
      for (let i = 0; i < MAX; i++) {
        const q = puffs[i], age = m - q.m; if (age < 0 || age > q.life) continue;
        const k = q.tau * (1 - Math.exp(-age / q.tau));
        p.copy(q.p).addScaledVector(q.v, k).addScaledVector(wind, age * (q.tint > 1.2 ? 0.2 : 1)); p.y += age * 0.5;
        const size = q.s0 + q.grow * Math.sqrt(age) + 0.25 * age;
        if (Number.isNaN(ground[i])) ground[i] = groundH(q.p.x, q.p.z); // the ground under a puff hardly changes as it drifts
        // exhaust piles up against the blast wall and rolls over it
        if (q.cloud && p.x < wall.x + size * 0.5 && q.p.x > wall.x) { const over = wall.x + size * 0.5 - p.x, w = 1 - sstep(wall.half - 2, wall.half + 5, Math.abs(p.z)); p.y += w * Math.min(over * 0.45, 9); p.x += w * over * (1 - 0.75 * sstep(wall.top - 1, wall.top + 3, p.y)); }
        const g = Math.max(0, ground[i]); p.y = Math.max(p.y, g + size * 0.45);
        // it condenses behind the flame rather than in it
        const d = Math.sqrt((p.x - eye.x) ** 2 + (p.y - eye.y) ** 2 + (p.z - eye.z) ** 2);
        const a = q.a * (q.thin ?? 1) * sstep(0.0, q.heat > 0.5 ? 0.05 : 0.04, age) * (1 - sstep(q.life * 0.4, q.life, age)) * sstep(size * 0.3, size * 1.4 + 1, d);
        if (a < 0.002) continue;
        pos[n * 3] = p.x; pos[n * 3 + 1] = p.y; pos[n * 3 + 2] = p.z; prm.set([size, a, q.heat * Math.exp(-age / 0.05), q.tint, 0.5, age, g], n * 7); depth[n] = d; id[n] = i; n++;
      }
      shade(n);
      const ord = Array.from({ length: n }, (_, i) => i).sort((a, b) => depth[b] - depth[a]);
      for (let j = 0; j < n; j++) {
        const i = ord[j], o = i * 7; iPos.array.set([pos[i * 3], pos[i * 3 + 1], pos[i * 3 + 2], seed[id[i]]], j * 4);
        iP.array.set([prm[o], prm[o + 1], prm[o + 2], prm[o + 3]], j * 4); iQ.array.set([prm[o + 4], prm[o + 5], prm[o + 6], 0], j * 4);
      }
      for (const a of [iPos, iP, iQ]) { a.updateRange.count = n * 4; a.needsUpdate = true; }
      geo.instanceCount = n;
    },
  };
}
