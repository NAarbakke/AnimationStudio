// The ConOps film's surroundings: a photographed sky and the light it gives, the ground of Novaya Zemlya with finer relief
// than the height function of arctic.js, scanned rock, tundra and snow, the sea and the haze. The same scans, rules and
// relief as the Cycles version (blender/burevestnik/conops_film.py); video/conops/textures.js packs the scans.
import * as THREE from 'three';
import { TERRAIN_GLSL } from './arctic.js';
import SKY from './sky.json';

const EXPOSURE = 0.5; // scene units for the horizon's radiance
const REACH = 21000;   // metres of air that let 1/e of the light through
const SUN_AZ = Math.atan2(0.9, 0.35);
export const SUN = new THREE.Vector3(Math.cos(SKY.elevation) * Math.cos(SUN_AZ), Math.sin(SKY.elevation), Math.cos(SKY.elevation) * Math.sin(SUN_AZ));
/** Radiance a white, matte surface returns: facing the sun, and level under the sky alone. */
export const SUN_LIGHT = new THREE.Vector3(...SKY.sunIrradiance).multiplyScalar(EXPOSURE / Math.PI);
const SKY_LIGHT = new THREE.Vector3(...SKY.skyIrradiance).multiplyScalar(EXPOSURE / Math.PI);

const ss = (a, b, x) => { const u = Math.min(1, Math.max(0, (x - a) / (b - a))); return u * u * (3 - 2 * u); };
const mix = (a, b, u) => a + (b - a) * u;
const v3 = v => `vec3(${v.toArray().map(x => x.toFixed(5)).join(', ')})`;

// ---------- value noise from one lattice, on the CPU (mesh, cameras, rocks) and the GPU (shading) ----------
const LN = 512, lattice = (() => { let s = 7; return Float32Array.from({ length: LN * LN }, () => (s = (Math.imul(1664525, s) + 1013904223) >>> 0) / 4294967296); })();
const latTex = (() => { // each texel holds its cell's four corners, so one fetch gives the whole cell
  const d = new Float32Array(LN * LN * 4), at = (i, j) => lattice[((j & (LN - 1)) * LN) + (i & (LN - 1))];
  for (let j = 0; j < LN; j++) for (let i = 0; i < LN; i++) d.set([at(i, j), at(i + 1, j), at(i, j + 1), at(i + 1, j + 1)], (j * LN + i) * 4);
  const t = new THREE.DataTexture(d, LN, LN, THREE.RGBAFormat, THREE.FloatType); t.needsUpdate = true; return t;
})();
function vnoise(x, z) {
  const i = Math.floor(x), j = Math.floor(z), f = x - i, g = z - j, u = f * f * f * (f * (f * 6 - 15) + 10), v = g * g * g * (g * (g * 6 - 15) + 10);
  const i0 = i & (LN - 1), i1 = (i + 1) & (LN - 1), j0 = (j & (LN - 1)) * LN, j1 = ((j + 1) & (LN - 1)) * LN;
  return mix(mix(lattice[j0 + i0], lattice[j0 + i1], u), mix(lattice[j1 + i0], lattice[j1 + i1], u), v);
}
/** What the smooth height function leaves out: hummocks on the flats, ridges and gullies on the mountains. */
export function relief(x, z, h) {
  const land = ss(0.5, 8, h) * ss(95, 260, Math.hypot(x + 15, z)); if (land <= 0) return 0;
  let hum = 0, rid = 0, sharp = 1, amp = 1;
  for (let k = 0, f = 1 / 46; k < 4; k++, f *= 2) hum += 0.5 ** k * (vnoise(x * f + 9 * k, z * f) - 0.5);
  if (h > 70) for (let k = 0, f = 1 / 1100; k < 6; k++, f *= 2, amp *= 0.5) { let n = 1 - Math.abs(2 * vnoise(x * f + 31 * k, z * f + 17 * k) - 1); n *= n * sharp; rid += n * amp; sharp = Math.min(1, n * 1.6); }
  return land * (hum * 1.6 + (h > 70 ? (rid - 0.75) * 0.42 * (h - 70) * ss(70, 350, h) : 0));
}

const COMMON = `
uniform sampler2D uSky, uLat; uniform vec3 uSun; uniform vec2 uRes; uniform mat4 uNextVP;
const vec3 SUNL = ${v3(SUN_LIGHT)}, SKYL = ${v3(SKY_LIGHT)};
vec3 skyLod(vec3 d, float lod){
  float u = 0.5 + (atan(d.z, d.x) - ${SUN_AZ.toFixed(6)})/6.2831853, v = asin(clamp(d.y, 0.0, 1.0))/1.5707963;
  return pow(textureLod(uSky, vec2(u, clamp(v, 0.0015, 0.999)), lod).rgb, vec3(2.2))*${(SKY.peak * EXPOSURE).toFixed(4)};
}
vec3 air(vec3 d){ return min(skyLod(normalize(vec3(d.x, 0.03, d.z)), 6.0), vec3(0.85)); }
vec3 fogged(vec3 col, vec3 wpos, vec3 cam){
  vec3 dv = wpos - cam; float d = length(dv);
  return mix(col, air(dv), 1.0 - exp(-d/${REACH.toFixed(1)}));
}`;
const SURFACE = `
float vn(vec2 p){ vec2 i = floor(p), f = p - i, u = f*f*f*(f*(f*6.0 - 15.0) + 10.0); vec4 c = texelFetch(uLat, ivec2(mod(i, ${LN}.0)), 0); return mix(mix(c.x, c.y, u.x), mix(c.z, c.w, u.x), u.y); }
float fbm(vec2 p){ return vn(p)*0.5 + vn(p*2.03 + 11.0)*0.27 + vn(p*4.1 + 23.0)*0.15 + vn(p*8.3 + 5.0)*0.08; }
// drifting cloud gaps: the sun reaches the ground in patches, always on the launch site
float cloudSun(vec2 p){ return mix(0.16, 1.0, max(smoothstep(0.40, 0.56, vn(p/2600.0 + 3.7)*0.62 + vn(p/900.0 + 1.3)*0.38), 1.0 - smoothstep(350.0, 900.0, length(p)))); }
// the height function with only the coast at hand worked out (the strait between them is 22 m deep)
float coastH(vec2 p){
  float h = -22.0;
  if (p.x < 1700.0) h = mix(-22.0, landH1(p.x, p.y), 1.0 - smoothstep(-38.0, 38.0, p.x - shore1(p.y)));
  else if (p.x > uX2 - 1300.0) h = mix(-22.0, landH2(p.x, p.y), smoothstep(-48.0, 48.0, p.x - shore2(p.y)));
  return mix(h, 6.0, 1.0 - smoothstep(85.0, 180.0, length(p + vec2(15.0, 0.0))));
}
// how far this point of the picture moves before the next sample of the open shutter (px): textures are filtered along it
vec2 screenMotion(vec3 w){ vec4 c = uNextVP*vec4(w, 1.0); return clamp(c.xy/max(c.w, 0.01)*0.5 + 0.5 - gl_FragCoord.xy/uRes, -0.2, 0.2)*uRes; }`;

/**
 * @param {object} o
 * @param {THREE.Scene} o.scene
 * @param {THREE.WebGLRenderer} o.renderer
 * @param {THREE.DirectionalLight} o.sun      its shadow map falls on the ground too
 * @param {(x:number,z:number)=>number} o.terrainH   the height function of arctic.js
 * @param {number} o.X2                        the far coast
 * @param {(x:number)=>number} o.pathZ         the flight path, which the finest strip of ground follows
 */
export function createWorld({ scene, renderer, sun, terrainH, X2, pathZ, ground = true }) {
  const loader = new THREE.TextureLoader(), waits = [], aniso = renderer.capabilities.getMaxAnisotropy();
  const load = (name, srgb = true) => {
    let t; waits.push(new Promise((ok, no) => { t = loader.load(`/textures/conops/${name}.jpg`, ok, undefined, () => no(new Error(`texture ${name} did not load`))); }));
    t.wrapS = t.wrapT = THREE.RepeatWrapping; t.anisotropy = Math.min(8, aniso); if (srgb) t.encoding = THREE.sRGBEncoding; return t;
  };
  const skyTex = load('sky', false); skyTex.wrapT = THREE.ClampToEdgeWrapping; skyTex.anisotropy = 1;
  const shared = { uSun: { value: SUN }, uSky: { value: skyTex }, uLat: { value: latTex }, uTime: { value: 0 }, uX2: { value: X2 }, uRes: { value: new THREE.Vector2(1, 1) }, uNextVP: { value: new THREE.Matrix4() } };

  // ---- sky dome, and the light it casts on the vehicle
  const skyVert = `varying vec3 vDir; void main(){ vDir = position; vec4 p = projectionMatrix*modelViewMatrix*vec4(position, 1.0); gl_Position = p.xyww; }`;
  const sky = new THREE.Mesh(new THREE.SphereGeometry(30000, 48, 24), new THREE.ShaderMaterial({ uniforms: shared, side: THREE.BackSide, depthWrite: false, depthTest: false, vertexShader: skyVert,
    fragmentShader: COMMON + `varying vec3 vDir; void main(){ vec3 d = normalize(vDir); vec3 c = mix(air(d), skyLod(d, 0.0), smoothstep(-0.002, 0.035, d.y)); /* the photo ends at the horizon, seen from high up there is haze below it */ float mu = dot(d, uSun);
      c += vec3(1.0, 0.86, 0.62)*(smoothstep(0.99988, 0.99996, mu)*14.0 + pow(max(mu, 0.0), 900.0)*1.6);
      gl_FragColor = vec4(c, 1.0); }` }));
  sky.renderOrder = -10; sky.frustumCulled = false; scene.add(sky);
  function light() { // once the sky has loaded
    const envScene = new THREE.Scene();
    envScene.add(new THREE.Mesh(new THREE.SphereGeometry(100, 48, 32), new THREE.ShaderMaterial({ uniforms: shared, side: THREE.BackSide, vertexShader: skyVert,
      fragmentShader: COMMON + `varying vec3 vDir; void main(){ vec3 d = normalize(vDir); vec3 c = min(skyLod(d, 3.0), vec3(2.5));
        if (d.y < 0.0) c = mix(c*0.7, vec3(0.055, 0.062, 0.068), smoothstep(0.0, 0.22, -d.y)); gl_FragColor = vec4(c, 1.0); }` })));
    scene.environment = new THREE.PMREMGenerator(renderer).fromScene(envScene, 0, 0.1, 1000).texture;
  }

  // ---- ground: a still grid, finest along the flight path, so nothing crawls as the camera moves
  const chunks = new THREE.Group(); scene.add(chunks);
  if (ground) {
    const spaced = knots => { const out = [knots[0][0]], end = knots[knots.length - 1][0]; let k = 0; while (out[out.length - 1] < end) { const x = out[out.length - 1]; while (k < knots.length - 2 && x > knots[k + 1][0]) k++; const [a, p] = knots[k], [b, q] = knots[k + 1]; out.push(x + mix(p, q, (x - a) / (b - a))); } return out; };
    const gx = spaced([[-11000, 60], [-2000, 24], [-250, 5], [250, 5], [1600, 10], [3500, 160], [X2 - 5200, 160], [X2 - 1700, 12], [X2 + 1700, 8], [X2 + 9000, 13], [X2 + 17000, 70], [X2 + 34000, 220]]);
    const half = spaced([[0, 5], [220, 5], [700, 13], [2500, 30], [6000, 50], [16000, 170]]);
    const texture = { uRocks: { value: load('rocks') }, uFace: { value: load('face') }, uTundra: { value: load('tundra') }, uConc: { value: load('concrete') } };
    // sun and shade on the mountains: marched over a coarse copy of the heights
    const C = 110, cx0 = -11000, cz0 = -17500, cw = Math.ceil((X2 + 34000 - cx0) / C) + 2, ch = Math.ceil(35000 / C) + 2, H = new Float32Array(cw * ch), lit = new Float32Array(cw * ch);
    for (let j = 0; j < ch; j++) for (let i = 0; i < cw; i++) { const x = cx0 + i * C, z = cz0 + j * C, h = terrainH(x, z); H[j * cw + i] = h + relief(x, z, h); }
    const coarse = (A, x, z) => { const a = Math.min(cw - 1.001, Math.max(0, (x - cx0) / C)), b = Math.min(ch - 1.001, Math.max(0, (z - cz0) / C)), i = a | 0, j = b | 0, u = a - i, v = b - j, k = j * cw + i; return (A[k] * (1 - u) + A[k + 1] * u) * (1 - v) + (A[k + cw] * (1 - u) + A[k + cw + 1] * u) * v; };
    const flat = Math.hypot(SUN.x, SUN.z), dx = SUN.x / flat, dz = SUN.z / flat, tan = SUN.y / flat;
    for (let j = 0; j < ch; j++) for (let i = 0; i < cw; i++) { const x = cx0 + i * C, z = cz0 + j * C, h = H[j * cw + i]; let m = 1e9; if (h > 0) for (let d = 150; d < 4500 && h + d * tan < 1000; d *= 1.09) m = Math.min(m, h + 10 + d * tan - coarse(H, x + dx * d, z + dz * d)); lit[j * cw + i] = ss(-35, 25, m); }

    const mat = new THREE.ShaderMaterial({
      uniforms: { ...shared, ...texture, uShadow: { value: null }, uShadowM: { value: sun.shadow.matrix } }, extensions: { derivatives: true },
      vertexShader: `attribute float lit; varying vec3 vW; varying float vLit; void main(){ vec4 w = modelMatrix*vec4(position, 1.0); vW = w.xyz; vLit = lit; gl_Position = projectionMatrix*modelViewMatrix*vec4(position, 1.0); }`,
      fragmentShader: COMMON + TERRAIN_GLSL + SURFACE + `
        #include <packing>
        uniform sampler2D uRocks, uFace, uTundra, uConc, uShadow; uniform mat4 uShadowM; varying vec3 vW; varying float vLit;
        float height(vec2 p, float fw){
          float h = coastH(p), land = smoothstep(0.5, 8.0, h)*smoothstep(95.0, 260.0, length(p + vec2(15.0, 0.0)));
          if (land <= 0.0) return h;
          float hum = 0.0, rid = 0.0, sharp = 1.0, amp = 1.0, f = 1.0/46.0;
          for (int k = 0; k < 4; k++){ float w = 1.0 - smoothstep(0.25, 0.6, fw*f); if (w > 0.0) hum += amp*w*(vn(p*f + vec2(9.0*float(k), 0.0)) - 0.5); f *= 2.0; amp *= 0.5; }
          if (h > 70.0){ f = 1.0/1100.0; amp = 1.0;
            for (int k = 0; k < 8; k++){ float w = 1.0 - smoothstep(0.25, 0.6, fw*f), n = 0.4; if (w > 0.0){ n = 1.0 - abs(2.0*vn(p*f + vec2(31.0, 17.0)*float(k)) - 1.0); n = mix(0.4, n*n, w); }
              n *= sharp; rid += n*amp; sharp = min(1.0, n*1.6); f *= 2.0; amp *= 0.5; } }
          return h + land*(hum*1.6 + (rid - 0.75)*0.42*max(h - 70.0, 0.0)*smoothstep(70.0, 350.0, h));
        }
        float land(vec2 p, float h){ return smoothstep(0.5, 8.0, h)*smoothstep(95.0, 260.0, length(p + vec2(15.0, 0.0))); }
        vec2 gA, gB;   // the pixel's footprint on the ground (m): its long axis covers the motion within the shutter
        vec3 scan(sampler2D t, vec2 p, float tile){ return textureGrad(t, p/tile, gA/tile, gB/tile).rgb; }
        vec3 tone(vec3 c, float sat, float val){ return mix(vec3(dot(c, vec3(0.3, 0.6, 0.1))), c, sat)*val; }
        float box2(vec2 p, vec2 b){ vec2 d = abs(p) - b; return length(max(d, 0.0)) + min(max(d.x, d.y), 0.0); }
        float mapShadow(vec3 w){
          vec4 s = uShadowM*vec4(w, 1.0); vec3 c = s.xyz/s.w; if (any(lessThan(c, vec3(0.002))) || any(greaterThan(c, vec3(0.998)))) return 1.0;
          float a = 0.0; for (int i = -1; i <= 1; i++) for (int j = -1; j <= 1; j++) a += step(c.z - 0.0012, unpackRGBAToDepth(texture2D(uShadow, c.xy + vec2(i, j)*1.3/4096.0)));
          return a/9.0;
        }
        void main(){
          vec2 p = vW.xz, m = screenMotion(vW); float d = length(cameraPosition - vW);
          vec2 px = dFdx(p), py = dFdy(p), pm = px*m.x + py*m.y; float lx = length(px), ly = length(py), lm = length(pm);
          gA = lx > ly ? px : py; gB = lx > ly ? py : px; if (lm > length(gA)) { gB = gA; gA = pm; if (length(gB) > 0.0 && min(lx, ly) < length(gB)) gB = lx > ly ? py : px; }
          float fw = max(min(max(lx, ly), 3.0*min(lx, ly) + 0.02*d), lm*0.6), e = max(0.4, fw);
          float h = height(p, fw), hx = height(p + vec2(e, 0.0), fw), hz = height(p + vec2(0.0, e), fw);
          vec3 N = normalize(vec3(h - hx, e, h - hz)); float up = N.y, near = smoothstep(450.0, 60.0, d);
          float big = fbm(p/420.0), mid = fbm(p/60.0 + 7.0), sml = mix(0.5, fbm(p/7.0 + 3.0), 1.0 - smoothstep(1.5, 5.0, fw));
          // the scans at two sizes: the large one far off, broken up by the small one close to the camera
          vec2 q = mat2(0.8, 0.6, -0.6, 0.8)*p;
          vec3 scree = tone(mix(scan(uRocks, p, 60.0), scan(uRocks, q, 13.0), 0.35 + 0.25*near), 0.36, 0.62), col = scree;
          float green = smoothstep(0.40, 0.62, mid)*smoothstep(170.0, 60.0, h), steep = smoothstep(0.88, 0.68, up);
          if (green > 0.0) { vec3 tundra = mix(scan(uTundra, p, 97.0), scan(uTundra, q, 14.0), 0.25 + 0.45*near); col = mix(col, tone(vec3(tundra.r*1.04, tundra.g*0.80, tundra.b*0.95), 0.55, 0.62), green); }
          col *= 0.72 + 0.56*big;
          if (steep > 0.0) col = mix(col, tone(scan(uRocks, q, 170.0)*0.55 + scan(uFace, vec2(abs(N.x) > abs(N.z) ? p.y : p.x, h), 38.0)*0.45, 0.34, 0.62), steep);
          // wind-packed snow: in hollows low down, wide on the tops, none on the faces
          float hollow = land(p, h)*(0.5 - vn(p/46.0))*0.22;   // the largest hummocks, upside down
          float drift = fbm(vec2(dot(p, vec2(0.93, 0.37))/190.0, dot(p, vec2(-0.37, 0.93))/38.0) + mid*0.8), wide = vn(p/1300.0 + 2.0);   // combed along the wind
          float lie = wide*0.34 + big*0.26 + drift*0.30 + sml*0.13 + hollow + min(h, 600.0)*0.00075;
          float snow = smoothstep(0.575, 0.635, lie)*smoothstep(0.70, 0.88, up);
          col = mix(col, vec3(0.70, 0.735, 0.78)*(0.90 + 0.16*sml), snow);
          float wet = smoothstep(3.0, 0.5, h); col = mix(col, vec3(0.026, 0.028, 0.030), wet*0.8);
          // the launch site: a slab apron, the access road, worn and dusted over
          float pad = smoothstep(21.0, 19.6, abs(p.x + 8.0))*smoothstep(15.0, 13.6, abs(p.y));
          float road = smoothstep(3.6, 3.0, abs(p.y - 4.0*sin(p.x*0.004)))*smoothstep(-25.0, -27.0, p.x), hard = max(pad, road);
          if (hard > 0.0) { vec2 joint = abs(fract(p/4.8) - 0.5)*4.8; vec3 conc = scan(uConc, p, 4.0)*0.62;
          conc = mix(conc, vec3(0.03), smoothstep(0.05, 0.02, min(joint.x, joint.y))*0.6*(1.0 - smoothstep(0.03, 0.12, fw))); conc = mix(conc, scree*0.8, smoothstep(0.47, 0.66, sml*0.6 + mid*0.4)*0.5);
          col = mix(col, conc, hard); }
          // the scan's own light and dark as a bump, where it is large enough to see
          float g = dot(col, vec3(0.4)); vec2 bump = vec2(dFdx(g), dFdy(g))*(1.0 - snow*0.7)*smoothstep(500.0, 30.0, d); N = normalize(N - vec3(px.x*bump.x + py.x*bump.y, 0.0, px.y*bump.x + py.y*bump.y)*0.10/max(fw*fw, 0.0004)*min(fw, 0.3));
          // contact shade under what stands on the apron, on top of its cast shadow
          float occ = min(min(box2(p - vec2(-0.5, 0.0), vec2(7.0, 2.6)), box2(p - vec2(-34.0, 0.0), vec2(9.2, 4.8))), box2(p - vec2(-16.0, 0.0), vec2(1.1, 13.0)));
          occ = min(occ, min(box2(p - vec2(-70.0, 40.0), vec2(7.1, 5.1)), box2(p - vec2(-60.0, -45.0), vec2(4.1, 4.1)))); occ = mix(0.45, 1.0, smoothstep(0.0, 2.6, occ));
          float ndl = max(dot(N, uSun), 0.0), sunlit = ndl*vLit*cloudSun(p)*mapShadow(vW + N*0.04);
          vec3 V = normalize(cameraPosition - vW), Hv = normalize(V + uSun);
          vec3 light = SUNL*sunlit + SKYL*(0.62 + 0.38*up)*occ;
          vec3 c = col*light + SUNL*sunlit*(pow(max(dot(N, Hv), 0.0), 60.0)*(wet*0.5 + snow*0.06) + 0.0);
          gl_FragColor = vec4(fogged(c, vW, cameraPosition), 1.0);
        }`,
    });
    // laid out in pieces the camera can skip. Beyond NEAR rows from the path the points along it are four times as far apart;
    // a skirt on that edge closes the seam where the two spacings meet
    const Q = 96, NEAR = 96, idx = []; for (let j = 0; j < Q; j++) for (let i = 0; i < Q; i++) { const a = j * (Q + 1) + i; idx.push(a, a + Q + 1, a + 1, a + 1, a + Q + 1, a + Q + 2); }
    const index = new THREE.Uint16BufferAttribute(idx, 1), wide = gx.filter((_, i) => i % 4 === 0 || i === gx.length - 1);
    const inner = [...half.slice(1, NEAR + 1).reverse().map(v => -v), ...half.slice(0, NEAR + 1)].map(v => [v, 0]), outer = [[half[NEAR], 14], ...half.slice(NEAR).map(v => [v, 0])];
    for (const [xs, rows] of [[gx, inner], [wide, outer], [wide, outer.map(([v, d]) => [-v, d]).reverse()]])
      for (let i0 = 0; i0 < xs.length - 1; i0 += Q) for (let j0 = 0; j0 < rows.length - 1; j0 += Q) {
        const pos = new Float32Array((Q + 1) ** 2 * 3), vis = new Float32Array((Q + 1) ** 2), ox = xs[i0], oz = pathZ(ox) + rows[j0][0]; let top = -1e9;
        for (let i = 0; i <= Q; i++) {
          const x = xs[Math.min(xs.length - 1, i0 + i)], pz = pathZ(x);
          for (let j = 0; j <= Q; j++) {
            const [off, drop] = rows[Math.min(rows.length - 1, j0 + j)], z = pz + off, k = j * (Q + 1) + i; let h = terrainH(x, z); h += relief(x, z, h) - drop;
            pos[k * 3] = x - ox; pos[k * 3 + 1] = h; pos[k * 3 + 2] = z - oz; vis[k] = coarse(lit, x, z); if (h > top) top = h;
          }
        }
        if (top < -5) continue; // all under water
        const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(pos, 3)); g.setAttribute('lit', new THREE.BufferAttribute(vis, 1)); g.setIndex(index); g.computeBoundingSphere();
        const mesh = new THREE.Mesh(g, mat); mesh.position.set(ox, 0, oz); mesh.name = 'ground';
        mesh.onBeforeRender = () => { const map = sun.shadow.map?.texture ?? null; if (mat.uniforms.uShadow.value !== map) { mat.uniforms.uShadow.value = map; mat.uniformsNeedUpdate = true; } };
        chunks.add(mesh);
      }
  }

  // ---- sea: one tile of wind waves laid over itself at three sizes, reflecting the photographed sky
  const waves = (() => {
    const n = 512, d = new Uint8Array(n * n * 4), sx = new Float32Array(n * n), sz = new Float32Array(n * n), hh = new Float32Array(n * n); let s = 5; const r = () => (s = (Math.imul(1664525, s) + 1013904223) >>> 0) / 4294967296;
    const SN = 4096, S = Float32Array.from({ length: SN }, (_, i) => Math.sin(i / SN * 2 * Math.PI));
    for (let w = 0; w < 90; w++) {
      const k = 3 * 14 ** r(), a = -0.5 + (r() - 0.5) * 2.2, kx = Math.round(k * Math.cos(a)), kz = Math.round(k * Math.sin(a)), kk = Math.hypot(kx, kz) || 1, ph = r() * SN, A = kk ** -0.62; // slope amplitude
      for (let j = 0, i = 0; j < n; j++) for (let x = 0; x < n; x++, i++) { const f = ((kx * x + kz * j) * SN / n + ph) & (SN - 1), c = S[(f + SN / 4) & (SN - 1)]; sx[i] += A * kx / kk * c; sz[i] += A * kz / kk * c; hh[i] += A / kk * 6 * S[f]; }
    }
    for (let i = 0; i < n * n; i++) d.set([127.5 + sx[i] * 42, 127.5 + sz[i] * 42, 127.5 + hh[i] * 60, 255], i * 4);
    const t = new THREE.DataTexture(d, n, n); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.magFilter = THREE.LinearFilter; t.minFilter = THREE.LinearMipmapLinearFilter; t.generateMipmaps = true; t.anisotropy = Math.min(8, aniso); t.needsUpdate = true; return t;
  })();
  const sea = (() => {
    const A = 96, K = 90, pos = [0, 0, 0], idx = []; for (let k = 1; k <= K; k++) { const r = 3 * (1.125 ** k - 1) / 0.125; for (let a = 0; a < A; a++) pos.push(Math.cos(a / A * 2 * Math.PI) * r, 0, Math.sin(a / A * 2 * Math.PI) * r); if (r > 88000) break; }
    const rings = (pos.length / 3 - 1) / A; for (let a = 0; a < A; a++) idx.push(0, 1 + (a + 1) % A, 1 + a); for (let k = 0; k < rings - 1; k++) for (let a = 0; a < A; a++) { const p = 1 + k * A + a, q = 1 + k * A + (a + 1) % A; idx.push(p, q, p + A, q, q + A, p + A); }
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); g.setIndex(idx);
    const m = new THREE.Mesh(g, new THREE.ShaderMaterial({ uniforms: { ...shared, uWaves: { value: waves } }, extensions: { derivatives: true },
      vertexShader: `varying vec3 vW; void main(){ vec4 w = modelMatrix*vec4(position, 1.0); vW = w.xyz; gl_Position = projectionMatrix*modelViewMatrix*vec4(position, 1.0); }`,
      fragmentShader: COMMON + TERRAIN_GLSL + SURFACE + `uniform sampler2D uWaves; uniform float uTime; varying vec3 vW;
        vec2 gA, gB; vec3 wave(vec2 p, float tile, float a, vec2 v){ mat2 R = mat2(cos(a), -sin(a), sin(a), cos(a)); vec3 t = textureGrad(uWaves, R*(p - v*uTime)/tile, R*gA/tile, R*gB/tile).rgb*2.0 - 1.0; return vec3(t.xy*R, t.z); }
        void main(){
          vec2 p = vW.xz, m = screenMotion(vW); float d = length(cameraPosition - vW); vec3 V = (cameraPosition - vW)/d;
          vec2 px = dFdx(p), py = dFdy(p), pm = px*m.x + py*m.y; float lx = length(px), ly = length(py), lm = length(pm);
          gA = lx > ly ? px : py; gB = lx > ly ? py : px; if (lm > length(gA)) gA = pm;
          float fw = max(min(max(lx, ly), 0.02*d + min(lx, ly)), lm*0.5), gust = 0.55 + 0.9*vn(p/700.0 + uTime*0.004)*vn(p/2300.0 + 5.0)*1.6;
          vec3 a = wave(p, 460.0, 0.0, vec2(9.0, -4.0)), b = wave(p, 103.0, 0.6, vec2(4.2, -2.6)), c = wave(p, 21.0, -0.5, vec2(1.9, -0.8)), f = wave(p, 5.3, 0.9, vec2(0.9, -0.5));
          vec2 sl = (a.xy*0.17 + b.xy*0.20 + (c.xy*0.17 + f.xy*0.12)*gust);
          // what the mip levels have averaged away still spreads the light
          float s2 = 0.0012 + 0.0040*smoothstep(0.02, 0.4, fw)*gust + 0.0050*smoothstep(0.1, 2.0, fw)*gust + 0.0050*smoothstep(0.6, 9.0, fw) + 0.0035*smoothstep(3.0, 40.0, fw), sg = sqrt(s2);
          vec3 N = normalize(vec3(-sl.x, 1.0, -sl.y)); float nv = max(dot(N, V), 0.02);
          float F = 0.02 + 0.98*pow(1.0 - nv, 5.0*exp(-2.69*sg))/(1.0 + 22.7*pow(sg, 1.5));
          vec3 R = reflect(-V, N); R.y = abs(R.y) + sg*0.9; R = normalize(R);
          float shade = cloudSun(p);
          vec3 body = vec3(0.010, 0.030, 0.038)*(SKYL*1.2 + SUNL*0.35*shade) + vec3(0.004, 0.020, 0.020)*SUNL*max(a.z*0.5 + b.z*0.5, 0.0)*0.5*shade;
          vec3 col = body*(1.0 - F) + min(skyLod(R, 3.5 + 18.0*sg), vec3(2.2))*F;
          vec3 Hv = normalize(V + uSun); vec2 z = -Hv.xz/Hv.y - sl; float pr = exp(-dot(z, z)/(2.0*s2))/(6.2831853*s2), Fh = 0.02 + 0.98*pow(1.0 - max(dot(V, Hv), 0.0), 5.0);
          col += SUNL*3.14159*shade*min(pr*Fh/(4.0*pow(Hv.y, 4.0)*max(V.y, 0.06)), 2.2);
          float cap = smoothstep(0.42, 0.75, b.z*0.55 + a.z*0.5 + (gust - 1.0)*0.4), surf = 0.0;
          if (cap > 0.0) cap *= smoothstep(0.42, 0.62, mix(0.5, fbm(p/2.6 + uTime*0.05), 1.0 - smoothstep(0.5, 2.5, fw)));
          if (p.x < 1700.0 || p.x > uX2 - 1300.0) { float h = coastH(p); if (h > -12.0) surf = smoothstep(-9.0, -0.5, h + 1.5*sin(uTime*0.5 + vn(p/40.0)*9.0))*smoothstep(0.35, 0.62, fbm(p/9.0 + uTime*0.03) + smoothstep(-3.0, 0.0, h)*0.2); }
          col = mix(col, vec3(0.74, 0.78, 0.80)*(SKYL + SUNL*0.35*shade), clamp(cap*0.55 + surf*0.75, 0.0, 0.9));
          gl_FragColor = vec4(fogged(col, vW, cameraPosition), 1.0);
        }` }));
    m.frustumCulled = false; m.name = 'sea'; scene.add(m); return m;
  })();

  return {
    shared, GLSL: COMMON,
    ready: Promise.all(waits).then(light),
    /** Before drawing: the sky and sea follow the camera. `next` is the view-projection at the shutter's next sample. */
    follow(camera, time, next) { sky.position.copy(camera.position); sea.position.set(camera.position.x, 0, camera.position.z); shared.uTime.value = time; shared.uNextVP.value.copy(next); },
  };
}
