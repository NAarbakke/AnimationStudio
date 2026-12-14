import * as THREE from 'three';

// One seamless, mipmapped tile for all opaque finishes. Red is broad mottling,
// green and blue are surface slopes, alpha is the grain of brushed metal.
let tile: THREE.DataTexture | undefined;
function finishTexture() {
  if (tile) return tile;
  let seed = 41;
  const rand = () => (seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) / 4294967296;
  const size = 256, data = new Uint8Array(size * size * 4);
  const field = new Float32Array(size * size);
  for (const n of [4, 8, 16, 32, 64]) {
    const grid = Float32Array.from({ length: n * n }, () => rand() - 0.5);
    const at = (x: number, y: number) => grid[(y % n) * n + x % n];
    const fade = (t: number) => t * t * (3 - 2 * t);
    for (let i = 0; i < field.length; i++) {
      const x = (i % size) * n / size, y = Math.floor(i / size) * n / size;
      const a = Math.floor(x), b = Math.floor(y), u = fade(x - a), v = fade(y - b);
      const lo = at(a, b) * (1 - u) + at(a + 1, b) * u;
      const hi = at(a, b + 1) * (1 - u) + at(a + 1, b + 1) * u;
      field[i] += (lo * (1 - v) + hi * v) / Math.sqrt(n);
    }
  }
  for (let y = 0; y < size; y++) {
    const line = rand();
    for (let x = 0; x < size; x++) {
      const i = y * size + x;
      data[4 * i] = 255 * THREE.MathUtils.clamp(0.5 + field[i], 0, 1);
      data[4 * i + 1] = 256 * rand();
      data[4 * i + 2] = 256 * rand();
      data[4 * i + 3] = 255 * line;
    }
  }
  tile = new THREE.DataTexture(data, size, size);
  tile.wrapS = tile.wrapT = THREE.RepeatWrapping;
  tile.magFilter = THREE.LinearFilter;
  tile.minFilter = THREE.LinearMipmapLinearFilter;
  tile.generateMipmaps = tile.needsUpdate = true;
  return tile;
}

// Colour variation, roughness variation, slope strength, directional grain.
const finishes = {
  paint:   [0.24, 0.26, 0.045, 0],
  metal:   [0.19, 0.28, 0.035, 0.55],
  rubber:  [0.29, 0.27, 0.075, 0],
  matte:   [0.34, 0.31, 0.085, 0],
};

// Project along all three local axes, before any animation, so unwrapped and
// UV-less models behave alike. Mip filtering fades the grain in wide shots.
const fragment = `
  vec3 wFinish = pow(abs(vFinishN), vec3(4.0));
  wFinish /= max(dot(wFinish, vec3(1.0)), 1e-5);
  vec4 fx = (texture2D(uFinishTile, vFinishP.zy) - 0.5) * wFinish.x;
  vec4 fy = (texture2D(uFinishTile, vFinishP.xz) - 0.5) * wFinish.y;
  vec4 fz = (texture2D(uFinishTile, vFinishP.xy) - 0.5) * wFinish.z;
  vec4 grain = fx + fy + fz;
  float tone = grain.r + grain.g * 0.24 + grain.a * uFinish.w;
  diffuseColor.rgb *= 1.0 + tone * uFinish.x;
  roughnessFactor = clamp(roughnessFactor + (tone + 0.2 * grain.b) * uFinish.y, 0.05, 1.0);
  vec3 slope = vec3(fy.g + fz.g, fx.b + fz.b, fx.g + fy.b);
  mat3 basis = mat3(normalize(normalMatrix[0]), normalize(normalMatrix[1]), normalize(normalMatrix[2]));
  normal = normalize(normal + basis * slope * (faceDirection * uFinish.z));
`;

/** Apply once, after any scene-specific shader hooks. Tile width is in scene units. */
export function finish<T extends THREE.MeshStandardMaterial>(mat: T, kind: keyof typeof finishes, width = 1): T {
  const previous = mat.onBeforeCompile, key = mat.customProgramCacheKey();
  mat.onBeforeCompile = (shader, renderer) => {
    previous.call(mat, shader, renderer);
    shader.uniforms.uFinishTile = { value: finishTexture() };
    shader.uniforms.uFinish = { value: new THREE.Vector4(...finishes[kind]) };
    shader.uniforms.uFinishWidth = { value: width };
    const varyings = 'varying vec3 vFinishP, vFinishN;\n';
    shader.vertexShader = varyings + 'uniform float uFinishWidth;\n' +
      shader.vertexShader.replace('#include <begin_vertex>', `#include <begin_vertex>
        vec3 scale = vec3(length(modelMatrix[0].xyz), length(modelMatrix[1].xyz), length(modelMatrix[2].xyz));
        vFinishP = position * scale / uFinishWidth;
        vFinishN = normalize(normal / max(scale, vec3(1e-8)));`);
    shader.fragmentShader = varyings + 'uniform mat3 normalMatrix; uniform sampler2D uFinishTile; uniform vec4 uFinish;\n' +
      shader.fragmentShader.replace('#include <normal_fragment_maps>', '#include <normal_fragment_maps>\n' + fragment);
  };
  mat.customProgramCacheKey = () => key + '/finish';
  return mat;
}
