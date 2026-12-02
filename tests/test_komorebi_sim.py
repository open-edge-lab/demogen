"""Simulazione di vento e foglie della scena komorebi (`scripts/komorebi_sim.py`).

Su una chioma piccola e un loop corto (circa 2 s): il moto dipende solo dal seed, i numeri sono finiti e
stanno in half float, il loop si chiude senza scatti, le ampiezze sono quelle di una brezza (non un
ramo immobile né un'esplosione), il layout `#define` descrive esattamente il blocco dati. Il cielo (nuvole di
passaggio) è periodico, parte col sole pieno e cambia ogni ~5 s, e il vento lo segue. Gli ultimi test
controllano che i file generati in `examples/` siano coerenti tra loro e con la timeline.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
F16_MAX = 65504.0


@pytest.fixture(scope="module")
def sim():
    """Lo script come modulo (scripts/ non è un pacchetto)."""
    spec = importlib.util.spec_from_file_location("komorebi_sim", ROOT / "scripts" / "komorebi_sim.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["komorebi_sim"] = mod  # le dataclass lo cercano in sys.modules
    spec.loader.exec_module(mod)
    return mod


def _small(sim, **kw):
    base = dict(period=8.0, far_branches=1, twigs_per_branch=(2, 2), near_twigs=2, leaves_far=(4, 5),
                leaves_near=(3, 4), warmup_periods=1, max_modes=5)
    base.update(kw)
    return sim.SimConfig(**base)


@pytest.fixture(scope="module")
def small(sim):
    return sim.run(_small(sim))


def _defines(text: str) -> dict[str, str]:
    return dict(re.findall(r"^#define (\w+) (.+)$", text, flags=re.M))


def _check_layout(d: dict[str, str], n_texels: int) -> None:
    """Il layout descrive il blocco: blocchi in ordine, dimensioni coerenti con conteggi e griglia."""
    offs = [int(d[k]) for k in ("KB_OFF_MODES", "KB_OFF_SKY", "KB_OFF_ELEM", "KB_OFF_LEAF", "KB_OFF_CELL",
                                "KB_OFF_ELIST", "KB_OFF_LLIST", "KB_CTRL")]
    assert offs[0] == 0 and offs == sorted(offs) and offs[-1] == n_texels - 1, f"block offsets {offs} / {n_texels}"
    keys, mq = int(d["KB_KEYS"]), int(d["KB_MQ"])
    assert keys == round(float(d["KB_PERIOD"]) * float(d["KB_RATE"])), "key frames do not span the period"
    assert offs[1] == keys * mq, "modes block size != KB_KEYS * KB_MQ"
    assert offs[2] - offs[1] == keys, "sky block: one texel per key frame"
    assert int(d["KB_ELEM_TEX"]) == 3 + 2 * mq
    assert (offs[3] - offs[2]) % int(d["KB_ELEM_TEX"]) == 0, "elements block is not whole records"
    assert (offs[4] - offs[3]) % 7 == 0, "leaves block is not whole 7-texel records"
    assert offs[5] - offs[4] == int(d["KB_GRID_NX"]) * int(d["KB_GRID_NY"]), "one texel per grid cell"


def test_stesso_seed_stessi_dati_seed_diverso_dati_diversi(sim, small) -> None:
    _, _, a = small
    _, _, b = sim.run(_small(sim))
    assert np.array_equal(a.texels, b.texels) and a.defines == b.defines, "same seed must give the same data"
    _, _, c = sim.run(_small(sim, seed=8))
    same = a.texels.shape == c.texels.shape and np.allclose(a.texels, c.texels)
    assert not same, "a different seed must give a different tree and wind"


def test_dati_finiti_e_in_half_float(small) -> None:
    _, _, out = small
    assert np.isfinite(out.texels).all(), "NaN or Inf in the data block"
    assert np.abs(out.texels).max() < F16_MAX, "values outside the half float range"


def test_loop_chiuso_senza_scatti(small) -> None:
    """Dopo la chiusura l'ultimo campione si raccorda al primo come due campioni vicini qualsiasi."""
    _, rec, out = small
    for name in ("theta", "alpha", "beta"):
        x = getattr(rec, name)
        step = np.abs(np.diff(x, axis=0)).max(axis=0)
        seam = np.abs(x[0] - x[-1])
        worst = float((seam / np.maximum(step, 1e-12)).max())
        assert worst <= 1.0 + 1e-6, f"{name}: loop seam {worst:.2f}x the largest step inside the loop"
        gap = out.stats["loop_gap_rel"][name]
        assert gap < 1.0, f"{name}: the motion did not settle before recording (gap {gap:.2f} std)"


def test_ampiezze_da_brezza(sim, small) -> None:
    _, _, out = small
    bm, fr = out.stats["branch_motion_px"], out.stats["flutter_rms_rad"]
    assert 1.0 < bm["rms"] < 60.0, f"branch sway rms {bm['rms']:.1f} px at 1080p"
    assert bm["max"] < 200.0, f"branch sway peak {bm['max']:.1f} px at 1080p"
    assert 0.02 < fr["twist"] < 0.5, f"leaf twist rms {fr['twist']:.3f} rad"
    assert 0.005 < fr["swing"] < 0.5, f"leaf swing rms {fr['swing']:.3f} rad"
    # i modi bastano a stare nell'errore chiesto (la chioma piccola non arriva al massimo dei modi)
    worst = out.stats["pca_error_px"]["worst_leaf"]
    assert out.stats["modes"] < _small(sim).max_modes and worst <= _small(sim).pca_px, f"PCA error {worst:.2f} px"


def test_cielo_periodico_che_parte_al_sole(sim) -> None:
    """Le nuvole cambiano ogni ~5 s, due tratti vicini sono diversi, il primo (intorno all'istante 0) è sereno,
    il loop si chiude; il vento sale sotto le nuvole e ha media 1. Senza nuvole il cielo è fermo."""
    cfg = sim.SimConfig()
    w = sim.make_weather(cfg)
    n = round(cfg.period / cfg.dt)
    assert w.sun.shape == w.wind.shape == (n,)
    segs = sorted(w.segments, key=lambda g: g["start"])
    starts = [g["start"] for g in segs] + [segs[0]["start"] + cfg.period]
    lengths = np.diff(starts)
    assert len(segs) == 6 and lengths.min() > 3.0 and lengths.max() < 7.0, f"sky segments {lengths}"
    kinds = [g["sky"] for g in segs]
    assert all(kinds[i] != kinds[i - 1] for i in range(len(kinds))) and "cloud" in kinds
    # le nuvole attenuano il sole (le ombre restano): mai buio, mai pieno sotto la nuvola
    assert w.sun[0] > 0.99 and w.sun.max() <= 1.0, "the poster is in full sun"
    assert 0.25 <= w.sun.min() < 0.5, f"the thickest cloud leaves {w.sun.min():.2f} of the sun"
    assert abs(w.wind.mean() - 1.0) < 1e-9
    # seam: il campione dopo l'ultimo (il primo) è vicino come due campioni vicini qualsiasi
    for x in (w.sun, w.wind):
        assert abs(x[0] - x[-1]) <= np.abs(np.diff(x)).max() + 1e-12
    assert np.corrcoef(1.0 - w.sun, w.wind)[0, 1] > 0.7, "the wind does not freshen under the clouds"
    calm = sim.make_weather(sim.SimConfig(clouds=False))
    assert np.all(calm.sun == 1.0) and np.all(calm.wind == 1.0)


def test_layout_descrive_il_blocco(sim, small) -> None:
    _, _, out = small
    text = sim.layout_glsl(_small(sim), out.defines)
    _check_layout(_defines(text), len(out.texels))


def test_file_di_esempio_coerenti_con_timeline() -> None:
    """examples/: il .bin ha la dimensione che il layout dice, KB_PERIOD è la durata della timeline."""
    spec = json.loads((EXAMPLES / "komorebi.timeline.json").read_text(encoding="utf-8"))
    raw = (EXAMPLES / spec["data"]["src"]).read_bytes()
    assert spec["data"]["format"] == "f16" and len(raw) % 8 == 0
    texels = np.frombuffer(raw, dtype="<f2").reshape(-1, 4)
    assert np.isfinite(texels).all()
    d = _defines((EXAMPLES / "komorebi_layout.glsl").read_text(encoding="utf-8"))
    _check_layout(d, len(texels))
    bars = sum(s["bars"] for s in spec["scenes"])
    duration = bars * spec["beats_per_bar"] * 60.0 / spec["bpm"]
    assert float(d["KB_PERIOD"]) == pytest.approx(duration), "KB_PERIOD must equal the timeline length"
    # cielo: il sole del blocco è quello che legge la pagina; il tremolio è più forte dove il vento rinforza
    sky = texels[int(d["KB_OFF_SKY"]):int(d["KB_OFF_ELEM"])].astype(np.float64)
    weather = json.loads((EXAMPLES / "komorebi.live.json").read_text(encoding="utf-8"))["weather"]
    assert np.allclose(sky[:, 0], weather["sun"], atol=2e-3), "sky block and live data disagree on the sun"
    for col in (1, 2):
        assert np.corrcoef(sky[:, col], np.asarray(weather["wind"]) ** 2)[0, 1] > 0.7, "flutter ignores the wind"
