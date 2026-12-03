# Player come libreria web (`@demogen/player`)

Il motore di rendering è una libreria TypeScript **zero dipendenze runtime**,
usabile in qualsiasi pagina web. Renderizza in realtime via WebGL2 sulla GPU
del visitatore (su Mac ANGLE→Metal; fallback CPU SwiftShader automatico se
WebGL2 manca): **nessun video, nessun consumo di banda dopo il load**.

## Build

```bash
npm run build --workspace player
# → player/dist/demogen-player.esm.js   (ESM, per <script type="module"> e bundler)
# → player/dist/demogen-player.min.js   (IIFE, globale `demogenPlayer`, per <script src>)
# → player/dist/types/index.d.ts        (tipi TypeScript)
```

`player/package.json` ha `exports`/`main`/`module`/`types`, quindi con un
bundler basta `import { Player } from "@demogen/player"`.

## Uso 1 — custom element (più semplice)

```html
<script type="module" src="./demogen-player.esm.js"></script>
<demogen-player src="./8bit.demo.json" autoplay style="width:320px;aspect-ratio:16/9"></demogen-player>
```

- `src` — URL di un payload `.demo` (JSON, tipicamente 2–12 KB gzip).
- inline: senza `src`, legge `<script type="application/json">` dentro il tag.
- attributi: `autoplay` (default on, `autoplay="none"` per disattivarlo), `loop` (presente = loop continuo,
  anche se il payload non lo chiede), `poster`, `fps`, `max-dpr`, `keep-playing` (vedi sotto). `fps`, `max-dpr`
  e `loop` si possono cambiare anche a player avviato.
- eventi: `demogen-ready` a player pronto; `demogen-first-frame` al primo frame disegnato;
  `demogen-error` (in `detail` l'errore, anche HTTP non 2xx) con l'attributo `data-error` sul tag.
  Spostare il tag nel DOM non crea un secondo player; rimuoverlo annulla il fetch in corso e libera tutto
  (`dispose`).

## Uso 2 — API programmatica

```html
<script type="module">
  import { Player, parsePayload, rendererInfo } from "./demogen-player.esm.js";
  const canvas = document.querySelector("#stage");
  const payload = parsePayload(await (await fetch("./8bit.demo.json")).json());
  const player = new Player(canvas, payload, { autoPlay: true });
  await player.load();
  console.log(rendererInfo(player.gl)); // diagnostics: renderer reale (es. SwiftShader = CPU)
  player.seek(4); player.pause(); player.play(); player.dispose();
</script>
```

Opzioni di `new Player(canvas, payload, opts)`:

| Opzione | Default | Note |
| --- | --- | --- |
| `autoPlay` | `true` | parte dopo `load()` |
| `autoResize` | `true` | il buffer del canvas segue la dimensione CSS × devicePixelRatio (max 2) con un `ResizeObserver` (più `resize` della finestra per i cambi di devicePixelRatio); in pausa o a demo finita il frame corrente viene ridisegnato alla nuova dimensione; `false` se la dimensione la gestisci tu |
| `audioContext` | — | un `AudioContext` già creato e sbloccato **nel gesto utente** (click): senza, l'audio parte al primo click/tasto successivo |
| `flashLimit` | `1` | limite fotosensibilità (0..1) per `beatFlash` e le transizioni flash; il player lo abbassa comunque sotto soglia WCAG se i beat superano 3/s o con `prefers-reduced-motion` |
| `volume` / `muted` | `1` / `false` | volume iniziale della musica (0..1) e mute |
| `targetFps` | `quality.target_fps` del payload, se no 60 | frame al secondo (1..240): pacing e budget della qualità adattiva; per uno sfondo ne bastano 30 |
| `maxDpr` | `2` | tetto del devicePixelRatio per il buffer del canvas (0.25..4): 1 = pixel CSS |
| `pauseWhenHidden` | `true` | si ferma quando il canvas è fuori dallo schermo o la scheda è nascosta e riparte da lì quando torna visibile; con la musica udibile continua a suonare (senza disegnare) |
| `interactive` | `true` | puntatore e scroll della pagina in `uMouse`/`uScroll`; i listener ci sono solo se una scena li legge |
| `preserveDrawingBuffer` | `false` | serve solo per catturare frame con `toDataURL` |
| `onReady` / `onError` / `onQualityChange` / `onFirstFrame` | — | callback (`onFirstFrame`: una volta, al primo frame sul canvas) |

`pause()` conserva la posizione (con l'audio attivo, quella del clock audio); `play()` riprende da lì.
`stop()` mette in pausa e torna all'inizio (a schermo resta il primo frame). `setLoop(on)` attiva o
disattiva il loop continuo anche durante la riproduzione (l'audio riparte dalla stessa posizione);
`loop` e `ended` dicono lo stato. In loop il tempo (video e audio) è modulo durata; senza loop la demo
si ferma alla fine e `play()` riparte da capo. `seek(t)` in pausa ridisegna subito il frame.
`volume` (0..1) e `muted` si leggono e si impostano anche durante la riproduzione (rampa di 15 ms, niente
click); `hasAudio` dice se la demo ha una colonna sonora. `targetFps` e `maxDpr` si cambiano al volo (un valore
non valido torna al default). `suspended` è `true` mentre il player è fermo perché non si vede: `isPlaying`
resta `true` (per chi lo guida è in riproduzione) e una `pause()` voluta in quel momento resta tale.

La pagina `.html` del bundle ha una barra di controlli (Start/Pausa, Stop, Loop on/off, posizione
cliccabile, tempo e, se c'è musica, mute e volume salvati in `localStorage`) che si nasconde mentre la
demo va e ricompare muovendo il mouse; tasti: spazio, S (stop), L (loop), M (mute), frecce su/giù
(volume ±10%). Il canvas occupa la finestra e la segue quando viene ridimensionata; le scene retro, a risoluzione interna
fissa, mantengono le proporzioni con bande nere invece di essere stirate. `dispose()` libera
programmi, FBO, listener,
`ResizeObserver` e audio (chiude l'`AudioContext` solo se l'ha creato il player).

## Sfondi e animazioni di pagina

Le quattro cose che servono a un'animazione dentro un sito, tutte sul tag:

```html
<demogen-player src="hero.demo" poster="hero.poster.webp" fps="30" max-dpr="1.5" aria-hidden="true"
                style="position:absolute; inset:0; pointer-events:none"></demogen-player>
```

- **Poster** (`poster="..."`): un'immagine sopra al canvas, mostrata subito (prima del fetch e della
  compilazione degli shader) e tolta con una dissolvenza di 400 ms al primo frame. Se WebGL2 manca o lo shader
  non compila resta al suo posto: è anche il ripiego. Si fa con
  `uv run demogen poster <timeline.json|.glsl|.demo> [--width 1280 --height 720] [--format webp|jpg|png]`
  (`out/<nome>.poster.webp`, di solito 10–60 KB; voce `poster` del menu; strumento MCP `bundle` con
  `poster: true`): è il frame che il player disegna al tempo 0 a quella dimensione, quindi il passaggio non si
  vede. Due avvertenze: con `object-fit: cover` un poster di altre proporzioni viene ritagliato, e combacia con il
  frame dal vivo solo se lo shader misura dal centro e in altezza (come chiede il contratto); con `--time` > 0
  il passaggio diventa un taglio visibile, perché il player parte da 0.
- **Pausa quando non si vede**: `IntersectionObserver` sul canvas e `visibilitychange`; fermo vuol dire nessun
  frame e nessun lavoro della GPU, con il tempo della demo congelato. `keep-playing` la disattiva.
- **Puntatore e scroll** negli shader:
  `uniform vec4 uMouse` — xy = puntatore in pixel di `fragCoord` (origine in basso a sinistra, levigato in
  ~80 ms; fuori dal canvas anche oltre i bordi), z = 1 col puntatore sopra il canvas, w = 1 premuto (z e w
  sfumano in ~0,2/0,1 s); al tocco il puntatore c'è solo col dito giù.
  `uniform vec3 uScroll` — x = passaggio del canvas nella finestra (0 = il bordo alto entra dal fondo,
  1 = il bordo basso esce in cima), y = pagina scorsa in altezze della finestra, z = velocità di scroll in
  altezze/s (levigata, positiva scendendo).
  I listener stanno sulla finestra, non sul canvas: uno sfondo sotto ai contenuti con `pointer-events:none`
  riceve lo stesso il puntatore. Nell'harness (anteprime, gate, golden, poster) restano ai valori di riposo,
  `uMouse = (centro, 0, 0)` e `uScroll = (0.5, 0, 0)`: la scena deve essere completa così, il puntatore aggiunge.
  Nel profilo retro le coordinate sono quelle dell'immagine 320×180 (bande nere escluse).
- **Frame al secondo e densità di pixel**: `fps` (default `quality.target_fps` del payload) e `max-dpr`
  (default 2). Su uno schermo retina a 2× un canvas a tutta pagina costa 4 volte i pixel di `max-dpr="1"`.

Esempio completo: `examples/web/edge-field.html` (puntini che rispondono a puntatore e scroll, poster da 12 KB,
etichetta di stato che mostra quando il player disegna).

## Dati per le scene (`data`)

Un payload può portare un blocco di numeri calcolati prima (una simulazione, un campionamento, una tabella):

```json
"data": { "format": "f16", "texels": 6089, "b64": "..." }
```

- `format`: `f16` (8 byte per texel) o `f32` (16 byte); `texels` ≤ 65 536; `b64` sono i texel RGBA grezzi
  little-endian. `parsePayload` controlla che la lunghezza decodificata sia `texels × 4 × byte`.
- Il player li carica in una texture `RGBA16F`/`RGBA32F` larga 1024 (NEAREST, senza mipmap) sull'unità 7, la
  ricrea dopo una perdita di contesto e la libera in `dispose()`. Solo con dati presenti l'header dello shader
  aggiunge `uniform highp sampler2D uData;`, `#define DATA_LEN <texels>` e `vec4 dataAt(int i)` (texel `i`).
- In `f16` gli interi sono esatti solo sotto 2048 (per indici e offset più grandi serve `f32`), e ogni valore
  deve stare entro ±65 504.
- Nella timeline si scrive `"data": {"src": "scena.data.bin", "format": "f16"}` (percorso relativo alla
  timeline); `build_payload` lo legge e lo codifica, `demogen.bundle.data.write_data_bin(path, texels, fmt)`
  scrive il file da un array numpy `(N, 4)`. Il gate di dimensione del payload (48 KB gzip) conta anche i dati.

- **Dati riscritti dalla pagina**: `player.setData(offset, values)` riscrive i texel da `offset` in poi
  (`Float32Array`, 4 valori per texel, anche a cavallo delle righe; con `f16` la conversione la fa la GPU). Così
  una pagina che calcola qualcosa dal vivo aggiorna i numeri che la scena legge, a ogni fotogramma se serve.
  Vale fino al prossimo `load()`: dopo una perdita di contesto tornano i dati del payload, quindi chi scrive a
  ogni fotogramma li rimette da sé. Con il custom element il `Player` è `element.player`, pronto all'evento
  `demogen-ready`; in pausa il player non ridisegna, e un `seek(player.currentTime())` mostra i dati nuovi.

Esempio: `examples/web/komorebi.html`, dove `scripts/komorebi_sim.py` simula vento, rami e foglie e lo shader
ridisegna le ombre dai ~7 300 texel che la simulazione produce, nuvole di passaggio comprese. Nella pagina la
stessa fisica gira anche dal vivo (`examples/web/komorebi-live.js`): il pannello riproduce il loop del cielo come
un piccolo player (i cursori di vento e luce lo seguono, in pausa si muovono a mano) e la pagina riscrive con
`setData` la posa di rami e foglie, la griglia e la luce a ogni fotogramma.

Secondo esempio, con pochi texel: `examples/web/snell.html`. Lì le onde sono analitiche nello shader (direzioni,
frequenze e fasi sono costanti GLSL generate da `scripts/snell_sea.py`, leggere il blocco dati in ogni pixel per
ogni onda costerebbe troppo) e nel blocco stanno solo le 28 ampiezze, 4 per texel, il cielo del loop e un texel
di controllo. `examples/web/snell-live.js` riscrive le ampiezze (7 texel da `offset` 0) quando cambia il vento e
il texel di controllo (altezza del sole, profondità, luce, peso del cielo registrato a 0) quando si muove un
cursore: due chiamate a `setData`, solo nei fotogrammi in cui qualcosa cambia.

## Embed 8bit stile sito (zero banda)

Vedi `examples/web/8bit.html`: un `<demogen-player>` 320×180 (profilo retro,
upscale nearest) dentro un frame CSS, payload `8bit.demo.json` di **2,5 KB gzip**.
Per mostrarlo nel tuo sito copia solo due file: `demogen-player.esm.js` e il
`.demo.json`, poi incolla il tag. Servire via HTTP (no `file://`, per la fetch).

## API esportata

| Export | Note |
| --- | --- |
| `Player` | `new Player(canvas, payload, opts)`; `load/play/pause/stop/seek/setLoop/dispose`, `setData(offset, values)`, `isPlaying`, `suspended`, `loop`, `ended`, `volume`, `muted`, `hasAudio`, `targetFps`, `maxDpr`, `currentTime()`, `gl`, `durationS` |
| `DemogenPlayerElement` | custom element `<demogen-player>` (auto-registrato se c'è DOM) |
| `parsePayload` / `textToUniform` / `textByteLength` | validazione payload `.demo` (max 1 MB, bpm/bars > 0); testo scroller in byte UTF-8 (max 256) |
| `PlaybackClock` | clock puro play/pause/seek/loop (usato dal player, testabile senza DOM) |
| `chunkSchedule` | chunk audio e offset per un tempo dato (scheduling del primo campione) |
| `stateAt` | stato timeline al tempo t (scene, transizioni, beat) |
| `QualityController` | quality adattiva (riduce la risoluzione interna se lento) |
| `rendererInfo` / `isSoftwareRenderer` | info GPU / detect CPU fallback |
| `buildHeader` / `buildFragment` | ricostruiscono il fragment shader (debug GLSL) |

Contratto GLSL degli shader: vedi `docs/api-libreria-glsl.md`.
Esempi completi: `examples/web/m1.html` (demo M1 fullscreen) e
`examples/web/8bit.html` (embed 8bit per siti).
