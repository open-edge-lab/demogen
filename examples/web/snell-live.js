// Mare dal vivo per snell window: le onde della scena (scripts/snell_sea.py) con il vento, la luce, l'altezza
// del sole e la profondità scelti nella pagina.
//
// Le onde sono analitiche nello shader (direzioni, frequenze e fasi sono costanti del layout generato): qui non
// c'è una simulazione per passi. Cambia solo quanto sono alte. Col vento le onde corte (sotto il metro)
// prendono l'ampiezza dello spettro di Donelan-Hamilton-Hui di quel vento, le lunghe e il mare lungo no: è la
// stessa formula di amp_at in scripts/snell_sea.py (una modifica va fatta in tutti e due). A ogni cambio la
// pagina riscrive nel blocco dati (Player.setData) i texel delle ampiezze e il texel di controllo (altezza del
// sole, profondità, luce, peso del cielo registrato: 0, il cielo lo porta la pagina). Senza questa pagina la
// scena gira sul loop registrato (bundle, poster, harness, test).
//
// Le onde corte non saltano: seguono il vento con un tempo di risposta di circa un secondo, come il mare vero.
//
// Nuvole di passaggio: il loop del cielo (spec.weather, lo stesso della scena registrata) si riproduce come un
// piccolo player e porta vento e intensità del sole; fermo, vento e luce si scelgono a mano. Altezza del sole e
// profondità sono sempre a mano.
//
// La pagina ha due viste dello stesso mare (in su e in giù), cioè due player con lo stesso blocco dati: start()
// li riceve tutti (o add() li aggiunge dopo) e scrive le stesse onde e lo stesso controllo in ognuno. Il loop del
// cielo avanza finché almeno uno è in riproduzione e si vede.
//
// Script classico (niente moduli: la pagina si apre anche da file://); in Node si carica con require per i test.

(function (root) {
  "use strict";

  const G = 9.81;
  const SEA_TAU = 0.8; // s: tempo di risposta delle onde corte al vento

  // Spettro di Donelan, Hamilton e Hui (1985) per vento U (m/s) e fetch (m): come dhh_params e dhh dello script
  function dhhParams(U, fetch) {
    const oc = Math.min(Math.max(11.6 * Math.pow((G * fetch) / (U * U), -0.23), 0.83), 5.0);
    return {
      oc,
      wp: (oc * G) / U,
      alpha: 0.006 * Math.pow(oc, 0.55),
      gamma: oc < 1 ? 1.7 : 1.7 + 6 * Math.log10(oc),
      sigma: 0.08 * (1 + 4 * Math.pow(oc, -3)),
    };
  }

  function dhh(w, p) {
    const r = Math.exp(-((w - p.wp) ** 2) / (2 * p.sigma ** 2 * p.wp ** 2));
    return ((p.alpha * G * G * w ** -4) / p.wp) * Math.exp(-((p.wp / w) ** 4)) * p.gamma ** r;
  }

  /**
   * Ampiezze delle onde (m) col vento U (m/s), nell'ordine del blocco dati: ogni onda va verso l'ampiezza dello
   * spettro di quel vento quanto dice la sua risposta (1 le onde corte, 0 le lunghe e il mare lungo, che hanno
   * d_omega = 0). Come amp_at in scripts/snell_sea.py.
   */
  function ampAt(spec, U, out) {
    const W = spec.waves;
    const n = W.amp.length;
    const a = out || new Float64Array(n);
    const p = dhhParams(U, spec.fetch);
    for (let i = 0; i < n; i++) {
      let ratio = 1;
      if (W.d_omega[i] > 0) ratio = Math.sqrt(2 * dhh(W.omega[i], p) * W.d_omega[i]) / W.amp[i];
      a[i] = W.amp[i] * (1 + W.respond[i] * (ratio - 1));
    }
    return a;
  }

  // cielo registrato al tempo t del loop, fra due campioni: vento (multiplo di spec.wind) e intensità del sole
  function skyAt(spec, t) {
    const W = spec.weather;
    const n = W.wind.length;
    const u = (((t % spec.period) + spec.period) % spec.period) * W.rate;
    const i = Math.floor(u);
    const f = u - i;
    const a = i % n;
    const b = (i + 1) % n;
    return { wind: W.wind[a] + (W.wind[b] - W.wind[a]) * f, sun: W.sun[a] + (W.sun[b] - W.sun[a]) * f };
  }

  // I texel che la pagina riscrive: le ampiezze (4 per texel, dall'inizio del blocco) e il controllo.
  class Writer {
    constructor(spec) {
      this.spec = spec;
      this.amp = new Float32Array(4 * Math.ceil(spec.layout.waves / 4));
      this.ctrl = new Float32Array(4);
      this.tmp = new Float64Array(spec.layout.waves);
    }
    /** Ampiezze col vento del mare `sea` (m/s), in `this.amp`. */
    waves(sea) {
      ampAt(this.spec, sea, this.tmp);
      this.amp.set(this.tmp);
      return this.amp;
    }
    /** Texel di controllo: altezza del sole (°), profondità (m), luce, peso del cielo registrato (0). */
    control(sun, depth, light) {
      this.ctrl[0] = sun;
      this.ctrl[1] = depth;
      this.ctrl[2] = light;
      this.ctrl[3] = 0;
      return this.ctrl;
    }
  }

  const clamp = (x, lo, hi) => Math.min(Math.max(x, lo), hi);

  /**
   * Avvia il mare dal vivo su un elemento <demogen-player> (o su un Player già caricato), o su una lista di
   * elementi: ricevono tutti gli stessi dati.
   *
   * Il loop del cielo (spec.weather, spec.period secondi) è un piccolo player. In riproduzione porta vento e luce
   * lungo le nuvole registrate: il vento è spec.wind per il fattore del cielo, la luce l'intensità del sole del
   * loop. Fermo, vento e luce sono quelli scelti a mano: setWind e setLight fermano il loop (la mano prende il
   * comando), play lo fa ripartire da dove era, e vento e luce lo raggiungono in meno di un secondo. setSun e
   * setDepth non toccano il loop.
   * Ritorna { play(), pause(), seek(s), playing, time, period, setWind(m/s), setLight(x), setSun(gradi),
   * setDepth(m), wind, sea, light, sun, depth, add(target), stop() }: la pagina li legge per muovere i cursori.
   */
  function start(target, spec, opts = {}) {
    const writer = new Writer(spec);
    const period = spec.period;
    const L = spec.layout;
    let playing = opts.loop !== false;
    let loopT = 0; // tempo nel loop del cielo, s
    let wind = spec.wind; // vento scelto (o del loop) e vento a cui sono arrivate le onde corte
    let sea = spec.wind;
    let light = 1;
    let sun = spec.sun_elevation;
    let depth = spec.depth;
    let glide = 0; // s: dopo play o seek vento e luce raggiungono il loop invece di saltare
    const players = [];
    let last = 0;
    let raf = 0;
    let wavesDirty = true;
    let ctrlDirty = true;
    let uploads = 0;

    const upload = () => {
      const amp = wavesDirty ? writer.waves(sea) : null;
      const ctrl = ctrlDirty ? writer.control(sun, depth, light) : null;
      for (const p of players) {
        if (amp) p.setData(L.amp, amp);
        if (ctrl) p.setData(L.ctrl, ctrl);
      }
      wavesDirty = ctrlDirty = false;
      uploads++;
    };
    // vento e luce verso il cielo del loop all'istante loopT; durante glide ci si avvicina (τ = 0,25 s)
    const follow = (dt) => {
      const s = skyAt(spec, loopT);
      const tw = clamp(spec.wind * s.wind, spec.wind_min, spec.wind_max);
      const k = glide > 0 && dt < 1 ? 1 - Math.exp(-dt / 0.25) : 1;
      wind += (tw - wind) * k;
      light += (s.sun - light) * k;
      glide = Math.max(glide - dt, 0);
      ctrlDirty = true;
    };
    // le onde corte vanno verso il vento con il loro tempo di risposta (dt = Infinity: subito)
    const seaFollow = (dt) => {
      if (Math.abs(wind - sea) < 1e-4) return;
      sea += (wind - sea) * (1 - Math.exp(-dt / SEA_TAU));
      if (Math.abs(wind - sea) < 1e-4) sea = wind;
      wavesDirty = true;
    };
    // vento, luce e mare con i valori iniziali del loop (il fotogramma 0 è quello del poster)
    follow(1);
    seaFollow(Infinity);

    const tick = (now) => {
      raf = requestAnimationFrame(tick);
      if (!players.length) return;
      if (players.some((p) => p.isPlaying && !p.suspended)) {
        const dt = last ? Math.min((now - last) / 1000, 0.1) : 0;
        last = now;
        if (playing) loopT = (loopT + dt) % period;
        if (playing || glide > 0) follow(dt);
        seaFollow(dt);
        if (wavesDirty || ctrlDirty) upload();
      } else {
        last = 0;
        if (glide > 0) follow(1); // scena ferma: niente transizione, il valore subito
        seaFollow(Infinity);
        // in pausa il player non ridisegna: un cambio si vede con un seek sul posto (uno sospeso ridisegna da
        // solo quando torna visibile)
        if (wavesDirty || ctrlDirty) {
          upload();
          for (const p of players) if (!p.isPlaying) p.seek(p.currentTime());
        }
      }
    };
    // si scrive al primo fotogramma utile: prima di "demogen-ready" il player non ha ancora la texture dei dati.
    // Un player nuovo riceve tutto (onde e controllo), e con lui gli altri: sono pochi texel
    const attach = (p) => {
      if (!players.includes(p)) players.push(p);
      wavesDirty = ctrlDirty = true;
    };
    const add = (t) => {
      if (typeof t.setData === "function") attach(t);
      else t.addEventListener("demogen-ready", () => attach(t.player));
    };
    for (const t of Array.isArray(target) ? target : [target]) add(t);
    raf = requestAnimationFrame(tick);

    return {
      /** Fa ripartire il loop del cielo: vento e luce tornano a seguirlo. */
      play() {
        playing = true;
        glide = 1;
      },
      /** Ferma il loop: vento e luce restano dove sono finché non si muovono a mano. */
      pause() {
        playing = false;
        glide = 0;
      },
      /** Porta il loop all'istante s (secondi): vento e luce raggiungono quel momento del cielo. */
      seek(s) {
        loopT = ((s % period) + period) % period;
        glide = 1;
      },
      get playing() {
        return playing;
      },
      get time() {
        return loopT;
      },
      period,
      /** Vento a mano (m/s): ferma il loop; le onde corte lo raggiungono in circa un secondo. */
      setWind(u) {
        playing = false;
        glide = 0;
        wind = clamp(u, spec.wind_min, spec.wind_max);
      },
      /** Luce a mano (1 = sole pieno): ferma il loop. */
      setLight(x) {
        playing = false;
        glide = 0;
        light = Math.max(0, x);
        ctrlDirty = true;
      },
      /** Altezza del sole sull'orizzonte (gradi). */
      setSun(deg) {
        sun = clamp(deg, spec.sun_min, spec.sun_max);
        ctrlDirty = true;
      },
      /** Profondità della camera (m). */
      setDepth(m) {
        depth = clamp(m, spec.depth_min, spec.depth_max);
        ctrlDirty = true;
      },
      get wind() {
        return wind;
      },
      /** Vento a cui sono arrivate le onde corte (m/s). */
      get sea() {
        return sea;
      },
      get light() {
        return light;
      },
      get sun() {
        return sun;
      },
      get depth() {
        return depth;
      },
      stats() {
        return { uploads, sea, wind, players: players.length };
      },
      /** Aggiunge un player (o un elemento <demogen-player>): riceve gli stessi dati degli altri. */
      add,
      stop() {
        cancelAnimationFrame(raf);
      },
    };
  }

  const api = { start, skyAt, ampAt, dhhParams, Writer };
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.SnellLive = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
