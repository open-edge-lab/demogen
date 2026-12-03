"""Mare dal vivo di snell window (examples/web/snell-live.js, examples/web/snell.html).

La pagina non simula nulla per passi: le onde sono analitiche nello shader, e lei riscrive nel blocco dati solo
le ampiezze (col vento scelto, con lo stesso spettro di `scripts/snell_sea.py`) e il texel di controllo (altezza
del sole, profondità, luce, cielo registrato spento). Qui si controlla che:
- i file generati siano coerenti fra loro (layout, texel di controllo, dati delle onde inline nella pagina);
- le ampiezze calcolate in JavaScript (in Node) siano quelle di `amp_at` in Python per ogni vento;
- il loop del cielo del pannello si comporti come un player (come in komorebi): in riproduzione vento e luce
  seguono le nuvole registrate, in pausa si fermano, a mano si cambiano (e il loop si ferma), play lo riprende;
  sole e profondità non toccano il loop; le onde corte raggiungono il vento in circa un secondo;
- quello che la pagina scrive all'avvio disegni lo stesso fotogramma del poster (t = 0 del loop), e luce,
  altezza del sole e profondità cambino l'immagine come dicono;
- le due viste della pagina (in su e in giù) portino i payload di oggi con lo stesso mare, e lo script scriva gli
  stessi dati in tutti i player, anche in quello che arriva dopo.
"""

from __future__ import annotations

import importlib.util
import io
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from demogen.bundle.build import build_payload

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
WEB = EXAMPLES / "web"
LIVE_JS = WEB / "snell-live.js"
W, H = 480, 270
LUMA = np.array([0.2126, 0.7152, 0.0722])

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node non installato")


def _spec() -> dict:
    return json.loads((EXAMPLES / "snell.live.json").read_text(encoding="utf-8"))


def _sea():
    spec = importlib.util.spec_from_file_location("snell_sea", ROOT / "scripts" / "snell_sea.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["snell_sea"] = mod
    spec.loader.exec_module(mod)
    return mod


def _node(script: str) -> dict:
    """Esegue uno script Node con l'API della pagina e spec già caricati; ritorna il JSON stampato."""
    head = (f"const {{ start, skyAt, ampAt, dhhParams, Writer }} = require({json.dumps(str(LIVE_JS))});\n"
            f"const spec = JSON.parse(require('fs').readFileSync({json.dumps(str(EXAMPLES / 'snell.live.json'))}, "
            "'utf8'));\n")
    r = subprocess.run(["node", "-e", head + script], capture_output=True, text=True, timeout=120, cwd=ROOT)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def _defines() -> dict[str, str]:
    text = (EXAMPLES / "snell_layout.glsl").read_text(encoding="utf-8")
    return dict(re.findall(r"^#define (\w+) (.+)$", text, flags=re.M))


def test_file_dal_vivo_coerenti() -> None:
    spec = _spec()
    L, d = spec["layout"], _defines()
    assert (L["amp"], L["sky"], L["ctrl"], L["waves"]) == (int(d["SW_OFF_AMP"]), int(d["SW_OFF_SKY"]),
                                                           int(d["SW_CTRL"]), int(d["SW_WAVES"]))
    assert L["amp"] == 0 and L["sky"] == L["waves"] // 4, "the amplitudes come first, 4 per texel"
    texels = np.frombuffer((EXAMPLES / "snell.data.bin").read_bytes(), dtype="<f4").reshape(-1, 4)
    assert len(texels) == L["ctrl"] + 1
    assert texels[L["ctrl"]].tolist() == [spec["sun_elevation"], spec["depth"], 1.0, 1.0], \
        "control texel: sun height, depth, light 1 and the recorded sky in the loop"
    assert np.allclose(texels[: L["sky"]].ravel(), spec["waves"]["amp"], rtol=1e-7)
    assert spec["period"] == float(d["SW_PERIOD"]) and spec["weather"]["rate"] == float(d["SW_RATE"])
    assert len(spec["weather"]["wind"]) == len(spec["weather"]["sun"]) == int(d["SW_KEYS"])
    assert spec["wind_min"] < spec["wind"] < spec["wind_max"]
    assert spec["sun_min"] < spec["sun_elevation"] < spec["sun_max"]
    assert spec["depth_min"] < spec["depth"] < spec["depth_max"]

    # la pagina porta le stesse onde, lo script e il pannello
    html = (WEB / "snell.html").read_text(encoding="utf-8")
    m = re.search(r'<script type="application/json" id="sw-live">(.*?)</script>', html, flags=re.S)
    assert m and json.loads(m[1]) == spec, "inline live data out of date: regenerate it (examples/web/README.md)"
    assert '<script src="snell-live.js"></script>' in html and "SnellLive.start(" in html
    for needle in ('id="sw-play"', 'id="sw-loop"', 'id="sw-wind"', 'id="sw-light"', 'id="sw-sun"', 'id="sw-depth"'):
        assert needle in html


def test_due_viste_con_i_payload_di_oggi() -> None:
    """In su il player della pagina, in giù quello nel <template>: payload uguali a un bundle fresco delle due
    timeline, con lo stesso blocco dati (lo stesso mare), e l'interruttore nel pannello."""
    html = (WEB / "snell.html").read_text(encoding="utf-8")
    up = re.search(r'<demogen-player id="sea"[^>]*>\s*<script type="application/json">(.*?)</script>', html, flags=re.S)
    down = re.search(r'<template id="sw-down-tpl">\s*<demogen-player id="sea-down"[^>]*>\s*'
                     r'<script type="application/json">(.*?)</script>', html, flags=re.S)
    assert up and down, "the page should hold the view looking up and, in a <template>, the one looking down"
    for m, name in ((up, "snell"), (down, "snell_deep")):
        spec = json.loads((EXAMPLES / f"{name}.timeline.json").read_text(encoding="utf-8"))
        stale = f"inline payload of {name} out of date: regenerate it (examples/web/README.md)"
        assert json.loads(m[1]) == build_payload(spec, EXAMPLES, do_minify=True), stale
    assert json.loads(up[1])["data"] == json.loads(down[1])["data"], "the two views must show the same sea"
    assert 'id="sw-view"' in html and 'data-view="up"' in html and 'data-view="down"' in html
    assert "live.add(" in html


@needs_node
def test_stessi_dati_a_tutti_i_player() -> None:
    """start() con due player finti e add() di un terzo più tardi: tutti ricevono onde e controllo uguali; il loop
    avanza finché uno è in riproduzione e si vede, e si ferma quando sono tutti sospesi."""
    out = _node("""
let cb = null;
globalThis.requestAnimationFrame = (f) => { cb = f; return 1; };
globalThis.cancelAnimationFrame = () => {};
const fake = (playing, suspended) => ({ isPlaying: playing, suspended, amp: null, ctrl: null, seeks: 0,
  currentTime: () => 3, seek() { this.seeks++; },
  setData(o, v) {
    if (o === spec.layout.ctrl) this.ctrl = Array.from(v);
    else if (o === spec.layout.amp) this.amp = Array.from(v);
  } });
const a = fake(true, false), b = fake(true, true);
const live = start([a, b], spec);
let now = 0;
const run = (s) => { for (let i = 0; i < Math.round(s * 60); i++) { now += 1000 / 60; cb(now); } };
const r = {};
run(1); r.t1 = live.time;
live.setWind(8); live.setSun(40); run(2);
const c = fake(true, true);
live.add(c); run(0.05);
r.same = JSON.stringify([a.amp, a.ctrl]) === JSON.stringify([b.amp, b.ctrl]) &&
         JSON.stringify([a.amp, a.ctrl]) === JSON.stringify([c.amp, c.ctrl]);
r.ctrl = c.ctrl; r.players = live.stats().players;
live.play(); a.suspended = true; const t0 = live.time; run(1); r.allHidden = live.time - t0;
b.suspended = false; run(1); r.oneShown = live.time - t0;
console.log(JSON.stringify(r));
""")
    assert abs(out["t1"] - 1.0) < 0.03, "the loop does not play with one player visible"
    assert out["same"] and out["players"] == 3, "every player must get the same waves and control"
    assert out["ctrl"][:2] == pytest.approx([40, _spec()["depth"]]), "a player added later misses the control texel"
    assert out["allHidden"] == 0, "the sky loop moves while no view is on screen"
    assert abs(out["oneShown"] - 1.0) < 0.03, "the sky loop does not resume with the other view"


@needs_node
def test_ampiezze_in_javascript_come_in_python() -> None:
    spec = _spec()
    winds = [spec["wind_min"], 2.8, spec["wind"], 7.3, spec["wind_max"]]
    out = _node(f"""
const W = {json.dumps(winds)};
console.log(JSON.stringify({{ amp: W.map((u) => Array.from(ampAt(spec, u))),
  par: W.map((u) => dhhParams(u, spec.fetch)) }}));
""")
    sea, wv = _sea(), spec["waves"]
    for u, got, par in zip(winds, out["amp"], out["par"], strict=True):
        want = sea.amp_at(np.asarray(wv["omega"]), np.asarray(wv["d_omega"]), np.asarray(wv["amp"]),
                          np.asarray(wv["respond"]), u, spec["fetch"])
        assert np.allclose(got, want, rtol=1e-12, atol=0), f"wind {u}: JS amplitudes differ from snell_sea.amp_at"
        p = sea.dhh_params(u, spec["fetch"])
        assert all(abs(par[k] - p[k]) <= 1e-12 * abs(p[k]) for k in p), f"wind {u}: spectrum parameters differ"
    # vento medio: le ampiezze del loop; vento forte: onde corte più alte, mare lungo uguale
    assert np.allclose(out["amp"][2], wv["amp"], rtol=1e-12)
    short = np.asarray(wv["respond"]) == 1.0
    assert np.all(np.asarray(out["amp"][-1])[short] > np.asarray(wv["amp"])[short])
    swell = np.asarray(wv["swell"])
    assert np.array_equal(np.asarray(out["amp"][-1])[swell], np.asarray(wv["amp"])[swell])


@needs_node
def test_loop_del_cielo_come_un_player() -> None:
    """start() con un player finto e requestAnimationFrame a mano, 60 fotogrammi al secondo."""
    out = _node("""
let cb = null;
globalThis.requestAnimationFrame = (f) => { cb = f; return 1; };
globalThis.cancelAnimationFrame = () => {};
let amp = null, ctrl = null, seeks = 0;
const fake = { isPlaying: true, suspended: false, currentTime: () => 3, seek() { seeks++; },
  setData(o, v) {
    if (o === spec.layout.ctrl) ctrl = Array.from(v);
    else if (o === spec.layout.amp) amp = Array.from(v);
  } };
const live = start(fake, spec);
let now = 0;
const run = (s) => { for (let i = 0; i < Math.round(s * 60); i++) { now += 1000 / 60; cb(now); } };
const snap = () => {
  const s = skyAt(spec, live.time);
  return { t: live.time, playing: live.playing, wind: live.wind, sea: live.sea, light: live.light, sun: live.sun,
           depth: live.depth, ctrl, amp,
           want: [Math.min(Math.max(spec.wind * s.wind, spec.wind_min), spec.wind_max), s.sun],
           ampSea: Array.from(new Float32Array(ampAt(spec, live.sea))) };
};
const r = {};
run(0.02); r.first = snap();
run(1); r.start = snap();
live.seek(21); run(1.5); r.cloud = snap();
live.pause(); const t0 = live.time; run(1); r.paused = snap(); r.pausedT0 = t0;
live.setWind(9); live.setLight(1.3); run(0.25); r.early = snap(); run(5); r.hand = snap();
live.play(); live.setSun(30); live.setDepth(12); run(1.5); r.again = snap();
live.setSun(120); live.setDepth(0); r.clamped = snap();
live.setLight(0.8); r.touched = snap();
fake.isPlaying = false; const s0 = seeks; live.setWind(2); run(0.05); r.still = snap(); r.redraws = seeks - s0;
console.log(JSON.stringify(r));
""")
    spec = _spec()
    near = lambda a, b, tol: abs(a - b) <= tol  # noqa: E731
    fi = out["first"]
    assert near(fi["wind"], fi["want"][0], 1e-3) and fi["sea"] == fi["wind"], "the page starts from the loop at t=0"
    assert fi["ctrl"] == pytest.approx([spec["sun_elevation"], spec["depth"], fi["light"], 0.0], abs=1e-5)
    st, cl = out["start"], out["cloud"]
    assert st["playing"] and near(st["t"], 1.0, 0.03), "the sky loop does not play from 0"
    assert near(st["wind"], st["want"][0], 1e-6) and near(st["light"], st["want"][1], 1e-6)
    assert near(cl["t"], 22.5, 0.03) and cl["want"][1] < 0.6, "seek to 21 s should land under a cloud"
    assert near(cl["wind"], cl["want"][0], 0.01) and near(cl["light"], cl["want"][1], 0.01), "sliders lag the loop"
    assert near(cl["ctrl"][2], cl["light"], 1e-3) and cl["ctrl"][3] == 0, "the page writes the light itself"
    pa = out["paused"]
    assert not pa["playing"] and pa["t"] == out["pausedT0"], "the loop moves while paused"
    early, hd = out["early"], out["hand"]
    assert not hd["playing"] and hd["wind"] == 9 and hd["light"] == 1.3 and near(hd["ctrl"][2], 1.3, 1e-5)
    assert early["sea"] < 0.5 * (9 + pa["wind"]) + 1, "the short waves jump to the wind instead of following it"
    assert near(hd["sea"], 9, 0.05), f"after 5 s the waves have not reached the wind ({hd['sea']:.2f})"
    assert hd["amp"] == pytest.approx(hd["ampSea"], rel=1e-6), "amplitudes written are not ampAt(sea)"
    ag = out["again"]
    assert ag["playing"], "sun and depth must not pause the loop"
    assert near(ag["light"], ag["want"][1], 0.01) and near(ag["wind"], ag["want"][0], 0.02)
    assert ag["ctrl"][:2] == pytest.approx([30, 12]) and (ag["sun"], ag["depth"]) == (30, 12)
    cp = out["clamped"]
    assert (cp["sun"], cp["depth"]) == (spec["sun_max"], spec["depth_min"])
    assert not out["touched"]["playing"], "moving the light slider must pause the loop"
    still = out["still"]
    assert still["sea"] == 2 and out["redraws"] >= 1, "with the player paused a change must show at once"


def _rgb(png: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGB"), dtype=np.float64) / 255


@needs_node
def test_avvio_come_il_poster_e_cursori(harness) -> None:
    """All'avvio la pagina scrive le ampiezze esatte col vento di t = 0 (il loop usa la loro retta) e spegne il
    cielo registrato: il fotogramma è quasi quello del poster. Luce al 50%: tutto più scuro, il fondo resta blu.
    Sole a 30°: la zona più chiara scende verso il basso. Profondità 15 m: più buio."""
    payload = build_payload(json.loads((EXAMPLES / "snell.timeline.json").read_text(encoding="utf-8")),
                            EXAMPLES, do_minify=True)
    res = harness.load(payload)
    assert res["ok"], "\n".join(res["errors"])[:1500]
    baked, baked1 = (_rgb(png) @ LUMA for png in harness.capture([0.0, 1.0], W, H))

    out = _node("""
const s = skyAt(spec, 0);
const wind = Math.min(Math.max(spec.wind * s.wind, spec.wind_min), spec.wind_max);
const w = new Writer(spec);
const c = (sun, depth, light) => Array.from(w.control(sun, depth, light));
console.log(JSON.stringify({ amp: Array.from(w.waves(wind)), start: c(spec.sun_elevation, spec.depth, s.sun),
  dim: c(spec.sun_elevation, spec.depth, 0.5 * s.sun), low: c(30, spec.depth, s.sun),
  deep: c(spec.sun_elevation, 15, s.sun) }));
""")
    spec = _spec()
    L = spec["layout"]

    def frame(ctrl: list[float]) -> np.ndarray:
        harness.page.evaluate("(o) => window.__demogen.setData(o)", {"offset": L["ctrl"], "values": ctrl})
        return _rgb(harness.capture([0.0], W, H)[0])

    harness.page.evaluate("(o) => window.__demogen.setData(o)", {"offset": L["amp"], "values": out["amp"]})
    live = frame(out["start"]) @ LUMA
    diff = float(np.abs(live - baked).mean())
    moved = float(np.abs(baked1 - baked).mean())  # un secondo di mare nel loop
    assert diff < 0.01, f"live start differs from the poster frame by {diff:.4f}"
    assert diff < 0.2 * moved, f"live start ({diff:.4f}) not much closer to the poster than one second ({moved:.4f})"

    dim_rgb = frame(out["dim"])
    dim = dim_rgb @ LUMA
    ratio = float(dim.mean() / live.mean())
    assert 0.5 < ratio < 0.95, f"light at 50% leaves the frame at {ratio:.2f} of its brightness"
    r, g, b = dim_rgb.reshape(-1, 3).mean(axis=0)
    assert b > g > r, "dimmed light should keep the water blue"

    def bright_row(lum: np.ndarray) -> float:  # riga media del 2% più chiaro (dove sta il sole)
        ys, _ = np.nonzero(lum >= np.quantile(lum, 0.98))
        return float(ys.mean())

    low = frame(out["low"]) @ LUMA
    assert bright_row(low) > bright_row(live) + 0.08 * H, "a lower sun should sit lower in the window"
    deep = frame(out["deep"]) @ LUMA
    assert deep.mean() < 0.8 * live.mean(), f"15 m down is not darker ({deep.mean():.2f} vs {live.mean():.2f})"
