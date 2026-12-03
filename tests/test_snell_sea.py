"""Mare e cielo della scena snell window (`scripts/snell_sea.py`).

Le onde dipendono solo dal seed; ognuna è un'onda d'acqua profonda vera (ω² = g k) con un numero intero di
oscillazioni nel loop, quindi la superficie si chiude senza giunture. Lo spettro discreto ha l'altezza e la
pendenza di quello continuo (Donelan, Hamilton e Hui), le lenti delle lame mettono il fuoco nella fascia
chiesta, col vento si muovono solo le onde corte. Il blocco dati, il layout `#define`/costanti e i dati della
pagina dal vivo descrivono le stesse onde, e i file generati in `examples/` sono quelli dello script con la
configurazione di default (rigenerati dopo ogni modifica).
"""

from __future__ import annotations

import importlib.util
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


@pytest.fixture(scope="module")
def sea():
    """Lo script come modulo (scripts/ non è un pacchetto)."""
    spec = importlib.util.spec_from_file_location("snell_sea", ROOT / "scripts" / "snell_sea.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["snell_sea"] = mod  # le dataclass lo cercano in sys.modules
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def base(sea):
    cfg = sea.SeaConfig()
    wv, out = sea.run(cfg)
    return cfg, wv, out


def _defines(text: str) -> dict[str, str]:
    return dict(re.findall(r"^#define (\w+) (.+)$", text, flags=re.M))


def _consts(text: str, name: str) -> np.ndarray:
    """Le righe di `const vecN NAME[SW_WAVES] = vecN[SW_WAVES](...)` come matrice."""
    body = re.search(rf"const vec\d {name}\[SW_WAVES\] = vec\d\[SW_WAVES\]\((.*?)\n\);", text, flags=re.S)
    assert body, f"{name} missing from the layout"
    return np.array([[float(x) for x in row.split(",")] for row in re.findall(r"vec\d\(([^)]*)\)", body[1])])


def test_stesso_seed_stesse_onde_seed_diverso_onde_diverse(sea, base) -> None:
    cfg, _, out = base
    _, again = sea.run(sea.SeaConfig())
    assert np.array_equal(out.texels, again.texels) and out.defines == again.defines
    _, other = sea.run(sea.SeaConfig(seed=8))
    assert not np.allclose(out.consts["SW_K"][1], other.consts["SW_K"][1]), "a different seed must change the sea"


def test_onde_di_acqua_profonda_con_loop_chiuso(sea, base) -> None:
    """Al rallentatore s ogni onda scorre con s ω = 2π m / T, m intero, e k = ω² / g con la ω vera: dopo T ogni
    onda torna dov'era."""
    cfg, wv, _ = base
    assert 0.0 < cfg.time_scale < 1.0
    w_loop = cfg.time_scale * wv.omega
    assert np.allclose(w_loop, 2.0 * math.pi * wv.m / cfg.period, rtol=1e-12)
    assert np.allclose(wv.k, wv.omega**2 / sea.G, rtol=1e-12)
    assert len(set(wv.m.tolist())) == len(wv.m), "two waves on the same frequency"
    # la superficie all'istante T è quella all'istante 0 (a meno dell'arrotondamento)
    x = np.array([3.7, -1.2])
    kx, kz = wv.k * np.cos(wv.heading), wv.k * np.sin(wv.heading)

    def h(t: float) -> float:
        return float((wv.amp * np.sin(kx * x[0] + kz * x[1] - w_loop * t + wv.phase)).sum())

    assert abs(h(cfg.period) - h(0.0)) < 1e-9
    assert abs(h(0.01) - h(0.0)) > 1e-5, "the surface does not move"


def test_spettro_di_un_mare_di_costa(sea, base) -> None:
    """Il mare di vento discreto ha l'altezza significativa e la pendenza dello spettro continuo; picco e lunghezze
    d'onda sono quelli di una brezza tesa su un paio di km."""
    cfg, wv, out = base
    st = out.stats
    par = sea.dhh_params(cfg.wind, cfg.fetch)
    assert st["peak_wavelength_m"] == pytest.approx(2.0 * math.pi * sea.G / par["wp"] ** 2)
    assert 1.0 < st["peak_wavelength_m"] < 5.0 and 0.05 < st["hs_wind_m"] < 0.3
    assert st["hs_wind_discrete_m"] == pytest.approx(st["hs_wind_m"], rel=0.15)
    assert 0.8 < st["slope_captured"] < 1.2, f"the waves carry {st['slope_captured']:.2f} of the spectrum's slope"
    lam = 2.0 * math.pi / wv.k
    assert lam.min() >= cfg.lambda_min * 0.95 and lam.max() > 40.0, "from short ripples to the swell"
    # mare lungo: le due onde più lunghe, con l'altezza chiesta
    sw = wv.swell
    assert sw.sum() == 2 and lam[sw].min() > lam[~sw].max()
    assert 2.0 * math.sqrt(2.0) * math.sqrt((wv.amp[sw] ** 2).sum()) == pytest.approx(cfg.swell_hs)


def test_lenti_delle_lame(sea, base) -> None:
    """Le prime `caustic` onde sono le più curve fra quelle lunghe quanto chiesto (lame larghe e lente), e
    nessuna è mare lungo; il fuoco è 1 / (β k² a)."""
    cfg, wv, out = base
    c = wv.caustic
    lo, hi = cfg.lens_band
    lam = 2.0 * math.pi / wv.k
    assert np.all((lam[:c] >= lo) & (lam[:c] <= hi)) and not wv.swell[:c].any()
    assert np.allclose(wv.focal, 1.0 / (sea.BETA * wv.k**2 * wv.amp))
    curv = wv.k**2 * wv.amp
    eligible = (lam >= lo) & (lam <= hi) & ~wv.swell
    left = curv[c:][eligible[c:]]
    assert left.size == 0 or curv[:c].min() >= left.max(), "a more curved lens was left out"
    assert int(out.defines["SW_CAUSTIC"]) == c


def test_col_vento_si_muovono_solo_le_onde_corte(sea, base) -> None:
    """Risposta 1 sotto il metro, 0 sopra i 3 m e per il mare lungo. Al vento medio le ampiezze sono quelle del
    loop; le onde corte crescono col vento e la retta del loop (pendenza) ha lo stesso segno."""
    cfg, wv, _ = base
    lam = 2.0 * math.pi / wv.k
    assert np.all(wv.respond[lam < cfg.short_wave[0]] == 1.0)
    assert np.all(wv.respond[(lam > cfg.short_wave[1]) | wv.swell] == 0.0)
    a = lambda U: sea.amp_at(wv.omega, wv.d_omega, wv.amp, wv.respond, U, cfg.fetch)  # noqa: E731
    assert np.allclose(a(cfg.wind), wv.amp, rtol=1e-12)
    short = wv.respond == 1.0
    lo, hi = a(0.5 * cfg.wind), a(1.6 * cfg.wind)
    assert np.all(hi[short] > wv.amp[short]) and np.all(lo[short] < wv.amp[short])
    assert np.array_equal(hi[wv.respond == 0.0], wv.amp[wv.respond == 0.0])
    assert np.all(wv.slope[short] > 0.0) and np.all(wv.slope[wv.respond == 0.0] == 0.0)


def test_cielo_al_sole_e_senza_nuvole(sea, base) -> None:
    cfg, _, out = base
    sky = out.texels[int(out.defines["SW_OFF_SKY"]):int(out.defines["SW_CTRL"])]
    assert len(sky) == int(out.defines["SW_KEYS"]) == round(cfg.period * cfg.key_rate)
    assert sky[0, 0] > 0.99, "the poster (t = 0) is in full sun"
    assert sky[:, 0].min() < 0.5 and abs(sky[:, 1].mean() - 1.0) < 1e-9
    _, calm = sea.run(sea.SeaConfig(clouds=False))
    calm_sky = calm.texels[int(calm.defines["SW_OFF_SKY"]):int(calm.defines["SW_CTRL"])]
    assert np.all(calm_sky[:, :2] == 1.0)


def test_blocco_layout_e_dati_dal_vivo_descrivono_le_stesse_onde(sea, base) -> None:
    cfg, wv, out = base
    d = _defines(sea.layout_glsl(cfg, out))
    n = int(d["SW_WAVES"])
    assert n == len(wv.m) and n % 4 == 0 and int(d["SW_AMP_TEX"]) == n // 4
    assert int(d["SW_OFF_AMP"]) == 0 and int(d["SW_OFF_SKY"]) == n // 4
    assert int(d["SW_CTRL"]) == len(out.texels) - 1
    assert out.texels[: n // 4].ravel().tolist() == pytest.approx(wv.amp.tolist())
    assert out.texels[-1].tolist() == [cfg.sun_elevation, cfg.depth, 1.0, 1.0], "control: recorded sky on"
    text = sea.layout_glsl(cfg, out)
    k, w = _consts(text, "SW_K"), _consts(text, "SW_W")
    assert k.shape == (n, 4) and w.shape == (n, 2)
    assert np.allclose(np.hypot(k[:, 0], k[:, 1]), wv.k, rtol=1e-6)
    assert np.allclose(k[:, 2], cfg.time_scale * wv.omega, rtol=1e-6), "the shader scrolls the waves in slow motion"
    assert np.allclose(w[:, 0], 2.0 * math.pi / wv.k, rtol=1e-6)
    live = out.live
    assert live["layout"] == {"amp": 0, "sky": n // 4, "ctrl": len(out.texels) - 1, "waves": n}
    assert np.allclose(live["waves"]["amp"], wv.amp, rtol=1e-7) and np.allclose(live["waves"]["omega"], wv.omega)


def test_file_di_esempio_rigenerati(sea, base) -> None:
    """examples/: dati, layout e dati dal vivo sono quelli dello script (rigenerali dopo ogni modifica), e
    SW_PERIOD è la durata della timeline."""
    cfg, _, out = base
    raw = (EXAMPLES / "snell.data.bin").read_bytes()
    assert np.array_equal(np.frombuffer(raw, dtype="<f4").reshape(-1, 4), out.texels.astype("<f4")), \
        "snell.data.bin out of date: run scripts/snell_sea.py"
    assert (EXAMPLES / "snell_layout.glsl").read_text(encoding="utf-8") == sea.layout_glsl(cfg, out)
    assert json.loads((EXAMPLES / "snell.live.json").read_text(encoding="utf-8")) == json.loads(json.dumps(out.live))
    spec = json.loads((EXAMPLES / "snell.timeline.json").read_text(encoding="utf-8"))
    assert spec["data"] == {"src": "snell.data.bin", "format": "f32"} and spec["loop"] is True
    bars = sum(s["bars"] for s in spec["scenes"])
    assert bars * spec["beats_per_bar"] * 60.0 / spec["bpm"] == pytest.approx(cfg.period)
