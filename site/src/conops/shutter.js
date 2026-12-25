// An open shutter for rendered films: each frame is the average light of several moments, each nudged by a fraction of a pixel,
// which gives motion blur and smooth edges together. Glow and grading come after, once, as in a camera.
import * as THREE from 'three';
import { FullScreenQuad } from 'three/examples/jsm/postprocessing/Pass.js';
import { ShaderPass } from 'three/examples/jsm/postprocessing/ShaderPass.js';

const radical = (i, b) => { let f = 1, r = 0; while (i > 0) { f /= b; r += f * (i % b); i = Math.floor(i / b); } return r; };
const VERT = 'varying vec2 u; void main(){ u = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }';

/** @returns (t, draw) => void: draw(time, dt, first) poses the scene; `open` is the time the shutter stands open (s). */
export function createShutter(st, { samples, open }) {
  const { renderer, scene, camera, composer } = st, size = new THREE.Vector2();
  const view = new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, stencilBuffer: true }), sum = new THREE.WebGLRenderTarget(1, 1, { type: THREE.FloatType, depthBuffer: false });
  // very bright points are held back a little, or a flame's edge would stay jagged however many samples it gets
  const add = new FullScreenQuad(new THREE.ShaderMaterial({ uniforms: { t: { value: view.texture }, k: { value: 1 / samples } }, depthTest: false, depthWrite: false, transparent: true, blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor,
    vertexShader: VERT, fragmentShader: 'uniform sampler2D t; uniform float k; varying vec2 u; void main(){ gl_FragColor = vec4(min(texture2D(t, u).rgb, vec3(6.0))*k, 1.0); }' }));
  const show = new ShaderPass(new THREE.ShaderMaterial({ uniforms: { tDiffuse: { value: null }, t: { value: sum.texture } }, vertexShader: VERT, fragmentShader: 'uniform sampler2D t; varying vec2 u; void main(){ gl_FragColor = vec4(texture2D(t, u).rgb, 1.0); }' }));
  composer.passes[0] = show; // in place of drawing the scene
  return (t, draw) => {
    renderer.getDrawingBufferSize(size); if (sum.width !== size.x || sum.height !== size.y) { sum.setSize(size.x, size.y); view.setSize(size.x, size.y); }
    for (let i = 0; i < samples; i++) {
      draw(t + open * (i + 0.5) / samples, open / samples, i === 0);
      camera.setViewOffset(size.x, size.y, radical(i + 1, 2) - 0.5, radical(i + 1, 3) - 0.5, size.x, size.y);
      renderer.setRenderTarget(view); renderer.clear(); renderer.render(scene, camera);
      camera.clearViewOffset();
      const auto = renderer.autoClear; renderer.autoClear = false; renderer.setRenderTarget(sum); if (i === 0) renderer.clear(); add.render(renderer); renderer.autoClear = auto;
    }
    renderer.setRenderTarget(null);
    st.render(0, t);
  };
}
