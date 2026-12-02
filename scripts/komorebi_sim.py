"""Simulazione fisica di vento e foglie per la scena komorebi (`examples/komorebi.timeline.json`).

Lo shader della scena non inventa il moto: ridisegna le ombre che questa simulazione calcola.

Modello (unità SI, muro sul piano z = 0, x a destra, y in alto, z verso il sole):
- **Sole** basso da golden hour, direzione `s`. Un punto X fa ombra sul muro in X - (X.z / s.z) s. Le ombre si
  descrivono nel "piano del fascio" (b1, b2 ortogonali a s): lì la proiezione è ortografica e la penombra
  è un disco di raggio (distanza lungo il raggio) × raggio angolare del sole. Sul muro lo stesso disegno è
  stirato di 1 / s.z lungo la direzione del sole.
- **Cielo**: nuvole di passaggio. Ogni ~5 s (tratti di durata casuale) il cielo cambia fra sole pieno, velo
  di nuvole e nuvola spessa: la luce del sole si attenua in 1-2 s quando il bordo della nuvola lo copre (le
  ombre restano, cambia l'intensità), e il vento lo
  segue, un po' prima e più piano (sotto la nuvola rinforza, col sole pieno cala). Periodico nel loop.
- **Vento** periodico nel loop (armoniche intere k / T), quindi la scena gira senza giunture:
  - velocità media dal cielo, raffiche e turbolenza in proporzione;
  - raffiche con spettro di tipo Kaimal e fasi casuali dal seed;
  - qualche raffica-evento con salita rapida e coda lenta;
  - turbolenza congelata di Taylor: la raffica attraversa la chioma alla velocità del vento;
  - turbolenza fine indipendente per ogni ramo e ogni foglia.
- **Rami e rametti** sono aste rigide con 2 gradi di libertà angolari alla base: molla, smorzatore, inerzia
  e resistenza aerodinamica quadratica ½ρC_dA|v⊥|v⊥ sulla velocità relativa. La base del rametto segue il
  ramo e l'accelerazione del ramo entra come coppia inerziale.
- **Foglie** con 2 gradi di libertà:
  - torsione intorno alla nervatura (α), che dà lo scorcio dell'ombra;
  - oscillazione nel proprio piano (β).

  Le forzano la pressione del vento relativo, il distacco di vortici (portanza a f_s = St·|v| / corda,
  resistenza a 2 f_s: in raffica tremano di più e più in fretta) e lo scuotimento del rametto.

Integrazione semi-implicita a 240 Hz: 2 periodi di assestamento, poi se ne registra uno. Lo scarto di
chiusura si misura e si annulla con una rampa lineare.

Bake nel blocco dati della timeline (`examples/komorebi.data.bin`, texel RGBA f16; layout in
`examples/komorebi_layout.glsl`):
- moto dei rami: componenti principali (SVD) a fotogrammi chiave + carichi per elemento;
- cielo a fotogrammi chiave: sole, inviluppo del tremolio (torsione, oscillazione), carico statico del vento;
- tremolio delle foglie: 2 armoniche dominanti per grado di libertà, con l'RMS simulato conservato, moltiplicate
  per l'inviluppo, più la risposta di ogni foglia al carico statico (col vento forte la lamina si gira);
- geometria a riposo e griglia sul muro con gli elementi e le foglie che possono toccare ogni cella.

    uv run python scripts/komorebi_sim.py [--seed 7] [--period 30] [--wind 2.4] [--no-clouds] [--out examples]
"""

from __future__ import annotations

import argparse
import base64
import gzip
import json
import math
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from demogen.bundle.data import encode_texels, write_data_bin

ROOT = Path(__file__).resolve().parents[1]
RHO = 1.2  # densità dell'aria, kg/m³
CD = 0.6  # coefficiente di resistenza di rami e chioma
# oltre STIFF_FROM rad un ramo si irrigidisce: K·(1 + ((|θ| - STIFF_FROM) / STIFF_WIDTH)²). Nel loop a 2,4 m/s
# quasi non entra in gioco; col vento forte della pagina tiene gli angoli dove la cinematica linearizzata
# dello shader (punta spostata di r × L) resta credibile
STIFF_FROM = 0.25
STIFF_WIDTH = 0.1
PX_PER_M = 1080.0  # il muro inquadrato è alto 1 m: a 1080p un metro è 1080 px
F16_INT_MAX = 2048  # interi esatti in half float


@dataclass
class SimConfig:
    seed: int = 7
    period: float = 30.0  # s, = durata della timeline
    wind: float = 2.4  # m/s, vento medio (brezza leggera)
    # nuvole di passaggio: ogni ~weather_every s il cielo cambia (sole pieno, velo, nuvola) e il vento con lui.
    # Sole: intensità della luce del sole (le ombre restano nitide, cambia solo quanta luce arriva); vento:
    # multiplo del medio (la media sul loop si riporta a 1)
    clouds: bool = True
    weather_every: float = 5.0
    sun_veil: tuple[float, float] = (0.62, 0.78)
    sun_cloud: tuple[float, float] = (0.32, 0.45)
    wind_clear: tuple[float, float] = (0.45, 0.8)
    wind_veil: tuple[float, float] = (0.9, 1.2)
    wind_cloud: tuple[float, float] = (1.3, 1.65)  # il fronte della nuvola porta la raffica
    turbulence: float = 0.35  # intensità di turbolenza σ_u / U
    gusts: int = 4  # raffiche-evento per periodo
    dt: float = 1.0 / 240.0
    warmup_periods: int = 2
    key_rate: float = 10.0  # Hz, fotogrammi chiave dei modi (interpolati con Catmull-Rom: errore < 0,2 px rms)
    max_modes: int = 15  # + il modo costante della media: 16 = 4 texel per fotogramma (con le nuvole ne servono 13)
    pca_px: float = 1.6  # errore rms di ogni foglia (px a 1080p), tollerato fino a penombra / 4 se più larga
    sun_elevation: float = 14.0  # gradi sopra l'orizzonte
    sun_azimuth: float = 55.0  # gradi dalla normale del muro, sole a sinistra
    sun_radius: float = 0.00465 * 1.2  # rad: raggio solare, un po' allargato dalla foschia della golden hour
    wind_heading: float = 25.0  # gradi: il vento corre lungo il muro (+x) e un po' verso di esso
    far_branches: int = 3
    twigs_per_branch: tuple[int, int] = (5, 6)
    near_twigs: int = 5
    leaves_far: tuple[int, int] = (13, 17)
    leaves_near: tuple[int, int] = (9, 12)
    leaf_half_len_far: tuple[float, float] = (0.04, 0.058)  # m: le foglie in alto, al sole, da 8-12 cm
    leaf_half_len_near: tuple[float, float] = (0.027, 0.04)  # m: 5-8 cm
    grid_x: tuple[float, float] = (-1.2, 1.2)  # m sul muro: copre anche schermi 21:9
    grid_y: tuple[float, float] = (-0.525, 0.525)
    cell: float = 0.075
    max_data_b64_gzip: int = 43_500  # B: dati in base64 compressi; con lo shader il payload sta sotto i 48 KB gzip
    # vento dal vivo (examples/web/komorebi.html): la pagina simula con lo stesso modello e riscrive nel blocco
    # dati elementi, foglie e griglia del fotogramma; senza la pagina la scena gira sul loop registrato
    live_wind_max: float = 6.0  # m/s, il massimo del cursore del vento
    live_capacity: float = 1.6  # posto negli elenchi della griglia dal vivo, sul più lungo visto nel loop


# ----------------------------------------------------------------------------------------- geometria
@dataclass
class Sun:
    s: np.ndarray  # verso il sole (unitario)
    b1: np.ndarray  # base del piano del fascio
    b2: np.ndarray
    P: np.ndarray  # 2×3: punto 3D → coordinate del fascio
    M: np.ndarray  # 2×2: punto del muro (z = 0) → coordinate del fascio
    Minv: np.ndarray

    @property
    def sz(self) -> float:
        return float(self.s[2])


def make_sun(cfg: SimConfig) -> Sun:
    e, a = math.radians(cfg.sun_elevation), math.radians(cfg.sun_azimuth)
    s = np.array([-math.sin(a) * math.cos(e), math.sin(e), math.cos(a) * math.cos(e)])
    b1 = np.cross([0.0, 1.0, 0.0], s)
    b1 /= np.linalg.norm(b1)
    b2 = np.cross(s, b1)
    P = np.stack([b1, b2])
    M = P[:, :2].copy()
    return Sun(s=s, b1=b1, b2=b2, P=P, M=M, Minv=np.linalg.inv(M))


def lift(sun: Sun, wall_xy: np.ndarray, z: float) -> np.ndarray:
    """Punto 3D a profondità z la cui ombra cade in wall_xy (si risale il raggio verso il sole)."""
    return np.array([wall_xy[0], wall_xy[1], 0.0]) + (z / sun.sz) * sun.s


def _perp_basis(d: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    ref = np.array([0.0, 0.0, 1.0]) if abs(d[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    n1 = np.cross(d, ref)
    n1 /= np.linalg.norm(n1)
    return n1, np.cross(d, n1)


def _rot2(v: np.ndarray, deg: float) -> np.ndarray:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([c * v[0] - s * v[1], s * v[0] + c * v[1]])


@dataclass
class Tree:
    # elementi (rami e rametti), ordinati per livello: i genitori prima dei figli
    parent: np.ndarray  # indice del genitore, n_elem per le radici (riga di zeri)
    level: np.ndarray
    B0: np.ndarray  # (E, 3) base a riposo
    d0: np.ndarray  # (E, 3) direzione a riposo
    L: np.ndarray
    n1: np.ndarray
    n2: np.ndarray
    omega: np.ndarray  # rad/s
    zeta: np.ndarray
    mass: np.ndarray
    inertia: np.ndarray
    area: np.ndarray  # m², foglie comprese
    cp: np.ndarray  # centro di pressione (frazione di L)
    half_thick: np.ndarray
    # foglie
    leaf_elem: np.ndarray
    Y: np.ndarray  # (N, 3) attacco del picciolo rispetto alla base dell'elemento
    t: np.ndarray  # (N, 3) nervatura
    w: np.ndarray  # (N, 3) larghezza
    n: np.ndarray  # (N, 3) normale
    half_len: np.ndarray
    half_wid: np.ndarray
    center: np.ndarray  # distanza attacco → centro della foglia (picciolo + metà lamina)
    omega_a: np.ndarray
    omega_b: np.ndarray
    zeta_l: np.ndarray
    chord: np.ndarray
    twist_sign: np.ndarray
    near: np.ndarray  # bool: ramo vicino al muro (ombre nitide)

    @property
    def n_elem(self) -> int:
        return len(self.L)

    @property
    def n_leaf(self) -> int:
        return len(self.half_len)


def build_tree(cfg: SimConfig, rng: np.random.Generator, sun: Sun) -> Tree:
    """Chioma lontana (2–3,5 m dal muro, chiazze morbide) + un ramo vicino (0,35–0,6 m, sagome nitide).

    Gli elementi si disegnano dove cade la loro ombra sul muro (lì conta la composizione) e poi si
    risalgono lungo il raggio fino alla loro profondità."""
    E: list[dict] = []
    leaves: list[dict] = []

    def add_elem(parent: int, level: int, base: np.ndarray, tip: np.ndarray, kind: str) -> int:
        d = tip - base
        L = float(np.linalg.norm(d))
        d /= L
        n1, n2 = _perp_basis(d)
        if kind == "branch":
            f0, zeta, m_wood, ht = rng.uniform(0.55, 0.85), 0.05, 0.9 * L, rng.uniform(0.006, 0.01)
        elif kind == "near_branch":
            f0, zeta, m_wood, ht = rng.uniform(1.0, 1.3), 0.06, 0.25 * L, rng.uniform(0.006, 0.009)
        else:  # rametto
            f0, zeta, m_wood, ht = rng.uniform(1.5, 2.6), 0.07, 0.08 * L, rng.uniform(0.0025, 0.004)
        E.append(dict(parent=parent, level=level, B0=base, d0=d, L=L, n1=n1, n2=n2, f0=f0, zeta=zeta,
                      m_wood=m_wood, half_thick=ht, cp=0.6 if kind != "twig" else 0.7, kind=kind))
        return len(E) - 1

    def add_leaves(ei: int, count: int, near: bool) -> None:
        e = E[ei]
        for j in range(count):
            frac = 0.22 + 0.78 * (j + rng.uniform(0.0, 0.8)) / count
            side = 1.0 if j % 2 == 0 else -1.0
            # verso della nervatura: dal rametto in fuori, alternato, con un po' di profondità
            ang = math.radians(side * rng.uniform(35.0, 80.0))
            t = math.cos(ang) * e["d0"] + math.sin(ang) * e["n1"] + rng.normal(0.0, 0.35) * e["n2"]
            t /= np.linalg.norm(t)
            # la lamina guarda il cielo e il sole, con dispersione
            want = 0.55 * sun.s + 0.45 * np.array([0.0, 1.0, 0.0]) + rng.normal(0.0, 0.45, 3)
            nrm = want - np.dot(want, t) * t
            nrm /= np.linalg.norm(nrm)
            hl = rng.uniform(*(cfg.leaf_half_len_near if near else cfg.leaf_half_len_far))
            leaves.append(dict(
                elem=ei, Y=frac * e["L"] * e["d0"] + rng.normal(0.0, 0.01, 3), t=t, n=nrm, w=np.cross(nrm, t),
                half_len=hl, half_wid=0.6 * hl * rng.uniform(0.85, 1.15),
                center=rng.uniform(0.015, 0.03) + hl,
                f_a=rng.uniform(3.0, 6.0), f_b=rng.uniform(2.0, 4.0), zeta=rng.uniform(0.09, 0.14),
                chord=1.2 * hl, sign=1.0 if rng.uniform() < 0.5 else -1.0, near=near,
            ))

    # chioma lontana: rami che entrano da sinistra in alto, fuori quadro, e attraversano la parte alta
    for bi in range(cfg.far_branches):
        z_base = rng.uniform(2.6, 3.4)
        base_w = np.array([-1.55 + rng.uniform(-0.15, 0.15), 0.62 - 0.22 * bi + rng.uniform(-0.06, 0.06)])
        dir_w = _rot2(np.array([1.0, 0.0]), rng.uniform(-24.0, -8.0) - 6.0 * bi)
        length_w = rng.uniform(1.9, 2.5)
        tip_w = base_w + length_w * dir_w
        z_tip = z_base + rng.uniform(-0.6, -0.2)
        bidx = add_elem(len(E), 0, lift(sun, base_w, z_base), lift(sun, tip_w, z_tip), "branch")
        n_tw = int(rng.integers(cfg.twigs_per_branch[0], cfg.twigs_per_branch[1] + 1))
        for k in range(n_tw):
            f = 0.38 + 0.6 * (k + rng.uniform(0.0, 0.7)) / n_tw
            att_w = base_w + f * length_w * dir_w
            z_att = z_base + f * (z_tip - z_base)
            side = 1.0 if (k + bi) % 2 == 0 else -1.0
            tw_dir = _rot2(dir_w, side * rng.uniform(30.0, 70.0))
            tw_tip = att_w + rng.uniform(0.25, 0.42) * tw_dir
            ti = add_elem(bidx, 1, lift(sun, att_w, z_att), lift(sun, tw_tip, z_att + rng.uniform(-0.35, 0.35)),
                          "twig")
            add_leaves(ti, int(rng.integers(cfg.leaves_far[0], cfg.leaves_far[1] + 1)), near=False)

    # ramo vicino: entra da sinistra a metà altezza e scende verso il centro
    z0 = rng.uniform(0.45, 0.55)
    base_w = np.array([-1.3, rng.uniform(0.08, 0.18)])
    dir_w = _rot2(np.array([1.0, 0.0]), rng.uniform(-22.0, -12.0))
    length_w = rng.uniform(1.15, 1.35)
    nb = add_elem(len(E), 0, lift(sun, base_w, z0), lift(sun, base_w + length_w * dir_w, z0 - 0.1), "near_branch")
    for k in range(cfg.near_twigs):
        f = 0.42 + 0.56 * (k + rng.uniform(0.0, 0.6)) / cfg.near_twigs
        att_w = base_w + f * length_w * dir_w
        side = 1.0 if k % 2 == 0 else -1.0
        tw_dir = _rot2(dir_w, side * rng.uniform(25.0, 60.0))
        z_att = z0 - 0.1 * f
        ti = add_elem(nb, 1, lift(sun, att_w, z_att),
                      lift(sun, att_w + rng.uniform(0.16, 0.26) * tw_dir, z_att + rng.uniform(-0.12, 0.05)), "twig")
        add_leaves(ti, int(rng.integers(cfg.leaves_near[0], cfg.leaves_near[1] + 1)), near=True)

    # genitori prima dei figli (radici a livello 0)
    order = sorted(range(len(E)), key=lambda i: (E[i]["level"], i))
    remap = {old: new for new, old in enumerate(order)}
    E = [E[i] for i in order]
    for lf in leaves:
        lf["elem"] = remap[lf["elem"]]
    n_e = len(E)
    parent = np.array([remap[e["parent"]] if e["level"] > 0 else n_e for e in E])

    leaf_area = np.zeros(n_e)
    leaf_mass = np.zeros(n_e)
    for lf in leaves:
        a = math.pi * lf["half_len"] * lf["half_wid"]
        leaf_area[lf["elem"]] += a
        leaf_mass[lf["elem"]] += 0.004 * a / 0.0028  # circa 4 g per una foglia da 7 cm
    child_area = np.zeros(n_e)
    child_mass = np.zeros(n_e)
    for i in range(n_e):
        if parent[i] < n_e:  # il ramo porta metà della spinta e la massa dei rametti
            child_area[parent[i]] += 0.5 * leaf_area[i]
            child_mass[parent[i]] += leaf_mass[i] + E[i]["m_wood"]
    L = np.array([e["L"] for e in E])
    m_wood = np.array([e["m_wood"] for e in E])
    ht = np.array([e["half_thick"] for e in E])
    mass = m_wood + leaf_mass + child_mass
    inertia = (m_wood / 3.0 + 0.6 * (leaf_mass + child_mass)) * L**2
    area = leaf_area + child_area + 2.0 * ht * L

    def arr(key: str) -> np.ndarray:
        return np.array([lf[key] for lf in leaves], dtype=np.float64)

    return Tree(
        parent=parent, level=np.array([e["level"] for e in E]),
        B0=np.array([e["B0"] for e in E]), d0=np.array([e["d0"] for e in E]), L=L,
        n1=np.array([e["n1"] for e in E]), n2=np.array([e["n2"] for e in E]),
        omega=2 * np.pi * np.array([e["f0"] for e in E]), zeta=np.array([e["zeta"] for e in E]),
        mass=mass, inertia=inertia, area=area, cp=np.array([e["cp"] for e in E]), half_thick=ht,
        leaf_elem=np.array([lf["elem"] for lf in leaves]), Y=arr("Y"), t=arr("t"), w=arr("w"), n=arr("n"),
        half_len=arr("half_len"), half_wid=arr("half_wid"), center=arr("center"),
        omega_a=2 * np.pi * arr("f_a"), omega_b=2 * np.pi * arr("f_b"), zeta_l=arr("zeta"), chord=arr("chord"),
        twist_sign=arr("sign"), near=np.array([lf["near"] for lf in leaves]),
    )


# ----------------------------------------------------------------------------------------- cielo
SKY_KINDS = ("clear", "veil", "cloud")


@dataclass
class Weather:
    wind: np.ndarray  # (N,) vento medio, multiplo di cfg.wind (media 1 sul loop)
    sun: np.ndarray  # (N,) frazione di sole che passa (1 = sole pieno)
    segments: list[dict]  # tratti di cielo: inizio (s), tipo, sole, vento


def _smooth_periodic(x: np.ndarray, dt: float, sigma: float) -> np.ndarray:
    """Convoluzione circolare con una gaussiana di deviazione standard sigma (s): gradini lisciati, periodici."""
    f = np.fft.rfftfreq(len(x), dt)
    return np.fft.irfft(np.fft.rfft(x) * np.exp(-2.0 * (np.pi * f * sigma) ** 2), n=len(x))


def make_weather(cfg: SimConfig) -> Weather:
    """Nuvole di passaggio, periodiche nel loop. Il cielo cambia ogni ~cfg.weather_every s (tratti di durata
    casuale ±30%) fra sole pieno, velo di nuvole e nuvola spessa, cioè fra tre intensità della luce del sole
    (le ombre restano); due tratti vicini non sono mai dello stesso tipo e almeno uno è una nuvola spessa. Il
    vento segue il cielo: sotto la nuvola rinforza (il suo fronte porta la raffica), col sole pieno cala. I
    gradini si lisciano con una gaussiana: il bordo della nuvola attenua il sole in 1-2 s, il vento cambia più
    piano e 0,8 s prima. Sotto le nuvole la luce ondeggia un po' (la nuvola non è
    uniforme). Il primo tratto è sereno e centrato sull'istante 0: il poster è al sole. Generatore separato
    (seed + 303): albero e raffiche non cambiano accendendo o spegnendo le nuvole."""
    n = round(cfg.period / cfg.dt)
    T = cfg.period
    if not cfg.clouds:
        return Weather(wind=np.ones(n), sun=np.ones(n), segments=[dict(start=0.0, sky="clear", sun=1.0, wind=1.0)])
    rng = np.random.default_rng(cfg.seed + 303)
    m = max(2, round(T / cfg.weather_every))
    dur = rng.uniform(0.7, 1.3, m)
    dur *= T / dur.sum()
    while True:  # kinds[-1] != kinds[0] compreso (i = 0): il loop gira
        kinds = [0] + [int(k) for k in rng.integers(0, 3, m - 1)]
        if all(kinds[i] != kinds[i - 1] for i in range(m)) and 2 in kinds:
            break
    sun_lv = np.array([1.0 if k == 0 else rng.uniform(*(cfg.sun_veil if k == 1 else cfg.sun_cloud)) for k in kinds])
    wind_lv = np.array([rng.uniform(*(cfg.wind_clear, cfg.wind_veil, cfg.wind_cloud)[k]) for k in kinds])
    tt = (np.arange(n) * cfg.dt + 0.5 * dur[0]) % T
    seg = np.minimum(np.searchsorted(np.cumsum(dur), tt, side="right"), m - 1)
    sun = _smooth_periodic(sun_lv[seg], cfg.dt, 0.4)
    # la nuvola non è uniforme: sotto, la luce ondeggia piano (qualche per cento)
    shade = 1.0 - sun
    sun *= 1.0 + 0.2 * shade * _periodic_noise(rng, 1, n, T, 0.1, 0.8, 0.3)[0]
    sun = np.clip(sun, 0.25, 1.0)
    wind = _smooth_periodic(np.roll(wind_lv[seg], -round(0.8 / cfg.dt)), cfg.dt, 0.9)
    scale = 1.0 / wind.mean()
    starts = np.cumsum(dur) - dur - 0.5 * dur[0]
    segments = [dict(start=round(float(starts[i] % T), 2), sky=SKY_KINDS[k], sun=round(float(sun_lv[i]), 3),
                     wind=round(float(wind_lv[i] * scale), 3)) for i, k in enumerate(kinds)]
    return Weather(wind=wind * scale, sun=sun, segments=segments)


# ----------------------------------------------------------------------------------------- vento
def _periodic_noise(rng: np.random.Generator, n_series: int, n: int, period: float, f_lo: float, f_hi: float,
                    corner: float) -> np.ndarray:
    """Serie periodiche (n_series, n) a media nulla e varianza 1: armoniche intere tra f_lo e f_hi, spettro
    piatto fino a `corner` e poi in calo come f^(-5/3) (Kaimal), fasi casuali."""
    k = np.arange(n // 2 + 1)
    f = k / period
    amp = np.where((f >= f_lo) & (f <= f_hi), (1.0 + (f / corner) ** 2) ** (-5.0 / 12.0), 0.0)
    phase = rng.uniform(0.0, 2 * np.pi, (n_series, len(k)))
    x = np.fft.irfft(amp * np.exp(1j * phase), n=n, axis=-1)
    return x / x.std(axis=-1, keepdims=True)


@dataclass
class Wind:
    U0: float  # vento medio del loop: normalizza la pressione
    mean: np.ndarray  # (N,) vento medio al passo, dal cielo
    dir_u: np.ndarray  # direzione media (orizzontale)
    dir_v: np.ndarray  # verticale
    dir_w: np.ndarray  # laterale
    u: np.ndarray  # (N,) raffiche longitudinali, m/s, funzione di τ = t - x/Uc
    v: np.ndarray
    w: np.ndarray
    elem_local: np.ndarray  # (E, N, 3) turbulenza fine per elemento, m/s
    leaf_local: np.ndarray  # (NL, N) per foglia, m/s


def make_wind(cfg: SimConfig, rng: np.random.Generator, n_elem: int, n_leaf: int, weather: Weather) -> Wind:
    """Raffiche e turbolenza in proporzione al vento medio del cielo (intensità di turbolenza costante): le tabelle
    delle raffiche si scalano al loro istante, quindi il cambio di cielo attraversa la chioma con le raffiche,
    mentre la media si applica al passo, come nella pagina (examples/web/komorebi-live.js)."""
    n = round(cfg.period / cfg.dt)
    T = cfg.period
    U0 = cfg.wind
    sig = cfg.turbulence * U0
    base = _periodic_noise(rng, 3, n, T, 1.0 / T, 4.0, U0 / (6.0 * 4.0))
    u = sig * base[0]
    # raffiche-evento: salita in ~1,5 s, coda di ~4 s (avvolte sul periodo)
    tt = np.arange(n) * cfg.dt
    for _ in range(cfg.gusts):
        t0 = rng.uniform(0.0, T)
        amp = rng.uniform(0.35, 0.75) * U0
        rise, fall = rng.uniform(0.8, 1.8), rng.uniform(3.0, 5.5)
        dtg = (tt - t0 + T / 2) % T - T / 2
        u += amp * np.where(dtg < 0, np.exp(-0.5 * (dtg / rise) ** 2), np.exp(-dtg / fall))
    u -= u.mean() - 0.1 * U0  # le raffiche alzano un po' la media
    h = math.radians(cfg.wind_heading)
    dir_u = np.array([math.cos(h), 0.0, -math.sin(h)])
    dir_v = np.array([0.0, 1.0, 0.0])
    wf = weather.wind
    elem_local = 0.12 * U0 * _periodic_noise(rng, n_elem * 3, n, T, 0.3, 6.0, 1.5).reshape(n_elem, 3, n) * wf
    leaf_local = 0.10 * U0 * _periodic_noise(rng, n_leaf, n, T, 0.5, 8.0, 3.0) * wf
    return Wind(U0=U0, mean=U0 * wf, dir_u=dir_u, dir_v=dir_v, dir_w=np.cross(dir_u, dir_v),
                u=u * wf, v=0.4 * sig * base[1] * wf, w=0.6 * sig * base[2] * wf,
                elem_local=elem_local.transpose(0, 2, 1), leaf_local=leaf_local)


class Sampler:
    """Vento nei punti X (fissi) con il ritardo di convezione x / Uc: interpolazione lineare sulle tabelle."""

    def __init__(self, wind: Wind, X: np.ndarray, dt: float):
        delay = (X @ wind.dir_u) / max(wind.U0, 0.5) / dt
        delay -= delay.min()
        self.i0 = np.floor(delay).astype(int)
        self.fr = delay - self.i0
        self.wind = wind
        self.n = len(wind.u)

    def gust(self, step: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        a = (step - self.i0) % self.n
        b = (a - 1) % self.n
        wd = self.wind
        lerp = lambda tab: (1 - self.fr) * tab[a] + self.fr * tab[b]  # noqa: E731
        return lerp(wd.u), lerp(wd.v), lerp(wd.w)


# ----------------------------------------------------------------------------------------- dinamica
@dataclass
class Record:
    theta: np.ndarray  # (N, E, 2): angoli di ogni elemento rispetto al genitore, i gradi di libertà veri
    alpha: np.ndarray  # (N, NL): torsione delle foglie
    beta: np.ndarray  # (N, NL): oscillazione nel piano della foglia
    seam: dict = field(default_factory=dict)


def _cross(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Prodotto vettoriale riga per riga di array (n, 3): su array piccoli np.cross costa molto di più."""
    a0, a1, a2 = a[:, 0], a[:, 1], a[:, 2]
    b0, b1, b2 = b[:, 0], b[:, 1], b[:, 2]
    return np.stack([a1 * b2 - a2 * b1, a2 * b0 - a0 * b2, a0 * b1 - a1 * b0], axis=1)


def _dot(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return (a * b).sum(axis=1)


def rot_axes(tree: Tree) -> tuple[np.ndarray, np.ndarray]:
    """Assi di rotazione dei due gradi di libertà: r_rel = θ1 a1 + θ2 a2 (punta spostata di L(θ1 n1 + θ2 n2))."""
    return np.cross(tree.d0, tree.n1), np.cross(tree.d0, tree.n2)


def simulate(cfg: SimConfig, tree: Tree, wind: Wind) -> Record:
    n = round(cfg.period / cfg.dt)
    stride = round(1.0 / (cfg.key_rate * cfg.dt))
    if abs(n * cfg.dt - cfg.period) > 1e-9 or abs(stride * cfg.key_rate * cfg.dt - 1.0) > 1e-9 or n % stride:
        raise ValueError("period, dt and key_rate must give whole numbers of steps and keys")
    if tree.level.max() > 1:
        raise ValueError("two levels at most (branches and twigs): the shader rebuilds one parent")
    dt = cfg.dt
    E, NL = tree.n_elem, tree.n_leaf
    U0 = wind.U0
    cd = CD

    # stato degli elementi; la riga E è il "genitore" fermo delle radici
    th = np.zeros((E, 2))
    thd = np.zeros((E, 2))
    uB, vB, aB, r, rd, rdd = (np.zeros((E + 1, 3)) for _ in range(6))
    B0p = np.vstack([tree.B0, np.zeros(3)])
    a1, a2 = rot_axes(tree)
    K = tree.inertia * tree.omega**2
    C = 2 * tree.zeta * tree.inertia * tree.omega
    per_level = []
    for lv in range(int(tree.level.max()) + 1):
        idx = np.flatnonzero(tree.level == lv)
        p = tree.parent[idx]
        L = tree.L[idx]
        d = tree.d0[idx]
        per_level.append(dict(
            idx=idx, p=p, lever=tree.B0[idx] - B0p[p], d=d, n1=tree.n1[idx], n2=tree.n2[idx], a1=a1[idx],
            a2=a2[idx], cpv=(tree.cp[idx] * L)[:, None] * d, half=(0.5 * L)[:, None] * d,
            drag=0.5 * RHO * cd * tree.area[idx], arm=tree.cp[idx] * L, mh=tree.mass[idx] * 0.5 * L,
            K=K[idx, None], C=C[idx, None], I=tree.inertia[idx, None],
        ))

    cp_pts = tree.B0 + (tree.cp * tree.L)[:, None] * tree.d0
    elem_wind = Sampler(wind, cp_pts, dt)
    leaf_wind = Sampler(wind, tree.B0[tree.leaf_elem] + tree.Y, dt)

    # fase del distacco di vortici: f_s = St·|v| / corda, con un numero intero di cicli nel periodo
    speed = np.empty((n, NL))
    for k in range(n):
        gu, gv, gw = leaf_wind.gust(k)
        uu = wind.mean[k] + gu + wind.leaf_local[:, k]
        speed[k] = np.sqrt(uu**2 + gv**2 + gw**2)
    fs = 0.15 * speed / tree.chord
    cycles = fs.sum(axis=0) * dt
    fs *= np.maximum(np.round(cycles), 1.0) / cycles
    shed = np.cumsum(2 * np.pi * fs * dt, axis=0)
    psi = shed_phase(cfg, NL)

    al, ald, be, bed = (np.zeros(NL) for _ in range(4))
    wa, wb, zl = tree.omega_a, tree.omega_b, tree.zeta_l
    e = tree.leaf_elem
    Y = tree.Y

    total = (cfg.warmup_periods + 1) * n
    start = cfg.warmup_periods * n
    theta = np.empty((n + 1, E, 2))
    alpha = np.empty((n + 1, NL))
    beta = np.empty((n + 1, NL))
    for step in range(total + 1):
        k = step % n
        gu, gv, gw = elem_wind.gust(k)
        U = np.maximum(wind.mean[k] + gu, 0.15 * wind.mean[k])
        W_e = (U[:, None] * wind.dir_u + gv[:, None] * wind.dir_v + gw[:, None] * wind.dir_w
               + wind.elem_local[:, k, :])
        for c in per_level:
            idx, p = c["idx"], c["p"]
            uB[idx] = uB[p] + _cross(r[p], c["lever"])
            vB[idx] = vB[p] + _cross(rd[p], c["lever"])
            aB[idx] = aB[p] + _cross(rdd[p], c["lever"])
            rd_i = rd[p] + thd[idx, :1] * c["a1"] + thd[idx, 1:] * c["a2"]
            vrel = W_e[idx] - (vB[idx] + _cross(rd_i, c["cpv"]))
            d = c["d"]
            vperp = vrel - _dot(vrel, d)[:, None] * d
            F = (c["drag"] * np.sqrt(_dot(vperp, vperp)))[:, None] * vperp
            a_frame = aB[idx] + _cross(rdd[p], c["half"])
            Q = np.column_stack([c["arm"] * _dot(F, c["n1"]) - c["mh"] * _dot(a_frame, c["n1"]),
                                 c["arm"] * _dot(F, c["n2"]) - c["mh"] * _dot(a_frame, c["n2"])])
            stiff = 1.0 + (np.maximum(np.hypot(th[idx, 0], th[idx, 1]) - STIFF_FROM, 0.0) / STIFF_WIDTH) ** 2
            thdd = (Q - c["K"] * stiff[:, None] * th[idx] - c["C"] * thd[idx]) / c["I"]
            thd[idx] += thdd * dt
            th[idx] += thd[idx] * dt
            r[idx] = r[p] + th[idx, :1] * c["a1"] + th[idx, 1:] * c["a2"]
            rd[idx] = rd[p] + thd[idx, :1] * c["a1"] + thd[idx, 1:] * c["a2"]
            rdd[idx] = rdd[p] + thdd[:, :1] * c["a1"] + thdd[:, 1:] * c["a2"]

        # foglie: vento relativo all'attacco, pressione dinamica normalizzata col vento medio del loop,
        # q = |v|² / U0²: a vento doppio la spinta è quattro volte
        v_att = vB[e] + _cross(rd[e], Y)
        a_att = aB[e] + _cross(rdd[e], Y)
        gu, gv, gw = leaf_wind.gust(k)
        U = np.maximum(wind.mean[k] + gu + wind.leaf_local[:, k], 0.15 * wind.mean[k])
        vrel = U[:, None] * wind.dir_u + gv[:, None] * wind.dir_v + gw[:, None] * wind.dir_w - v_att
        q = _dot(vrel, vrel) / U0**2
        a_s = 0.16 * q * tree.twist_sign  # la pressione torce la lamina
        b_s = 0.10 * _dot(vrel, tree.w) * np.sqrt(q) / U0  # e la spinge di lato
        aldd = (-wa**2 * (al - a_s) - 2 * zl * wa * ald + wa**2 * 0.055 * q * np.sin(shed[k])
                - 1.5 * wa**2 * al**3)
        bedd = (-wb**2 * (be - b_s) - 2 * zl * wb * bed + wb**2 * 0.04 * q * np.sin(2.0 * shed[k] + psi)
                - _dot(a_att, tree.w) / tree.center - 1.5 * wb**2 * be**3)
        ald += aldd * dt
        al += ald * dt
        bed += bedd * dt
        be += bed * dt

        if step >= start:
            i = step - start
            theta[i] = th
            alpha[i] = al
            beta[i] = be

    rec = Record(theta=theta, alpha=alpha, beta=beta)
    rec.seam = close_loop(rec)
    return rec


def shed_phase(cfg: SimConfig, n_leaf: int) -> np.ndarray:
    """Sfasamento fra la portanza e la resistenza del distacco di vortici, per foglia (lo usa anche la pagina)."""
    return np.random.default_rng(cfg.seed + 101).uniform(0.0, 2 * np.pi, n_leaf)


def close_loop(rec: Record) -> dict:
    """Scarto fra l'inizio del periodo registrato e il campione un periodo dopo (relativo alla deviazione
    standard), poi correzione con una rampa lineare: x(T) = x(0) esattamente."""
    out = {}
    for name in ("theta", "alpha", "beta"):
        x = getattr(rec, name)
        n = x.shape[0] - 1
        gap = x[n] - x[0]
        std = x[:n].std(axis=0)
        live = std > 1e-9
        out[name] = float(np.max(np.abs(gap)[live] / std[live])) if np.any(live) else 0.0
        ramp = (np.arange(n + 1) / n).reshape((-1,) + (1,) * (x.ndim - 1))
        setattr(rec, name, (x - ramp * gap)[:n])
    return out


def kinematics(tree: Tree, theta: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Spostamento della base (..., E, 3) e rotazione assoluta (..., E, 3) per angoli theta (..., E, 2): la
    stessa cinematica linearizzata di simulate, che lo shader rifà con un solo genitore."""
    a1, a2 = rot_axes(tree)
    r_rel = theta[..., :1] * a1 + theta[..., 1:] * a2
    has_p = tree.parent < tree.n_elem
    p = np.where(has_p, tree.parent, 0)
    r_p = np.where(has_p[:, None], r_rel[..., p, :], 0.0)
    uB = np.cross(r_p, tree.B0 - tree.B0[p])
    return uB, r_p + r_rel


def point_matrix(tree: Tree, sun: Sun, elem: int, Y: np.ndarray) -> np.ndarray:
    """2 × (E·2): angoli → spostamento nel fascio del punto B0[elem] + Y, rigido con l'elemento."""
    a1, a2 = rot_axes(tree)
    G = np.zeros((2, tree.n_elem * 2))
    G[:, 2 * elem] = sun.P @ np.cross(a1[elem], Y)
    G[:, 2 * elem + 1] = sun.P @ np.cross(a2[elem], Y)
    p = tree.parent[elem]
    if p < tree.n_elem:
        lever = tree.B0[elem] - tree.B0[p] + Y
        G[:, 2 * p] = sun.P @ np.cross(a1[p], lever)
        G[:, 2 * p + 1] = sun.P @ np.cross(a2[p], lever)
    return G


# ----------------------------------------------------------------------------------------- bake
@dataclass
class Bake:
    texels: np.ndarray  # (N, 4)
    defines: dict
    stats: dict
    live: dict  # parametri per la simulazione dal vivo della pagina (examples/komorebi.live.json)


def _catmull_rom(keys: np.ndarray, u: np.ndarray) -> np.ndarray:
    """Interpolazione Catmull-Rom ciclica dei fotogrammi chiave (righe) in posizioni u (in fotogrammi)."""
    n = keys.shape[0]
    i = np.floor(u).astype(int)
    f = (u - i)[:, None]
    p0, p1, p2, p3 = (keys[(i + o) % n] for o in (-1, 0, 1, 2))
    return 0.5 * ((2 * p1) + (-p0 + p2) * f + (2 * p0 - 5 * p1 + 4 * p2 - p3) * f**2
                  + (-p0 + 3 * p1 - 3 * p2 + p3) * f**3)


def _wall_px(sun: Sun, beam: np.ndarray) -> np.ndarray:
    """Lunghezza in px (1080p) sul muro di spostamenti nel fascio (..., 2)."""
    return np.linalg.norm(beam @ sun.Minv.T, axis=-1) * PX_PER_M


def pca_modes(cfg: SimConfig, tree: Tree, sun: Sun, rec: Record) -> dict:
    """Componenti principali degli angoli di rami e rametti nella metrica dell'errore visibile sulle foglie.
    G porta gli angoli nello spostamento di ogni foglia nel fascio; ogni foglia pesa 1 / max(1, penombra / 4 px),
    perché dentro un'ombra sfocata un errore di qualche pixel non si vede. Con Gw = QR, |Gw Δθ| = |R Δθ|:
    la SVD di Δθ Rᵀ minimizza quell'errore. Si aggiungono modi finché il moto ricostruito di OGNI foglia
    (fotogrammi chiave interpolati con Catmull-Rom, come nello shader) resta entro cfg.pca_px rms pesati."""
    n = rec.theta.shape[0]
    stride = round(1.0 / (cfg.key_rate * cfg.dt))
    E = tree.n_elem
    X = rec.theta.reshape(n, E * 2)
    mean = X.mean(axis=0)
    G = np.concatenate([point_matrix(tree, sun, int(tree.leaf_elem[i]), tree.Y[i]) for i in range(tree.n_leaf)])
    depth = (tree.B0[tree.leaf_elem] + tree.Y)[:, 2]
    blur_px = blur_radius(cfg, sun, depth) * float(np.linalg.norm(sun.Minv, axis=1).mean()) * PX_PER_M
    vis = 1.0 / np.maximum(1.0, blur_px / 4.0)
    R = np.linalg.qr(G * np.repeat(vis, 2)[:, None], mode="r")
    Rinv = np.linalg.pinv(R)
    keys = (X[::stride] - mean) @ R.T
    _, S, Vt = np.linalg.svd(keys, full_matrices=False)
    full = (X - mean) @ G.T
    u = np.arange(n) / stride
    total_var = float((S**2).sum())
    chosen = None
    for M in range(1, min(cfg.max_modes, len(S)) + 1):
        comp = Vt[:M] @ Rinv.T  # modi → angoli
        modes_k = keys @ Vt[:M].T
        err = _wall_px(sun, ((_catmull_rom(modes_k, u) @ comp) @ G.T - full).reshape(n, -1, 2))
        worst = float((np.sqrt((err**2).mean(axis=0)) * vis).max())  # la foglia peggiore, pesata
        chosen = (M, comp, modes_k, worst, float(np.sqrt((err**2).mean())))
        if worst <= cfg.pca_px:
            break
    M, comp, modes_k, err_max, err_rms = chosen
    # segno fissato (il massimo assoluto di ogni modo è positivo) e modi normalizzati a 1
    for j in range(M):
        col = modes_k[:, j]
        sgn = float(np.sign(col[np.argmax(np.abs(col))])) or 1.0
        scale = float(np.abs(col).max()) or 1.0
        modes_k[:, j] = col * sgn / scale
        comp[j] *= sgn * scale
    amp = _wall_px(sun, full.reshape(n, -1, 2))
    return dict(M=M, modes=modes_k, loadings=comp, mean=mean, err_max=err_max, err_rms=err_rms,
                explained=float((S[:M] ** 2).sum() / total_var) if total_var else 1.0,
                rms_px=float(np.sqrt((amp**2).mean())), max_px=float(amp.max()))


def flutter_harmonics(x: np.ndarray, count: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Armoniche dominanti delle serie periodiche (N, NL): indice k, coseno, seno. Le ampiezze si riscalano
    per conservare l'RMS della parte variabile (al più ×2); ritorna anche la frazione di energia catturata."""
    n = x.shape[0]
    X = np.fft.rfft(x - x.mean(axis=0), axis=0)
    power = np.abs(X) ** 2
    power[0] = 0.0
    top = np.argsort(-power, axis=0, kind="stable")[:count]
    cols = np.arange(x.shape[1])
    sel = X[top, cols]
    captured = power[top, cols].sum(axis=0) / np.maximum(power.sum(axis=0), 1e-30)
    gain = np.minimum(1.0 / np.sqrt(np.maximum(captured, 0.25)), 2.0)
    return top.astype(np.float64), 2.0 * sel.real / n * gain, -2.0 * sel.imag / n * gain, captured


def static_load(weather: Weather, dt: float) -> np.ndarray:
    """Carico statico del vento sulle foglie: la pressione media va col quadrato del vento medio, lisciata come la
    segue una foglia (~0,25 s). A media nulla e scarto 1; zero col cielo fermo."""
    g = _smooth_periodic(weather.wind**2, dt, 0.25)
    g -= g.mean()
    sd = float(g.std())
    return g / sd if sd > 1e-9 else np.zeros_like(g)


def flutter_split(x: np.ndarray, load: np.ndarray, dt: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Moto di una lamina (N, NL) intorno alla media = s·G(t) + E(t)·h(t). s·G è la risposta di ogni foglia al
    carico statico (minimi quadrati: col vento forte la lamina si gira), E l'inviluppo comune del resto (RMS
    fra le foglie lisciato su ~0,5 s, scarto quadratico medio 1): col sole pieno e poco vento le foglie quasi
    si fermano, sotto la nuvola tremano. h = resto / E va alle armoniche. Ritorna s (NL,), E (N,), h (N, NL)."""
    d = x - x.mean(axis=0)
    gg = float(load @ load)
    s = (load @ d) / gg if gg > 0 else np.zeros(x.shape[1])
    r = d - load[:, None] * s
    e2 = np.maximum(_smooth_periodic((r**2).mean(axis=1), dt, 0.5), 1e-12)
    env = np.sqrt(e2 / e2.mean())
    return s, env, r / env[:, None]


def _rotate_frame(tree: Tree, a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Riferimento della foglia dopo l'oscillazione b (intorno a n) e la torsione a (intorno alla nervatura)."""
    ca, sa, cb, sb = np.cos(a)[:, None], np.sin(a)[:, None], np.cos(b)[:, None], np.sin(b)[:, None]
    t1 = cb * tree.t + sb * tree.w
    w1 = -sb * tree.t + cb * tree.w
    return t1, ca * w1 + sa * tree.n, -sa * w1 + ca * tree.n


def blur_radius(cfg: SimConfig, sun: Sun, depth: np.ndarray) -> np.ndarray:
    """Raggio della penombra nel fascio: distanza dal muro lungo il raggio × raggio angolare del sole."""
    return depth / sun.sz * cfg.sun_radius


def build_grid(cfg: SimConfig, tree: Tree, sun: Sun, theta: np.ndarray, leaf_c: np.ndarray,
               leaf_reach: np.ndarray) -> dict:
    """Per ogni cella del muro gli elementi (legno o foglie) e le foglie che possono toccarla nel loop: lo
    stesso test dello shader (centro a riposo C che segue l'elemento, portata + penombra) lungo tutto il moto.
    theta (T, E, 2) è il moto che disegna lo shader (ricostruito dai modi), non quello simulato: altrimenti
    una foglia che si scosta di qualche pixel esce dalle sue celle e la sua ombra si taglia sul bordo."""
    nx = round((cfg.grid_x[1] - cfg.grid_x[0]) / cfg.cell)
    ny = round((cfg.grid_y[1] - cfg.grid_y[0]) / cfg.cell)
    x0, y0, cs = cfg.grid_x[0], cfg.grid_y[0], cfg.cell
    leaf_cells: list[set[int]] = [set() for _ in range(nx * ny)]
    elem_cells: list[set[int]] = [set() for _ in range(nx * ny)]
    ext = np.linalg.norm(sun.Minv, axis=1)  # un disco di raggio 1 nel fascio, sul muro: semiassi in x e y

    def mark(target: list[set[int]], item: int, lo: np.ndarray, hi: np.ndarray) -> None:
        i0 = max(int(math.floor((lo[0] - x0) / cs)), 0)
        i1 = min(int(math.floor((hi[0] - x0) / cs)), nx - 1)
        j0 = max(int(math.floor((lo[1] - y0) / cs)), 0)
        j1 = min(int(math.floor((hi[1] - y0) / cs)), ny - 1)
        for j in range(j0, j1 + 1):
            for i in range(i0, i1 + 1):
                target[j * nx + i].add(item)

    uB, r = kinematics(tree, theta)
    e = tree.leaf_elem
    center = (tree.B0[e] + leaf_c + uB[:, e] + np.cross(r[:, e], leaf_c)) @ sun.P.T
    wall = center @ sun.Minv.T  # (T, NL, 2)
    rad = leaf_reach + blur_radius(cfg, sun, (tree.B0[e] + leaf_c)[:, 2]) + 0.004
    lo = wall.min(axis=0) - rad[:, None] * ext
    hi = wall.max(axis=0) + rad[:, None] * ext
    for i in range(tree.n_leaf):
        mark(leaf_cells, i, lo[i], hi[i])
        mark(elem_cells, int(e[i]), lo[i], hi[i])
    # legno: punti lungo il ramo nel tempo, allargati di spessore e penombra
    for k in range(tree.n_elem):
        tip = tree.L[k] * tree.d0[k]
        R = tree.half_thick[k] + blur_radius(cfg, sun, (tree.B0[k] + 0.5 * tip)[2]) + 0.004
        for f in np.linspace(0.0, 1.0, max(int(tree.L[k] / 0.03), 2)):
            path = ((tree.B0[k] + f * tip) + uB[:, k] + np.cross(r[:, k], f * tip)) @ sun.P.T @ sun.Minv.T
            mark(elem_cells, k, path.min(axis=0) - R * ext, path.max(axis=0) + R * ext)
    return dict(nx=nx, ny=ny, leaf_cells=leaf_cells, elem_cells=elem_cells)


def elem_rank(tree: Tree) -> np.ndarray:
    """Posto di ogni elemento negli elenchi di una cella: ogni ramo seguito dai suoi rametti, così lo shader
    ricostruisce un genitore una volta sola (le foglie seguono lo stesso ordine)."""
    E = tree.n_elem
    root = np.where(tree.parent < E, tree.parent, np.arange(E))
    order = sorted(range(E), key=lambda k: (int(root[k]), int(tree.level[k]), k))
    rank = np.empty(E, dtype=int)
    rank[order] = np.arange(E)
    return rank


def grid_lists(tree: Tree, grid: dict) -> dict:
    """Elenchi della griglia nel formato dello shader. Per cella un texel (texel dell'elenco elementi, quanti,
    texel dell'elenco foglie, quante); elementi a coppie (indice, foglie nella cella), due per texel; foglie a
    gruppi di 4 per elemento (un texel: quattro letture indipendenti), il gruppo finale completato con la prima
    foglia (lo shader le scarta). Ogni elenco parte a inizio texel. La pagina di komorebi rifà la stessa cosa
    in JavaScript per il fotogramma corrente (examples/web/komorebi-live.js)."""
    rank = elem_rank(tree)
    nc = grid["nx"] * grid["ny"]
    elist: list[float] = []
    llist: list[float] = []
    cells = np.zeros((nc, 4))
    max_e = max_l = 0
    for c in range(nc):
        leaves_c = sorted(grid["leaf_cells"][c], key=lambda i: (rank[int(tree.leaf_elem[i])], i))
        elems_c = sorted(grid["elem_cells"][c] | {int(tree.leaf_elem[i]) for i in leaves_c}, key=lambda k: rank[k])
        cells[c] = [len(elist) // 4, len(elems_c), len(llist) // 4, len(leaves_c)]
        for k in elems_c:
            mine = [float(i) for i in leaves_c if tree.leaf_elem[i] == k]
            elist += [float(k), float(len(mine))]
            llist += mine + [mine[0] if mine else 0.0] * (-len(mine) % 4)
        elist += [0.0] * (-len(elist) % 4)
        max_e, max_l = max(max_e, len(elems_c)), max(max_l, len(leaves_c))
    return dict(cells=cells, elist=np.array(elist or [0.0] * 4).reshape(-1, 4),
                llist=np.array(llist or [0.0] * 4).reshape(-1, 4), max_e=max_e, max_l=max_l)


def live_spec(cfg: SimConfig, tree: Tree, sun: Sun, rec: Record, weather: Weather, layout: dict) -> dict:
    """Tutto quello che serve alla pagina per simulare dal vivo lo stesso albero (examples/web/komorebi-live.js):
    il modello è quello di simulate, il vento è generato dal vivo (non periodico) con la velocità del cursore.
    A ogni fotogramma la pagina riscrive i record che lo shader legge già (elementi, foglie, griglia): angoli
    dei rami nel carico del modo costante, posa esatta di ogni foglia con le armoniche a zero. `state0` è lo
    stato all'istante 0 del loop (velocità dalle differenze finite): la simulazione parte dalla posa del poster.
    `weather` è il cielo del loop a fotogrammi chiave (vento × medio, sole): la pagina ci legge il vento al tempo
    del player, lo shader il sole dal suo blocco.
    Numeri arrotondati (0,1 mm, 1e-4 sui versori, 5 cifre significative sulle costanti): la pagina li porta
    inline."""
    def r(a: np.ndarray | float, nd: int = 4) -> list | float:
        out = np.round(np.asarray(a, dtype=np.float64), nd) + 0.0
        return out.tolist()

    def g(a: np.ndarray) -> list:  # costanti fisiche (inerzie anche da 1e-6): 5 cifre significative
        return [float(f"{x:.5g}") for x in np.asarray(a, dtype=np.float64)]

    h = math.radians(cfg.wind_heading)
    dir_u = np.array([math.cos(h), 0.0, -math.sin(h)])
    dir_v = np.array([0.0, 1.0, 0.0])
    a1, a2 = rot_axes(tree)
    E = tree.n_elem
    stride = round(1.0 / (cfg.key_rate * cfg.dt))
    return {
        "about": "Generated by scripts/komorebi_sim.py: the tree and the wind model of the komorebi scene, for the "
                 "live simulation of examples/web/komorebi.html. Do not edit by hand.",
        "seed": cfg.seed, "dt": cfg.dt, "period": cfg.period, "wind": cfg.wind, "wind_max": cfg.live_wind_max,
        "turbulence": cfg.turbulence, "gust_rate": cfg.gusts / cfg.period, "rho": RHO, "cd": CD,
        "stiff": [STIFF_FROM, STIFF_WIDTH],
        "weather": {"rate": cfg.key_rate, "wind": r(weather.wind[::stride], 3), "sun": r(weather.sun[::stride], 3)},
        "dir_u": r(dir_u, 6), "dir_v": r(dir_v, 6), "dir_w": r(np.cross(dir_u, dir_v), 6),
        "sun": {"P": r(sun.P, 6), "Minv": r(sun.Minv, 6), "blur": r(cfg.sun_radius / sun.sz, 8)},
        "grid": {"x0": cfg.grid_x[0], "y0": cfg.grid_y[0], "cell": cfg.cell, "nx": layout.pop("nx"),
                 "ny": layout.pop("ny")},
        "layout": {k: int(v) for k, v in layout.items()},
        "elem": {
            "parent": [int(p) if p < E else -1 for p in tree.parent], "level": tree.level.tolist(),
            "rank": elem_rank(tree).tolist(), "B0": r(tree.B0), "d0": r(tree.d0), "L": r(tree.L),
            "n1": r(tree.n1), "n2": r(tree.n2), "a1": r(a1), "a2": r(a2), "omega": g(tree.omega),
            "zeta": g(tree.zeta), "mass": g(tree.mass), "inertia": g(tree.inertia), "area": g(tree.area),
            "cp": r(tree.cp), "half_thick": r(tree.half_thick, 5),
        },
        "leaf": {  # w = n × t
            "elem": tree.leaf_elem.tolist(), "Y": r(tree.Y), "t": r(tree.t), "n": r(tree.n),
            "center": r(tree.center), "half_len": r(tree.half_len), "half_wid": r(tree.half_wid),
            "chord": r(tree.chord), "omega_a": g(tree.omega_a), "omega_b": g(tree.omega_b), "zeta": g(tree.zeta_l),
            "sign": tree.twist_sign.astype(int).tolist(), "psi": r(shed_phase(cfg, tree.n_leaf), 3),
        },
        "state0": {
            "th": r(rec.theta[0], 5), "thd": r((rec.theta[1] - rec.theta[0]) / cfg.dt, 4),
            "al": r(rec.alpha[0]), "ald": r((rec.alpha[1] - rec.alpha[0]) / cfg.dt, 3),
            "be": r(rec.beta[0]), "bed": r((rec.beta[1] - rec.beta[0]) / cfg.dt, 3),
        },
        # statistiche del loop (deviazione standard media per livello e per foglia): il test della pagina
        # confronta con queste la simulazione dal vivo con lo stesso cielo
        "ref": {
            "theta_std": [float(f"{rec.theta[:, tree.level == lv].std(axis=0).mean():.5g}")
                          for lv in range(int(tree.level.max()) + 1)],
            "alpha_std": float(f"{rec.alpha.std(axis=0).mean():.5g}"),
            "beta_std": float(f"{rec.beta.std(axis=0).mean():.5g}"),
        },
    }


def bake(cfg: SimConfig, tree: Tree, sun: Sun, rec: Record, weather: Weather) -> Bake:
    pca = pca_modes(cfg, tree, sun, rec)
    M = pca["M"]
    MQ = (M + 1 + 3) // 4  # i modi più quello costante (vale 1: i suoi carichi sono gli angoli medi)
    E, NL = tree.n_elem, tree.n_leaf
    stride = round(1.0 / (cfg.key_rate * cfg.dt))

    # tremolio: la media (spinta costante del vento) entra nel riferimento a riposo della foglia; il resto è
    # carico statico × risposta della foglia + inviluppo comune × armoniche
    gust_load = static_load(weather, cfg.dt)
    s_a, env_a, h_a = flutter_split(rec.alpha, gust_load, cfg.dt)
    s_b, env_b, h_b = flutter_split(rec.beta, gust_load, cfg.dt)
    ka, ca, sa, cap_a = flutter_harmonics(h_a, 2)
    kb, cb, sb, cap_b = flutter_harmonics(h_b, 2)
    # oscillazione massima (rad) intorno alla media, lungo il loop
    swing = (env_b[:, None] * np.sqrt(cb**2 + sb**2).sum(axis=0) + np.abs(gust_load[:, None] * s_b)).max(axis=0)
    t_r, w_r, n_r = _rotate_frame(tree, rec.alpha.mean(axis=0), rec.beta.mean(axis=0))

    blocks: list[np.ndarray] = []

    def block(arr: np.ndarray) -> int:
        off = sum(len(b) for b in blocks)
        blocks.append(np.asarray(arr, dtype=np.float64).reshape(-1, 4))
        return off

    # 1. modi: fotogramma chiave i, quartetto j → off + i·MQ + j; il modo M vale sempre 1
    keys = np.zeros((pca["modes"].shape[0], MQ * 4))
    keys[:, :M] = pca["modes"]
    keys[:, M] = 1.0
    off_modes = block(keys)

    # 2. cielo, un texel per fotogramma chiave: (sole, inviluppo della torsione, dell'oscillazione, carico statico)
    off_sky = block(np.column_stack([weather.sun, env_a, env_b, gust_load])[::stride])

    # 3. elementi: t0 (B0, mezzo spessore), t1 (L·d0, genitore o -1), t2 (a2, -) con a1 = a2 × d0,
    #    poi i carichi: angolo k quartetto j → 3 + k·MQ + j (il carico del modo costante è l'angolo medio)
    a1, a2 = rot_axes(tree)
    if not np.allclose(a1, np.cross(a2, tree.d0), atol=1e-9):
        raise ValueError("rotation axes: a1 must equal a2 × d0 (the shader rebuilds a1 that way)")
    el = np.zeros((E, 3 + 2 * MQ, 4))
    el[:, 0] = np.column_stack([tree.B0, tree.half_thick])
    el[:, 1] = np.column_stack([tree.L[:, None] * tree.d0, np.where(tree.parent < E, tree.parent, -1)])
    el[:, 2] = np.column_stack([a2, np.zeros(E)])
    load = np.zeros((E, 2, MQ * 4))
    load[:, :, :M] = pca["loadings"].reshape(M, E, 2).transpose(1, 2, 0)
    load[:, :, M] = pca["mean"].reshape(E, 2)
    el[:, 3:] = load.reshape(E, 2 * MQ, 4)
    off_elem = block(el)

    # 4. foglie, 7 texel. t0 (C, portata): C = centro della lamina a riposo rispetto alla base dell'elemento,
    #    rigido con l'elemento; portata = mezza lunghezza + spostamento massimo del centro per l'oscillazione.
    #    Basta t0 per scartare una foglia lontana dal pixel. Il resto: t1 (P·t, P·w), t2 (P·n, distanza
    #    picciolo → centro, mezza lunghezza), t3 (k torsione ×2, k oscillazione ×2), t4 coseno/seno della
    #    torsione, t5 dell'oscillazione, t6 (mezza larghezza, risposta al carico statico di torsione e
    #    oscillazione, -). Torsione = inviluppo × armoniche + risposta × carico, e così l'oscillazione. Il
    #    riferimento della foglia non segue la rotazione del rametto (pochi centesimi di radiante): segue la sua
    #    oscillazione e la sua torsione.
    lf = np.zeros((NL, 7, 4))
    leaf_c = tree.Y + tree.center[:, None] * t_r
    # + 1 mm: lo spessore minimo (0,5 mm) che lo shader dà a una foglia vista di taglio, con margine
    reach = tree.half_len + tree.center * 2.0 * np.sin(0.5 * np.minimum(swing, 3.0)) + 0.001
    lf[:, 0] = np.column_stack([leaf_c, reach])
    lf[:, 1] = np.column_stack([t_r @ sun.P.T, w_r @ sun.P.T])
    lf[:, 2] = np.column_stack([n_r @ sun.P.T, tree.center, tree.half_len])
    lf[:, 3] = np.column_stack([ka[0], ka[1], kb[0], kb[1]])
    lf[:, 4] = np.column_stack([ca[0], sa[0], ca[1], sa[1]])
    lf[:, 5] = np.column_stack([cb[0], sb[0], cb[1], sb[1]])
    lf[:, 6] = np.column_stack([tree.half_wid, s_a, s_b, np.zeros(NL)])
    off_leaf = block(lf)

    # 5. griglia: per cella (texel dell'elenco elementi, quanti, texel dell'elenco foglie, quante)
    # moto ricostruito come nello shader (modi a fotogrammi chiave con Catmull-Rom), a 60 Hz
    n_steps = rec.theta.shape[0]
    u = np.arange(0, n_steps, 4) / stride
    theta_shader = (_catmull_rom(pca["modes"], u) @ pca["loadings"] + pca["mean"]).reshape(len(u), E, 2)
    grid = build_grid(cfg, tree, sun, theta_shader, leaf_c, reach)
    nx, ny = grid["nx"], grid["ny"]
    gl = grid_lists(tree, grid)
    cells, max_e, max_l = gl["cells"], gl["max_e"], gl["max_l"]

    # dal vivo (examples/web/komorebi.html) la pagina riscrive elementi, foglie e griglia a ogni fotogramma:
    # la griglia di una posa sola, con la posa esatta delle foglie (portata = mezza lunghezza). Gli elenchi
    # hanno posto per live_capacity volte il più lungo visto nelle pose del loop (a 2,5 Hz), entro i 2048
    # texel interi esatti in f16
    tight = tree.half_len + 0.001
    frames = []
    for i in range(0, n_steps, 4 * stride):
        t_i = _rotate_frame(tree, rec.alpha[i], rec.beta[i])[0]
        frames.append(grid_lists(tree, build_grid(cfg, tree, sun, rec.theta[i][None],
                                                  tree.Y + tree.center[:, None] * t_i, tight)))
    frame_e = max(len(f["elist"]) for f in frames)
    frame_l = max(len(f["llist"]) for f in frames)
    cap_e = max(len(gl["elist"]), min(math.ceil(cfg.live_capacity * frame_e), F16_INT_MAX - 1))
    cap_l = max(len(gl["llist"]), min(math.ceil(cfg.live_capacity * frame_l), F16_INT_MAX - 1))
    if max(cells.max(), cap_e, cap_l) >= F16_INT_MAX:
        raise ValueError(f"grid offsets up to {max(cells.max(), cap_e, cap_l):.0f}: not exact in f16 "
                         f"(max {F16_INT_MAX})")
    max_e_live = max(f["max_e"] for f in frames)
    max_elems = max(max_e, max_e_live + 2)  # margine: con vento forte le pose si spostano
    off_cell = block(cells)
    off_elist = block(np.vstack([gl["elist"], np.zeros((cap_e - len(gl["elist"]), 4))]))
    off_llist = block(np.vstack([gl["llist"], np.zeros((cap_l - len(gl["llist"]), 4))]))
    # 6. controllo: (intensità del sole, peso del cielo registrato, -, -). Nel loop (1, 1): sole del cielo. La
    #    pagina mette nel primo il cursore della luce e nel secondo 0 se le nuvole sono spente
    off_ctrl = block(np.array([[1.0, 1.0, 0.0, 0.0]]))

    names = ("modes", "sky", "elements", "leaves", "cells", "element lists", "leaf lists", "control")
    block_sizes = {k: int(len(b)) for k, b in zip(names, blocks, strict=True)}
    texels = np.concatenate(blocks)
    raw = encode_texels(texels, "f16")
    per_cell = [len(s) for s in grid["leaf_cells"]]
    defines = {
        "KB_PERIOD": f"{cfg.period:.1f}", "KB_RATE": f"{cfg.key_rate:.1f}",
        "KB_KEYS": str(keys.shape[0]), "KB_MQ": str(MQ),
        "KB_OFF_MODES": str(off_modes), "KB_OFF_SKY": str(off_sky), "KB_OFF_ELEM": str(off_elem),
        "KB_ELEM_TEX": str(3 + 2 * MQ),
        "KB_OFF_LEAF": str(off_leaf), "KB_OFF_CELL": str(off_cell), "KB_OFF_ELIST": str(off_elist),
        "KB_OFF_LLIST": str(off_llist), "KB_CTRL": str(off_ctrl),
        "KB_GRID_X0": f"{cfg.grid_x[0]:.4f}", "KB_GRID_Y0": f"{cfg.grid_y[0]:.4f}", "KB_CELL": f"{cfg.cell:.4f}",
        "KB_GRID_NX": str(nx), "KB_GRID_NY": str(ny),
        "KB_MAX_ELEMS": str(max(max_elems, 1)), "KB_MAX_LEAVES": str(max(max_l, 1)),
        # + 0.0: niente "-0.000000" nel layout
        "KB_P1": "vec3({:.6f}, {:.6f}, {:.6f})".format(*(sun.b1 + 0.0)),
        "KB_P2": "vec3({:.6f}, {:.6f}, {:.6f})".format(*(sun.b2 + 0.0)),
        "KB_SUN": "vec3({:.6f}, {:.6f}, {:.6f})".format(*(sun.s + 0.0)),
        "KB_BLUR": f"{cfg.sun_radius / sun.sz:.6f}",  # raggio della penombra nel fascio per metro di profondità
    }
    stats = {
        "elements": E, "leaves": NL, "leaves_near": int(tree.near.sum()),
        "texels": int(len(texels)), "bytes": len(raw), "gzip_bytes": len(gzip.compress(raw, 9)),
        "b64_gzip_bytes": len(gzip.compress(base64.b64encode(raw), 9)), "blocks": block_sizes,
        "modes": M, "pca_explained": pca["explained"],
        "pca_error_px": {"worst_leaf": pca["err_max"], "rms": pca["err_rms"]},
        "branch_motion_px": {"rms": pca["rms_px"], "max": pca["max_px"]},
        "flutter_energy_captured": {"twist": float(cap_a.mean()), "swing": float(cap_b.mean())},
        "flutter_rms_rad": {"twist": float(rec.alpha.std(axis=0).mean()), "swing": float(rec.beta.std(axis=0).mean())},
        "flutter_envelope": {"twist": [float(env_a.min()), float(env_a.max())],
                             "swing": [float(env_b.min()), float(env_b.max())]},
        "static_load_share": {"twist": _share(rec.alpha, gust_load, s_a), "swing": _share(rec.beta, gust_load, s_b)},
        "sun": {"min": float(weather.sun.min()), "mean": float(weather.sun.mean())},
        "loop_gap_rel": rec.seam,
        "per_cell": {"max_elements": max_e, "max_leaves": max_l, "mean_leaves": float(np.mean(per_cell))},
        "live_grid": {"element_texels": int(frame_e), "leaf_texels": int(frame_l), "capacity": [cap_e, cap_l],
                      "max_elements": int(max_e_live),
                      "mean_leaves": float(np.mean([f["cells"][:, 3].mean() for f in frames]))},
    }
    live = live_spec(cfg, tree, sun, rec, weather, dict(
        elem=off_elem, elem_tex=3 + 2 * MQ, mq=MQ, const_mode=M, leaf=off_leaf, leaf_tex=7, cells=off_cell,
        elist=off_elist, elist_cap=cap_e, llist=off_llist, llist_cap=cap_l, ctrl=off_ctrl,
        max_elems=max(max_elems, 1), max_leaves=max(max_l, 1), nx=nx, ny=ny))
    return Bake(texels=texels, defines=defines, stats=stats, live=live)


def _share(x: np.ndarray, load: np.ndarray, s: np.ndarray) -> float:
    """Frazione della varianza di x (N, NL) intorno alla media spiegata dalla risposta al carico statico."""
    d = x - x.mean(axis=0)
    total = float((d**2).sum())
    return 1.0 - float(((d - load[:, None] * s) ** 2).sum()) / total if total > 0 else 0.0


# ----------------------------------------------------------------------------------------- uscita
def layout_glsl(cfg: SimConfig, defines: dict) -> str:
    lines = [
        "// Generato da scripts/komorebi_sim.py: non modificare a mano (rigenera con lo script).",
        f"// seed {cfg.seed}, vento {cfg.wind} m/s, periodo {cfg.period} s. Offset in texel di dataAt().",
    ]
    lines += [f"#define {k} {v}" for k, v in defines.items()]
    return "\n".join(lines) + "\n"


def run(cfg: SimConfig) -> tuple[Tree, Record, Bake]:
    rng = np.random.default_rng(cfg.seed)
    sun = make_sun(cfg)
    tree = build_tree(cfg, rng, sun)
    weather = make_weather(cfg)
    wind = make_wind(cfg, rng, tree.n_elem, tree.n_leaf, weather)
    rec = simulate(cfg, tree, wind)
    out = bake(cfg, tree, sun, rec, weather)
    out.stats["wind"] = {"mean": float((wind.mean + wind.u).mean()), "max": float((wind.mean + wind.u).max())}
    out.stats["sky"] = weather.segments
    return tree, rec, out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Wind and leaf physics for the komorebi scene, baked into a data block.")
    ap.add_argument("--seed", type=int, default=SimConfig.seed)
    ap.add_argument("--period", type=float, default=SimConfig.period, help="loop length in seconds (= timeline)")
    ap.add_argument("--wind", type=float, default=SimConfig.wind, help="mean wind speed, m/s")
    ap.add_argument("--no-clouds", action="store_true", help="steady sky: no passing clouds")
    ap.add_argument("--out", type=Path, default=ROOT / "examples", help="folder for the data and layout files")
    ap.add_argument("--report", type=Path, default=ROOT / "out" / "komorebi_sim.json")
    args = ap.parse_args(argv)
    cfg = SimConfig(seed=args.seed, period=args.period, wind=args.wind, clouds=not args.no_clouds)
    t0 = time.perf_counter()
    _, _, out = run(cfg)
    st = out.stats
    print(f"simulated {st['elements']} branches/twigs and {st['leaves']} leaves in {time.perf_counter() - t0:.1f} s")
    print(f"  wind: mean {st['wind']['mean']:.2f} m/s, gusts up to {st['wind']['max']:.2f} m/s")
    sky = ", ".join(f"{g['start']:.1f} s {g['sky']} (sun {100 * g['sun']:.0f}%, wind x{g['wind']:.2f})"
                    for g in sorted(st["sky"], key=lambda g: g["start"]))
    print(f"  sky: {sky}")
    gap = st["loop_gap_rel"]
    print(f"  loop gap before closing (x std): branches {gap['theta']:.4f}, twist {gap['alpha']:.4f}, "
          f"swing {gap['beta']:.4f}")
    bm, pe = st["branch_motion_px"], st["pca_error_px"]
    print(f"  branch motion: rms {bm['rms']:.1f} px, max {bm['max']:.1f} px (1080p); {st['modes']} modes, "
          f"{100 * st['pca_explained']:.2f}% variance, error rms {pe['rms']:.2f} px, "
          f"worst leaf {pe['worst_leaf']:.2f} px (weighted)")
    fe, fr = st["flutter_energy_captured"], st["flutter_rms_rad"]
    print(f"  leaf flutter: rms twist {fr['twist']:.3f} rad, swing {fr['swing']:.3f} rad; energy kept "
          f"{100 * fe['twist']:.0f}% / {100 * fe['swing']:.0f}% (2 harmonics each)")
    ev, sl = st["flutter_envelope"], st["static_load_share"]
    print(f"  flutter envelope: twist {ev['twist'][0]:.2f}-{ev['twist'][1]:.2f}, swing {ev['swing'][0]:.2f}-"
          f"{ev['swing'][1]:.2f}; static load explains {100 * sl['twist']:.0f}% / {100 * sl['swing']:.0f}%")
    pc = st["per_cell"]
    print(f"  grid: up to {pc['max_elements']} elements and {pc['max_leaves']} leaves per cell "
          f"(mean {pc['mean_leaves']:.1f})")
    print(f"  data: {st['texels']} texels, {st['bytes']} B ({st['gzip_bytes']} B gzip, {st['b64_gzip_bytes']} B "
          f"as base64 gzip); texels per block {st['blocks']}")
    if st["b64_gzip_bytes"] > cfg.max_data_b64_gzip:
        print(f"error: data block {st['b64_gzip_bytes']} B (base64 gzip) > {cfg.max_data_b64_gzip} B budget: "
              "nothing written", file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    write_data_bin(args.out / "komorebi.data.bin", out.texels, "f16")
    (args.out / "komorebi_layout.glsl").write_text(layout_glsl(cfg, out.defines), encoding="utf-8", newline="\n")
    # per la pagina (vento dal vivo): JSON compatto, la pagina lo porta inline (examples/web/README.md)
    (args.out / "komorebi.live.json").write_text(json.dumps(out.live, separators=(",", ":")) + "\n",
                                                 encoding="utf-8", newline="\n")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps({"config": asdict(cfg), "stats": st}, indent=2), encoding="utf-8")
    lg = st["live_grid"]
    print(f"  live grid (one pose): {lg['element_texels']} + {lg['leaf_texels']} list texels, room for "
          f"{lg['capacity'][0]} + {lg['capacity'][1]}; up to {lg['max_elements']} elements per cell")
    print(f"  wrote {args.out / 'komorebi.data.bin'}, {args.out / 'komorebi_layout.glsl'} and "
          f"{args.out / 'komorebi.live.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
