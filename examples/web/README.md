# Esempio web del player demogen

La pagina usa il motore di rendering come **libreria** in una pagina web
standard: nessun build proprietary, solo un `<script type="module">`.

## Avvio

Le pagine funzionano **anche da `file://`** (doppio click sull'HTML): usano lo
script classico `player/dist/demogen-player.min.js` e il payload inline nel tag
(no `fetch`, no moduli ESM — entrambi bloccati da Chrome su `file://`).

```bash
npm run build --workspace player     # genera player/dist/ (esm + min.js + types)
# poi apri direttamente:
#   examples/web/index.html  → homepage: anteprime e descrizioni di tutte le demo
#   examples/web/8bit.html   → embed 8bit
#   examples/web/m1.html     → demo M1 fullscreen
# In alternativa, via HTTP server (utile per la variante ESM con fetch):
#   python -m http.server 8000  →  http://localhost:8000/examples/web/
```

## Online

Le pagine si possono pubblicare su GitHub Pages come sito statico, con `index.html` come pagina iniziale. Il
sito si monta con `npm run build && npm run site` in `out/site/`
(`scripts/build-site.mts`, che riscrive `../../player/dist/` in `player/`) e lo pubblica
`.github/workflows/pages.yml`, per ora solo avviandolo a mano da Actions.

## File

- `index.html` — **homepage**: per ogni demo un fotogramma di anteprima (`previews/`), titolo, durata, peso del
  payload e descrizione. Una pagina nuova va aggiunta qui: `scripts/build-site.mts` e `tests/test_site.py` si
  fermano se la homepage non porta a ogni pagina o se manca un'anteprima.
- **Lingue**: tutte le pagine hanno i testi in inglese e in italiano (ogni testo due volte, con `lang="en"` e
  `lang="it"`) e un selettore EN/IT; la scelta si salva in `localStorage` (`demogen.lang`) e vale per tutte le
  pagine, altrimenti conta la lingua del browser. Senza JavaScript resta l'inglese. `dead-channel.html` e
  `whisker-hunt.html` vengono da `demogen bundle`: titolo, descrizione e selettore stanno nella schermata
  iniziale (`#hud`), aggiunta a mano, che va rimessa dopo averle rigenerate (`tests/test_site.py` lo segnala).
- `previews/` — anteprime WebP della homepage: 1280×720 per komorebi, 800×450 per le altre. Sono fotogrammi del
  payload della pagina resi con `demogen poster` (komorebi t=16, col sole pieno, snell window t=9 con
  `--quality 50`, dead channel t=39, whisker hunt t=6.13, penguin t=8, 8bit t=6.4, M1 t=7.68), per esempio
  `uv run demogen poster examples/whisker_hunt.timeline.json --time 6.13 --width 800 --height 450 --out out`,
  poi il `.poster.webp` prodotto va copiato in `previews/whisker-hunt.webp`; edge horizon ed edge field invece sono schermate della
  pagina intera a 1280×720 (con la hero e il testo, edge field col puntatore sopra la griglia), ridotte a 800×450.
- `m1.html` — demo M1: custom element `<demogen-player>` a schermo intero con il payload inline, con snippet
  commentati per l'uso via ESM e API programmatica.
- `demo.demo.json` — payload `.demo` generato da `examples/timeline.json`:
  `uv run demogen bundle examples/timeline.json --out /tmp/x && cp /tmp/x/*.demo examples/web/demo.demo.json`
- `8bit.html` — **embed 8bit stile sito** (come le animazioni pixelate di mistral.ai):
  canvas 320×180 profilo retro, payload `8bit.demo.json` di soli **2,5 KB gzip**,
  rendering realtime sulla GPU del visitatore → zero banda, zero video.
- `retro8bit.timeline.json` — spec usata per rigenerare `8bit.demo.json`:
  `uv run demogen bundle examples/web/retro8bit.timeline.json --name 8bit --out /tmp/x && cp /tmp/x/8bit.demo examples/web/8bit.demo.json`
- `penguin.html` — demo test **"penguin walk"**: pinguino pixel-art con camminata goffa
  che attraversa la scena, si ferma, salta gridando "HI!", e torna indietro in loop (16 s).
  Palette pastello, gate epilettico verde (`demogen inspect`: flash passed, 0 blocker).
  Sorgenti: `examples/penguin.timeline.json` + `examples/shaders/penguin_walk.glsl` +
  `examples/penguin_common.glsl`; payload `penguin.demo.json` (~3,3 KB gzip), rigenerabile con
  `uv run demogen bundle examples/penguin.timeline.json --out /tmp/x && cp /tmp/x/penguin-walk.demo examples/web/penguin.demo.json`
- `whisker-hunt.html` — **"whisker hunt"**, pagina autonoma (player e payload dentro l'HTML, controlli,
  si apre con doppio click o dalla voce `cats` del menu): rifacimento a mano della demo generata "Whisker Idle" con gli stessi colori.
  Gattino che si sveglia; il gatto arancione del finale (stesso disegno e stessa misura in tutte le
  scene) seduto che vede arrivare una falena; la caccia (si acquatta scodinzolando, dimena il sedere,
  salta in avanti, si rimette composto e la guarda volare via in alto, poi si siede dove lo trova la
  dissolvenza); dissolvenza finale. Il gattone rosa della demo generata non c'è più. 8,75 s a 128 BPM,
  retro 320×180, gate flash verde, 0 blocker.
  Sorgenti: `examples/whisker_hunt.timeline.json` + `examples/whisker_common.glsl` +
  `examples/shaders/whisker_*.glsl`; rigenerabile con
  `uv run demogen bundle examples/whisker_hunt.timeline.json --out /tmp/x && cp /tmp/x/whisker-hunt.html examples/web/ && cp /tmp/x/whisker-hunt.demo examples/web/whisker-hunt.demo.json`

- `edge-horizon.html` — **"edge horizon"**, sfondo vivo per la hero di un sito nello stile di
  openedge.consulting (fondo slate-950, griglia di puntini al 6%, ciano #22D3EE e accenti rosa #EC4899):
  pianeta ghiacciato in basso disegnato come un progetto (meridiani, paralleli tratteggiati, rete di nodi
  con impulsi), onde di dati che accendono i puntini, alone che vira al rosa a destra. Loop di 128 s
  senza giunture, profilo modern, payload ~3,5 KB gzip inline; il player si ferma da solo quando la hero esce
  dallo schermo o la scheda è nascosta, e la pagina con `prefers-reduced-motion: reduce` mostra un fotogramma
  fermo (t = 40 s). Voce `horizon` del menu.
  Sorgenti: `examples/edge_horizon.timeline.json` + `examples/edge_horizon_common.glsl` +
  `examples/shaders/edge_horizon.glsl`. Per rigenerare il payload inline:
  ```bash
  uv run demogen bundle examples/edge_horizon.timeline.json --out out/eh
  uv run python -c "import re,pathlib as p; f=p.Path('examples/web/edge-horizon.html'); d=p.Path('out/eh/edge-horizon.demo').read_text(encoding='utf-8').strip(); f.write_text(re.sub(r'(<demogen-player id=\"hero-bg\"[^>]*>\s*<script type=\"application/json\">).*?(</script>)', lambda m: m[1]+d+m[2], f.read_text(encoding='utf-8'), count=1, flags=re.S), encoding='utf-8')"
  ```
  Per metterla in un sito: copiare `player/dist/demogen-player.min.js` e `edge-horizon.demo`, poi
  ```html
  <section class="hero" style="position:relative; overflow:hidden">
    <demogen-player id="hero-bg" src="/assets/edge-horizon.demo" autoplay aria-hidden="true"
                    style="position:absolute; inset:0; z-index:0; display:block; pointer-events:none"></demogen-player>
    <!-- contenuti della hero con position:relative; z-index:1 -->
  </section>
  <script src="/assets/demogen-player.min.js"></script>
  ```
  con lo script "riduci movimento" in fondo a `edge-horizon.html` (con `src=` il payload arriva via
  `fetch`, quindi serve HTTP, non `file://`). La pausa fuori dallo schermo la fa il player (dal 2026-11-28):
  uno script di pausa scritto a mano nella pagina non serve più.
  Per il resto della pagina c'è la compagna `examples/edge_blueprint.timeline.json` (stesso style): la
  griglia di puntini da disegno tecnico, con un "+" ogni 5 puntini, che respira a onde lente; 30 fps,
  ~1,5 KB gzip. Va in un `<demogen-player>` con `position:fixed; inset:0; z-index:-1` subito dentro
  `<body>`, con le sezioni sopra semitrasparenti (sul sito: `bg-slate-900/50`, le altre trasparenti) e
  senza la griglia CSS, che ora disegna lo shader; si mette in pausa finché la hero copre lo schermo.

- `edge-field.html` — **"edge field"**, l'esempio dell'embed web: la griglia di puntini del sito (stesso style di
  edge horizon) come sfondo di una hero che risponde a chi visita. Vicino al puntatore i puntini si gonfiano e
  virano al ciano, tenendo premuto al rosa (`uMouse`); scorrendo la griglia resta indietro rispetto alla pagina
  e si allunga un poco con la velocità (`uScroll`). Poster `edge-field.poster.webp` (il primo frame, ~12 KB)
  finché il player non disegna, pausa fuori dallo schermo, `max-dpr="1.5"`, un bottone che mette `fps="30"` al
  volo e un'etichetta di stato in basso a destra (live / paused / no WebGL2). Loop di 32 s, payload ~1,7 KB gzip
  inline. Sorgenti: `examples/edge_field.timeline.json` + `examples/edge_horizon_common.glsl` +
  `examples/shaders/edge_field.glsl`. Per rigenerare payload inline e poster:
  ```bash
  uv run demogen bundle examples/edge_field.timeline.json --out out/ef
  uv run python -c "import re,pathlib as p; f=p.Path('examples/web/edge-field.html'); d=p.Path('out/ef/edge-field.demo').read_text(encoding='utf-8').strip(); f.write_text(re.sub(r'(<demogen-player id=\"hero-bg\"[^>]*>\s*<script type=\"application/json\">).*?(</script>)', lambda m: m[1]+d+m[2], f.read_text(encoding='utf-8'), count=1, flags=re.S), encoding='utf-8')"
  uv run demogen poster examples/edge_field.timeline.json --out examples/web
  ```

- `komorebi.html` — **"komorebi"**, pagina autonoma (player e payload dentro l'HTML): ombre di foglie ovali
  mosse dal vento su un muro d'intonaco in luce di golden hour, con le nuvole che ogni tanto attenuano il sole.
  Il moto non lo inventa lo shader: lo calcola `scripts/komorebi_sim.py` (nuvole di passaggio che ogni ~5 s
  cambiano il cielo fra sole pieno, velo e nuvola spessa, cioè l'intensità del sole, col vento che le segue; vento periodico con raffiche e
  turbolenza congelata, rami e rametti come aste smorzate con resistenza aerodinamica, torsione e oscillazione di
  ogni foglia con distacco di vortici) e lo cuoce nel blocco dati `examples/komorebi.data.bin` (~7 300 texel
  f16: 13 modi principali a 10 fotogrammi chiave al secondo, il cielo a fotogrammi chiave con sole, inviluppo
  del tremolio e carico statico, 2 armoniche di tremolio e la risposta al carico per foglia, geometria a riposo
  e griglia), che il player passa allo shader come texture (`dataAt(i)`, chiave `data` della timeline). Loop di
  30 s senza giunture, profilo modern, payload ~44 KB gzip di cui ~40 KB di dati; poster `komorebi.poster.webp`
  (~22 KB), `max-dpr="1"` perché è la scena più pesante della galleria. Nella pagina il vento è anche dal vivo:
  `komorebi-live.js` (~9 KB gzip) rifà la fisica dello script a 240 passi al secondo con i dati dell'albero
  inline in `<script id="kb-live">` (da `examples/komorebi.live.json`, ~21 KB gzip, col cielo del loop). Il
  pannello in basso a sinistra è un piccolo player del loop del cielo (play/pausa e barra dei 30 s): in
  riproduzione i cursori di vento (0–6 m/s) e luce (20–150%) seguono le nuvole registrate, in pausa si muovono a
  mano, e toccarne uno mette il loop in pausa. Come i comandi di un video, compare quando il mouse si muove
  sull'animazione e dopo 2 s di mouse fermo si nasconde, e con lui il puntatore (sui touch screen resta). A ogni
  fotogramma la pagina riscrive con `Player.setData` gli stessi record che lo shader legge (angoli dei rami,
  posa delle foglie, griglia, intensità del sole; il cielo registrato dello shader resta spento). Senza la
  pagina resta il loop registrato. Sorgenti: `examples/komorebi.timeline.json` + `examples/komorebi_common.glsl` +
  `examples/komorebi_layout.glsl` (generato) + `examples/komorebi.data.bin` (generato) +
  `examples/komorebi.live.json` (generato) + `examples/shaders/komorebi_wall.glsl` + `komorebi-live.js`. Per
  rigenerare dati, payload e albero inline e poster:
  ```bash
  uv run python scripts/komorebi_sim.py --seed 7 --wind 2.4   # anche komorebi_layout.glsl, komorebi.live.json e out/komorebi_sim.json
  uv run demogen bundle examples/komorebi.timeline.json --out out/kb
  uv run python -c "import re,pathlib as p; f=p.Path('examples/web/komorebi.html'); d=p.Path('out/kb/komorebi.demo').read_text(encoding='utf-8').strip(); f.write_text(re.sub(r'(<demogen-player id=\"wall\"[^>]*>\s*<script type=\"application/json\">).*?(</script>)', lambda m: m[1]+d+m[2], f.read_text(encoding='utf-8'), count=1, flags=re.S), encoding='utf-8')"
  uv run python -c "import re,pathlib as p; f=p.Path('examples/web/komorebi.html'); d=p.Path('examples/komorebi.live.json').read_text(encoding='utf-8').strip(); f.write_text(re.sub(r'(<script type=\"application/json\" id=\"kb-live\">).*?(</script>)', lambda m: m[1]+d+m[2], f.read_text(encoding='utf-8'), count=1, flags=re.S), encoding='utf-8')"
  uv run demogen poster examples/komorebi.timeline.json --out examples/web
  uv run demogen poster examples/komorebi.timeline.json --time 16 --width 1280 --height 720 --out out   # poi in previews/komorebi.webp
  ```

- `snell.html` — **"snell window"**, pagina autonoma (player e payload dentro l'HTML), sorella di komorebi:
  cinque metri sott'acqua in mare aperto, lo sguardo verso la superficie. In alto la finestra di Snell (tutto il
  cielo in un cono di 48,6° attorno allo zenit, rifrazione con n = 1,333 e Fresnel; fuori, la riflessione totale
  del blu profondo), le lame di luce che le onde di un metro o due concentrano nell'acqua (caustiche nel volume:
  1/|det J| dall'hessiana delle 8 onde più curve fra quelle lunghe 0,7–3,5 m, lungo ogni raggio di vista, con
  diffusione in avanti di Henyey-Greenstein e assorbimento per canale) e due strati di neve marina sfocata che
  scendono e si schiariscono dentro le lame. Resa opaca: la camera mette a fuoco l'acqua (onde corte sciolte,
  bordo della finestra sfumato, sole senza disco), neri sollevati e grana come komorebi. Le onde vanno al
  rallentatore (`time_scale` 0,35 nello script): a velocità vera le lame tremolavano su quasi tutto lo schermo
  fra 1 e 3 Hz e il pulviscolo ondeggiava tutto insieme col mare lungo, e davano nausea. Le onde le sceglie `scripts/snell_sea.py`: 26 onde di un mare di vento di costa (spettro di
  Donelan-Hamilton-Hui, vento 5 m/s su 2 km, distribuzione direzionale di Mitsuyasu, da 13 cm a qualche metro) più
  2 di mare lungo, ognuna d'acqua profonda (ω² = g k) con un numero intero di oscillazioni nei 30 s (al
  rallentatore), quindi il loop si chiude esatto; le nuvole di passaggio sono quelle di komorebi (`make_weather`), e il vento che portano
  cambia le onde corte. Direzioni, frequenze e fasi sono costanti GLSL in `examples/snell_layout.glsl`
  (generato); nel blocco dati `examples/snell.data.bin` (308 texel f32) stanno solo le ampiezze, 4 per texel, il
  cielo a 10 fotogrammi chiave al secondo e il texel di controllo (altezza del sole, profondità, luce, peso del
  cielo registrato). Loop di 30 s, profilo modern, payload ~8 KB gzip; poster `snell.poster.webp` (~17 KB a
  qualità 60), `max-dpr="1"`. Sull'Intel UHD 620 a 1080p costa ~38 ms medi, meno di komorebi misurato subito
  dopo; gate flash a 1/s (a 30 fps 128×72 e a 60 fps 256×144). Nella pagina
  `snell-live.js` (~4 KB gzip) con i dati delle onde inline in `<script id="sw-live">` (da
  `examples/snell.live.json`): il pannello è un piccolo player del loop del cielo come in komorebi (vento 1–10 m/s
  coi nomi Beaufort e luce 20–150% seguono le nuvole, in pausa si muovono a mano), più altezza del sole (20–85°) e
  profondità (2–20 m) sempre a mano. Il vento cambia le ampiezze delle onde corte con lo spettro di quel vento
  (`ampAt`, la stessa formula di `amp_at` nello script: una modifica va fatta in tutti e due), e le onde lo
  raggiungono in circa un secondo; la pagina riscrive con `Player.setData` le ampiezze e il texel di controllo
  solo quando cambiano. Lo sguardo segue un poco il puntatore (`uMouse`, ±4°, torna al centro quando il
  puntatore esce). Pannello e puntatore si nascondono dopo 2 s di mouse fermo, come in komorebi.
  **Vista in giù**: la riga "View" del pannello (Up/Down) gira la camera verso il fondo sullo stesso mare
  (`examples/snell_deep.timeline.json` + `examples/shaders/snell_deep.glsl`, stesso common e stesso blocco dati,
  payload ~7 KB gzip). Sguardo a -49°, un po' di lato rispetto alla luce: le lame, quasi parallele alla luce
  rifratta, convergono nel suo punto di fuga nel terzo basso (col sole basso sale verso il centro). Lame nette:
  lenti più forti (`SD_LENS` 2,5, fuochi a 4–12 m), fuochi stretti (`SD_EPS`), poca sfocatura con la profondità e
  la luce debole fra le lame tolta (`SD_FLOOR`); fra due campioni lungo il raggio non si prende un punto ma la
  media di C^1,5 col det lineare, dalla primitiva in forma chiusa (`sdPrim`): con i campioni puntuali le lame
  sottili lasciavano una trama a righine. 10–30 campioni secondo quanto il raggio corre sulla superficie (~29 in
  media; il passo sulla superficie resta sotto ~0,3 m, più lungo la trama torna); al tetto, di lato, il raggio si
  accorcia da 14 fino a 10 m invece di allungare il passo, mentre vicino al punto di fuga resta intero: la piega
  luminosa delle lame che si vede lì nasce in fondo, e con 11 m per tutti spariva. Nel ciclo avanza solo il seno
  delle fasi, con la ricorrenza di Chebyshev. Niente superficie in quadro e niente neve marina. Sull'Intel UHD
  620 a 1080p costa ~1,05 volte komorebi (la vista in su ~0,85 volte), misurati uno dopo l'altro; gate flash a 1/s;
  tremolio 1–3 Hz rms 0,019 sul 2% dello schermo (komorebi 0,021 sul 12%), 3–15 Hz 0,020 (komorebi 0,008: bordi
  netti che si muovono, più la grana). Il secondo player sta in
  `<template id="sw-down-tpl">` e nasce al primo Down (chi resta in su non paga la compilazione); al cambio
  riparte dallo stesso istante del mare, compare o sparisce con una dissolvenza di 0,6 s (subito con "riduci
  movimento") quando l'altro ha già disegnato, e quello coperto va in `display: none` e si sospende.
  `snell-live.js` scrive gli stessi dati a tutti i player (`start([...])`, `add()`); il loop del cielo avanza
  finché uno si vede. Pagina ~28 KB gzip con lo script. Sorgenti:
  `examples/snell.timeline.json` + `examples/snell_deep.timeline.json` + `examples/snell_common.glsl` +
  `examples/snell_layout.glsl` (generato) + `examples/snell.data.bin` (generato) + `examples/snell.live.json`
  (generato) + `examples/shaders/snell_water.glsl` + `examples/shaders/snell_deep.glsl` + `snell-live.js`. Per
  rigenerare dati, payload e onde inline, poster e anteprima:
  ```bash
  uv run python scripts/snell_sea.py --seed 7 --wind 5   # anche snell_layout.glsl, snell.live.json e out/snell_sea.json
  uv run demogen bundle examples/snell.timeline.json --out out/sw
  uv run demogen bundle examples/snell_deep.timeline.json --out out/sd
  uv run python -c "import re,pathlib as p; f=p.Path('examples/web/snell.html'); d=p.Path('out/sw/snell.demo').read_text(encoding='utf-8').strip(); f.write_text(re.sub(r'(<demogen-player id=\"sea\"[^>]*>\s*<script type=\"application/json\">).*?(</script>)', lambda m: m[1]+d+m[2], f.read_text(encoding='utf-8'), count=1, flags=re.S), encoding='utf-8')"
  uv run python -c "import re,pathlib as p; f=p.Path('examples/web/snell.html'); d=p.Path('out/sd/snell-deep.demo').read_text(encoding='utf-8').strip(); f.write_text(re.sub(r'(<demogen-player id=\"sea-down\"[^>]*>\s*<script type=\"application/json\">).*?(</script>)', lambda m: m[1]+d+m[2], f.read_text(encoding='utf-8'), count=1, flags=re.S), encoding='utf-8')"
  uv run python -c "import re,pathlib as p; f=p.Path('examples/web/snell.html'); d=p.Path('examples/snell.live.json').read_text(encoding='utf-8').strip(); f.write_text(re.sub(r'(<script type=\"application/json\" id=\"sw-live\">).*?(</script>)', lambda m: m[1]+d+m[2], f.read_text(encoding='utf-8'), count=1, flags=re.S), encoding='utf-8')"
  uv run demogen poster examples/snell.timeline.json --quality 60 --out examples/web
  uv run demogen poster examples/snell.timeline.json --time 9 --width 800 --height 450 --quality 50 --out out   # poi in previews/snell.webp
  ```

- `dead-channel.html` — **"dead channel"**, pagina autonoma (player e payload dentro l'HTML): un
  monoscopio anni '80 originale (canale "DEMOGEN TV", nessun marchio reale) su un tubo CRT curvo, che a
  mezzanotte viene bucato da un hacker. Quattro scene a 90 BPM, loop di 85 s senza giunture: il monoscopio
  (pulito nella prima metà: è anche l'immagine fissa), l'intrusione (blocchi corrotti, sincronia che salta,
  quadro che scivola, INTRUSION/HACKED, dump esadecimali, il volto dell'entità a blocchi, spegnimento del
  tubo), il segnale dirottato (città cyberpunk al neon sotto la pioggia, terminale che scorre, barra di
  UPLINK fino a HACKED) e il ritorno in palette neon fino al monoscopio di partenza. Profilo modern, bloom
  leggero, ~7,5 KB gzip, gate flash a 2/s (limite 3). Scanline, fosfori e zone plate svaniscono sotto i
  2 pixel (`detailFade`): a 1080p niente moiré, in uno still 8K si vedono tutti.
  Sorgenti: `examples/dead_channel.timeline.json` + `examples/dead_channel_common.glsl` +
  `examples/shaders/dead_channel_*.glsl`; rigenerabile con
  `uv run demogen bundle examples/dead_channel.timeline.json --out /tmp/x && cp /tmp/x/dead-channel.html examples/web/ && cp /tmp/x/dead-channel.demo examples/web/dead-channel.demo.json`;
  immagine 8K: `uv run demogen still examples/dead_channel.timeline.json --time 2 --width 7680 --height 4320 --spp 16 --gpu hardware`

## API esportata (`@demogen/player`)

| Export | Uso |
| --- | --- |
| `Player` | `new Player(canvas, payload, opts)` → `load()`, `play()`, `pause()`, `seek(t)`, `dispose()` |
| `DemogenPlayerElement` | custom element `<demogen-player src="..." autoplay>` (si registra da solo) |
| `parsePayload(json)` | valida/normalizza un payload `.demo` |
| `rendererInfo(gl)`, `isSoftwareRenderer(gl)` | diagnostics GPU (utile per capire se stai usando SwiftShader/CPU) |
| `buildHeader`, `buildFragment` | ricostruiscono il fragment shader completo (utile per debug GLSL) |
| `stateAt(timeline, t)` | stato della timeline al tempo t (scene attiva, transizioni, beat) |
| `QualityController` | kate/adaptive quality (auto-riduzione risoluzione se lento) |

Vedi `docs/player-web-library.md` per i dettagli e `docs/api-libreria-glsl.md`
per il contratto GLSL che gli shader devono rispettare.
