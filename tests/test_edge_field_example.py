"""Esempio "edge field" (examples/edge_field.timeline.json, examples/web/edge-field.html): sfondo di una hero che
risponde al puntatore e allo scroll.

A riposo (anteprime, gate, poster) deve essere un fondo discreto completo, e il puntatore deve accendere i
puntini lì dove sta. La pagina porta il payload inline e il poster: devono restare allineati ai sorgenti
(il poster è il primo frame, che il player sostituisce con una dissolvenza: se non combacia, si vede).
"""

from __future__ import annotations

import io
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image

from demogen.bundle.build import build_payload

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
PAGE = EXAMPLES / "web" / "edge-field.html"
POSTER = EXAMPLES / "web" / "edge-field.poster.webp"
W, H = 640, 360


def _payload() -> dict:
    spec = json.loads((EXAMPLES / "edge_field.timeline.json").read_text(encoding="utf-8"))
    return build_payload(spec, EXAMPLES, do_minify=True)


def _rgb(png: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGB"), dtype=np.float64) / 255


def _luma(rgb: np.ndarray) -> np.ndarray:
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


def test_payload_inline_e_poster_nella_pagina() -> None:
    html = PAGE.read_text(encoding="utf-8")
    m = re.search(r'<demogen-player id="hero-bg"([^>]*)>\s*<script type="application/json">(.*?)</script>', html, re.S)
    assert m, "inline payload missing"
    assert json.loads(m[2]) == _payload(), "inline payload out of date: regenerate it (examples/web/README.md)"
    assert 'poster="edge-field.poster.webp"' in m[1] and "pointer-events: none" in html
    with Image.open(POSTER) as img:
        assert img.format == "WEBP" and img.size == (1280, 720)
    assert POSTER.stat().st_size < 40_000


def test_a_riposo_discreto_e_il_poster_e_il_primo_frame(harness) -> None:
    payload = _payload()
    assert harness.load(payload)["ok"]
    period = payload["meta"]["duration_s"]
    first, mid, last = (_rgb(p) for p in harness.capture([0.0, 13.0, round(period - 1 / 60, 4)], 1280, 720))
    for rgb in (first, mid):
        lum = _luma(rgb)
        assert lum.min() >= 0.02 and lum.mean() < 0.045, (lum.min(), lum.mean())
        assert 0.002 < float((lum > 0.06).mean()) < 0.08  # puntini sopra il fondo, non troppi
    assert float(np.abs(first - mid).max()) > 0.02  # respira
    assert float(np.abs(first - last).mean()) < 0.005  # loop senza giunture
    poster = np.asarray(Image.open(POSTER).convert("RGB"), dtype=np.float64) / 255
    diff = float(np.abs(poster - first).mean())
    assert diff < 0.01, f"poster out of date ({diff:.4f}): uv run demogen poster examples/edge_field.timeline.json"


def test_il_puntatore_accende_i_puntini_dove_sta(harness) -> None:
    # nell'harness uMouse è a riposo: qui un #define lo fissa sopra la hero, a 1/4 da sinistra e a metà altezza
    payload = _payload()
    src = payload["scenes"]["field"]
    payload["scenes"]["field"] = f"#define uMouse vec4({W * 0.25:.1f}, {H * 0.5:.1f}, 1.0, 0.0)\n" + src
    assert harness.load(payload)["ok"]
    near = _rgb(harness.capture([0.0], W, H)[0])
    assert harness.load(_payload())["ok"]  # stesso tempo, uMouse a riposo
    calm = _rgb(harness.capture([0.0], W, H)[0])
    box = (slice(H // 2 - 40, H // 2 + 40), slice(W // 4 - 40, W // 4 + 40))
    far = (slice(H // 2 - 40, H // 2 + 40), slice(3 * W // 4 - 40, 3 * W // 4 + 40))
    cyan = lambda a: float(((a[..., 1] + a[..., 2]) / 2 - a[..., 0]).max())  # noqa: E731
    assert cyan(near[box]) > cyan(calm[box]) + 0.2, (cyan(near[box]), cyan(calm[box]))
    assert abs(_luma(near[far]).mean() - _luma(calm[far]).mean()) < 0.003  # lontano dal puntatore non cambia
