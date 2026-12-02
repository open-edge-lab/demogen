# CLAUDE.md — demogen

## Scopo (allineato con lo stakeholder)

Motore di rendering **realtime interno** (player WebGL2 nostro), dual-mode: GPU su macOS (ANGLE → Metal) e fallback CPU (SwiftShader). Il consumo di GPU e LLM è confinato alla fase di generazione (prompt → LLM scrive shader → motore renderizza → LLM con visione critica → itera). **Nessun output video nel primo step**; export MP4 e distribuzione web sono posticipati. Vedi `docs/piano-esecuzione.md` §0.

## Stato fasi

- [x] Fase 0 — ✅ M0: scheletro + spike player dual-mode + doctor (commit 73f8260)
- [x] Fase 1 — ✅ M1: player core realtime, libreria GLSL, harness, CLI play/bundle/probe, demo M1, golden, CI (commit 301bd6c)
- [x] Fase 3 — ✅ M3 (CI): livello LLM completo — config, client, envelope/structured, capabilities, budget, `demogen init` + `models check` (commit 55267e3)
- [x] Fase 4 — ✅ M4: metriche video/perf/flash + gate numerici + sheets (contact/burst/diff/perf) + `demogen inspect`/`calibrate`; harness con stats float (NaN/Inf) e cellSequence; 10 test sintetici gate + E2E inspect; pytest 31/31
- [x] Fase 5 — ✅ M5 (CI): orchestratore S0–S9, prompt Jinja, FakeLLM `--fake`, CLI generate/resume/revise/report, E2E finto verde (~23 s)
- [x] Fase 2 — ✅ M2: audio GPU a blocchi (`player/src/audio.ts`) + chip.glsl + metrics_audio + gate onset; demo `examples/audio_chip.timeline.json` (onset err 1.5 ms)
- [x] Fase 6 — ✅ M6: oracolo matematico `demogen/math/` (safe_parse subprocess, verify sdf/lipschitz/period/easing, codegen GLSL), integrato in S2/S7/S9 via math_requests → `vN.math.glsl`
- [ ] Fase 7 — distribuzione/export (posticipata)
- [x] Fase 9 — ✅ server MCP (`demogen mcp`, `demogen/mcp_server.py`): un agente esterno scrive shader/style/timeline, demogen compila, rende, misura (gate) e fa il bundle; nessun LLM lato demogen

## Comandi

- Python: `uv sync`, test `uv run pytest`, CLI `uv run demogen <cmd>`
- Browser Playwright: `uv run playwright install chromium`
- Player: `npm install`, build `npm run build`, test `npm test --workspace player`
- Spike: `uv run python -m demogen.browser.spike` (PNG + ms/frame in `out/`)
- Doctor: `uv run demogen doctor`
- LLM: `uv run demogen init` (crea `demogen.yaml`, gitignored, dal template `demogen/demo.yaml`; chiave in `api_key` o env `api_key_env`), `uv run demogen models check` (tabella ruoli; live, manuale)
- Play: `uv run demogen play <shader.glsl|timeline.json> [--gpu auto|hardware|swiftshader] [--headless]`
- Bundle: `uv run demogen bundle examples/timeline.json --out out` → `.demo` + `.html`
- Probe: `uv run demogen probe examples/timeline.json --gpu swiftshader|hardware` (PNG + ms in `out/`)
- Inspect: `uv run demogen inspect examples/timeline.json --gpu swiftshader` (metriche+gate+fogli in `out/inspect_*/`)
- Calibrate: `uv run demogen calibrate --gpu hardware` (ms dei 4 shader examples → `out/calibrate.json`)
- Still (spike, immagini fisse): `uv run demogen still <shader|timeline> [--time T] [--width 7680 --height 4320] [--spp 16] [--tile 1024] [--quality 1..4] --gpu hardware` → `out/still_*.png|.json`; tile + campioni sub-pixel sommati in float (`player/src/still.ts`, solo harness; `demogen/still.py`); il player somma `uJitter` a fragCoord (0 in realtime); bloom sull'immagine intera (`apply_bloom`, raggio scalato da 1080p) e gate NaN/nero; niente scene retro. Dettaglio che cresce con la risoluzione: `fbmPx`/`detailFade` (regole nel contratto)
- Poster (embed web): `uv run demogen poster <shader|timeline|.demo> [--time 0] [--width 1280 --height 720] [--format webp|jpg|png]` → `out/<nome>.poster.webp`, il frame che il player disegna per primo (`demogen/poster.py`, harness `capture`; anche MCP `bundle(poster=true)` e voce `poster` del menu)
- Generate (pipeline LLM completa): `uv run demogen generate "<prompt>" --project projects/x [--fake] [--duration 30] [--bpm 120] [--profile modern|retro] [--gpu hardware|swiftshader] [--music "<prompt musica>" | --no-music] [--max-cost USD] [--loop | --no-loop] [--review-plan]` → `out/*.demo|*.html` + `report.md`; `resume <progetto> [--fake]` (niente chiamate già fatte), `revise <progetto> --scene s1 --note "nota" [--fake]` (versione max+1), `music <progetto> [--prompt "..."] [--fake]` (colonna sonora: ruolo `composer`, `demogen/orchestrator/music.py`, step SM, `audio/vN.*`), `report <progetto>`; `--review-plan` si ferma dopo S0 (`state["paused"]="plan"`), `plan <progetto> [--scene s1 --title/--description/--motion | --note "..." [--fake]]` mostra e cambia il piano finché S1 non è fatto (`demogen/orchestrator/plan.py`, nota → `s0_replan`), poi `resume`; anteprima di una scena: `play <progetto> --scene s1 [--version N]` (`demogen/orchestrator/preview.py`, sola lettura, va anche a generazione in corso); lo stile (`--profile`) è dell'utente e vale per tutte le scene (`apply_request` toglie gli override per scena dell'LLM); in un terminale pannello dal vivo (`demogen/dashboard.py`, eventi da `demogen/progress.py`), `--plain` per il log semplice. Perf: gate relativo alla scena di riferimento (`demogen/critic/perf_ref.py`, max 4×), valido anche su SwiftShader
- Menu: `npm run menu` (Windows: anche doppio click su `run.cmd`; macOS/Linux: `sh run.sh`) avvia `demogen menu` (`demogen/menu.py`, stile del pannello): tutta l'app (generate/resume/plan/revise/music/report/preview, esempi e immagini fisse con `still`, setup/test/config, tetti di spesa, processi); `--action <nome> [--yes]` senza menu (`--action list`), `--setup` per `uv sync`. Il lanciatore è `scripts/run.mts` (Node ≥ 22.18 esegue il TypeScript senza build; `npm run typecheck:scripts`)
- MCP: `uv run demogen mcp --root <progetto> [--gpu hardware|swiftshader]` (stdio; strumenti guide/glsl_library/validate/render/render_still/inspect/verify_math/bundle; percorsi confinati in `--root`, risultati in `<root>/out/mcp/`); `.mcp.json` lo dichiara per Claude Code; misure e gate condivisi con la CLI in `demogen/engine.py`
- Tetti di consumo LLM: `budget:` in `demogen.yaml` (`max_total_cost_usd` per run, `max_daily_cost_usd`, `max_monthly_cost_usd` su tutte le generazioni dal registro `<cache_dir>/spend.jsonl`, `max_calls_per_run`, `max_wall_minutes`); `uv run demogen budget [--daily 3 --monthly 20 --calls 80 --run 1]` mostra la spesa e li imposta
- Testi visibili all'utente (CLI, pannello, menu, report, pagina del player, messaggi all'LLM) in **inglese**; commenti, docstring e guide in italiano. Il `README.md` ha due sezioni, English sopra e Italiano sotto: ogni modifica va fatta in entrambe. Eccezione: le pagine di `examples/web/` hanno i testi in inglese **e** italiano (ogni testo due volte, `lang="en"`/`lang="it"`, selettore EN/IT condiviso via `localStorage` `demogen.lang`)
- Libreria web: il player è esportato da `player/src/index.ts` — build ESM/IIFE/types con `npm run build --workspace player`; esempi in `examples/web/` (`index.html` homepage delle demo, `m1.html` demo M1, `8bit.html` embed 8bit zero-banda, `edge-field.html` embed web completo); doc `docs/player-web-library.md`. Embed web: attributi `poster`, `fps`, `max-dpr`, `keep-playing` (opzioni `targetFps`/`maxDpr`/`pauseWhenHidden`/`interactive`/`onFirstFrame`); pausa fuori schermo e a scheda nascosta (`Player.suspended`); `player/src/inputs.ts` per `uMouse`/`uScroll` (l'harness li tiene a riposo: `interactive: false`). Gate dimensione core 14 KB gzip (`tests/test_size.py`)
- Rigenera vettori timeline: `uv run python scripts/gen_vectors.py`
- Canale dati delle scene: chiave `data` della timeline (`{"src": "x.data.bin", "format": "f16|f32"}`, texel RGBA grezzi little-endian, ≤ 65 536) → payload `data` in base64 (`demogen/bundle/data.py`, `write_data_bin` da numpy) → texture larga 1024 sull'unità 7 → nello shader `dataAt(int i)` e `DATA_LEN` (dichiarati solo se ci sono dati). In f16 gli interi sono esatti sotto 2048. Lo conta il gate payload 48 KB gzip; la pipeline LLM non lo usa, la guida MCP sì
- Komorebi (ombre di foglie da una simulazione fisica): `uv run python scripts/komorebi_sim.py [--seed 7 --wind 2.4]` (~20 s) → `examples/komorebi.data.bin` + `examples/komorebi_layout.glsl` (generati, non a mano) + `out/komorebi_sim.json`; scena `examples/komorebi.timeline.json`, pagina `examples/web/komorebi.html` (rigenerazione in `examples/web/README.md`). Scena pesante: ~35 ms a 1080p su Intel UHD 620 (2,5× la scena di riferimento), il budget assoluto modern va verificato su Mac
- Sito delle demo (GitHub Pages, https://open-edge-lab.github.io/demogen/): `npm run build && npm run site` → `out/site/` (`scripts/build-site.mts`: copia le pagine di `examples/web/` e `previews/`, `../../player/dist/` → `player/`; la pagina iniziale è `examples/web/index.html`); lo pubblica `.github/workflows/pages.yml`, solo a mano (Actions → pages → Run workflow; Source: GitHub Actions nelle impostazioni del repo). Una pagina nuova in `examples/web/` va aggiunta alla homepage con anteprima in `previews/` (comandi in `examples/web/README.md`), durata, peso e descrizione EN/IT, e deve avere il link alla homepage e il selettore EN/IT: `build-site.mts` e `tests/test_site.py` si fermano altrimenti. `player/dist/` non si committa

## Convenzioni

- Python 3.11+, uv, typer, pydantic v2; ruff line-length 120.
- Player TypeScript **zero dipendenze runtime**; build esbuild (`dist/`), test vitest.
- Shader: GLSL ES 3.00, contratto `mainImage(out vec4, in vec2)` con uniform `iResolution`/`iTime` (e gli altri in `demogen/llm/prompts/system_contract.md.j2`, compresi `uMouse`/`uScroll` per gli embed web); il player aggiunge header e `main()`.
- Nessuna chiamata API reale nei test standard (`@pytest.mark.live`); perf su GPU reale solo locale (`@pytest.mark.perf`).
- Le pagine pilotate da Playwright hanno la rete esterna bloccata (solo 127.0.0.1 servito).
- Al termine di ogni fase: test verdi, commit `phase N: <sintesi>`, aggiorna le checkbox qui e in `docs/piano-esecuzione.md`.
- CI/CD disattivata dal 2026-11-27 (account GitHub dell'organizzazione bloccato per fatturazione, i job non partono): `ci.yml` e `pages.yml` hanno solo `workflow_dispatch`; i test si lanciano in locale (`uv run pytest`, `npm test --workspace player`). Per riattivarle: trigger originali nei commenti dei due file
- Repo remoto: `origin` = https://github.com/open-edge-lab/demogen.git (pubblico). **Mai committare file sensibili**: `.gitignore` esclude `demogen.yaml` (config locale con chiave), `.env*`, `*.pem/key/p12/pfx`, `id_rsa*`, `secrets/`, `*credentials*`, `llm_calls/`, `*.log`. Prima di ogni push scansiona la history per pattern di chiavi (`sk-…`, `ghp_…`, `AKIA…`, `BEGIN … PRIVATE KEY`).
