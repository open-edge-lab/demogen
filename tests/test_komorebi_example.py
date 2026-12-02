"""Esempio "komorebi" (examples/komorebi.timeline.json): ombre di foglie mosse dal vento su un muro in luce
di golden hour, dal blocco dati che scrive `scripts/komorebi_sim.py`.

Il muro deve essere in buona parte al sole ma con ombre vere (né tutto chiaro né tutto scuro), la luce calda
(R > G > B dove batte il sole, anche nelle ombre il rosso resta sopra il blu), le foglie si muovono e il loop
di 32 s si chiude senza scatti: l'ultimo fotogramma si raccorda al primo come due fotogrammi vicini qualsiasi.
Il blocco dati viaggia nel payload, che deve restare sotto il gate di 48 KB gzip.
"""

from __future__ import annotations

import gzip
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image

from demogen.bundle.build import build_payload

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
W, H = 480, 270
LUMA = np.array([0.2126, 0.7152, 0.0722])


def _rgb(png: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGB"), dtype=np.float64) / 255


def test_muro_al_sole_con_ombre_calde_che_si_muovono_in_loop(harness) -> None:
    spec = json.loads((EXAMPLES / "komorebi.timeline.json").read_text(encoding="utf-8"))
    payload = build_payload(spec, EXAMPLES, do_minify=True)
    assert payload["meta"]["loop"] is True and payload["meta"]["duration_s"] == 32.0
    assert payload["data"]["format"] == "f16" and payload["data"]["texels"] > 0
    gz = len(gzip.compress(json.dumps(payload).encode(), 9))
    assert gz <= 48 * 1024, f"payload {gz} B gzip > 48 KB"
    period = payload["meta"]["duration_s"]
    res = harness.load(payload)
    assert res["ok"], "\n".join(res["errors"])[:1500]

    times = [0.0, 1.0, 9.0, 9.0 + 1 / 60, 17.0, 25.0, round(period - 1 / 60, 4)]
    frames = [_rgb(png) for png in harness.capture(times, W, H)]
    for t, im in zip(times, frames, strict=True):
        lum = im @ LUMA
        lit, shade = lum > 0.6, lum < 0.45
        assert 0.15 < lit.mean() < 0.85, f"t={t}: sunlit fraction {lit.mean():.3f}"
        assert shade.mean() > 0.04, f"t={t}: almost no leaf shadow ({shade.mean():.3f} of the wall)"
        r, g, b = im[lit].mean(axis=0)
        assert r > g + 0.08 and g > b + 0.15, f"t={t}: sunlight not warm (rgb {r:.2f} {g:.2f} {b:.2f})"
        r, _, b = im[shade].mean(axis=0)
        assert r > b, f"t={t}: shadows turned blue (r {r:.2f}, b {b:.2f})"

    lum = [im @ LUMA for im in frames]
    moved = float(np.abs(lum[0] - lum[1]).mean())
    assert moved > 0.01, f"the leaves do not move: mean change between t=0 and t=1 is {moved:.4f}"
    step = float(np.abs(lum[2] - lum[3]).mean())  # un fotogramma a 60 fps dentro il loop
    seam = float(np.abs(lum[-1] - lum[0]).mean())
    assert seam < max(2.0 * step, 0.002), f"loop seam {seam:.4f} vs {step:.4f} between two frames inside the loop"
