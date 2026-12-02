// Vento dal vivo per komorebi: la stessa fisica di scripts/komorebi_sim.py (raffiche con turbolenza congelata,
// rami e rametti come aste smorzate con resistenza aerodinamica, torsione e oscillazione di ogni foglia con
// distacco di vortici), calcolata nella pagina a 240 passi al secondo con la velocità del vento scelta.
//
// A ogni fotogramma riscrive nel blocco dati della scena (Player.setData) gli stessi record che lo shader legge
// già: l'angolo di ogni ramo nel carico del modo costante (gli altri carichi a zero), la posa esatta di ogni
// foglia con le armoniche a zero, la griglia di quella posa e l'intensità del sole. Senza questa pagina la scena
// gira sul loop registrato (bundle, poster, harness, test).
//
// Il vento non è periodico: rumore a banda limitata (differenza di due passa-basso), raffiche-evento a tempi
// casuali (processo di Poisson) e ritardo di convezione dal registro delle raffiche. La simulazione parte dallo
// stato all'istante 0 del loop (spec.state0), cioè dalla posa del poster.
//
// Nuvole di passaggio: il loop del cielo (spec.weather, lo stesso della scena registrata) si riproduce come un
// piccolo player e porta vento e intensità del sole; fermo, vento e luce si scelgono a mano. La luce la scrive
// la pagina nel texel di controllo (il cielo registrato dello shader resta spento).
//
// Script classico (niente moduli: la pagina si apre anche da file://); in Node si carica con require per i test.

(function (root) {
  "use strict";

  const TAU = 2 * Math.PI;
  const SQRT_HALF_PI = Math.sqrt(Math.PI / 2);
  const HISTORY = 4096; // passi del registro delle raffiche: 17 s a 240 Hz, oltre il ritardo massimo

  // generatore riproducibile (mulberry32) e gaussiana (Box-Muller)
  function makeRandom(seed) {
    let s = seed >>> 0;
    let spare = null;
    const uni = () => {
      s = (s + 0x6d2b79f5) >>> 0;
      let t = s;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
    const gauss = () => {
      if (spare !== null) {
        const g = spare;
        spare = null;
        return g;
      }
      const u = Math.max(uni(), 1e-12);
      const m = Math.sqrt(-2 * Math.log(u));
      const a = TAU * uni();
      spare = m * Math.sin(a);
      return m * Math.cos(a);
    };
    return { uni, gauss };
  }

  // n serie di rumore a varianza 1 nella banda [fLo, fHi]: differenza di due passa-basso a un polo sullo
  // stesso rumore bianco (la varianza si calcola in forma chiusa, anche quando la banda cambia col vento)
  class Band {
    constructor(n, fLo, fHi, dt, rnd) {
      this.n = n;
      this.dt = dt;
      this.rnd = rnd;
      this.y1 = new Float64Array(n);
      this.y2 = new Float64Array(n);
      this.out = new Float64Array(n);
      this.setBand(fLo, fHi);
      // partenza dalla varianza stazionaria (circa): niente minuti di assestamento
      for (let i = 0; i < n; i++) {
        const g = rnd.gauss();
        this.y1[i] = g * Math.sqrt(this.v1);
        this.y2[i] = g * Math.sqrt(this.v2) * 0.9;
      }
    }

    setBand(fLo, fHi) {
      const a = Math.exp(-TAU * fHi * this.dt);
      const b = Math.exp(-TAU * fLo * this.dt);
      this.a = a;
      this.b = b;
      this.v1 = (1 - a) / (1 + a);
      this.v2 = (1 - b) / (1 + b);
      const cov = ((1 - a) * (1 - b)) / (1 - a * b);
      this.k = 1 / Math.sqrt(Math.max(this.v1 + this.v2 - 2 * cov, 1e-12));
    }

    step() {
      const { a, b, k, y1, y2, out, rnd } = this;
      for (let i = 0; i < this.n; i++) {
        const x = rnd.gauss();
        y1[i] = a * y1[i] + (1 - a) * x;
        y2[i] = b * y2[i] + (1 - b) * x;
        out[i] = k * (y1[i] - y2[i]);
      }
      return out;
    }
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

  const v3 = (arr, i) => [arr[i][0], arr[i][1], arr[i][2]];
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

  // a × b scritto in o (offset io) da a (offset ia) e b (offset ib), tutto in array piatti
  function crossInto(o, io, a, ia, b, ib) {
    const x = a[ia + 1] * b[ib + 2] - a[ia + 2] * b[ib + 1];
    const y = a[ia + 2] * b[ib] - a[ia] * b[ib + 2];
    const z = a[ia] * b[ib + 1] - a[ia + 1] * b[ib];
    o[io] = x;
    o[io + 1] = y;
    o[io + 2] = z;
  }

  class Sim {
    constructor(spec, seed) {
      const S = spec;
      this.S = S;
      this.dt = S.dt;
      this.Uref = S.wind; // la pressione si normalizza col vento del loop: a vento doppio, quattro volte la spinta
      this.U = S.wind;
      this.t = 0;
      const E = (this.E = S.elem.parent.length);
      const NL = (this.NL = S.leaf.elem.length);
      const rnd = (this.rnd = makeRandom(seed ?? S.seed));

      // elementi: costanti per il passo
      const el = S.elem;
      this.order = [...Array(E).keys()].sort((p, q) => el.level[p] - el.level[q] || p - q);
      this.parent = Int32Array.from(el.parent);
      const flat = (a) => Float64Array.from(a.flat());
      this.B0 = flat(el.B0);
      this.d0 = flat(el.d0);
      this.n1 = flat(el.n1);
      this.n2 = flat(el.n2);
      this.a1 = flat(el.a1);
      this.a2 = flat(el.a2);
      this.lever = new Float64Array(3 * E);
      this.cpv = new Float64Array(3 * E);
      this.half = new Float64Array(3 * E);
      this.drag = new Float64Array(E);
      this.arm = new Float64Array(E);
      this.mh = new Float64Array(E);
      this.K = new Float64Array(E);
      this.C = new Float64Array(E);
      this.I = Float64Array.from(el.inertia);
      for (let k = 0; k < E; k++) {
        const p = el.parent[k];
        const L = el.L[k];
        for (let c = 0; c < 3; c++) {
          this.lever[3 * k + c] = el.B0[k][c] - (p >= 0 ? el.B0[p][c] : 0);
          this.cpv[3 * k + c] = el.cp[k] * L * el.d0[k][c];
          this.half[3 * k + c] = 0.5 * L * el.d0[k][c];
        }
        this.drag[k] = 0.5 * S.rho * S.cd * el.area[k];
        this.arm[k] = el.cp[k] * L;
        this.mh[k] = el.mass[k] * 0.5 * L;
        this.K[k] = el.inertia[k] * el.omega[k] ** 2;
        this.C[k] = 2 * el.zeta[k] * el.inertia[k] * el.omega[k];
      }

      // foglie
      const lf = S.leaf;
      this.le = Int32Array.from(lf.elem);
      this.Y = flat(lf.Y);
      this.lt = flat(lf.t);
      this.ln = flat(lf.n);
      this.lw = new Float64Array(3 * NL); // w = n × t
      for (let i = 0; i < NL; i++) crossInto(this.lw, 3 * i, this.ln, 3 * i, this.lt, 3 * i);
      this.center = Float64Array.from(lf.center);
      this.chord = Float64Array.from(lf.chord);
      this.wa = Float64Array.from(lf.omega_a);
      this.wb = Float64Array.from(lf.omega_b);
      this.zl = Float64Array.from(lf.zeta);
      this.sign = Float64Array.from(lf.sign);
      this.psi = Float64Array.from(lf.psi);

      // stato: parte dalla posa del loop all'istante 0
      const s0 = S.state0;
      this.th = flat(s0.th);
      this.thd = flat(s0.thd);
      this.al = Float64Array.from(s0.al);
      this.ald = Float64Array.from(s0.ald);
      this.be = Float64Array.from(s0.be);
      this.bed = Float64Array.from(s0.bed);
      this.shed = new Float64Array(NL);
      // cinematica (la riga E è il genitore fermo delle radici)
      for (const name of ["uB", "vB", "aB", "r", "rd", "rdd"]) this[name] = new Float64Array(3 * (E + 1));
      this.tmp = new Float64Array(9);
      this.kinematics();

      // vento: raffiche (u, v, w) nel registro, turbolenza fine per elemento (3 componenti) e per foglia
      this.base = new Band(3, 1 / S.period, Math.max(S.wind / 24, 0.05), this.dt, rnd);
      this.elemLocal = new Band(3 * E, 0.3, 1.5, this.dt, rnd);
      this.leafLocal = new Band(NL, 0.5, 3.0, this.dt, rnd);
      this.hist = new Float64Array(3 * HISTORY);
      this.head = 0;
      this.gusts = [];
      this.nextGust = this.expGap();
      // posizione lungo il vento: il ritardo di convezione la divide per la velocità
      this.xe = new Float64Array(E);
      this.xl = new Float64Array(NL);
      for (let k = 0; k < E; k++) {
        this.xe[k] = (el.B0[k][0] + this.cpv[3 * k]) * S.dir_u[0] + (el.B0[k][1] + this.cpv[3 * k + 1]) * S.dir_u[1]
          + (el.B0[k][2] + this.cpv[3 * k + 2]) * S.dir_u[2];
      }
      for (let i = 0; i < NL; i++) {
        const e = this.le[i];
        let x = 0;
        for (let c = 0; c < 3; c++) x += (el.B0[e][c] + this.Y[3 * i + c]) * S.dir_u[c];
        this.xl[i] = x;
      }
      this.xmin = Math.min(...this.xe, ...this.xl);
      this.de = new Float64Array(E);
      this.dl = new Float64Array(NL);
      this.setWind(S.wind);
    }

    expGap() {
      return -Math.log(1 - this.rnd.uni()) / this.S.gust_rate;
    }

    /** Velocità media del vento, m/s: cambia intensità delle raffiche, turbolenza e ritardo di convezione. */
    setWind(U) {
      this.U = Math.max(0, U);
      this.base.setBand(1 / this.S.period, Math.max(this.U / 24, 0.05));
      const inv = 1 / Math.max(this.U, 0.5) / this.dt;
      for (let k = 0; k < this.E; k++) this.de[k] = (this.xe[k] - this.xmin) * inv;
      for (let i = 0; i < this.NL; i++) this.dl[i] = (this.xl[i] - this.xmin) * inv;
    }

    // raffiche (u, v, w) al ritardo d passi, interpolate sul registro
    sample(d, out) {
      const i0 = Math.floor(d);
      const f = d - i0;
      const a = ((this.head - i0) % HISTORY + HISTORY) % HISTORY;
      const b = (a - 1 + HISTORY) % HISTORY;
      const h = this.hist;
      out[0] = (1 - f) * h[3 * a] + f * h[3 * b];
      out[1] = (1 - f) * h[3 * a + 1] + f * h[3 * b + 1];
      out[2] = (1 - f) * h[3 * a + 2] + f * h[3 * b + 2];
    }

    windNow() {
      const S = this.S;
      const U = this.U;
      const sig = S.turbulence * U;
      const nb = this.base.step();
      // raffiche-evento: salita gaussiana, coda esponenziale; nuove a tempi di Poisson, 6 s in anticipo
      while (this.nextGust < this.t + 6) {
        const r = this.rnd.uni;
        this.gusts.push({ t0: this.nextGust, amp: 0.35 + 0.4 * r(), rise: 0.8 + r(), fall: 3 + 2.5 * r() });
        this.nextGust += this.expGap();
      }
      let g = 0;
      this.gusts = this.gusts.filter((q) => this.t - q.t0 < 10 * q.fall);
      for (const q of this.gusts) {
        const d = this.t - q.t0;
        g += q.amp * (d < 0 ? Math.exp(-0.5 * (d / q.rise) ** 2) : Math.exp(-d / q.fall));
      }
      // la media delle raffiche si toglie e resta +10% sul vento medio, come nel loop
      const mean = S.gust_rate * 0.55 * (1.3 * SQRT_HALF_PI + 4.25) - 0.1;
      this.head = (this.head + 1) % HISTORY;
      const h = 3 * this.head;
      this.hist[h] = sig * nb[0] + U * (g - mean);
      this.hist[h + 1] = 0.4 * sig * nb[1];
      this.hist[h + 2] = 0.6 * sig * nb[2];
    }

    kinematics() {
      // uB e r anche senza passo (posa iniziale): la cinematica linearizzata dello shader
      const { E, th, a1, a2, parent, lever, uB, r } = this;
      for (const k of this.order) {
        const p = parent[k] >= 0 ? parent[k] : E;
        crossInto(uB, 3 * k, r, 3 * p, lever, 3 * k);
        for (let c = 0; c < 3; c++) {
          uB[3 * k + c] += uB[3 * p + c];
          r[3 * k + c] = r[3 * p + c] + th[2 * k] * a1[3 * k + c] + th[2 * k + 1] * a2[3 * k + c];
        }
      }
    }

    step() {
      const S = this.S;
      const dt = this.dt;
      const U = this.U;
      const E = this.E;
      this.windNow();
      const g = [0, 0, 0];
      const du = S.dir_u, dv = S.dir_v, dw = S.dir_w;
      const { uB, vB, aB, r, rd, rdd, th, thd, a1, a2, lever, cpv, half, n1, n2, d0, parent, tmp } = this;
      const loc = this.elemLocal.step();
      for (const k of this.order) {
        const p = parent[k] >= 0 ? parent[k] : E;
        const k3 = 3 * k;
        const p3 = 3 * p;
        crossInto(uB, k3, r, p3, lever, k3);
        crossInto(vB, k3, rd, p3, lever, k3);
        crossInto(aB, k3, rdd, p3, lever, k3);
        for (let c = 0; c < 3; c++) {
          uB[k3 + c] += uB[p3 + c];
          vB[k3 + c] += vB[p3 + c];
          aB[k3 + c] += aB[p3 + c];
        }
        this.sample(this.de[k], g);
        const Ue = Math.max(U + g[0], 0.15 * U);
        // vento relativo al centro di pressione, la sua parte perpendicolare all'asta, resistenza quadratica
        for (let c = 0; c < 3; c++) tmp[c] = rd[p3 + c] + thd[2 * k] * a1[k3 + c] + thd[2 * k + 1] * a2[k3 + c];
        crossInto(tmp, 3, tmp, 0, cpv, k3);
        for (let c = 0; c < 3; c++) {
          tmp[6 + c] = Ue * du[c] + g[1] * dv[c] + g[2] * dw[c] + loc[k3 + c] * 0.12 * U - (vB[k3 + c] + tmp[3 + c]);
        }
        const along = tmp[6] * d0[k3] + tmp[7] * d0[k3 + 1] + tmp[8] * d0[k3 + 2];
        for (let c = 0; c < 3; c++) tmp[6 + c] -= along * d0[k3 + c];
        const f = this.drag[k] * Math.hypot(tmp[6], tmp[7], tmp[8]);
        // accelerazione del telaio (base + rotazione del genitore a metà asta): coppia d'inerzia
        crossInto(tmp, 0, rdd, p3, half, k3);
        for (let c = 0; c < 3; c++) tmp[c] += aB[k3 + c];
        let Q1 = 0, Q2 = 0, F1 = 0, F2 = 0;
        for (let c = 0; c < 3; c++) {
          F1 += tmp[6 + c] * n1[k3 + c];
          F2 += tmp[6 + c] * n2[k3 + c];
          Q1 += tmp[c] * n1[k3 + c];
          Q2 += tmp[c] * n2[k3 + c];
        }
        // oltre stiff[0] rad il ramo si irrigidisce (come nello script): angoli credibili anche col vento forte
        const over = Math.max(Math.hypot(th[2 * k], th[2 * k + 1]) - S.stiff[0], 0) / S.stiff[1];
        const I = this.I[k], K = this.K[k] * (1 + over * over), C = this.C[k];
        const dd1 = (this.arm[k] * f * F1 - this.mh[k] * Q1 - K * th[2 * k] - C * thd[2 * k]) / I;
        const dd2 = (this.arm[k] * f * F2 - this.mh[k] * Q2 - K * th[2 * k + 1] - C * thd[2 * k + 1]) / I;
        thd[2 * k] += dd1 * dt;
        thd[2 * k + 1] += dd2 * dt;
        th[2 * k] += thd[2 * k] * dt;
        th[2 * k + 1] += thd[2 * k + 1] * dt;
        for (let c = 0; c < 3; c++) {
          r[k3 + c] = r[p3 + c] + th[2 * k] * a1[k3 + c] + th[2 * k + 1] * a2[k3 + c];
          rd[k3 + c] = rd[p3 + c] + thd[2 * k] * a1[k3 + c] + thd[2 * k + 1] * a2[k3 + c];
          rdd[k3 + c] = rdd[p3 + c] + dd1 * a1[k3 + c] + dd2 * a2[k3 + c];
        }
      }

      // foglie: vento relativo all'attacco, pressione normalizzata q = |v|² / Uref²
      const ll = this.leafLocal.step();
      const { le, Y, lw, al, ald, be, bed, wa, wb, zl, shed } = this;
      const Uref2 = this.Uref * this.Uref;
      for (let i = 0; i < this.NL; i++) {
        const e3 = 3 * le[i];
        const i3 = 3 * i;
        crossInto(tmp, 0, rd, e3, Y, i3);
        crossInto(tmp, 3, rdd, e3, Y, i3);
        this.sample(this.dl[i], g);
        const uu = U + g[0] + ll[i] * 0.1 * U;
        const Ul = Math.max(uu, 0.15 * U);
        let q = 0, vw = 0, aw = 0;
        for (let c = 0; c < 3; c++) {
          const v = Ul * du[c] + g[1] * dv[c] + g[2] * dw[c] - (vB[e3 + c] + tmp[c]);
          q += v * v;
          vw += v * lw[i3 + c];
          aw += (aB[e3 + c] + tmp[3 + c]) * lw[i3 + c];
        }
        q /= Uref2;
        const fs = (0.15 * Math.sqrt(uu * uu + g[1] * g[1] + g[2] * g[2])) / this.chord[i];
        shed[i] = (shed[i] + TAU * fs * dt) % TAU;
        const a = al[i], b = be[i], A = wa[i], B = wb[i];
        const aS = 0.16 * q * this.sign[i]; // la pressione torce la lamina
        const bS = (0.1 * vw * Math.sqrt(q)) / this.Uref; // e la spinge di lato
        const aldd = -A * A * (a - aS) - 2 * zl[i] * A * ald[i] + A * A * 0.055 * q * Math.sin(shed[i])
          - 1.5 * A * A * a * a * a;
        const bedd = -B * B * (b - bS) - 2 * zl[i] * B * bed[i] + B * B * 0.04 * q * Math.sin(2 * shed[i] + this.psi[i])
          - aw / this.center[i] - 1.5 * B * B * b * b * b;
        ald[i] += aldd * dt;
        al[i] += ald[i] * dt;
        bed[i] += bedd * dt;
        be[i] += bed[i] * dt;
      }
      this.t += dt;
    }
  }

  // Scrive la posa corrente nei record della scena: mirror copre i texel da layout.elem a layout.ctrl compreso.
  class Writer {
    constructor(spec) {
      const S = spec;
      const L = (this.L = S.layout);
      this.S = S;
      this.base = L.elem;
      this.mirror = new Float32Array(4 * (L.ctrl - L.elem + 1));
      const m = this.mirror;
      const el = S.elem;
      const E = el.parent.length;
      const NL = S.leaf.elem.length;
      // parti fisse dei record: elementi t0 (B0, mezzo spessore), t1 (L·d0, genitore), t2 (a2, -)
      for (let k = 0; k < E; k++) {
        const o = 4 * (L.elem + k * L.elem_tex - this.base);
        m.set([...el.B0[k], el.half_thick[k]], o);
        m.set([el.L[k] * el.d0[k][0], el.L[k] * el.d0[k][1], el.L[k] * el.d0[k][2], el.parent[k]], o + 4);
        m.set([...el.a2[k], 0], o + 8);
      }
      // foglie: t6 (mezza larghezza, risposte al carico statico a zero); t3, t4, t5 a zero (niente armoniche)
      for (let i = 0; i < NL; i++) m[4 * (L.leaf + i * L.leaf_tex + 6 - this.base)] = S.leaf.half_wid[i];
      this.light = 1; // intensità del sole; il secondo canale del controllo resta 0: il cielo registrato no
      // griglia: per cella le coppie (elemento, foglie) e le foglie, in ordine di rango
      this.byRank = [...Array(E).keys()].sort((p, q) => el.rank[p] - el.rank[q]);
      this.leavesOf = Array.from({ length: E }, () => []);
      S.leaf.elem.forEach((e, i) => this.leavesOf[e].push(i));
      const nc = S.grid.nx * S.grid.ny;
      this.pairs = Array.from({ length: nc }, () => []);
      this.cellLeaves = Array.from({ length: nc }, () => []);
      const Mi = S.sun.Minv;
      this.ext = [Math.hypot(Mi[0][0], Mi[0][1]), Math.hypot(Mi[1][0], Mi[1][1])];
      this.overflow = 0;
      this.C = new Float64Array(3 * NL);
    }

    // centro sul muro e semiassi del riquadro di un punto 3D allargato di rad (nel fascio)
    box(x, y, z, rad, out) {
      const P = this.S.sun.P;
      const Mi = this.S.sun.Minv;
      const bx = P[0][0] * x + P[0][1] * y + P[0][2] * z;
      const by = P[1][0] * x + P[1][1] * y + P[1][2] * z;
      out[0] = Mi[0][0] * bx + Mi[0][1] * by;
      out[1] = Mi[1][0] * bx + Mi[1][1] * by;
      out[2] = rad * this.ext[0];
      out[3] = rad * this.ext[1];
    }

    // segna l'elemento k (e la foglia i, se >= 0) nelle celle del rettangolo [x0, x1] × [y0, y1] sul muro
    mark(x0, x1, y0, y1, k, i) {
      const G = this.S.grid;
      const c0 = Math.max(Math.floor((x0 - G.x0) / G.cell), 0);
      const c1 = Math.min(Math.floor((x1 - G.x0) / G.cell), G.nx - 1);
      const r0 = Math.max(Math.floor((y0 - G.y0) / G.cell), 0);
      const r1 = Math.min(Math.floor((y1 - G.y0) / G.cell), G.ny - 1);
      for (let j = r0; j <= r1; j++) {
        for (let c = c0; c <= c1; c++) {
          const pr = this.pairs[j * G.nx + c];
          if (pr.length === 0 || pr[pr.length - 2] !== k) pr.push(k, 0);
          if (i >= 0) {
            pr[pr.length - 1]++;
            this.cellLeaves[j * G.nx + c].push(i);
          }
        }
      }
    }

    write(sim) {
      const S = this.S;
      const L = this.L;
      const m = this.mirror;
      const P = S.sun.P;
      const th = sim.th;
      const lf = S.leaf;
      // elementi: l'angolo nel carico del modo costante (vale 1 in ogni fotogramma chiave)
      const cm = L.const_mode;
      for (let k = 0; k < sim.E; k++) {
        const o = 4 * (L.elem + k * L.elem_tex - this.base);
        for (let j = 0; j < 2; j++) m[o + 4 * (3 + j * L.mq + (cm >> 2)) + (cm & 3)] = th[2 * k + j];
      }
      // foglie: riferimento ruotato da oscillazione e torsione, come _rotate_frame dello script
      const { lt, ln, lw, al, be, le, Y, center } = sim;
      const C = this.C;
      for (let i = 0; i < sim.NL; i++) {
        const i3 = 3 * i;
        const ca = Math.cos(al[i]), sa = Math.sin(al[i]), cb = Math.cos(be[i]), sb = Math.sin(be[i]);
        const t = [0, 0, 0], w = [0, 0, 0], n = [0, 0, 0];
        for (let c = 0; c < 3; c++) {
          t[c] = cb * lt[i3 + c] + sb * lw[i3 + c];
          const w1 = -sb * lt[i3 + c] + cb * lw[i3 + c];
          w[c] = ca * w1 + sa * ln[i3 + c];
          n[c] = -sa * w1 + ca * ln[i3 + c];
          C[i3 + c] = Y[i3 + c] + center[i] * t[c];
        }
        const o = 4 * (L.leaf + i * L.leaf_tex - this.base);
        m[o] = C[i3];
        m[o + 1] = C[i3 + 1];
        m[o + 2] = C[i3 + 2];
        m[o + 3] = lf.half_len[i] + 0.001; // portata: la posa è esatta, niente oscillazione da coprire
        m[o + 4] = dot(P[0], t);
        m[o + 5] = dot(P[1], t);
        m[o + 6] = dot(P[0], w);
        m[o + 7] = dot(P[1], w);
        m[o + 8] = dot(P[0], n);
        m[o + 9] = dot(P[1], n);
        m[o + 10] = center[i];
        m[o + 11] = lf.half_len[i];
      }
      this.grid(sim);
      m[4 * (L.ctrl - this.base)] = this.light;
      return m;
    }

    // griglia della posa: lo stesso test dello shader (centro della lamina + portata + penombra), poi gli elenchi
    // nel formato di grid_lists dello script
    grid(sim) {
      const S = this.S;
      const L = this.L;
      const m = this.mirror;
      const el = S.elem;
      const lf = S.leaf;
      const blur = S.sun.blur;
      const { uB, r, B0 } = sim;
      const C = this.C;
      for (const a of this.pairs) a.length = 0;
      for (const a of this.cellLeaves) a.length = 0;
      const b = [0, 0, 0, 0];
      const q = [0, 0, 0, 0];
      const x = [0, 0, 0];
      for (const k of this.byRank) {
        const k3 = 3 * k;
        // legno: riquadri dei tratti fra punti vicini lungo il ramo, allargati di spessore e penombra
        const tip = [el.L[k] * el.d0[k][0], el.L[k] * el.d0[k][1], el.L[k] * el.d0[k][2]];
        const R = el.half_thick[k] + blur * (B0[k3 + 2] + 0.5 * tip[2]) + 0.004;
        const steps = Math.max(Math.floor(el.L[k] / 0.03), 2);
        for (let s = 0; s < steps; s++) {
          const f = s / (steps - 1);
          for (let c = 0; c < 3; c++) x[c] = f * tip[c];
          const rx = r[k3 + 1] * x[2] - r[k3 + 2] * x[1];
          const ry = r[k3 + 2] * x[0] - r[k3] * x[2];
          const rz = r[k3] * x[1] - r[k3 + 1] * x[0];
          this.box(B0[k3] + x[0] + uB[k3] + rx, B0[k3 + 1] + x[1] + uB[k3 + 1] + ry,
            B0[k3 + 2] + x[2] + uB[k3 + 2] + rz, R, b);
          if (s > 0) {
            this.mark(Math.min(b[0], q[0]) - b[2], Math.max(b[0], q[0]) + b[2],
              Math.min(b[1], q[1]) - b[3], Math.max(b[1], q[1]) + b[3], k, -1);
          }
          q[0] = b[0];
          q[1] = b[1];
        }
        // foglie dell'elemento, in ordine di indice
        for (const i of this.leavesOf[k]) {
          const i3 = 3 * i;
          const cx = C[i3], cy = C[i3 + 1], cz = C[i3 + 2];
          const rx = r[k3 + 1] * cz - r[k3 + 2] * cy;
          const ry = r[k3 + 2] * cx - r[k3] * cz;
          const rz = r[k3] * cy - r[k3 + 1] * cx;
          const rad = lf.half_len[i] + 0.001 + blur * (B0[k3 + 2] + cz) + 0.004;
          this.box(B0[k3] + cx + uB[k3] + rx, B0[k3 + 1] + cy + uB[k3 + 1] + ry, B0[k3 + 2] + cz + uB[k3 + 2] + rz,
            rad, b);
          this.mark(b[0] - b[2], b[0] + b[2], b[1] - b[3], b[1] + b[3], k, i);
        }
      }
      // impaccamento: per cella (texel elenco elementi, quanti, texel elenco foglie, quante); coppie (elemento,
      // foglie) due per texel; foglie a gruppi di 4 per elemento, completati con la prima
      let ne = 0; // float scritti nell'elenco elementi
      let nl = 0; // float scritti nell'elenco foglie
      const oe = 4 * (L.elist - this.base);
      const ol = 4 * (L.llist - this.base);
      const oc = 4 * (L.cells - this.base);
      const capE = 4 * L.elist_cap;
      const capL = 4 * L.llist_cap;
      for (let c = 0; c < this.pairs.length; c++) {
        const pr = this.pairs[c];
        const lv = this.cellLeaves[c];
        let nPairs = Math.min(pr.length / 2, L.max_elems);
        let need = 2 * nPairs + (-2 * nPairs & 3);
        let needL = 0;
        for (let p = 0; p < nPairs; p++) needL += Math.ceil(Math.min(pr[2 * p + 1], L.max_leaves) / 4) * 4;
        if (ne + need > capE || nl + needL > capL) {
          this.overflow++;
          nPairs = 0;
          need = 0;
        }
        if (pr.length / 2 > L.max_elems) this.overflow++;
        m[oc + 4 * c] = ne / 4;
        m[oc + 4 * c + 1] = nPairs;
        m[oc + 4 * c + 2] = nl / 4;
        let nLeaves = 0;
        let li = 0;
        for (let p = 0; p < nPairs; p++) {
          const cnt = pr[2 * p + 1];
          const keep = Math.min(cnt, L.max_leaves);
          m[oe + ne++] = pr[2 * p];
          m[oe + ne++] = keep;
          for (let j = 0; j < keep; j++) m[ol + nl++] = lv[li + j];
          for (let j = keep; j % 4; j++) m[ol + nl++] = lv[li];
          li += cnt;
          nLeaves += keep;
        }
        while (ne & 3) m[oe + ne++] = 0;
        m[oc + 4 * c + 3] = nLeaves;
      }
      this.used = { elist: ne / 4, llist: nl / 4 };
    }
  }

  /**
   * Avvia il vento dal vivo su un elemento <demogen-player> (o su un Player già caricato).
   *
   * Il loop del cielo (spec.weather, spec.period secondi) è un piccolo player. In riproduzione porta vento e luce
   * lungo le nuvole registrate: il vento è spec.wind per il fattore del cielo, la luce l'intensità del sole del
   * loop. Fermo, vento e luce sono quelli scelti a mano: setWind e setLight fermano il loop (la mano prende il
   * comando), play lo fa ripartire da dove era, e vento e luce lo raggiungono in meno di un secondo.
   * Ritorna { play(), pause(), seek(s), playing, time, period, setWind(m/s), setLight(x), wind, light, stats(),
   * stop() }: la pagina legge wind, light e time per muovere i cursori.
   */
  function start(target, spec, opts = {}) {
    const sim = new Sim(spec, opts.seed);
    const writer = new Writer(spec);
    const period = spec.period;
    let playing = opts.loop !== false;
    let loopT = 0; // tempo nel loop del cielo, s
    let wind = sim.U; // vento e luce che vede la scena (e che mostrano i cursori)
    let light = 1;
    let glide = 0; // s: dopo play o seek vento e luce raggiungono il loop invece di saltare
    let player = null;
    let last = 0;
    let acc = 0;
    let raf = 0;
    let dirty = true;
    let frames = 0;
    let stepMs = 0;

    const upload = () => {
      player.setData(writer.base, writer.write(sim));
      dirty = false;
    };
    const apply = () => {
      if (Math.abs(wind - sim.U) > 1e-4) sim.setWind(wind);
      writer.light = light;
      dirty = true;
    };
    // vento e luce verso il cielo del loop all'istante loopT; durante glide ci si avvicina (τ = 0,25 s)
    const follow = (dt) => {
      const s = skyAt(spec, loopT);
      const tw = Math.min(spec.wind * s.wind, spec.wind_max);
      const k = glide > 0 && dt < 1 ? 1 - Math.exp(-dt / 0.25) : 1;
      wind += (tw - wind) * k;
      light += (s.sun - light) * k;
      glide = Math.max(glide - dt, 0);
      apply();
    };
    // wind con i valori iniziali del loop (il fotogramma 0 è quello del poster)
    follow(1);

    const tick = (now) => {
      raf = requestAnimationFrame(tick);
      if (!player) return;
      if (player.isPlaying && !player.suspended) {
        // il tempo del vento segue l'orologio della pagina; dopo una pausa riparte da dove era
        const dt = last ? Math.min((now - last) / 1000, 0.1) : 0;
        last = now;
        acc += dt;
        if (playing) loopT = (loopT + dt) % period;
        if (playing || glide > 0) follow(dt);
        const t0 = performance.now();
        while (acc >= sim.dt) {
          sim.step();
          acc -= sim.dt;
          dirty = true;
        }
        stepMs = performance.now() - t0;
        if (dirty) {
          upload();
          frames++;
        }
      } else {
        last = 0;
        if (glide > 0) follow(1); // scena ferma: niente transizione, il valore subito
        // in pausa il player non ridisegna: un cambio di luce (o di vento) si vede con un seek sul posto
        if (dirty) {
          upload();
          if (!player.isPlaying) player.seek(player.currentTime());
        }
      }
    };
    // si scrive al primo fotogramma utile: prima di "demogen-ready" il player non ha ancora la texture dei dati
    const attach = (p) => {
      player = p;
      dirty = true;
    };
    if (typeof target.setData === "function") attach(target);
    else target.addEventListener("demogen-ready", () => attach(target.player));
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
      /** Vento a mano (m/s): ferma il loop. */
      setWind(u) {
        playing = false;
        glide = 0;
        wind = Math.min(Math.max(u, 0), spec.wind_max);
        apply();
      },
      /** Luce a mano (1 = sole pieno): ferma il loop. */
      setLight(x) {
        playing = false;
        glide = 0;
        light = Math.max(0, x);
        apply();
      },
      get wind() {
        return wind;
      },
      get light() {
        return light;
      },
      stats() {
        return { t: sim.t, frames, stepMs, overflow: writer.overflow, used: writer.used };
      },
      stop() {
        cancelAnimationFrame(raf);
      },
    };
  }

  const api = { start, skyAt, Sim, Writer };
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.KomorebiLive = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
