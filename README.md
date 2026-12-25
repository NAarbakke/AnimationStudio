# Kestrel labs

One website of interactive three.js pages (rocket-propulsion labs and two short films), plus the tooling around
it: code-CAD that feeds the pages their models, and scripts that turn the pages into video. Everything shares one Vite project, one
`package.json` and the renderer in `site/src/shared/`.

| Page | URL | Source (under `site/`) | What it is |
| --- | --- | --- | --- |
| Launch | `/` (`index.html`) | `src/launch/` | The launch animation, HUD included |
| Liquid engine | `/engine.html` | `src/engine/` | Gas-generator cycle lab |
| Solid motor | `/srm.html` | `src/srm/` | Solid-motor lab, burn-back from your own CAD |
| The maths | `/math.html` | `src/math/` + `video/manim/` | The labs' equations as ManimGX films (rendered videos, see below) |
| Burevestnik ConOps | `/conops.html` | `src/conops/` | 3-minute notional concept-of-operations film (the bar hides in `?film`) |
| Razorbill drop | `/drone.html` | `src/drone/` | 39 s film, Operation SKYFALL: the Razorbill farm drone drops its sensor rod into a crop field, larvae climb the rod and each crossing of the sensor strip spikes a signal plot (the bar hides in `?film`) |
| X-12 Autonomous | `/x12.html` | `src/x12/` | 51 s investor film: the uncrewed compact X-12 (notional mission fit) in rough seas in a northern Norwegian fjord, a pan round the boat naming its six main parts, a sprint to an escort group and the detection and interception of a one-way attack drone (`npm run video:x12` for the browser render; the Cycles version: `npm run video:x12:bake`, then `npm run video:x12:blender` or `video/x12/render-server.sh` on a GPU server, then `npm run video:x12:finish`) |

All seven are linked by the tabs in the top-left corner (the X-12 tab only on its own page so far). Nothing is published:
the site runs from `npm run dev`, or from `dist/` on any static file server.

```bash
npm install
npm run dev          # http://localhost:5173
npm run build        # type-check, then the static site in dist/; host anywhere
```

## Project layout

```
site/                the website (Vite root): everything here ends up in dist/
  *.html             the seven pages; URLs stay /srm.html etc.
  src/
    shared/          stage (renderer + post + quality), nozzle gas dynamics, plume, lab.css, fonts/ (local webfonts)
    launch/          launch animation (index.html; plain JS module)
    engine/          liquid-engine lab (plain JS module)
    srm/             solid-motor lab: main, burn worker, ballistics, CAD loader, grain volume renderer
    math/            maths page: shows a hint where a film has not been rendered yet
    conops/          Burevestnik ConOps film (main.js; arctic.js: the Novaya Zemlya landforms; world.js: sky, ground, sea and light;
                     smoke.js; shutter.js: motion blur for renders)
    drone/           Razorbill drop film
    x12/             X-12 Autonomous film (fjord terrain, Gerstner sea, wake and spray, launcher rig, HUD)
  public/models/     models the site loads, served as-is at /models/ (srm.glb, srm.json, razorbill.glb, vegetation.glb,
                     x12-compact.glb from blender/x12/model/scripts/export_film.py, the X-12 film's boat);
                     committed, so a fresh checkout runs without the CAD venv or Blender
  public/videos/     the maths page's films, put there by `npm run insert` (git-ignored)
blender/               one folder per film
  run.js             runs a script from this folder in headless Blender (5.1 or newer): npm run blender -- <film>/<script>.py
  shared/            kit.py: mesh builder, AO bake and GLB export (burevestnik.py, vegetation.py);
                     film_kit.py: node helpers, smoke volumes, render loop (launch_film.py, conops_film.py)
  burevestnik/       burevestnik.py: missile exterior, launch site and rocks, source of site/public/models/burevestnik.glb and of
                     out/burevestnik-cruise.glb (the flying missile, for AeroSim); conops_film.py: the ConOps film in Cycles
  launch/            launch_film.py: the rocket launch page as a film, in Cycles
  razorbill/         razorbill.py: SolidWorks GLB → flat, named-part GLB (site/public/models/razorbill.glb); vegetation.py: trees and
                     maize (site/public/models/vegetation.glb); razorbill_teaser.py and skyfall_field.py: films in Cycles
  x12/               x12_film.py: the X-12 Autonomous film, in Cycles
    model/           the compact X-12: X12_Compact.blend as supplied, X12_Compact_AD.blend the one we use
      scripts/       what builds, exports and renders it; renders/ holds the views and studio pictures
cad/
  srm.py             default solid motor (build123d), the source of site/public/models/srm.glb
  requirements.txt   pinned Python packages for cad/.venv
  imports/           third-party CAD received as-is (STEP, GLB)
video/                 one folder per film, plus:
  tools/             render.js: page → MP4 (Playwright + ffmpeg), also used as a module; stills.js: single frames from a film-mode page;
                     web.js: streaming copies; cycles-finish.js: HUD and encode for the Cycles films; hf.js: HyperFrames CLI wrapper
                     (bundled ffmpeg/ffprobe on PATH); render-pack.sh, render-server.sh: rendering on a GPU server
  hyperframes/       HyperFrames compositions: index.html (the solid-motor film), showcase.html (the showcase edit);
                     site/ and clips/ next to them are generated, git-ignored
  conops/            export.js (full ConOps delivery), review.js (timeline checks), score.js (its soundtrack), textures.js (packs the scans),
                     bake.js (the choreography for Blender)
  launch/ skyfall/ teaser/ x12/      the other films: assets, bake, export and finish scripts
  manim/             ManimGX equation scenes: kit.py, srm.py, engine.py, their data (srm.json, engine.json,
                     from export.js), insert.js (renders the films) and requirements.txt (its venv)
  out/               everything generated, git-ignored:
    *.mp4            the current finished films
    older/ games/    earlier cuts; captures of the former Unity versions
    web/ stills/     streaming copies; check frames from stills.js
    work/<film>/     what a film is made from: downloaded assets, bakes, frames, overlays, test renders
reference/           source material: the Hecla & Kemp Burevestnik paper, conops-visual-references.md
                     (what the ConOps exterior and setting follow); rendered/ holds PDF page renders (git-ignored)
tools/pdf/           PDF text extraction and page rendering for reference/ (own venv, see tools/pdf/README.md)
tmp/                 git-ignored scratch space
```

`vite.config.ts`, `tsconfig.json` and `package.json` stay at the top: they configure the whole project, and
`npm run dev` / `build` work from there as before. Scripts that render pages take page paths relative to
`site/` (`"srm.html?film"`).

**Why `public/`?** It is Vite's folder for files that are served and copied to `dist/` exactly as they are,
without bundling or renamed hashes. The solid-motor lab fetches `/models/srm.glb` by that fixed URL at runtime and
reloads it when it changes, so the GLB has to live there. `cad/` holds the Python *source* (and its 21k-file
venv), which must never be published; `site/public/models/` holds only its *output*.

Generated output is never committed. It lands in `video/out/` (finished films at the top, web copies, stills, and each film's working files in `work/<film>/`),
`video/hyperframes/clips/` (clips the showcase is cut from), `site/public/videos/` (the maths page's films) and `dist/` (the built
site). The only generated files in git are the CAD exports in `site/public/models/` and the labs' numbers in
`video/manim/*.json`, because the site and the scenes need them to run.

## Stack

| Layer | Choice | Why |
| --- | --- | --- |
| Renderer | three.js **0.147** (pinned) | Same renderer and version the pages were tuned on, so the look is unchanged. Upgrading (r15x+ changes lighting and colour management) is a deliberate re-tune, not a bump. |
| Build / dev | Vite 6 + TypeScript | Instant reload; watches `site/public/models/` and hot-swaps CAD exports into open pages without losing state. |
| Heavy compute | Web Worker (`site/src/srm/burn.worker.ts`) | Grain voxelisation and the distance transform run off the main thread. |
| CAD | build123d (Python, `cad/.venv`) | Code-CAD scripts export named-part GLBs. CadQuery `Assembly.save('x.glb')` and FreeCAD's glTF export work the same way. |
| Maths films | ManimGX (Python, `video/manim/.venv`) | Equations typeset and animated from the labs' own numbers; one render serves the showcase and `math.html`. |
| Video | Playwright + ffmpeg-static, HyperFrames for editing | Frame-stepped rendering, so output is smooth however slow the GPU is. |

Performance budget (measured on Intel UHD integrated graphics): no MSAA on the HDR target, bloom at half
resolution, render scale starts at ≤1.25× and steps down automatically below ~40 fps, then bloom turns off
as a last resort. See `site/src/shared/stage.ts`.

## Setting up on another machine

The repo holds everything needed to rebuild the site and re-render every video; nothing generated is committed
(no `dist/`, no videos). Versions are pinned: npm through `package-lock.json` (HyperFrames included, so renders
don't download it), Python through `cad/requirements.txt`, `video/manim/requirements.txt` and `tools/pdf/requirements.txt`.

Needs Node 22+ (developed on 24), Python 3.13 and Google Chrome (Playwright drives the installed Chrome;
pass `--channel msedge` to use Edge).

```bash
git clone https://github.com/NAarbakke/AnimationStudio.git && cd AnimationStudio
npm ci
python -m venv cad/.venv && cad/.venv/Scripts/pip install -r cad/requirements.txt
python -m venv video/manim/.venv && video/manim/.venv/Scripts/pip install -r video/manim/requirements.txt
npm run insert       # the maths page's films (needs the manim venv)
npm run build        # the site, in dist/
npm run sample       # or any of the video scripts below
```

(On Linux/macOS the venv paths are `.venv/bin/…`; the `cad` npm scripts assume Windows.)
The venvs are only needed for CAD export and the ManimGX films; the rest of the site and the page renders need
just npm. Skip `npm run insert` and the maths page shows how to make its films instead of playing them. The PDF
tools' venv (`tools/pdf/README.md`) is only for working with the reference paper.

**If a script times out loading a page** right after `npm ci` or a dependency change, run it again: the first dev
server start re-optimises the dependencies, which can outlast a script's page timeout.

**Without internet access** (an intranet machine), the install steps need an npm registry and a PyPI mirror. After
that everything runs offline. The fonts (IBM Plex Mono, Saira Condensed) are in the repo, in
`site/src/shared/fonts/` with their OFL licences, so pages and renders look the same as on a connected machine.

## npm scripts

| Script | Does |
| --- | --- |
| `dev` / `build` / `preview` | Vite dev server, production build to `dist/`, serve the build |
| `cad` / `cad:watch` | Export `cad/srm.py` to `site/public/models/` once / on every save |
| `cad:drone` | Convert the Razorbill GLB to `site/public/models/razorbill.glb` (needs Blender) |
| `blender -- razorbill/vegetation.py` | Rebuild `site/public/models/vegetation.glb` in headless Blender (`BLENDER` overrides the path to `blender.exe`) |
| `render -- <page> [opts]` | Render any page to MP4 (see below) |
| `stills -- <page> <t>…` | PNG frames from a film-mode page at the given seconds, to `video/out/stills/` |
| `video` | Solid-motor film through HyperFrames → `video/out/srm-hyperframes.mp4` |
| `insert` | Export the labs' physics, render the ManimGX films → `video/hyperframes/clips/*-math.mp4` and `site/public/videos/` |
| `sample` | Clip every page, make the inserts, cut the showcase → `video/out/showcase.mp4` |
| `video:conops` | Build, then the full ConOps delivery → `video/out/burevestnik-conops-v2.mp4` (`older/burevestnik-conops.mp4` is the first film, October 2026) |
| `video:conops:review` | Sample the ConOps timeline and check cutaway labels → `video/out/work/conops/review/` |
| `video:drone` | Operation SKYFALL film → `video/out/operation-skyfall.mp4` (39 s, 1080p, 30 fps) |
| `video:skyfall` | Operation SKYFALL programme film (design, assembly, field tests, with a timeline) → `video/out/operation-skyfall-programme.mp4` (77 s) |
| `video:skyfall:field` | Phase 3 of that film rendered in Blender, with the ManimGX signal plot → `video/out/work/skyfall/field-blender.mp4` (hours) |
| `video:launch:blender`, `video:launch:finish` | The launch page (142 s) in Cycles, then HUD and encode → `video/out/rocket-launch.mp4` |
| `video:conops:bake`, `video:conops:blender`, `video:conops:finish` | The ConOps film (180 s) in Cycles, then HUD and encode → `video/out/burevestnik-conops-cycles.mp4` |
| `video:web -- [files] [--crf n]` | Streaming copies of finished videos → `video/out/web/` (see below) |

## Common tasks

| You want to… | Run |
| --- | --- |
| Work on a page | `npm run dev`, open http://localhost:5173 |
| Change a lab, keep the maths page in step | edit the lab, then `npm run insert` and `npm run build` |
| Change the solid motor's CAD | `npm run cad:watch`, pick **CAD** on the Solid motor page |
| Replace the drone model | new GLB in `cad/imports/`, adjust `blender/razorbill/razorbill.py`, `npm run cad:drone` |
| Hand over the site | `npm run insert && npm run build`, copy `dist/` to any static file server (opening the files directly does not work) |
| Make and share a film | its `video:*` script (or `render`), then `npm run video:web`, share from `video/out/web/` |
| Check a few frames of a film | `npm run stills -- "<page>?film" <seconds>…` |

## Using your own CAD (solid motor)

1. Edit `cad/srm.py`, or write your own script, then run `npm run cad:watch` in a second terminal.
   Every save re-exports `site/public/models/srm.glb`.
2. On the Solid motor page, pick **CAD**. Each export is picked up live: the grain burn-back,
   pressure, thrust, charts, plume and tour all recompute from the new geometry.

**Contract.** A GLB with parts named by prefix (case-insensitive):

| Name | Needed | Used for |
| --- | --- | --- |
| `grain…` | yes, one or more closed solids | voxelised; burn-back distance field, Ab(w), propellant mass |
| `nozzle…` | yes | sliced along the axis; throat and exit radius, flow profile |
| `case…` | optional | case inner radius (particle/plume bounds); displayed |
| `insulation…`, `liner…`, `forward_closure…`, `igniter…`, anything else | optional | displayed |

- Axis, orientation and units (m or mm) are detected: the axis runs from nozzle to grain, and the throat
  is found as the narrowest nozzle section.
- An optional `site/public/models/srm.json` next to the GLB sets
  `{"units": "mm", "inhibit": ["forward", "aft"], "meop_MPa": 9}`. Inhibited ends are treated as bonded and
  don't burn; `meop_MPa` is the case pressure limit used for burst warnings.
- The grain is assumed case-bonded on its outside. Faces open to the port or to the end gaps burn.

## Rendering video

### Any page: `video/tools/render.js`

```bash
npm run render -- "srm.html?film" --duration 18        # video/out/srm.mp4, 1920x1080 @ 30 fps
npm run render -- index.html --duration 60 --fps 60    # the launch, HUD included
npm run render -- engine.html --size 1280x720 --out video/out/engine-720.mp4
npm run stills -- "conops.html?film" 10 30 95          # check shots without a full render
```

`render.js` starts the Vite dev server, opens the page in headless Chrome through Playwright, steps it
one frame at a time on a virtual clock and pipes the screenshots to ffmpeg (H.264). Frames are stepped rather
than recorded live, so the result is smooth however slow the GPU is. `--click <selector>` (repeatable) presses
a control before the first frame. A page that sets `window.__film` (`srm.html?film`, `conops.html?film`, `drone.html?film`) is
given the time directly; any other page is driven through `requestAnimationFrame`, so CSS transitions there
still run in real time and look snappier than live. `renderVideo()` is exported for use from other scripts.
ffmpeg comes from the `ffmpeg-static` package (`FFMPEG_PATH` overrides it); the browser is the installed
Chrome (`--channel msedge` or `chromium` to change).

### Visual detail

The six 3D pages share a small, deterministic material texture in `site/src/shared/finish.ts`.
It projects onto the local axes of each mesh, including imports without UV coordinates. Paint, brushed
metal, matte surfaces and rubber have different amounts of grain and roughness. Existing decals and
vertex colours remain visible. The field scene shades the backs of leaves and softens distant foliage.

Append `?film` to preview a capture. At native resolution this adds edge smoothing to the 3D view
before the browser draws text. The launch page also includes Earth, clouds, atmosphere and smoke
particles in film mode. Interactive playback keeps the beams and plumes with a lighter background.
`npm run render` enables film mode for local `index.html` and `engine.html` captures automatically.

For the compact X-12, `npm run blender -- x12/model/scripts/render_studio.py` renders three studio
angles and two water views using the sky from `node video/x12/assets.js`. The script applies its
lights and finishes in memory and leaves both Blender files unchanged. Set `X12_OUT` to a fresh
folder to keep older renders. Set `X12_MODEL=X12_Compact` to use the original model.

The X-12 film uses the compact X-12 too. After changing `X12_Compact_AD.blend`, run
`npm run blender -- x12/model/scripts/export_film.py`. It writes `site/public/models/x12-compact.glb` in the film's frame,
one node per part with the EO/IR, launcher and weapon station rigs, then bake again.

### HyperFrames edits

Both go through `video/tools/hf.js`, which runs the HyperFrames CLI with the bundled ffmpeg and ffprobe on `PATH`:

- `npm run video` films the solid motor directly: it builds the site into `video/hyperframes/site` and renders the
  composition in `video/hyperframes/index.html`, which drives the lab's `window.__film` clock, to `video/out/srm-hyperframes.mp4`.
- `npm run sample` uses everything: Playwright renders a clip of each page into `video/hyperframes/clips/`, `insert`
  renders the ManimGX equation inserts, then HyperFrames cuts them together with titles (`video/hyperframes/showcase.html`)
  into `video/out/showcase.mp4`.

### ManimGX equation scenes

`video/manim/srm.py` and `engine.py` (sharing `kit.py`) write out the labs' equations with the labs' own numbers.
`export.js` loads each lab headless and saves its physics to `srm.json` / `engine.json` (committed, so the scenes
can be rendered as they are). `npm run insert` re-exports, renders both films once at 4K (a few minutes in all) and
writes them to `site/public/videos/` at 3840x2160 for the maths page (sharp full screen on any monitor, ~4 MB each)
and to `video/hyperframes/clips/` scaled to 1080p for the showcase; rebuild the site afterwards.
After changing either lab, run it again so the films show the new numbers. `npm run insert -- inspect` writes
storyboards and layout checks only.

### Burevestnik ConOps

The sequence is a notional reconstruction after Hecla & Kemp, Figure 4 (paper in `reference/`); the authors also
allow that the twin boosters were for testing only.

The red exterior follows Figures 2–3, with a squared body, long pale side pods,
panel detail and a ventral tail fin. The setting evokes Novaya Zemlya's rocky,
snow-patched coast and mountain ridges; it is an illustrative landscape, not a
surveyed site. See [visual reference notes](reference/conops-visual-references.md).
The [project PDF tools](tools/pdf/README.md) extract text and render reference
pages using a persistent environment in `tools/pdf/.venv/`.

The exterior, launch site and rocks come from `blender/burevestnik/burevestnik.py`: procedural meshes with ambient occlusion baked in
Cycles. Run `npm run blender -- burevestnik/burevestnik.py` after changing it. The shell keeps the film's outer dimensions and its colour comes from
the materials in `site/src/conops/main.js`; the vertices only carry AO, seams and weathering. The launcher, shelter, containers and
other site furniture are invented scene dressing. The cutaway internals are still built in `main.js`.
The skin has the belly intake cut into the fairing shoulder, with its duct, and a recessed tail base. A `nozzle` node is
exported too. The film uses all of it. The same run writes `blender/burevestnik/out/burevestnik-cruise.glb`: the missile as
it flies (wings and tails deployed, no boosters), a lighter hull without rivets, the red paint baked into the vertex colours and AO
baked over the whole assembly. AeroSim's terrain-flight pages use it (`scripts/bake_burevestnik_model.py` there).

```bash
npm run video:conops:review   # sample the timeline, check cutaway label placement
npm run video:conops          # video/out/burevestnik-conops-v2.mp4: 3:00, 1080p, 30 fps, ambient audio
```

Sky, rock, tundra, snow and concrete are Poly Haven scans (CC0), packed into `site/public/textures/conops/` by `node video/conops/textures.js`
(needs the scans that `video/x12/assets.js` and `video/launch/assets.js` download). In `?film` every frame averages six moments of a
1/60 s shutter; `&samples=1` is quicker for checks.

The export renders six 30 s sections from a frozen copy of the build (`video/out/work/conops/site/`) into
`video/out/work/conops/parts-<hash>/`, so `--resume` continues an interrupted run and `--mux-only` only redoes the
audio and chapters. The final MP4 has chapter markers, source/uncertainty cards and a synthesized ambient
soundtrack (`score.js`, no weapon sounds); on-screen captions carry the explanation. Media validation details go to
`video/out/burevestnik-conops-v2.validation.json`.

### Web copies

The renders are masters (CRF 14–18, large: the ConOps film is ~118 MB). `npm run video:web` re-encodes every
`.mp4` directly in `video/out/` into `video/out/web/` at CRF 26 with `+faststart`, keeping audio and chapters:
about a quarter of the size (ConOps 27 MB, showcase 6 MB) and visually the same (SSIM 0.98 against the master).
`--crf` trades size for quality (lower is bigger). Videos are never committed; copy them from `video/out/`
to wherever they are shared.

### Razorbill drop

`blender/razorbill/razorbill.py` imports the SolidWorks GLB `cad/imports/2000_Razorbill_farm_drone.glb`, flattens its assembly
into one frame and renames the parts by their SolidWorks part numbers (`hub`, `battery`, `arm_N`, `leg_N`, `motor_N`,
`prop_N`, `release_*`, `rod_*`). The film colours parts by those names and spins `prop_N` about `motor_N`. For the drop
it turns `release_hook` and `release_horn` together, shifts `release_lever` between them, and flies the `rod_*` parts
on their own. The pivots are estimated from the geometry, since the GLB has no motion data; they are `HOOK_PIVOT` and
the horn's pivot in `site/src/drone/main.js`. The STEP (AP214) next to it is the same assembly, kept as the exact
source geometry.

```bash
npm run cad:drone      # GLB → site/public/models/razorbill.glb
npm run video:drone    # video/out/operation-skyfall.mp4
npm run stills -- "drone.html?film" 7 19 23.5 32   # check shots
```

A wide shot carries the title, then one long scan (wide, in to the rod's nose, up the rod, the airframe, back to the fishhook) leads to the release (0.4× speed),
the fall and a cut to the strike. The crop fades back in a lane toward the camera (`REVEAL`) and four larvae climb the
rod. The plot is computed from their positions against the spiral strip `rod_tape` (12.5 mm wide, 60 mm pitch), so each
spike lines up with a crossing; its shape and height are illustrative, not sensor data.

The trees and maize come from `blender/razorbill/vegetation.py`: seeded procedural meshes with ambient occlusion baked in Cycles
and all colour in the vertices. Run `npm run blender -- razorbill/vegetation.py` after changing it; the film instances the nodes
in `vegetation.glb`, using `crop_hero_N` round the rod's landing point and `crop_field_N` elsewhere, `tree_N` on the hedges and
`tree_far_N` beyond them.

### Razorbill teasers

Two dark 21 s launch teasers (1080p, 24 fps) with the same titles and soundtrack, cut to the same beats (3.75, 7.5, 11.5 and 16.5 s). The words are `TITLES` in `video/teaser/finish.js`, the sound is synthesised by `video/teaser/audio.py` (needs numpy on `python`, or set `PYTHON`).

```bash
npm run video:teaser:shoot     # video/out/razorbill-teaser-shoot.mp4: the real airframe path-traced in Cycles
npm run video:teaser:figure    # video/out/razorbill-teaser-figure.mp4: an isometric illustration drawn with the Anatomy kit
node video/teaser/finish.js shoot --reuse    # keep the base picture, redo only grade, titles and audio
```

`blender/razorbill/razorbill_teaser.py` writes every second frame to `video/out/work/teaser/frames/` and skips frames already there (82 minutes on the i7-10610U); `finish.js` interpolates each shot on its own to 24 fps. `video/teaser/figure/build.mjs` draws the plate from sizes measured on `razorbill.glb` (the shapes are drawn from those sizes, not traced) and `live.js` is its film clock. Anatomy is installed as a project skill in `.claude/skills/anatomy` (MIT, upstream commit `1482e84`); the figure imports its kit from there.

### Operation SKYFALL programme film

One 77 s film of the programme, with a timeline along the bottom that fills as each phase runs:

| Phase | When / where | Picture |
| --- | --- | --- |
| 1 Design of Razorbill | Fall 2026, StartupLab | The Anatomy plate as a blueprint: outlines draw on, faces fill in, dimensions and callouts, design freeze (REV A → C) |
| 2 Assembly of drone | Winter 2027, Sagene, Oslo | The same plate shaded on the bench: it explodes, closes up assembly by assembly, the props spin up and it lifts off, dissolving into the field |
| 3 Field tests to verify ConOps | Spring 2027, NIBIO-affiliated farm | The Razorbill drop film (`drone.html?film&notitle&blend`: opens close on the drone at the drawing's angle and pulls back into the wide, then the drop, the rod, larvae climbing it, the signal plot) |

```bash
npm run video:skyfall                        # video/out/operation-skyfall-programme.mp4
node video/skyfall/export.js --reuse         # redo only the pieces missing from video/out/work/skyfall/
node video/skyfall/export.js --field         # also re-render the field film (the slow part)
node video/skyfall/build.mjs && node video/skyfall/stills.js 9 15 23 30   # check plate shots
```

The running order, words, dates and places are all in `video/skyfall/phases.mjs`. `build.mjs` draws the plate from
`video/teaser/figure/razorbill.mjs` (the teaser's drawing, shared) and `live.js` is its clock, in programme seconds.
`timeline.html` is the strip, rendered with alpha and laid over the cut. The field film is rendered once and kept in
`video/out/work/skyfall/field.mp4` and redone when its page string in `phases.mjs` changes; pass `--field` after changing the drone page itself. No soundtrack yet.

**Phase 3 rendered in Blender.** The field tests can come from Blender instead of the browser. The choreography stays in
`site/src/drone/main.js`; Blender only renders it:

```bash
npm run video:skyfall:field    # bake, Blender render, plot -> video/out/work/skyfall/field-blender.mp4
npm run video:skyfall          # then uses it (pass --three for the browser film)
```

1. `video/skyfall/field/bake.js` steps the film without drawing it and writes out, per frame, the camera, every moving part,
   the larvae meshes, clods, dust and the shader inputs, plus the 313 000 plants once (`video/out/work/skyfall/blender/`).
   It skips itself when current; `--force` after editing the film.
2. `blender/razorbill/skyfall_field.py` rebuilds the scene from that: the GLB models, the ground and sky shaders ported to nodes,
   crops and trees as instances that sway in the wind and downwash, and renders `frames/NNNN.png`. EEVEE at 8 samples is
   about 10–40 s a frame on this laptop (Quadro P520), so 4–8 hours for 1170 frames; it resumes where it stopped.
   `FIELD_ENGINE=cycles`, `FIELD_SAMPLES`, `FIELD_FRAMES` (e.g. `450,800`) and `FIELD_OUT` are for tests.
3. `video/skyfall/field/finish.js` renders the signal plot (`video/manim/signal.py`, ManimGX) on black and on white,
   takes its transparency from the difference, lays it over the frames and fades out. The plot keeps the film's place
   and clock and adds a detection level: each time the signal rises through it, a ring flashes, a tick stays on the
   time axis, and the count goes up.

## Not done yet

- **CAD import for the liquid engine.** The same pattern applies: slice a `chamber`/`nozzle` part for the
  contour that drives the 1-D flow, spin `rotor*` parts, and take flow paths from a manifest. The engine
  code is still procedural.
- Solid-motor physics omits erosive burning, throat erosion and the ignition transient. The footnote on
  the page says so.

## Rendering the Cycles films on a GPU server

The launch, ConOps and Skyfall films take days on the laptop. `bash video/tools/render-pack.sh launch|conops|skyfall` packs what a
render needs into `video/out/work/<film>-render.tgz` (run the film's bake and asset scripts first). On the server, unpack it and run the
command it printed: `video/tools/render-server.sh` fetches Blender and starts one process per GPU. Frames already rendered are skipped, so
it can be stopped, restarted or split over machines with `LAUNCH_FRAMES=0-999`, `CONOPS_FRAMES=...`, `FIELD_FRAMES=...`. Copy the
frames back into the same folder here and run the film's finish script. Sky and ground scans are CC0 (Poly Haven); the Earth maps are
CC BY 4.0, credit "Solar System Scope".
