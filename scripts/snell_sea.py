"""Mare e cielo per la scena snell window (`examples/snell.timeline.json`): sott'acqua, sguardo verso la superficie.

Lo shader della scena disegna la luce; le onde che la piegano le sceglie questo script, da uno spettro di mare
vero. Modello (unità SI, y in alto, superficie media in y = 0):

- **Onde d'acqua profonda** (teoria lineare di Airy): la superficie è una somma di onde
  h = Σ aᵢ sin(k⃗ᵢ·x - ωᵢ t + φᵢ), con la relazione di dispersione ω² = g k. Ogni frequenza è un multiplo intero
  di 2π / T (T = durata del loop): dopo T ogni onda ha fatto un numero intero di oscillazioni, quindi il loop si
  chiude esatto senza giunture.
- **Rallentatore**: le onde scorrono a `time_scale` (≈ 1/3) della velocità vera. La forma resta quella fisica
  (k = ω² / g con la ω vera); è la frequenza al rallentatore, s ω, a essere un multiplo intero di 2π / T. A
  velocità vera le lame tremavano su quasi tutto lo schermo fra 1 e 3 Hz, e davano nausea.
- **Mare di vento**: spettro di Donelan, Hamilton e Hui (1985) per un mare limitato dal fetch (vento di qualche
  m/s su un paio di km, un mare di costa): picco a ω_p = Ω_c g / U con Ω_c = U / c_p = 11,6 (g F / U²)^-0,23,
  coda in ω⁻⁴. Distribuzione direzionale cos^2s(θ/2) di Mitsuyasu: stretta al picco, quasi isotropa per le onde
  corte. Lo spettro si divide in bande di frequenza a passo logaritmico; ogni banda è un'onda con l'energia
  della banda (a = √(2 S Δω)), direzione estratta dalla distribuzione e fase casuale (seed).
- **Onda lunga**: due componenti di mare lungo (swell) da lontano, che fanno respirare la finestra di Snell.
- **Caustiche**: le onde fanno da lenti. Un'onda di curvatura k²a concentra la luce a una profondità focale
  f = 1 / (β k² a), con β = 1 - 1/n (deviazione del raggio rifratto per unità di pendenza). Lo shader calcola
  le lame di luce dall'hessiana delle `caustic` onde più curve fra quelle lunghe `lens_band` (le prime nel
  blocco dati): onde di un metro o due, quindi poche lame larghe e lente. Il loro fuoco vero cade oltre i 10 m;
  lo shader ne moltiplica la curvatura per SW_LENS (scelta di resa) e le lame si formano a qualche metro.
- **Cielo**: nuvole di passaggio come in komorebi (`make_weather` di `scripts/komorebi_sim.py`): ogni ~5 s il
  sole pieno, un velo o una nuvola ne cambiano l'intensità, e il vento le segue. Il vento cambia solo le onde
  corte (sotto il metro rispondono in pochi secondi, le lunghe no): ampiezza = base + pendenza × (vento - 1),
  pendenza stimata sullo spettro.

Bake nel blocco dati della timeline (`examples/snell.data.bin`, texel RGBA f32; layout in
`examples/snell_layout.glsl`): le ampiezze delle onde, 4 per texel (la pagina dal vivo le riscrive col vento), il
cielo a fotogrammi chiave (sole, vento) e il texel di controllo (altezza del sole, profondità della camera, luce,
peso del cielo registrato: la pagina dal vivo lo mette a 0 e scrive lei vento e luce). Il resto delle onde
(direzione e numero d'onda, frequenza, fase, lunghezza, risposta al vento) non cambia mai e va in costanti GLSL
nel layout (`SW_K`, `SW_W`). I dati per la pagina (`examples/snell.live.json`) portano spettro, ampiezze e cielo:
`examples/web/snell-live.js` ricalcola le ampiezze con la stessa formula (`amp_at`).

    uv run python scripts/snell_sea.py [--seed 7] [--wind 5] [--fetch 2000] [--no-clouds] [--out examples]
"""

from __future__ import annotations

import argparse
import base64
import gzip
import importlib.util
import json
import math
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from demogen.bundle.data import encode_texels, write_data_bin

ROOT = Path(__file__).resolve().parents[1]
G = 9.81  # m/s²
N_WATER = 1.333  # indice di rifrazione dell'acqua di mare (luce visibile)
BETA = 1.0 - 1.0 / N_WATER  # deviazione del raggio rifratto per unità di pendenza (incidenza quasi normale)


@dataclass
class SeaConfig:
    seed: int = 7
    period: float = 30.0  # s, = durata della timeline
    wind: float = 5.0  # m/s a 10 m, vento medio del loop (brezza tesa)
    fetch: float = 2000.0  # m: il vento soffia sull'acqua da un paio di km (mare di costa)
    wind_heading: float = 20.0  # gradi: da dove arrivano le onde, rispetto alla direzione di vista
    waves: int = 26  # onde del mare di vento (bande di frequenza)
    # il mare al rallentatore: le onde scorrono a questa frazione della velocità vera (forma e lunghezze restano
    # quelle fisiche). A velocità vera le lenti delle lame oscillano 1,5-2,5 volte al secondo e tutto il campo
    # visivo tremola fra 1 e 3 Hz: dà fastidio, anche nausea
    time_scale: float = 0.35
    caustic: int = 8  # le lenti delle lame di luce: le più curve con la lunghezza d'onda in lens_band
    lens_band: tuple[float, float] = (0.7, 3.5)  # m: onde lunghe, quindi poche lame larghe e lente
    lambda_min: float = 0.12  # m: l'onda più corta (sotto i ~2 cm conta la tensione superficiale)
    peak_low: float = 0.6  # la banda più bassa parte da questa frazione della frequenza di picco
    swell_hs: float = 0.45  # m, altezza significativa del mare lungo
    swell_periods: tuple[float, float] = (7.5, 6.0)  # s (multipli interi della frequenza del loop)
    swell_heading: float = -35.0  # gradi
    short_wave: tuple[float, float] = (1.0, 3.0)  # m: sotto il primo le onde seguono il vento, sopra il secondo no
    # cielo: stessi campi di SimConfig di komorebi (make_weather), fotogrammi chiave a 10 Hz
    clouds: bool = True
    key_rate: float = 10.0
    weather_every: float = 5.0
    sun_veil: tuple[float, float] = (0.62, 0.78)
    sun_cloud: tuple[float, float] = (0.32, 0.45)
    wind_clear: tuple[float, float] = (0.45, 0.8)
    wind_veil: tuple[float, float] = (0.9, 1.2)
    wind_cloud: tuple[float, float] = (1.3, 1.65)
    # scena (texel di controllo; la pagina li cambia dal vivo)
    sun_elevation: float = 62.0  # gradi sopra l'orizzonte
    depth: float = 5.0  # m, profondità della camera
    # pagina dal vivo: limiti dei cursori (vento in m/s, altezza del sole in gradi, profondità in m)
    live_wind: tuple[float, float] = (1.0, 10.0)
    live_sun: tuple[float, float] = (20.0, 85.0)
    live_depth: tuple[float, float] = (2.0, 20.0)

    @property
    def dt(self) -> float:  # passo dei fotogrammi chiave (make_weather lo usa come passo del tempo)
        return 1.0 / self.key_rate


# ----------------------------------------------------------------------------------------- spettro
def dhh_params(U: float, fetch: float) -> dict:
    """Parametri dello spettro di Donelan-Hamilton-Hui per vento U (m/s) e fetch (m)."""
    oc = float(np.clip(11.6 * (G * fetch / U**2) ** -0.23, 0.83, 5.0))  # inverso dell'età dell'onda U / c_p
    wp = oc * G / U
    return dict(oc=oc, wp=wp, alpha=0.006 * oc**0.55,
                gamma=1.7 if oc < 1.0 else 1.7 + 6.0 * math.log10(oc), sigma=0.08 * (1.0 + 4.0 * oc**-3))


def dhh(omega: np.ndarray, U: float, fetch: float) -> np.ndarray:
    """Densità spettrale S(ω) in m²·s (Donelan, Hamilton e Hui 1985): coda in ω⁻⁴, picco accentuato."""
    p = dhh_params(U, fetch)
    w = np.asarray(omega, dtype=float)
    r = np.exp(-((w - p["wp"]) ** 2) / (2.0 * p["sigma"] ** 2 * p["wp"] ** 2))
    return p["alpha"] * G**2 * w**-4 / p["wp"] * np.exp(-((p["wp"] / w) ** 4)) * p["gamma"] ** r


def spreading_s(omega: float, wp: float, oc: float) -> float:
    """Esponente s della distribuzione direzionale cos^2s(θ/2) (Mitsuyasu): massimo al picco."""
    sp = 11.5 * oc**-2.5
    return sp * (omega / wp) ** 5 if omega < wp else sp * (omega / wp) ** -2.5


def sample_direction(rng: np.random.Generator, s: float) -> float:
    """Angolo (rad, rispetto alla direzione media) estratto da cos^2s(θ/2) con la CDF inversa."""
    th = np.linspace(-math.pi, math.pi, 2001)
    pdf = np.cos(th / 2.0) ** (2.0 * max(s, 0.0)) + 1e-12
    cdf = np.cumsum(pdf)
    cdf /= cdf[-1]
    return float(np.interp(rng.uniform(), cdf, th))


@dataclass
class Waves:
    m: np.ndarray  # (N,) frequenze intere nel loop: l'onda scorre con 2π m / T, al rallentatore
    omega: np.ndarray  # pulsazione fisica (2π m / T / time_scale): spettro e numero d'onda
    k: np.ndarray  # numero d'onda, ω² / g
    heading: np.ndarray  # rad, direzione di propagazione
    phase: np.ndarray
    amp: np.ndarray  # m, al vento medio del loop
    slope: np.ndarray  # m per unità di (vento / medio - 1): risposta delle onde corte al vento
    d_omega: np.ndarray  # larghezza della banda (per ricalcolare l'ampiezza dal vivo)
    respond: np.ndarray  # 0..1: quanto l'onda segue il vento del momento
    swell: np.ndarray  # bool
    focal: np.ndarray  # m: profondità focale 1 / (β k² a)
    caustic: int  # le prime `caustic` onde fanno le caustiche


def omega_of(m: np.ndarray | float, period: float) -> np.ndarray:
    return 2.0 * math.pi * np.asarray(m, dtype=float) / period


def unique_round(x: np.ndarray, start: int = 1) -> np.ndarray:
    """Interi vicini ai valori (crescenti) e tutti diversi: se due cadono sullo stesso, il secondo sale di uno."""
    out: list[int] = []
    for v in x:
        out.append(max(int(round(float(v))), out[-1] + 1 if out else start))
    return np.array(out)


def respond_of(lam: np.ndarray, short: tuple[float, float]) -> np.ndarray:
    """1 sotto short[0] m, 0 sopra short[1], in mezzo lineare in log λ."""
    x = (np.log(lam) - math.log(short[0])) / (math.log(short[1]) - math.log(short[0]))
    return np.clip(1.0 - x, 0.0, 1.0)


def wind_amp(omega: np.ndarray, d_omega: np.ndarray, U: float, fetch: float) -> np.ndarray:
    return np.sqrt(2.0 * dhh(omega, U, fetch) * d_omega)


def amp_at(omega: np.ndarray, d_omega: np.ndarray, amp: np.ndarray, respond: np.ndarray, U: float,
           fetch: float) -> np.ndarray:
    """Ampiezze col vento U (m/s): ogni onda va verso l'ampiezza dello spettro di quel vento quanto dice la sua
    risposta (1 le onde corte, 0 le lunghe e il mare lungo, che hanno d_omega = 0). La pagina dal vivo usa la
    stessa formula (ampAt in examples/web/snell-live.js)."""
    ratio = np.ones_like(amp)
    sea = d_omega > 0
    ratio[sea] = wind_amp(omega[sea], d_omega[sea], U, fetch) / amp[sea]
    return amp * (1.0 + respond * (ratio - 1.0))


def make_waves(cfg: SeaConfig, rng: np.random.Generator, wind_samples: np.ndarray) -> Waves:
    """Onde del mare di vento (bande a passo logaritmico) più il mare lungo, ordinate: prima le `caustic` lenti,
    poi le altre per energia. Al rallentatore (time_scale s) un'onda di pulsazione fisica ω scorre con s ω: è
    questa a essere un multiplo intero di 2π / T (il loop si chiude), la fisica (k = ω² / g, spettro) usa ω."""
    T, sc = cfg.period, cfg.time_scale
    par = dhh_params(cfg.wind, cfg.fetch)
    m_peak = par["wp"] * T / (2.0 * math.pi)
    m_hi = math.sqrt(2.0 * math.pi * G / cfg.lambda_min) * T / (2.0 * math.pi)
    m_lo = max(2.0 / sc, cfg.peak_low * m_peak)
    edges = np.geomspace(m_lo, m_hi, cfg.waves + 1)  # in frequenza fisica
    m = unique_round(sc * np.sqrt(edges[:-1] * edges[1:]), start=4)
    omega = omega_of(m, T) / sc
    # ogni onda porta l'energia della banda attorno alla sua frequenza vera (punti medi in log fra onde vicine):
    # gli interi spostano un poco le frequenze basse, le bande li seguono
    mid = np.sqrt(omega[:-1] * omega[1:])
    band = np.concatenate([[omega[0] ** 2 / mid[0]], mid, [omega[-1] ** 2 / mid[-1]]])
    d_omega = np.diff(band)
    heading = np.array([math.radians(cfg.wind_heading) + sample_direction(rng, spreading_s(w, par["wp"], par["oc"]))
                        for w in omega])
    phase = rng.uniform(0.0, 2.0 * math.pi, len(m))
    amp = wind_amp(omega, d_omega, cfg.wind, cfg.fetch)
    k = omega**2 / G
    respond = respond_of(2.0 * math.pi / k, cfg.short_wave)
    # risposta al vento del cielo: ampiezza col vento U·w per le onde corte, retta stimata sui valori del loop
    w = np.asarray(wind_samples, dtype=float)
    a_w = np.stack([amp_at(omega, d_omega, amp, respond, cfg.wind * x, cfg.fetch) for x in w])  # (keys, N)
    dw = w - 1.0
    slope = (dw[:, None] * (a_w - amp[None, :])).sum(0) / max(float((dw**2).sum()), 1e-12)

    # mare lungo: Hs = 2√2 · ampiezza totale, energia 60/40 fra le due componenti
    sm = unique_round(np.sort(T * sc / np.asarray(cfg.swell_periods)))[::-1]
    if set(sm.tolist()) & set(m.tolist()):
        raise ValueError("the swell shares a frequency with the wind sea: change swell_periods")
    s_omega = omega_of(sm, T) / sc
    a_tot = cfg.swell_hs / (2.0 * math.sqrt(2.0))
    s_amp = a_tot * np.sqrt(np.array([0.6, 0.4]))
    s_head = math.radians(cfg.swell_heading) + np.radians([-4.0, 5.0])
    s_phase = rng.uniform(0.0, 2.0 * math.pi, 2)

    all_m = np.concatenate([m, sm])
    all_omega = np.concatenate([omega, s_omega])
    all_k = all_omega**2 / G
    all_amp = np.concatenate([amp, s_amp])
    curv = all_k**2 * all_amp
    focal = 1.0 / (BETA * curv)
    swell = np.concatenate([np.zeros(len(m), bool), np.ones(2, bool)])
    lo, hi = cfg.lens_band
    lam = 2.0 * math.pi / all_k
    order_c = [int(i) for i in np.argsort(-curv) if not swell[i] and lo <= lam[i] <= hi][: cfg.caustic]
    if len(order_c) < cfg.caustic:
        raise ValueError(f"only {len(order_c)} waves between {lo} and {hi} m long: widen lens_band or add waves")
    rest = [int(i) for i in np.argsort(-(all_amp**2)) if i not in order_c]
    order = np.array(order_c + rest)
    return Waves(
        m=all_m[order], omega=all_omega[order], k=all_k[order],
        heading=np.concatenate([heading, s_head])[order], phase=np.concatenate([phase, s_phase])[order],
        amp=all_amp[order], slope=np.concatenate([slope, np.zeros(2)])[order],
        d_omega=np.concatenate([d_omega, np.zeros(2)])[order],
        respond=np.concatenate([respond, np.zeros(2)])[order], swell=swell[order],
        focal=focal[order], caustic=cfg.caustic)


# ----------------------------------------------------------------------------------------- cielo
def _komorebi():
    """scripts/komorebi_sim.py come modulo (scripts/ non è un pacchetto): ne riuso il cielo."""
    name = "komorebi_sim"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "komorebi_sim.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod  # le dataclass lo cercano in sys.modules
        spec.loader.exec_module(mod)
    return sys.modules[name]


def make_sky(cfg: SeaConfig):
    """Nuvole di passaggio, periodiche nel loop, ai fotogrammi chiave: sole (frazione) e vento (multiplo del
    medio, media 1). Generatore seed + 303, come in komorebi."""
    return _komorebi().make_weather(cfg)


# ----------------------------------------------------------------------------------------- statistiche
def spectrum_stats(cfg: SeaConfig, wv: Waves) -> dict:
    """Quanto della pendenza e della curvatura del mare continuo catturano le onde discrete."""
    w = np.linspace(0.3, float(wv.omega.max()) * 1.02, 20000)
    S = dhh(w, cfg.wind, cfg.fetch)
    k = w**2 / G
    dw = w[1] - w[0]
    hs_wind = 4.0 * math.sqrt(float((S * dw).sum()))
    wind = ~wv.swell
    slope_c = float((k**2 * S * dw).sum())
    slope_d = float(((wv.k * wv.amp)[wind] ** 2 / 2.0).sum())
    hs_d = 4.0 * math.sqrt(float((wv.amp[wind] ** 2 / 2.0).sum()))
    par = dhh_params(cfg.wind, cfg.fetch)
    c = slice(0, wv.caustic)
    return {
        "peak_wavelength_m": 2.0 * math.pi * G / par["wp"] ** 2,
        "peak_period_s": 2.0 * math.pi / par["wp"],
        "inverse_wave_age": par["oc"],
        "hs_wind_m": hs_wind, "hs_wind_discrete_m": hs_d, "hs_swell_m": cfg.swell_hs,
        "slope_rms_rad": math.sqrt(slope_d), "slope_captured": slope_d / slope_c,
        "wavelengths_m": [round(float(2.0 * math.pi / x), 3) for x in wv.k],
        "caustic_focal_m": [round(float(x), 2) for x in wv.focal[c]],
        "caustic_wavelength_m": [round(float(2.0 * math.pi / x), 3) for x in wv.k[c]],
        "caustic_heading_deg": [round(float(math.degrees(x)), 1) for x in wv.heading[c]],
    }


# ----------------------------------------------------------------------------------------- bake
@dataclass
class Bake:
    texels: np.ndarray
    defines: dict
    live: dict
    stats: dict
    consts: dict


def blur_slope(wv: Waves) -> float:
    """Pendenza rms (rad) delle onde più corte delle lenti: deviano a caso i raggi e sfocano le caustiche.
    A profondità d la sfocatura ha raggio b = d β σ, e una lente di numero d'onda k perde contrasto come
    exp(-k² b² / 2) (la convoluzione gaussiana di una sinusoide)."""
    k_min = float(wv.k[: wv.caustic].max())
    short = (wv.k > k_min) & ~wv.swell
    return math.sqrt(float(((wv.k[short] * wv.amp[short]) ** 2 / 2.0).sum()))


def glsl_float(x: float) -> str:
    """Letterale float GLSL a 7 cifre significative (sempre con il punto decimale)."""
    t = f"{float(x):.7g}"
    if "e" in t and "." not in t.split("e")[0]:
        a, b = t.split("e")
        t = f"{a}.0e{b}"
    elif "e" not in t and "." not in t:
        t += ".0"
    return t


def bake(cfg: SeaConfig, wv: Waves, sky) -> Bake:
    """Blocco dati: ampiezze (4 per texel: la pagina dal vivo le riscrive), cielo, controllo. Il resto delle onde
    (direzione, frequenza, fase, lunghezza, risposta al vento) non cambia mai e va in costanti GLSL nel layout:
    leggere il blocco dati costa (una lettura di texture per pixel per onda), le costanti no."""
    n = len(wv.m)
    if n % 4:
        raise ValueError(f"{n} waves: the amplitudes go 4 per texel, use a multiple of 4")
    keys = len(sky.sun)
    off_amp, off_sky = 0, n // 4
    ctrl = off_sky + keys
    tex = np.zeros((ctrl + 1, 4))
    tex[off_amp:off_sky] = wv.amp.reshape(-1, 4)
    tex[off_sky:ctrl, 0] = sky.sun
    tex[off_sky:ctrl, 1] = sky.wind
    tex[ctrl] = (cfg.sun_elevation, cfg.depth, 1.0, 1.0)
    kx, kz = wv.k * np.cos(wv.heading), wv.k * np.sin(wv.heading)
    gain = np.where(wv.amp > 0, wv.slope / wv.amp, 0.0)
    consts = {
        "SW_K": ("vec4", np.stack([kx, kz, omega_of(wv.m, cfg.period), wv.phase], 1)),
        "SW_W": ("vec2", np.stack([2.0 * math.pi / wv.k, gain], 1)),
    }
    defines = {
        "SW_PERIOD": f"{cfg.period:.1f}", "SW_RATE": f"{cfg.key_rate:.1f}", "SW_KEYS": keys,
        "SW_WAVES": n, "SW_CAUSTIC": wv.caustic, "SW_OFF_AMP": off_amp, "SW_AMP_TEX": n // 4,
        "SW_OFF_SKY": off_sky, "SW_CTRL": ctrl, "SW_BLUR": glsl_float(BETA * blur_slope(wv)),
    }
    raw = encode_texels(tex, "f32")
    stats = {
        "texels": int(len(tex)), "bytes": len(raw), "gzip_bytes": len(gzip.compress(raw, 9)),
        "b64_gzip_bytes": len(gzip.compress(base64.b64encode(raw), 9)),
        "sky": sky.segments, "blur_slope_rad": blur_slope(wv),
    }

    def r(a, nd=6):
        return [round(float(x), nd) for x in np.asarray(a).ravel()]

    live = {
        "about": "Generated by scripts/snell_sea.py: the waves and the sky of the snell window scene, for the live "
                 "sea on examples/web/snell.html. Do not edit by hand.",
        "period": cfg.period, "wind": cfg.wind, "fetch": cfg.fetch, "wind_min": cfg.live_wind[0],
        "wind_max": cfg.live_wind[1], "sun_elevation": cfg.sun_elevation, "sun_min": cfg.live_sun[0],
        "sun_max": cfg.live_sun[1], "depth": cfg.depth, "depth_min": cfg.live_depth[0], "depth_max": cfg.live_depth[1],
        "weather": {"rate": cfg.key_rate, "wind": r(sky.wind, 4), "sun": r(sky.sun, 4)},
        "waves": {"omega": r(wv.omega), "d_omega": r(wv.d_omega), "respond": r(wv.respond, 4),
                  "amp": [float(f"{float(x):.8g}") for x in wv.amp], "swell": [bool(x) for x in wv.swell]},
        "layout": {"amp": off_amp, "sky": off_sky, "ctrl": ctrl, "waves": n},
    }
    return Bake(texels=tex, defines=defines, live=live, stats=stats, consts=consts)


def layout_glsl(cfg: SeaConfig, out: Bake) -> str:
    lines = [
        "// Generato da scripts/snell_sea.py: non modificare a mano (rigenera con lo script).",
        f"// seed {cfg.seed}, vento {cfg.wind} m/s su {cfg.fetch:.0f} m, periodo {cfg.period} s. Offset in texel di"
        " dataAt().",
    ]
    lines += [f"#define {k} {v}" for k, v in out.defines.items()]
    lines.append(f"// onde: SW_K = (kx, kz, ω al rallentatore ×{cfg.time_scale:g}, fase), SW_W = (lunghezza d'onda, "
                 "risposta relativa al vento)")
    for name, (typ, arr) in out.consts.items():
        items = [f"{typ}({', '.join(glsl_float(x) for x in row)})" for row in arr]
        lines.append(f"const {typ} {name}[SW_WAVES] = {typ}[SW_WAVES](")
        lines += [f"    {it}{',' if i < len(items) - 1 else ''}" for i, it in enumerate(items)]
        lines.append(");")
    return "\n".join(lines) + "\n"


def run(cfg: SeaConfig) -> tuple[Waves, Bake]:
    rng = np.random.default_rng(cfg.seed)
    sky = make_sky(cfg)
    wv = make_waves(cfg, rng, sky.wind)
    out = bake(cfg, wv, sky)
    out.stats.update(spectrum_stats(cfg, wv))
    return wv, out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Sea waves and sky for the snell window scene, baked into a data block.")
    ap.add_argument("--seed", type=int, default=SeaConfig.seed)
    ap.add_argument("--period", type=float, default=SeaConfig.period, help="loop length in seconds (= timeline)")
    ap.add_argument("--wind", type=float, default=SeaConfig.wind, help="mean wind speed at 10 m, m/s")
    ap.add_argument("--fetch", type=float, default=SeaConfig.fetch, help="distance the wind blows over water, m")
    ap.add_argument("--no-clouds", action="store_true", help="steady sky: no passing clouds")
    ap.add_argument("--out", type=Path, default=ROOT / "examples", help="folder for the data and layout files")
    ap.add_argument("--report", type=Path, default=ROOT / "out" / "snell_sea.json")
    args = ap.parse_args(argv)
    cfg = SeaConfig(seed=args.seed, period=args.period, wind=args.wind, fetch=args.fetch, clouds=not args.no_clouds)
    wv, out = run(cfg)
    st = out.stats
    print(f"sea: wind {cfg.wind} m/s over {cfg.fetch:.0f} m, peak {st['peak_wavelength_m']:.2f} m "
          f"({st['peak_period_s']:.2f} s), Hs {st['hs_wind_m']:.2f} m (waves {st['hs_wind_discrete_m']:.2f} m) "
          f"+ swell {st['hs_swell_m']:.2f} m")
    print(f"  {len(wv.m)} waves from {min(st['wavelengths_m']):.2f} to {max(st['wavelengths_m']):.1f} m; slope rms "
          f"{math.degrees(st['slope_rms_rad']):.1f} deg ({100 * st['slope_captured']:.0f}% of the spectrum)")
    print(f"  caustics: {wv.caustic} waves, {min(st['caustic_wavelength_m']):.2f}-"
          f"{max(st['caustic_wavelength_m']):.2f} m, focus at {min(st['caustic_focal_m']):.1f}-"
          f"{max(st['caustic_focal_m']):.1f} m")
    sky = ", ".join(f"{g['start']:.1f} s {g['sky']} (sun {100 * g['sun']:.0f}%, wind x{g['wind']:.2f})"
                    for g in sorted(st["sky"], key=lambda g: g["start"]))
    print(f"  sky: {sky}")
    print(f"  data: {st['texels']} texels, {st['bytes']} B ({st['b64_gzip_bytes']} B as base64 gzip)")
    args.out.mkdir(parents=True, exist_ok=True)
    write_data_bin(args.out / "snell.data.bin", out.texels, "f32")
    (args.out / "snell_layout.glsl").write_text(layout_glsl(cfg, out), encoding="utf-8", newline="\n")
    (args.out / "snell.live.json").write_text(json.dumps(out.live, separators=(",", ":")) + "\n",
                                              encoding="utf-8", newline="\n")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps({"config": asdict(cfg), "stats": st}, indent=2), encoding="utf-8")
    print(f"  wrote {args.out / 'snell.data.bin'}, {args.out / 'snell_layout.glsl'} and "
          f"{args.out / 'snell.live.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
