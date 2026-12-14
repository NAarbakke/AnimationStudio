import type { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js';
import { ShaderPass } from 'three/examples/jsm/postprocessing/ShaderPass.js';
import { FXAAShader } from 'three/examples/jsm/shaders/FXAAShader.js';

/** Smooth high-contrast silhouettes after grading, before the HTML overlay.
 * Captures using --scale already get a downsampling pass in ffmpeg. */
export function addFilmAA(composer: EffectComposer) {
  if (!new URLSearchParams(location.search).has('film') || devicePixelRatio > 1) return;
  const pass = new ShaderPass(FXAAShader);
  pass.setSize = (w, h) => pass.uniforms.resolution.value.set(1 / w, 1 / h);
  composer.addPass(pass);
}
