"""Esempio "snell window" (examples/snell.timeline.json): sott'acqua, lo sguardo verso la superficie, dalle onde
che scrive `scripts/snell_sea.py`; e la sua vista in giù (examples/snell_deep.timeline.json), sullo stesso mare.

L'acqua è blu (B > G > R, il rosso quasi spento), in alto la finestra di Snell è più chiara del fondo, il mare si
muove e il loop di 30 s si chiude senza scatti. Le lame di luce si misurano su quello che aggiunge il sole: la
scena col sole meno la stessa scena con la luce a zero (texel di controllo riscritto come fa la pagina). Nella
metà bassa, lontano dalla finestra, quel contributo deve avere la struttura delle lame lungo le righe (con la
caustica spenta resta circa un terzo), anche sotto la nuvola, dove il sole aggiunge meno. Il blocco dati viaggia
nel payload, che deve restare sotto il gate di 48 KB gzip.

Vista in giù: acqua blu che scurisce verso il fondo, loop senza giunture, e lame sottili. Si misura la struttura
fine (scarto dalla media mobile larga 9 px) di quello che aggiunge il sole; togliendo le lenti (ampiezze delle 8
onde più curve a zero) deve quasi sparire.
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


def _blades(lum: np.ndarray, width: int = 41, rows: tuple[float, float] = (0.55, 0.95)) -> float:
    """Struttura lungo le righe (di default la metà bassa): scarto dalla media mobile larga `width` px, mediana
    sulle righe."""
    k = np.ones(width) / width
    out = []
    for y in range(int(rows[0] * H), int(rows[1] * H), 6):
        row = lum[y]
        out.append((row - np.convolve(np.pad(row, width // 2, mode="edge"), k, "valid")).std())
    return float(np.median(out))


def test_acqua_blu_con_finestra_e_lame_che_si_muovono_in_loop(harness) -> None:
    spec = json.loads((EXAMPLES / "snell.timeline.json").read_text(encoding="utf-8"))
    payload = build_payload(spec, EXAMPLES, do_minify=True)
    assert payload["meta"]["loop"] is True and payload["meta"]["duration_s"] == 30.0
    assert payload["data"]["format"] == "f32" and payload["data"]["texels"] > 0
    gz = len(gzip.compress(json.dumps(payload).encode(), 9))
    assert gz <= 48 * 1024, f"payload {gz} B gzip > 48 KB"
    period = payload["meta"]["duration_s"]
    res = harness.load(payload)
    assert res["ok"], "\n".join(res["errors"])[:1500]

    live = json.loads((EXAMPLES / "snell.live.json").read_text(encoding="utf-8"))
    sun = np.asarray(live["weather"]["sun"])
    assert sun[0] > 0.97, "t = 0 is not in full sun any more: pick other times"
    cloudy = float(np.argmin(sun)) / live["weather"]["rate"]
    times = [0.0, 1.0, 9.0, 9.0 + 1 / 60, round(period - 1 / 60, 4)]
    frames = [_rgb(png) for png in harness.capture([*times, cloudy], W, H)]
    covered = frames.pop()
    for t, im in zip([*times, cloudy], [*frames, covered], strict=True):
        r, g, b = im.reshape(-1, 3).mean(axis=0)
        assert b > g > 2.0 * r, f"t={t}: not sea blue (rgb {r:.2f} {g:.2f} {b:.2f})"
        lum = im @ LUMA
        top, bottom = lum[: H // 3].mean(), lum[2 * H // 3:].mean()
        assert top > 1.4 * bottom, f"t={t}: the window above ({top:.2f}) is not brighter than the deep ({bottom:.2f})"
        assert 0.1 < lum.mean() < 0.8, f"t={t}: mean luma {lum.mean():.2f}"

    lum = [im @ LUMA for im in frames]
    moved = float(np.abs(lum[0] - lum[1]).mean())
    assert moved > 0.01, f"the sea does not move: mean change between t=0 and t=1 is {moved:.4f}"
    step = float(np.abs(lum[2] - lum[3]).mean())  # un fotogramma a 60 fps dentro il loop
    seam = float(np.abs(lum[-1] - lum[0]).mean())
    assert seam < max(2.0 * step, 0.002), f"loop seam {seam:.4f} vs {step:.4f} between two frames inside the loop"

    # lame: quello che aggiunge il sole (luce a zero e cielo registrato spento nel texel di controllo)
    ctrl = live["layout"]["ctrl"]

    def sun_adds(t: float, im: np.ndarray) -> np.ndarray:
        harness.page.evaluate("(o) => window.__demogen.setData(o)",
                              {"offset": ctrl, "values": [live["sun_elevation"], live["depth"], 0.0, 0.0]})
        dark = _rgb(harness.capture([t], W, H)[0]) @ LUMA
        harness.page.evaluate("(o) => window.__demogen.setData(o)",
                              {"offset": ctrl, "values": [live["sun_elevation"], live["depth"], 1.0, 1.0]})
        return im @ LUMA - dark

    clear, cloud = sun_adds(0.0, frames[0]), sun_adds(cloudy, covered)
    low = slice(int(0.55 * H), int(0.95 * H))
    # lame larghe e morbide: 0,018-0,026 sul blocco di oggi, senza lenti (curvatura a zero) 0,004-0,009
    for name, d in (("full sun", clear), ("cloud", cloud)):
        assert _blades(d) > 0.013, f"{name}: no blades of light in the deep ({_blades(d):.4f})"
    assert cloud[low].mean() < 0.85 * clear[low].mean(), "the cloud does not dim the light in the water"


def test_vista_in_giu_lame_sottili_nel_blu(harness) -> None:
    spec = json.loads((EXAMPLES / "snell_deep.timeline.json").read_text(encoding="utf-8"))
    payload = build_payload(spec, EXAMPLES, do_minify=True)
    assert payload["meta"]["loop"] is True and payload["meta"]["duration_s"] == 30.0
    gz = len(gzip.compress(json.dumps(payload).encode(), 9))
    assert gz <= 48 * 1024, f"payload {gz} B gzip > 48 KB"
    period = payload["meta"]["duration_s"]
    res = harness.load(payload)
    assert res["ok"], "\n".join(res["errors"])[:1500]

    times = [0.0, 1.0, 9.0, 9.0 + 1 / 60, round(period - 1 / 60, 4)]
    frames = [_rgb(png) for png in harness.capture(times, W, H)]
    for t, im in zip(times, frames, strict=True):
        r, g, b = im.reshape(-1, 3).mean(axis=0)
        assert b > g > 2.0 * r, f"t={t}: not sea blue (rgb {r:.2f} {g:.2f} {b:.2f})"
        lum = im @ LUMA
        top, bottom = lum[: H // 3].mean(), lum[2 * H // 3:].mean()
        assert bottom < top, f"t={t}: the deep below ({bottom:.2f}) is not darker than the water ahead ({top:.2f})"
        assert 0.05 < lum.mean() < 0.6, f"t={t}: mean luma {lum.mean():.2f}"
    lum = [im @ LUMA for im in frames]
    moved = float(np.abs(lum[0] - lum[1]).mean())
    assert moved > 0.005, f"the blades do not move: mean change between t=0 and t=1 is {moved:.4f}"
    step = float(np.abs(lum[2] - lum[3]).mean())
    seam = float(np.abs(lum[-1] - lum[0]).mean())
    assert seam < max(2.0 * step, 0.002), f"loop seam {seam:.4f} vs {step:.4f} between two frames inside the loop"

    live = json.loads((EXAMPLES / "snell.live.json").read_text(encoding="utf-8"))
    L = live["layout"]

    def put(offset: int, values: list[float]) -> None:
        harness.page.evaluate("(o) => window.__demogen.setData(o)", {"offset": offset, "values": values})

    def sun_adds() -> np.ndarray:
        lit = _rgb(harness.capture([0.0], W, H)[0]) @ LUMA
        put(L["ctrl"], [live["sun_elevation"], live["depth"], 0.0, 0.0])
        dark = _rgb(harness.capture([0.0], W, H)[0]) @ LUMA
        put(L["ctrl"], [live["sun_elevation"], live["depth"], 1.0, 1.0])
        return lit - dark

    def fine(d: np.ndarray) -> float:
        return _blades(d, 9, (0.1, 0.9))

    blades = fine(sun_adds())
    put(L["amp"], [0.0] * 8)  # le lenti sono le prime 8 onde: due texel di ampiezze
    flat = fine(sun_adds())
    put(L["amp"], live["waves"]["amp"][:8])
    # sul blocco di oggi 0,025 con le lenti, 0,0013 senza
    assert blades > 0.015, f"no thin blades of light ({blades:.4f})"
    assert blades > 8 * flat, f"the blades ({blades:.4f}) barely beat the water without lenses ({flat:.4f})"
