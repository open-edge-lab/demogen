# demogen

![edge horizon: a single fragment shader rendered live in the browser by the demogen player](docs/img/edge-horizon.jpg)

[English](#english) · [Italiano](#italiano)

## English

**Offline** generator of realtime demoscene-style demos from a text prompt.

- The user types a prompt; an LLM writes the GLSL shaders (GLSL ES 3.00, `mainImage` contract).
- **Our own rendering engine** (a WebGL2 player) renders the demo in realtime: on macOS it uses the GPU (ANGLE → Metal), with a **CPU fallback** (SwiftShader) when no GPU is available.
- A vision LLM looks at the frames captured by the engine and iterates (critique → revision), after numeric gates (NaN, black frames, flicker, WCAG 2.3.1 flashes, perf, size).
- GPU and LLM usage is confined to the generation phase. No video output in the first step.

See `docs/demogen-piano-implementazione.md` (plan v2), `docs/piano-esecuzione.md` (roadmap) and
`docs/review-piano-correzione.md` (review and fixes); the design docs are in Italian.

### Setup

```bash
uv sync                              # Python environment (3.11+)
uv run playwright install chromium   # browser for the engine/harness
npm install                          # player workspace
npm run build                        # player build (player/dist/)
uv run demogen doctor                # checks the environment + GPU/CPU renderer
```

### Menu

```bash
npm run menu                           # interactive menu (Windows: also double click run.cmd; macOS/Linux: sh run.sh)
npm run menu -- --action list          # list of the entries, which also run without the menu
npm run menu -- --action kill --yes    # closes leftover processes (Playwright browsers, python, node)
npm run menu -- --setup                # uv sync before the menu
uv run demogen menu                    # the same menu, without the launcher
```

The whole app is in one menu styled like the generation panel (`demogen/menu.py`; the launcher
`scripts/run.mts`, TypeScript run by Node ≥ 22.18 without a build step, finds uv, creates the environment
if missing and starts it; it works the same on Windows, macOS and Linux). At the top: venv and player
status, today's and this month's LLM spending against the caps, the models of each role, the detected GPU
and leftover processes. Entries: generate (real LLM or `--fake`, with music and a per-run spending cap),
resume, plan, revise, music, report, open, preview; examples (main demo in realtime, the cat demo, play, inspect,
still: one image up to 8K of a modern example, poster: the first frame for a web embed, bundle, web pages);
setup, doctor, LLM config, spending caps, tests, calibrate; show and close demogen processes. Each entry
is tagged `[GPU]` (realtime rendering: choppy without a GPU), `[CPU]` (same speed with or without a GPU)
or `[CPU+]` (runs on CPU alone; a GPU speeds up the checks). With `--action` the questions take their
default and confirmations (spending, closing, opening the browser) are yes only with `--yes`. Ctrl+C
during a command goes back to the menu (the command gets time to save its state and close the browser).

### LLM configuration

```bash
uv run demogen init                  # creates demogen.yaml from the demogen/demo.yaml template
uv run demogen models check          # tries each role (text / vision / json) with a minimal call
```

`demogen.yaml` is in `.gitignore`: the OpenRouter key can live in `providers.openrouter.api_key`
(only there) or in an environment variable named by `api_key_env`. Roles: `orchestrator`,
`critic` (needs vision), `math`, `fixer`, `composer`. `pricing` holds prices per million tokens
(used when the provider does not return the cost).

**LLM spending caps** (`budget:` in `demogen.yaml`, or `demogen budget` / the Spending caps entry):

| key | meaning |
|---|---|
| `max_total_cost_usd` | maximum spending of one generation (also `--max-cost` on generate/resume/revise/music) |
| `max_daily_cost_usd` | maximum spending per day, across all generations (`null` = no cap) |
| `max_monthly_cost_usd` | maximum spending per month, across all generations |
| `max_calls_per_run` | maximum number of LLM calls in one generation |
| `max_wall_minutes` | maximum duration of one generation |

Before every call the maximum cost is estimated (prompt + `max_tokens`): if it would break a cap the
call is not made and the generation stops with the reason (when the scenes are ready, the bundle is
built from the best versions). Daily and monthly spending come from the local ledger
`<cache_dir>/spend.jsonl` (one line per paid call).

```bash
uv run demogen budget                                   # spending today, this month, per project, and the caps
uv run demogen budget --daily 3 --monthly 20 --calls 80 # sets the caps (0 = no cap)
```

### Generating a demo

```bash
uv run demogen generate "neon tunnel pulsing on the kick" --duration 30 --bpm 128 --project projects/tunnel
uv run demogen generate "plasma 8s" --project projects/t --fake      # fake LLM, no API calls
uv run demogen generate "..." --music "acid techno, four on the floor" # music driven by a prompt
uv run demogen generate "..." --no-music --max-cost 0.5              # silent demo, per-run spending cap
uv run demogen generate "..." --loop                                 # continuous loop (no flag: the prompt decides)
uv run demogen generate "..." --profile retro                        # retro style (320x180, 16-color palette) for every scene
uv run demogen generate "..." --review-plan                          # stops after the plan: read it, change it, then resume
uv run demogen plan projects/tunnel                                   # shows the plan: scenes, timing, palette
uv run demogen plan projects/tunnel --scene s1 --description "..."    # changes a scene yourself (also --title, --motion)
uv run demogen plan projects/tunnel --note "the cat is black"         # the LLM rewrites the plan with your note (one call)
uv run demogen play projects/tunnel --scene s2                        # preview of one scene, also during the generation
uv run demogen music projects/tunnel --prompt "slow synthwave"       # (re)composes only the soundtrack
uv run demogen resume projects/tunnel                                 # resumes without repeating the calls already made
uv run demogen revise projects/tunnel --scene s2 --note "less fog, more contrast on the kick"
uv run demogen report projects/tunnel                                 # prints report.md
```

The project holds `spec.json`, `style.glsl`, `scenes/<id>/vN.*` (sources, probes, critiques, oracle
math), `llm_calls/` (redacted logs), `state.json` (steps done, spending) and `out/` with
`<title>.demo` + a standalone `<title>.html`: click to start, then a control bar with Start/Pause,
Stop (back to the start), continuous Loop on/off, clickable position and time, and, when the demo has
music, mute and volume, remembered for the next visit (keys: space, S, L, M, up/down arrows). The page
follows the window: when it is resized the player adapts resolution and graphics, even while paused;
retro scenes (fixed internal resolution) keep their proportions with black bars. `resume`, `revise` and
`music` also accept `--fake`. The style (`--profile modern|retro`, default modern) is the user's choice and
applies to every scene: the LLM cannot change it scene by scene.

**Plan review and previews.** The first step writes the plan in `spec.json`: scenes (what you see, how it
moves), timing, palette, art direction. It is one cheap call; most of the cost comes later, while the
scenes are drawn and judged. With `--review-plan` (in the menu: "review the plan first", yes by default)
the generation stops there: `demogen plan` shows the plan, `--scene s1 --description/--title/--motion`
changes a scene without calling the LLM, `--note "..."` asks the LLM to rewrite the plan (the CLI flags
still win: duration, BPM, style, loop), and `demogen resume` draws it. The plan can change only before the
style step; afterwards a scene changes with `revise`. `demogen play <project> --scene s1 [--version N]`
plays one scene in a loop as it will look in the demo (project style, oracle functions, post-processing;
default: the best version so far, else the latest), also while the generation is running: it only reads
the project. The 16 frames the critic saw are in `scenes/<id>/vN.probe/contact.png`. In the menu: Plan
and Preview (which also offers to open the frame sheet).

![Frame sheet: 16 frames of a demo on one image, each with its time and bar](docs/img/whisker-hunt-contact.png)

*The frame sheet the critic judges: 16 frames spread over the demo, each with its time and bar (here
`demogen inspect` on `examples/whisker_hunt.timeline.json`).*

**Music.** After the shaders, the `composer` role writes the soundtrack (`mainAudio` in GLSL, on the
demo's BPM), driven by `--music` or, when missing, by the demo prompt. It is listened to automatically:
compilation, loudness, NaN, compute cost (≥ 10× realtime), strong hits on the rhythm grid, distortion,
silent bars; on a blocking problem the composer revises it. Versions in `audio/vN.*` with a
spectrogram; `--no-music` makes a silent demo.

In a terminal, `generate`, `resume` and `revise` show a live panel: steps S0–S9 with a progress bar,
each scene with phase, version, cost and score, the LLM calls in flight with their running time and the
credits spent against the cap. `--plain` (or redirected output, or `DEMOGEN_PLAIN=1`) keeps only the
text log.

**Perf.** Every scene is measured in multiples of a reference scene
(`demogen/critic/reference_scene.glsl`: a raymarched tunnel, 96 steps, normals, soft shadows), in the
same browser and at the same resolution, so the check also holds on SwiftShader. Above 4×
(`realtime.max_ref_ratio_p95`) the scene is blocking and the LLM has to lighten it; in the final bundle
the excess stays a warning in the report. With `--gpu hardware` the absolute ms budgets on the real GPU
apply as well; the fixed cost of a measurement (an empty scene with the same rendering: GPU sync and the
player's compositing, a few ms on some GPUs) is subtracted first, otherwise scaling it to the budget
resolution failed even an empty scene. The budgets are set for the development machine (Apple Silicon):
on a slower GPU a scene can be over budget there and still fine on the target. When a demo is slow the
player goes down to 1/4 of the resolution.

### Other commands

```bash
uv run demogen play examples/timeline.json        # realtime rendering in a window (also a single .glsl)
uv run demogen inspect examples/timeline.json     # metrics + gates + sheets in out/inspect_*/
uv run demogen bundle examples/timeline.json --out out   # .demo + .html from a hand-written timeline
uv run demogen probe examples/timeline.json --gpu swiftshader
uv run demogen calibrate --gpu hardware           # ms of the 4 example shaders (informational)
uv run demogen still examples/shaders/terrain.glsl --gpu hardware --width 7680 --height 4320 --spp 16
                                                  # experimental: one high-resolution PNG (tiles + sub-pixel samples)
uv run demogen poster examples/edge_field.timeline.json   # the first frame as a light WebP for <demogen-player poster>
```

Ready-made examples in `examples/web/` open with a double click, for instance `whisker-hunt.html`
(an orange pixel-art cat hunting a moth; also the `cats` menu entry), `penguin.html` and
`edge-horizon.html` (a live shader as the background of a website hero: dotted grid, icy planet drawn
as a blueprint, network pulses, 128 s seamless loop, paused off screen; also the `horizon` menu entry);
see `examples/web/README.md`. `edge-field.html` is the web-embed example: the same dotted grid as a hero
background that answers the pointer and the scroll, with a poster, a pause off screen and fps/DPR caps (see
"Websites" below). The companion of edge horizon, `examples/edge_blueprint.timeline.json`, is the background of
the rest of the page: the technical-drawing dot grid with a "+" every 5 dots, breathing in slow waves
(fixed behind the sections, 30 fps, 1.5 KB gzip). `dead-channel.html` is an 80s test card on a CRT
that gets hacked: block glitches and hex dumps, then a hijacked broadcast (neon city, a terminal, the
intruder's face) and the slow return, 85 s seamless loop, flash gate at 2/s; its first scene rendered
with `demogen still` at 8K shows the phosphor stripes and the zone plates that 1080p cannot resolve.
`komorebi.html` is leaf shadows on a plaster wall at golden hour, and the shader does not invent their motion:
`scripts/komorebi_sim.py` simulates the wind, the branches and every leaf (seeded, periodic, about 30 s) and
bakes the result into a data block that the scene reads (below). Every five seconds or so a cloud passes: the
sunlight dims while the shadows keep their shape, and the wind follows the sky, so the 30 s loop goes from
bright sun in a light air to a dimmer wall in a fresh breeze. On the page the same physics also runs live
(`examples/web/komorebi-live.js`, 240 steps a second). A small panel plays that sky loop like a player, with
the wind and light sliders moving along; paused, the sliders set the wind speed and the sunlight by hand.
Every frame the page rewrites the pose of branches and leaves and the light in the data block with
`Player.setData`. Like the controls of a video, the panel shows when the mouse moves over the scene and
hides after 2 s of stillness, and the pointer hides with it.
`snell.html` is its sister scene: five metres under the sea, looking up. The whole sky squeezes into Snell's
window (48.6° from straight up), outside it the surface mirrors the deep blue, and the waves focus the sun into
blades of light that cut the water, with marine snow that lights up as it drifts through them.
`scripts/snell_sea.py` picks 28 deep-water waves from the spectrum of a coastal wind sea (Donelan, Hamilton and
Hui, every wave a whole number of times in the 30 s loop) and the same passing clouds as komorebi; the shader
draws refraction, absorption and the caustic blades from them. The waves move at about a third of their true
speed and the camera focuses on the water, not on the surface: at full speed the blades flickered over most of
the screen two or three times a second, which can make people seasick. On the page (`examples/web/snell-live.js`) the
wind slider changes the short waves through the same spectrum, and light, sun height and depth go straight to
the shader; the pointer turns the view a little. A switch in the panel turns the camera down over the same sea
(`examples/snell_deep.timeline.json`): thin, sharp blades fall into the deep and meet far below. Between two
samples along a view ray the shader works out the light of the blades in closed form, so thin blades stay sharp
instead of breaking into a fine hatch.
`play` and `inspect` on a single shader of a timeline use that timeline's common code, text, style and data.

**Data for a scene.** A timeline can carry a block of numbers computed offline:
`"data": {"src": "scene.data.bin", "format": "f16"}`, raw little-endian RGBA texels (`f16` or `f32`, up to
65,536). It travels base64 inside the payload, the player uploads it as a texture and every scene reads it with
`vec4 dataAt(int i)` (`DATA_LEN` texels; integers are exact in `f16` only below 2048). A page can rewrite
texels while it plays with `player.setData(offset, Float32Array)`.
`demogen.bundle.data.write_data_bin` writes the file from a numpy array, and the size gate counts the block with
the rest of the payload (48 KB gzip). The LLM pipeline does not produce data; the MCP `guide` describes it for
external agents.

The same pages can be published as a static site. `examples/web/index.html` is its homepage: a preview frame,
the length, the weight and a description of every demo, in English and Italian (an EN/IT switch shared with the
demo pages, which carry their texts in both languages too). `npm run build && npm run site` assembles the site in
`out/site/` (`scripts/build-site.mts`: the pages as they are, with the built player in `player/`, after checking
that the homepage links every page), and `.github/workflows/pages.yml`, started by hand (Actions → pages → Run
workflow; automatic runs on push are off for now, like the CI), publishes it on GitHub Pages. `player/dist/` stays out of the repository.

![whisker hunt: an orange pixel-art kitten sitting on a dark teal background, with the player's control bar](docs/img/whisker-hunt.png)

*`whisker-hunt.html`: retro profile (320×180, scaled up without smoothing) and the control bar of the
standalone page. The picture at the top is `edge-horizon.html` full screen.*

### Websites: the player as a page animation

The player is a 14.0 KB gzip library with a `<demogen-player>` tag (`docs/player-web-library.md`). Four
attributes and two shader inputs make it behave like a page element rather than a demo:

```html
<demogen-player src="hero.demo" poster="hero.poster.webp" fps="30" max-dpr="1.5" aria-hidden="true"
                style="position:absolute; inset:0; pointer-events:none"></demogen-player>
<script src="demogen-player.min.js"></script>
```

- **Poster**: an image shown at once, faded out when the player draws its first frame, kept when WebGL2 is
  missing. `uv run demogen poster <timeline.json>` renders it as the frame the player draws first (WebP,
  usually 10–60 KB), so the switch does not show; also the `poster` menu entry and `bundle` with `poster: true`
  over MCP.
- **Pauses when unseen**: off screen or in a hidden tab it draws nothing and its clock stops; it starts again
  where it was. Music that is playing keeps playing. `keep-playing` turns this off.
- **Pointer and scroll in the shader**: `uMouse` (position in pixels, over the canvas, pressed; smoothed) and
  `uScroll` (passage of the canvas through the viewport, page scrolled, scroll speed), read from the window,
  so a background under the content with `pointer-events:none` still gets them. Previews, gates and posters
  use rest values, so a scene must be complete without the pointer.
- **Frame rate and pixel density**: `fps` and `max-dpr`, also changed while it plays.

Example: `examples/web/edge-field.html` (the badge in the corner shows when the player draws and when it is
paused).

#### Pros and cons compared with CSS, SVG, Lottie/Rive, Canvas 2D, Three.js and video

Where it wins:

- **Weight.** Player 14.0 KB gzip plus a payload of 1.7–7.5 KB gzip for the examples (and an optional
  10–60 KB poster). A video loop for a hero weighs hundreds of KB to a few MB, Lottie is about 60 KB gzip of
  library before its JSON, Three.js about 150 KB gzip before any model. Nothing more is downloaded after
  loading.
- **Sharp at any size.** Every pixel is computed live: no compression artefacts on retina or 4K screens, loops
  without the seam of a video, detail that grows with the resolution (`fbmPx`, `detailFade`).
- **Effects out of reach for CSS and Canvas 2D**: raymarching, SDF shapes, noise fields, bloom, all on the GPU.
- **Answers the page**: pointer halos and hover effects, scroll-linked parallax and speed effects, written in the
  shader, with no animation code in the page.
- **Easy on the device**: no work while unseen, `fps` and `max-dpr` caps, adaptive quality down to 1/4 of the
  resolution when the GPU is slow.
- **Fast first paint and a fallback**: the poster covers fetch and shader compilation, and stays without WebGL2.
- **On the beat**: `uBeat`, `uBar`, `uBeatPhase` and a soundtrack synthesized on the GPU from the same payload.
- **Checked before it ships**: WCAG 2.3.1 flash limit measured by the gates, flashes lowered with
  `prefers-reduced-motion`, NaN/black/flicker/perf gates.
- **Made from a prompt**: the LLM writes the shader and the gates measure it, or an agent does it over MCP: a
  custom visual without a motion designer or a shader artist.

Where it loses:

- **The GPU works on every frame while it is visible.** A full-screen fragment shader computes every pixel; a
  CSS `transform`/`opacity` animation is almost free. The caps help, but a heavy scene still costs battery on a
  low-end phone.
- **It is a picture, not the DOM.** Text drawn in the shader cannot be selected, indexed or read by a screen
  reader, and the shader does not animate buttons, layout or page transitions: CSS and the Web Animations API
  remain the tools for interface motion.
- **One WebGL context per player.** Browsers cap the active contexts (Chrome: 16 per page): one large
  background works, a grid of twenty cards each with its own player does not.
- **No memory between frames.** The shader sees levels (where the pointer is, whether it is pressed), not
  events: trails or a ripple for every click are beyond what it can do.
- **Interaction is not measured.** Gates, previews and posters see the rest state: pointer and scroll effects
  must be checked by hand in the page.
- **The poster is one more file** to regenerate when the shader changes (the edge-field test catches a stale
  one), and it lines up with the live frame only at the same aspect ratio or with a shader measured from the
  centre.
- **Art direction**: no keyframe timeline for a designer as in After Effects or Rive; exact logos and brand
  type in SDF are laborious.
- **Reduced motion and pause controls are up to the page**: the player lowers flashes but keeps moving; a still
  frame with `prefers-reduced-motion` takes a few lines (see `edge-horizon.html`), and so does a pause button
  for WCAG 2.2.2.
- **The player grew**: from 12.0 to 13.4 KB gzip with these four features, then to 14.0 KB with the data
  channel and its live updates from the page (the size gate is now 14.5 KB).

| Need | Tool |
|---|---|
| Hover, micro-interactions, interface transitions, layout | CSS / Web Animations API |
| Illustrations animated by a designer (icons, onboarding) | Lottie / Rive / SVG |
| Charts, a few particles, simple 2D games | Canvas 2D |
| 3D with models, textures and assets | Three.js |
| Real footage | Video |
| **Generative heroes and backgrounds, ambient loops, visuals on the beat that answer pointer and scroll, in a few KB** | **demogen** |

### MCP server: an external agent writes the demo

`demogen mcp` turns demogen into a pure engine: an agent (Claude Code, Claude Desktop, any MCP client)
writes shaders, style and timeline as files, and demogen compiles, renders, measures and bundles them.
No LLM runs on the demogen side, so there are no keys and no spending.

| Tool | What it does |
|---|---|
| `guide` | workflow, file formats, the GLSL contract and the gates: the agent reads it first |
| `glsl_library` | the library functions a scene can call without defining them (`query` filters) |
| `validate` | compiles in the real player; errors come back as `file:line: message` |
| `render` | frames at the given times, returned as one image (PNGs saved under `out/mcp/`) |
| `render_still` | one high-resolution image (tiles + sub-pixel samples, bloom, image gates): preview and a 1:1 crop |
| `inspect` | the gates of the pipeline: NaN, black, flicker, loop seam, WCAG flashes, perf, size |
| `verify_math` | the math oracle: verified formulas (SDF, Lipschitz, period, easing) become GLSL |
| `bundle` | `.demo` payload + standalone `.html` (+ the first frame as a WebP poster with `poster: true`) |

```bash
uv run demogen mcp --root <project folder> [--gpu hardware|swiftshader]   # stdio
claude mcp add demogen -- uv --directory <demogen folder> run demogen mcp --root <project folder>
```

In this repository `.mcp.json` already declares the server for Claude Code (approve it once). Paths of
the tools are relative to `--root` (use an absolute path) and cannot leave it; demogen's `examples/` can
always be read. The browser opens at the first request and stays open (`--gpu hardware` falls back to
SwiftShader when there is no GPU). Also the `mcp` menu entry.

### Tests

```bash
uv run ruff check .
uv run pytest                        # browser tests are skipped only when Chromium is missing (they fail in CI)
npm run typecheck --workspace player
npm test --workspace player
```

Frame goldens: `DEMOGEN_UPDATE_GOLDEN=1 uv run pytest tests/test_golden.py` regenerates them
(only after checking them by eye). `live`/`perf` tests are excluded by default.

## Italiano

Generatore **offline** di demo realtime stile demoscene da un prompt testuale.

- L'utente digita un prompt; un LLM scrive gli shader GLSL (GLSL ES 3.00, contratto `mainImage`).
- Il **motore di rendering creato da noi** (player WebGL2) renderizza la demo in realtime: su macOS sfrutta la GPU (ANGLE → Metal), con **fallback su CPU** (SwiftShader) quando la GPU non è disponibile.
- Un LLM con visione analizza i frame catturati dal motore e itera (critica → revisione), dopo gate numerici (NaN, nero, flicker, flash WCAG 2.3.1, perf, dimensione).
- Consumo GPU e LLM confinato alla fase di generazione. Nessun output video nel primo step.

Vedi `docs/demogen-piano-implementazione.md` (piano v2), `docs/piano-esecuzione.md` (roadmap) e
`docs/review-piano-correzione.md` (review e correzioni).

### Setup

```bash
uv sync                              # ambiente Python (3.11+)
uv run playwright install chromium   # browser per il motore/harness
npm install                          # workspace player
npm run build                        # build del player (player/dist/)
uv run demogen doctor                # verifica ambiente + renderer GPU/CPU
```

### Menu

```bash
npm run menu                           # menu interattivo (Windows: anche doppio click su run.cmd; macOS/Linux: sh run.sh)
npm run menu -- --action list          # elenco delle voci, eseguibili anche senza menu
npm run menu -- --action kill --yes    # chiude i processi rimasti aperti (browser di Playwright, python, node)
npm run menu -- --setup                # uv sync prima del menu
uv run demogen menu                    # lo stesso menu, senza il lanciatore
```

Tutta l'app è in un menu nello stile del pannello di generazione (`demogen/menu.py`; il lanciatore
`scripts/run.mts`, in TypeScript eseguito da Node ≥ 22.18 senza build, trova uv, crea l'ambiente se manca
e lo avvia; funziona uguale su Windows, macOS e Linux). In alto: stato di venv e player, spesa LLM di oggi e del
mese sui tetti, modelli dei ruoli, GPU rilevata, processi rimasti aperti. Voci: generate (LLM reale o
`--fake`, con musica e tetto di spesa del run), resume, plan, revise, music, report, open, preview; esempi (demo
principale in tempo reale, demo dei gatti, play, inspect, still: un'immagine fino all'8K di un esempio modern, poster: il
primo frame per un embed web, bundle, pagine web); setup, doctor, config LLM, spending caps,
test, calibrate; mostra e chiudi i processi di demogen. Ogni voce ha l'etichetta `[GPU]` (rendering in
tempo reale: senza GPU va a scatti), `[CPU]` (stessa velocità con o senza GPU) o `[CPU+]` (va anche
solo su CPU; la GPU accelera i controlli). Con `--action` le domande prendono il default e le conferme
(spesa, chiusura, apertura del browser) valgono sì solo con `--yes`. Ctrl+C durante un comando torna al
menu (il comando ha il tempo di salvare lo stato e chiudere il browser).

### Configurazione LLM

```bash
uv run demogen init                  # crea demogen.yaml dal template demogen/demo.yaml
uv run demogen models check          # prova ogni ruolo (testo / vision / json) con una chiamata minima
```

`demogen.yaml` è in `.gitignore`: la chiave OpenRouter può stare in `providers.openrouter.api_key`
(solo lì) oppure in una variabile d'ambiente indicata da `api_key_env`. Ruoli: `orchestrator`,
`critic` (serve vision), `math`, `fixer`, `composer`. In `pricing` i prezzi per milione di token
(usati se il provider non restituisce il costo).

**Tetti di consumo LLM** (`budget:` in `demogen.yaml`, oppure `demogen budget` / voce Spending caps):

| chiave | significato |
|---|---|
| `max_total_cost_usd` | spesa massima di una generazione (anche `--max-cost` su generate/resume/revise/music) |
| `max_daily_cost_usd` | spesa massima del giorno, sommando tutte le generazioni (`null` = nessun tetto) |
| `max_monthly_cost_usd` | spesa massima del mese, sommando tutte le generazioni |
| `max_calls_per_run` | numero massimo di chiamate LLM in una generazione |
| `max_wall_minutes` | durata massima di una generazione |

Prima di ogni chiamata si stima il costo massimo (prompt + `max_tokens`): se sforerebbe un tetto la
chiamata non parte e la generazione si ferma con il motivo (con le scene già pronte il bundle si fa con
le versioni migliori). La spesa di giorno e mese viene dal registro locale `<cache_dir>/spend.jsonl`
(una riga per chiamata pagata).

```bash
uv run demogen budget                                   # spesa di oggi, del mese, per progetto e tetti
uv run demogen budget --daily 3 --monthly 20 --calls 80 # imposta i tetti (0 = nessun tetto)
```

### Generare una demo

```bash
uv run demogen generate "tunnel neon che pulsa sul kick" --duration 30 --bpm 128 --project projects/tunnel
uv run demogen generate "plasma 8s" --project projects/t --fake      # LLM finto, nessuna API
uv run demogen generate "..." --music "acid techno, cassa dritta"    # musica guidata da un prompt
uv run demogen generate "..." --no-music --max-cost 0.5              # demo muta, tetto di spesa del run
uv run demogen generate "..." --loop                                 # loop continuo (senza flag: lo decide il prompt)
uv run demogen generate "..." --profile retro                        # stile retro (320x180, palette a 16 colori) per tutte le scene
uv run demogen generate "..." --review-plan                          # si ferma dopo il piano: lo leggi, lo cambi, poi resume
uv run demogen plan projects/tunnel                                   # mostra il piano: scene, tempi, palette
uv run demogen plan projects/tunnel --scene s1 --description "..."    # cambi tu una scena (anche --title, --motion)
uv run demogen plan projects/tunnel --note "il gatto è nero"          # l'LLM riscrive il piano con la tua nota (una chiamata)
uv run demogen play projects/tunnel --scene s2                        # anteprima di una scena, anche durante la generazione
uv run demogen music projects/tunnel --prompt "synthwave lenta"      # (ri)compone solo la colonna sonora
uv run demogen resume projects/tunnel                                 # riprende senza rifare le chiamate fatte
uv run demogen revise projects/tunnel --scene s2 --note "meno nebbia, più contrasto sul kick"
uv run demogen report projects/tunnel                                 # stampa report.md
```

Il progetto contiene `spec.json`, `style.glsl`, `scenes/<id>/vN.*` (sorgenti, probe, critiche,
math dell'oracolo), `llm_calls/` (log redatti), `state.json` (step fatti, spesa) e `out/` con
`<titolo>.demo` + `<titolo>.html` standalone: click per avviare, poi una barra di controlli con
Start/Pausa, Stop (torna all'inizio), Loop continuo on/off, posizione cliccabile e tempo, e se la
demo ha musica mute e volume, ricordati alla prossima apertura (tasti: spazio, S, L, M, frecce
su/giù). La pagina segue la finestra: ridimensionandola il player adatta risoluzione e grafica,
anche in pausa; le scene retro (risoluzione interna fissa) mantengono le proporzioni con bande nere.
`resume`, `revise` e `music` accettano anche `--fake`. Lo stile (`--profile modern|retro`, default modern) è
la scelta dell'utente e vale per tutte le scene: l'LLM non può cambiarlo scena per scena.

**Revisione del piano e anteprime.** Il primo passo scrive il piano in `spec.json`: scene (cosa si vede,
come si muove), tempi, palette, direzione artistica. È una chiamata economica; la maggior parte della
spesa arriva dopo, mentre le scene vengono disegnate e giudicate. Con `--review-plan` (nel menu: "review
the plan first", sì di default) la generazione si ferma lì: `demogen plan` mostra il piano, `--scene s1
--description/--title/--motion` cambia una scena senza chiamare l'LLM, `--note "..."` chiede all'LLM di
riscrivere il piano (i flag della CLI vincono comunque: durata, BPM, stile, loop) e `demogen resume` lo
disegna. Il piano si cambia solo prima del passo dello stile; dopo, una scena si cambia con `revise`.
`demogen play <progetto> --scene s1 [--version N]` mostra una scena in loop come apparirà nella demo
(stile del progetto, funzioni dell'oracolo, post-processing; di default la versione migliore finora,
altrimenti l'ultima), anche mentre la generazione è in corso: legge soltanto il progetto. I 16 fotogrammi
visti dal critico sono in `scenes/<id>/vN.probe/contact.png`. Nel menu: Plan e Preview (che propone anche
di aprire il foglio dei fotogrammi).

![Foglio dei fotogrammi: 16 fotogrammi di una demo in un'unica immagine, ciascuno con tempo e battuta](docs/img/whisker-hunt-contact.png)

*Il foglio dei fotogrammi che il critico giudica: 16 fotogrammi distribuiti sulla demo, ciascuno con tempo e
battuta (qui `demogen inspect` su `examples/whisker_hunt.timeline.json`).*

**Musica.** Dopo gli shader il ruolo `composer` scrive la colonna sonora (`mainAudio` in GLSL, sul
BPM della demo), guidata da `--music` o, se manca, dal prompt della demo. Viene ascoltata in
automatico: compilazione, volume, NaN, costo di calcolo (≥ 10× il tempo reale), colpi forti sulla
griglia ritmica, distorsione, battute mute; se c'è un problema bloccante il compositore la rivede.
Versioni in `audio/vN.*` con spettrogramma; `--no-music` fa una demo muta.

In un terminale `generate`, `resume` e `revise` mostrano un pannello dal vivo: passi S0–S9 con la
barra di avanzamento, ogni scena con fase, versione, costo e voto, le chiamate LLM in corso col tempo
che scorre e i crediti spesi sul tetto. `--plain` (o output rediretto, o `DEMOGEN_PLAIN=1`) lascia il
solo log testuale.

**Perf.** Ogni scena è misurata in multipli di una scena di riferimento
(`demogen/critic/reference_scene.glsl`: tunnel in raymarching, 96 passi, normali, soft shadow),
nello stesso browser e alla stessa risoluzione, quindi il controllo vale anche su SwiftShader.
Oltre 4× (`realtime.max_ref_ratio_p95`) la scena è bloccante e l'LLM deve alleggerirla; nel bundle
finale l'eccesso resta un avviso nel report. Con `--gpu hardware` valgono in più i budget in ms
assoluti sulla GPU reale; prima si toglie il costo fisso della misura (una scena vuota con la stessa resa:
sincronizzazione con la GPU e composizione del player, qualche ms su alcune GPU), che scalato alla
risoluzione del budget bocciava anche una scena vuota. I budget sono tarati sulla macchina di sviluppo
(Apple Silicon): su una GPU più lenta una scena può sforare lì e andare bene sul target. Il player, se una
demo è lenta, scende fino a 1/4 della risoluzione.

### Altri comandi

```bash
uv run demogen play examples/timeline.json        # rendering realtime in finestra (anche .glsl singolo)
uv run demogen inspect examples/timeline.json     # metriche + gate + fogli in out/inspect_*/
uv run demogen bundle examples/timeline.json --out out   # .demo + .html da una timeline scritta a mano
uv run demogen probe examples/timeline.json --gpu swiftshader
uv run demogen calibrate --gpu hardware           # ms dei 4 shader di esempio (informativo)
uv run demogen still examples/shaders/terrain.glsl --gpu hardware --width 7680 --height 4320 --spp 16
                                                  # sperimentale: un PNG ad alta risoluzione (tile + campioni sub-pixel)
uv run demogen poster examples/edge_field.timeline.json   # il primo frame come WebP leggero per <demogen-player poster>
```

Esempi pronti in `examples/web/`, da aprire con un doppio click: per esempio `whisker-hunt.html`
(un gatto arancione in pixel art caccia una falena; anche la voce `cats` del menu), `penguin.html` e
`edge-horizon.html` (uno shader vivo come sfondo della hero di un sito: griglia di puntini, pianeta
ghiacciato disegnato come un progetto, impulsi di rete, loop di 128 s senza giunture, in pausa fuori
schermo; anche la voce `horizon` del menu); vedi `examples/web/README.md`. `edge-field.html` è l'esempio
dell'embed web: la stessa griglia di puntini come sfondo di una hero che risponde al puntatore e allo scroll,
con poster, pausa fuori schermo e tetti di fps e DPR (vedi "Siti web" più sotto). La compagna di edge horizon,
`examples/edge_blueprint.timeline.json`, è lo sfondo del resto della pagina: la griglia di puntini da
disegno tecnico con un "+" ogni 5 puntini, che respira a onde lente (fissa dietro le sezioni, 30 fps,
1,5 KB gzip). `dead-channel.html` è un monoscopio anni '80 su un tubo CRT che viene bucato da un
hacker: blocchi corrotti e dump esadecimali, poi la trasmissione dirottata (città al neon, un terminale,
il volto dell'intruso) e il ritorno lento, loop di 85 s senza giunture, gate flash a 2/s; la sua prima
scena resa con `demogen still` in 8K mostra le strisce dei fosfori e i zone plate che a 1080p non si
vedono. `komorebi.html` sono ombre di foglie su un muro d'intonaco in luce di golden hour, e il loro moto non lo
inventa lo shader: `scripts/komorebi_sim.py` simula il vento, i rami e ogni foglia (con un seed, in un periodo
che si chiude, circa 30 s) e cuoce il risultato in un blocco dati che la scena legge (più sotto). Più o meno
ogni cinque secondi passa una nuvola: la luce del sole si attenua mentre le ombre restano quelle, e il vento
segue il cielo, così il loop di 30 s va dal sole pieno con una bava di vento al muro meno illuminato con una
brezza tesa. Nella pagina la stessa fisica gira anche dal vivo (`examples/web/komorebi-live.js`, 240 passi al
secondo). Un piccolo pannello riproduce quel loop del cielo come un player, e i cursori di vento e luce si
muovono con lui; in pausa i cursori regolano a mano la velocità del vento e la luce del sole. A ogni
fotogramma la pagina riscrive nel blocco dati la posa di rami e foglie e la luce con `Player.setData`. Come
i comandi di un video, il pannello compare quando il mouse si muove sull'animazione e si nasconde dopo 2 s di
mouse fermo, e con lui il puntatore.
`snell.html` è la scena sorella: cinque metri sott'acqua, lo sguardo in su. Tutto il cielo si stringe nella
finestra di Snell (48,6° attorno allo zenit), fuori la superficie fa da specchio al blu profondo, e le onde
concentrano il sole in lame di luce che tagliano l'acqua, con la neve marina che si accende quando ci passa
dentro. `scripts/snell_sea.py` sceglie 28 onde d'acqua profonda dallo spettro di un mare di vento di costa
(Donelan, Hamilton e Hui, ogni onda un numero intero di volte nel loop di 30 s) e le stesse nuvole di passaggio di
komorebi; lo shader ne ricava rifrazione, assorbimento e le lame delle caustiche. Le onde si muovono a circa un
terzo della velocità vera e la camera mette a fuoco l'acqua, non la superficie: a velocità piena le lame
tremolavano su quasi tutto lo schermo due o tre volte al secondo, e questo può dare il mal di mare. Nella pagina
(`examples/web/snell-live.js`) il cursore del vento cambia le onde corte con lo stesso spettro, e luce, altezza
del sole e profondità vanno dritte allo shader; il puntatore gira un poco lo sguardo. Un interruttore nel pannello
gira la camera in giù sullo stesso mare (`examples/snell_deep.timeline.json`): lame sottili e nette scendono nel
blu e si incontrano lontano, in basso. Fra due campioni lungo un raggio di vista lo shader calcola la luce delle
lame in forma chiusa, così le lame sottili restano nette invece di sfaldarsi in una trama di righine.
`play` e `inspect` su un singolo shader di una timeline usano common, testo, stile e dati di quella
timeline.

**Dati per una scena.** Una timeline può portare un blocco di numeri calcolati prima:
`"data": {"src": "scena.data.bin", "format": "f16"}`, texel RGBA grezzi little-endian (`f16` o `f32`, fino a
65 536). Viaggia in base64 dentro il payload, il player lo carica come texture e ogni scena lo legge con
`vec4 dataAt(int i)` (`DATA_LEN` texel; in `f16` gli interi sono esatti solo sotto 2048). Una pagina può
riscrivere dei texel mentre la demo gira con `player.setData(offset, Float32Array)`.
`demogen.bundle.data.write_data_bin` scrive il file da un array numpy, e il gate di dimensione conta il blocco
con il resto del payload (48 KB gzip). La pipeline LLM non produce dati; la `guide` MCP li descrive agli agenti
esterni.

Le stesse pagine si possono pubblicare come sito statico. `examples/web/index.html` ne è la homepage: un
fotogramma di anteprima, la durata, il peso e una descrizione di ogni demo, in inglese e in italiano (un selettore
EN/IT condiviso con le pagine delle demo, che hanno anche loro i testi nelle due lingue). `npm run build && npm run
site` monta il sito in `out/site/` (`scripts/build-site.mts`: le pagine così come sono, con il player compilato in
`player/`, dopo aver controllato che la homepage porti a ogni pagina), e `.github/workflows/pages.yml`, avviato
a mano (Actions → pages → Run workflow; l'avvio automatico al push per ora è spento, come la CI), lo pubblica su
GitHub Pages. `player/dist/` resta fuori dal repository.

![whisker hunt: un gattino arancione in pixel art seduto su fondo verde petrolio scuro, con la barra dei controlli del player](docs/img/whisker-hunt.png)

*`whisker-hunt.html`: profilo retro (320×180, ingrandito senza sfumature) e la barra dei controlli della
pagina autonoma. L'immagine in cima è `edge-horizon.html` a tutto schermo.*

### Siti web: il player come animazione di pagina

Il player è una libreria da 14,0 KB gzip con un tag `<demogen-player>` (`docs/player-web-library.md`). Quattro
attributi e due ingressi degli shader lo fanno comportare da elemento della pagina invece che da demo:

```html
<demogen-player src="hero.demo" poster="hero.poster.webp" fps="30" max-dpr="1.5" aria-hidden="true"
                style="position:absolute; inset:0; pointer-events:none"></demogen-player>
<script src="demogen-player.min.js"></script>
```

- **Poster**: un'immagine mostrata subito, tolta con una dissolvenza quando il player disegna il primo frame,
  lasciata al suo posto se manca WebGL2. `uv run demogen poster <timeline.json>` la rende come il frame che il
  player disegna per primo (WebP, di solito 10–60 KB), quindi il passaggio non si vede; anche la voce `poster`
  del menu e `bundle` con `poster: true` via MCP.
- **Pausa quando non si vede**: fuori dallo schermo o con la scheda nascosta non disegna niente e il suo tempo
  si ferma; riparte da dove era. La musica che sta suonando continua. `keep-playing` la disattiva.
- **Puntatore e scroll nello shader**: `uMouse` (posizione in pixel, sopra il canvas, premuto; levigati) e
  `uScroll` (passaggio del canvas nella finestra, pagina scorsa, velocità dello scroll), letti dalla finestra,
  quindi li riceve anche uno sfondo sotto ai contenuti con `pointer-events:none`. Anteprime, gate e poster
  usano i valori di riposo: la scena deve essere completa senza puntatore.
- **Frame al secondo e densità di pixel**: `fps` e `max-dpr`, che si cambiano anche mentre suona.

Esempio: `examples/web/edge-field.html` (l'etichetta nell'angolo dice quando il player disegna e quando è
fermo).

#### Pro e contro rispetto a CSS, SVG, Lottie/Rive, Canvas 2D, Three.js e video

Dove vince:

- **Peso.** Player da 14,0 KB gzip più un payload da 1,7–7,5 KB gzip negli esempi (e un poster facoltativo da
  10–60 KB). Un video in loop per una hero pesa da centinaia di KB a qualche MB, Lottie circa 60 KB gzip di sola
  libreria prima del suo JSON, Three.js circa 150 KB gzip prima di qualsiasi modello. Dopo il caricamento non si
  scarica più niente.
- **Nitido a qualsiasi dimensione.** Ogni pixel è calcolato al momento: niente compressione sugli schermi retina
  o 4K, loop senza lo stacco del video, dettaglio che cresce con la risoluzione (`fbmPx`, `detailFade`).
- **Effetti fuori portata per CSS e Canvas 2D**: raymarching, forme SDF, campi di rumore, bloom, tutto sulla GPU.
- **Risponde alla pagina**: aloni sotto il puntatore ed effetti al passaggio, parallasse ed effetti legati allo
  scroll, scritti nello shader, senza codice di animazione nella pagina.
- **Leggero sul dispositivo**: nessun lavoro quando non si vede, tetti `fps` e `max-dpr`, qualità adattiva fino a
  1/4 della risoluzione quando la GPU è lenta.
- **Primo frame veloce e un ripiego**: il poster copre fetch e compilazione degli shader, e resta senza WebGL2.
- **A tempo di musica**: `uBeat`, `uBar`, `uBeatPhase` e una colonna sonora sintetizzata sulla GPU dallo stesso
  payload.
- **Controllato prima di uscire**: limite dei flash WCAG 2.3.1 misurato dai gate, flash abbassati con
  `prefers-reduced-motion`, gate NaN/nero/flicker/perf.
- **Fatto da un prompt**: l'LLM scrive lo shader e i gate lo misurano, oppure lo fa un agente via MCP: un visual su
  misura senza motion designer né shader artist.

Dove perde:

- **La GPU lavora a ogni frame finché si vede.** Uno shader a tutto schermo calcola ogni pixel; un'animazione CSS
  su `transform`/`opacity` costa quasi zero. I tetti aiutano, ma una scena pesante su un telefono economico
  consuma comunque batteria.
- **È un'immagine, non DOM.** Il testo disegnato nello shader non si seleziona, non viene indicizzato e gli screen
  reader non lo leggono, e lo shader non anima bottoni, layout o transizioni di pagina: per il movimento
  dell'interfaccia restano CSS e la Web Animations API.
- **Un contesto WebGL per player.** I browser limitano i contesti attivi (Chrome: 16 per pagina): uno sfondo
  grande va bene, una griglia di venti card ognuna col suo player no.
- **Nessuna memoria tra un frame e l'altro.** Lo shader vede livelli (dove sta il puntatore, se è premuto), non
  eventi: scie o un'onda per ogni clic sono fuori dalla sua portata.
- **L'interazione non si misura.** Gate, anteprime e poster vedono lo stato di riposo: gli effetti di puntatore e
  scroll vanno controllati a mano nella pagina.
- **Il poster è un file in più** da rigenerare quando cambia lo shader (il test di edge field se ne accorge), e
  combacia con il frame dal vivo solo alle stesse proporzioni o con uno shader misurato dal centro.
- **Direzione artistica**: nessuna timeline a keyframe per un designer come in After Effects o Rive; loghi esatti e
  caratteri del marchio in SDF sono faticosi.
- **"Riduci movimento" e controlli di pausa spettano alla pagina**: il player abbassa i flash ma continua a
  muoversi; un fotogramma fermo con `prefers-reduced-motion` sono poche righe (vedi `edge-horizon.html`), come un
  bottone di pausa per WCAG 2.2.2.
- **Il player è cresciuto**: da 12,0 a 13,4 KB gzip con queste quattro funzioni, poi a 14,0 KB con il canale
  dati e il suo aggiornamento dalla pagina (il gate di dimensione ora è 14,5 KB).

| Esigenza | Strumento |
|---|---|
| Hover, micro-interazioni, transizioni dell'interfaccia, layout | CSS / Web Animations API |
| Illustrazioni animate da un designer (icone, onboarding) | Lottie / Rive / SVG |
| Grafici, poche particelle, giochi 2D semplici | Canvas 2D |
| 3D con modelli, texture e asset | Three.js |
| Riprese reali | Video |
| **Hero e sfondi generativi, loop ambientali, visual a tempo di musica che rispondono a puntatore e scroll, in pochi KB** | **demogen** |

### Server MCP: la demo la scrive un agente esterno

`demogen mcp` fa di demogen un motore puro: un agente (Claude Code, Claude Desktop, qualunque client
MCP) scrive shader, style e timeline come file, e demogen li compila, li rende, li misura e ne fa il
bundle. Dal lato di demogen non gira nessun LLM, quindi niente chiavi e niente spesa.

| Strumento | Cosa fa |
|---|---|
| `guide` | flusso di lavoro, formato dei file, contratto GLSL e gate: l'agente la legge per prima |
| `glsl_library` | le funzioni della libreria che una scena può chiamare senza definirle (`query` filtra) |
| `validate` | compila nel player vero; gli errori tornano come `file:riga: messaggio` |
| `render` | fotogrammi ai tempi chiesti, in un'unica immagine (i PNG restano in `out/mcp/`) |
| `render_still` | un'immagine ad alta risoluzione (tile + campioni sub-pixel, bloom, gate): anteprima e ritaglio 1:1 |
| `inspect` | i gate della pipeline: NaN, nero, sfarfallio, giunta del loop, flash WCAG, perf, dimensione |
| `verify_math` | l'oracolo matematico: le formule verificate (SDF, Lipschitz, periodo, easing) diventano GLSL |
| `bundle` | payload `.demo` + `.html` autonomo (+ il primo frame come poster WebP con `poster: true`) |

```bash
uv run demogen mcp --root <cartella del progetto> [--gpu hardware|swiftshader]   # stdio
claude mcp add demogen -- uv --directory <cartella di demogen> run demogen mcp --root <cartella del progetto>
```

In questo repository `.mcp.json` dichiara già il server per Claude Code (va approvato una volta). I
percorsi degli strumenti sono relativi a `--root` (meglio un percorso assoluto) e non ne possono uscire;
gli `examples/` di demogen si leggono sempre. Il browser si apre alla prima richiesta e resta aperto
(`--gpu hardware` ripiega su SwiftShader se manca la GPU). Anche la voce `mcp` del menu.

### Test

```bash
uv run ruff check .
uv run pytest                        # i test con il browser vanno in skip solo se Chromium manca (in CI falliscono)
npm run typecheck --workspace player
npm test --workspace player
```

Golden dei frame: `DEMOGEN_UPDATE_GOLDEN=1 uv run pytest tests/test_golden.py` li rigenera
(da fare solo dopo un controllo a vista). I test `live`/`perf` sono esclusi di default.
