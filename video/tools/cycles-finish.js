// Finishes a film rendered by Blender: the page's HTML layer (HUD, captions, callouts, cards) captured on a transparent page and
// laid over the Cycles frames, a light lens finish, then a master and a copy under 100 MB.
//   node video/tools/cycles-finish.js launch | conops [--reuse] [--overlay-only]
//     --reuse         keep overlay frames already captured
//     --overlay-only  just capture the overlay
// Frames come from blender/launch/launch_film.py and blender/burevestnik/conops_film.py (NNNN.png, 24 fps).
// (The X-12 film has its own, video/x12/finish.js, for its thermal shot.)
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import ffmpegStatic from 'ffmpeg-static';
import { chromium } from 'playwright';
import { createServer } from 'vite';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..'), FPS = 24, LIMIT = 100e6;
const FILMS = {
  // the launch page has no film mode: it runs on a virtual clock, 60 ticks a second, as video/tools/render.js drives it
  launch: { page: 'index.html', work: 'work/launch', frames: 3401, out: 'rocket-launch', clock: true, hide: '.labs, .ctl, .mission p { display: none !important }' },
  conops: { page: 'conops.html?film&overlay', work: 'work/conops', frames: 4320, out: 'burevestnik-conops-cycles', hide: '' },
};
const film = FILMS[process.argv[2]];
if (!film) { console.error(`usage: node video/tools/cycles-finish.js ${Object.keys(FILMS).join('|')} [--reuse] [--overlay-only]`); process.exit(1); }
const NF = film.frames, work = join(root, 'video/out', film.work), frames = join(work, 'frames'), overlay = join(work, 'overlay');
const out = join(root, `video/out/${film.out}.mp4`), master = join(root, `video/out/${film.out}-master.mp4`);
const name = f => `${String(f).padStart(4, '0')}.png`, all = [...Array(NF).keys()];
mkdirSync(overlay, { recursive: true });

// ---- 1. the HTML layer, transparent, one PNG per frame
const reuse = process.argv.includes('--reuse');
if (!reuse || !all.every(f => existsSync(join(overlay, name(f))))) {
  const server = await (await createServer({ configFile: join(root, 'vite.config.ts'), logLevel: 'warn', server: { hmr: false, watch: null } })).listen();
  const browser = await chromium.launch({ channel: 'chrome', args: ['--ignore-gpu-blocklist', '--enable-gpu', '--use-angle=d3d11'] });
  try {
    const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
    page.on('pageerror', e => console.error(`[page] ${e.message}`));
    if (film.clock) await page.addInitScript(() => {
      let now = 0, queue = [], id = 0;
      performance.now = () => now;
      window.requestAnimationFrame = cb => (queue.push([++id, cb]), id);
      window.cancelAnimationFrame = h => { queue = queue.filter(([i]) => i !== h); };
      window.__step = ms => { now += ms; const q = queue; queue = []; for (const [, cb] of q) cb(now); };
    });
    await page.goto(new URL(film.page, server.resolvedUrls.local[0]).href, { waitUntil: 'load' });
    if (!film.clock) { await page.waitForFunction(() => window.__film, null, { timeout: 120_000 }); await page.evaluate(() => window.__film.ready); }
    await page.evaluate(() => document.fonts.ready);
    await page.addStyleTag({ content: `html, body { background: transparent !important } #c { visibility: hidden !important } ${film.hide}` });
    const cdp = await page.context().newCDPSession(page);
    await cdp.send('Emulation.setDefaultBackgroundColorOverride', { color: { r: 0, g: 0, b: 0, a: 0 } });
    for (let f = 0; f < NF; f++) {
      if (film.clock) await page.evaluate(([n, ms]) => { for (let k = 0; k < n; k++) window.__step(ms); }, f ? [3, 1000 / FPS / 3] : [1, 0]);
      if (reuse && existsSync(join(overlay, name(f)))) continue;
      if (!film.clock) await page.evaluate(t => window.__film.seek(t), f / FPS);
      const { data } = await cdp.send('Page.captureScreenshot', { format: 'png', optimizeForSpeed: true });
      writeFileSync(join(overlay, name(f)), Buffer.from(data, 'base64'));
      if (f % 240 === 0) console.log(`overlay ${f}/${NF}`);
    }
  } finally { await browser.close(); await server.close(); }
}
if (process.argv.includes('--overlay-only')) process.exit(0);

// ---- 2. composite and finish (needs every Blender frame)
const have = new Set(existsSync(frames) ? readdirSync(frames) : []), missing = all.filter(f => !have.has(name(f)));
if (missing.length) { console.error(`${missing.length} of ${NF} Blender frames missing (first: ${missing.slice(0, 8).join(', ')})`); process.exit(1); }
const graph = [
  '[0:v]format=rgb24,split[base][hi]',
  // a soft bloom from the brightest parts only: flames, lamps, sun glints
  `[hi]lutrgb=r='max(val-205,0)*5':g='max(val-205,0)*5':b='max(val-205,0)*5',gblur=sigma=26[glow]`,
  '[base][glow]blend=all_mode=screen:all_opacity=0.32,vignette=angle=PI/5.5,noise=alls=3:allf=t+u[img]',
  '[img][1:v]overlay=format=auto,format=yuv420p[v]',
].join(';');
function run(args) { const r = spawnSync(process.env.FFMPEG_PATH || ffmpegStatic, ['-y', '-loglevel', 'error', ...args], { stdio: 'inherit', cwd: work }); if (r.status !== 0) throw new Error(`ffmpeg failed (${r.status})`); }
const rate = ['-framerate', String(FPS)];
run([...rate, '-i', join(frames, '%04d.png'), ...rate, '-i', join(overlay, '%04d.png'), '-filter_complex', graph, '-map', '[v]', '-c:v', 'libx264', '-preset', 'slow', '-crf', '16', '-movflags', '+faststart', master]);
console.log(`${master}: ${(statSync(master).size / 1e6).toFixed(1)} MB`);
const kbps = Math.floor(LIMIT * 0.97 * 8 / (NF / FPS) / 1000); // two passes at the bitrate that lands just under the limit
const enc = ['-i', master, '-c:v', 'libx264', '-preset', 'slow', '-b:v', `${kbps}k`, '-maxrate', `${Math.round(kbps * 1.6)}k`, '-bufsize', `${kbps * 3}k`, '-pix_fmt', 'yuv420p'];
run([...enc, '-pass', '1', '-passlogfile', 'x264pass', '-an', '-f', 'mp4', process.platform === 'win32' ? 'NUL' : '/dev/null']);
run([...enc, '-pass', '2', '-passlogfile', 'x264pass', '-movflags', '+faststart', out]);
console.log(`${out}: ${(statSync(out).size / 1e6).toFixed(1)} MB at ${kbps} kb/s`);
