"""Vento dal vivo di komorebi (examples/web/komorebi-live.js, examples/web/komorebi.html).

La pagina simula vento, rami e foglie con la fisica di `scripts/komorebi_sim.py` e a ogni fotogramma riscrive
nel blocco dati i record che lo shader già legge. Qui si controlla che:
- i file generati siano coerenti fra loro (layout, texel di controllo, dati dell'albero inline nella pagina);
- la fisica in JavaScript (in Node) muova rami e foglie come il loop registrato con lo stesso cielo (nuvole di
  passaggio), si fermi senza vento e resti credibile al massimo del cursore, senza traboccare dagli elenchi
  della griglia;
- la posa da cui parte la pagina disegni quasi lo stesso fotogramma del poster (t = 0 del loop) e il
  cursore della luce scurisca il muro al sole;
- il loop del cielo del pannello si comporti come un player: in riproduzione vento e luce seguono le nuvole
  registrate, in pausa si fermano, a mano si cambiano (e il loop si ferma), play lo riprende.
"""

from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from demogen.bundle.build import build_payload

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
WEB = EXAMPLES / "web"
LIVE_JS = WEB / "komorebi-live.js"
W, H = 480, 270
LUMA = np.array([0.2126, 0.7152, 0.0722])

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node non installato")


def _spec() -> dict:
    return json.loads((EXAMPLES / "komorebi.live.json").read_text(encoding="utf-8"))


def _node(script: str) -> dict:
    """Esegue uno script Node con Sim e Writer della pagina e spec già caricati; ritorna il JSON stampato."""
    head = (f"const {{ Sim, Writer, skyAt }} = require({json.dumps(str(LIVE_JS))});\n"
            f"const spec = JSON.parse(require('fs').readFileSync({json.dumps(str(EXAMPLES / 'komorebi.live.json'))}, "
            "'utf8'));\n")
    r = subprocess.run(["node", "-e", head + script], capture_output=True, text=True, timeout=180, cwd=ROOT)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def _defines() -> dict[str, str]:
    text = (EXAMPLES / "komorebi_layout.glsl").read_text(encoding="utf-8")
    return dict(re.findall(r"^#define (\w+) (.+)$", text, flags=re.M))


def test_file_dal_vivo_coerenti() -> None:
    spec = _spec()
    L = spec["layout"]
    d = _defines()
    for key, name in (("elem", "KB_OFF_ELEM"), ("leaf", "KB_OFF_LEAF"), ("cells", "KB_OFF_CELL"),
                      ("elist", "KB_OFF_ELIST"), ("llist", "KB_OFF_LLIST"), ("ctrl", "KB_CTRL"),
                      ("elem_tex", "KB_ELEM_TEX"), ("mq", "KB_MQ"), ("max_elems", "KB_MAX_ELEMS"),
                      ("max_leaves", "KB_MAX_LEAVES")):
        assert L[key] == int(d[name]), f"layout {key} != {name}"
    assert (spec["grid"]["nx"], spec["grid"]["ny"]) == (int(d["KB_GRID_NX"]), int(d["KB_GRID_NY"]))
    # blocchi contigui fino al controllo, l'ultimo texel: la pagina li carica in un colpo solo
    E, NL = len(spec["elem"]["parent"]), len(spec["leaf"]["elem"])
    assert L["leaf"] == L["elem"] + E * L["elem_tex"] and L["cells"] == L["leaf"] + NL * L["leaf_tex"]
    assert L["elist"] == L["cells"] + spec["grid"]["nx"] * spec["grid"]["ny"]
    assert L["llist"] == L["elist"] + L["elist_cap"] and L["ctrl"] == L["llist"] + L["llist_cap"]
    assert max(L["elist_cap"], L["llist_cap"]) < 2048, "list offsets must stay exact in f16"
    assert L["const_mode"] < 4 * L["mq"]
    texels = np.frombuffer((EXAMPLES / "komorebi.data.bin").read_bytes(), dtype="<f2").reshape(-1, 4)
    assert len(texels) == L["ctrl"] + 1
    assert texels[L["ctrl"]].tolist() == [1.0, 1.0, 0.0, 0.0], "control texel: sun 1 and the recorded sky in the loop"
    # il modo costante vale 1 in ogni fotogramma chiave: la pagina ci mette gli angoli dei rami
    modes = texels[: int(d["KB_OFF_SKY"])].reshape(-1, 4 * L["mq"])
    assert np.all(modes[:, L["const_mode"]] == 1.0)
    # il cielo della pagina copre il loop
    assert spec["period"] == float(d["KB_PERIOD"]) and spec["weather"]["rate"] == float(d["KB_RATE"])
    assert len(spec["weather"]["wind"]) == len(spec["weather"]["sun"]) == int(d["KB_KEYS"])

    # la pagina porta lo stesso albero, lo script e il pannello
    html = (WEB / "komorebi.html").read_text(encoding="utf-8")
    m = re.search(r'<script type="application/json" id="kb-live">(.*?)</script>', html, flags=re.S)
    assert m and json.loads(m[1]) == spec, "inline live data out of date: regenerate it (examples/web/README.md)"
    assert '<script src="komorebi-live.js"></script>' in html
    for needle in ('id="kb-play"', 'id="kb-loop"', 'id="kb-wind"', 'id="kb-light"', "KomorebiLive.start("):
        assert needle in html


@needs_node
def test_fisica_dal_vivo_come_il_loop() -> None:
    """Con lo stesso cielo del loop (il vento sale e scende con le nuvole, come fa la pagina) le oscillazioni medie
    stanno vicino a quelle registrate; senza vento tutto si ferma; al massimo del cursore, a cielo fermo, i rami
    restano entro mezzo radiante (la cinematica dello shader è lineare)."""
    out = _node("""
function run(U, seconds, skip, clouds) {
  const sim = new Sim(spec, 3);
  sim.setWind(U);
  const w = new Writer(spec);
  const E = sim.E, NL = sim.NL, n = Math.round(seconds / sim.dt);
  const s1 = new Float64Array(2 * E), s2 = new Float64Array(2 * E);
  const a1 = new Float64Array(NL), a2 = new Float64Array(NL), b1 = new Float64Array(NL), b2 = new Float64Array(NL);
  let cnt = 0, maxTh = 0, maxUsed = [0, 0];
  for (let i = 0; i < n; i++) {
    if (clouds && i % 4 === 0) sim.setWind(Math.min(U * skyAt(spec, sim.t).wind, spec.wind_max));
    sim.step();
    if (i * sim.dt < skip) continue;
    cnt++;
    for (let k = 0; k < 2 * E; k++) {
      s1[k] += sim.th[k]; s2[k] += sim.th[k] ** 2; maxTh = Math.max(maxTh, Math.abs(sim.th[k]));
    }
    for (let j = 0; j < NL; j++) {
      a1[j] += sim.al[j]; a2[j] += sim.al[j] ** 2; b1[j] += sim.be[j]; b2[j] += sim.be[j] ** 2;
    }
    if (i % 24 === 0) {
      w.write(sim);
      maxUsed = [Math.max(maxUsed[0], w.used.elist), Math.max(maxUsed[1], w.used.llist)];
    }
  }
  const sd = (s, q, i) => Math.sqrt(Math.max(q[i] / cnt - (s[i] / cnt) ** 2, 0));
  const th = [0, 1].map((lv) => {
    let a = 0, m = 0;
    for (let k = 0; k < E; k++) {
      if (spec.elem.level[k] === lv) { a += sd(s1, s2, 2 * k) + sd(s1, s2, 2 * k + 1); m += 2; }
    }
    return a / m;
  });
  let as = 0, bs = 0;
  for (let j = 0; j < NL; j++) { as += sd(a1, a2, j); bs += sd(b1, b2, j); }
  const finite = [...sim.th, ...sim.al, ...sim.be].every(Number.isFinite);
  return { theta_std: th, alpha_std: as / NL, beta_std: bs / NL, maxTh, finite, overflow: w.overflow, maxUsed };
}
console.log(JSON.stringify({
  ref: run(spec.wind, 68, 8, true), calm: run(0, 24, 12, false), strong: run(spec.wind_max, 32, 8, false),
}));
""")
    ref = _spec()["ref"]
    live = out["ref"]
    for got, want in [*zip(live["theta_std"], ref["theta_std"], strict=True), (live["alpha_std"], ref["alpha_std"]),
                      (live["beta_std"], ref["beta_std"])]:
        assert 0.7 * want < got < 1.6 * want, f"live motion {got:.5f} vs recorded {want:.5f}"
    calm, strong = out["calm"], out["strong"]
    assert max(calm["theta_std"]) < 0.05 * ref["theta_std"][1] and calm["alpha_std"] < 0.01 * ref["alpha_std"]
    assert strong["finite"] and strong["theta_std"][1] > 2 * live["theta_std"][1], "strong wind barely moves"
    assert strong["maxTh"] < 0.5, f"branch angle {strong['maxTh']:.2f} rad at the strongest wind"
    L = _spec()["layout"]
    for run in (live, calm, strong):
        assert run["overflow"] == 0, "grid lists overflowed"
        assert run["maxUsed"][0] <= L["elist_cap"] and run["maxUsed"][1] <= L["llist_cap"]


@needs_node
def test_loop_del_cielo_come_un_player() -> None:
    """start() con un player finto e requestAnimationFrame a mano, 60 fotogrammi al secondo."""
    out = _node("""
const { start } = require(""" + json.dumps(str(LIVE_JS)) + """);
let cb = null;
globalThis.requestAnimationFrame = (f) => { cb = f; return 1; };
globalThis.cancelAnimationFrame = () => {};
let light = null;
const fake = { isPlaying: true, suspended: false, currentTime: () => 0, seek() {},
  setData(o, v) { light = [v[4 * (spec.layout.ctrl - o)], v[4 * (spec.layout.ctrl - o) + 1]]; } };
const live = start(fake, spec);
let now = 0;
const run = (s) => { for (let i = 0; i < Math.round(s * 60); i++) { now += 1000 / 60; cb(now); } };
const snap = () => {
  const s = skyAt(spec, live.time);
  return { t: live.time, playing: live.playing, wind: live.wind, light: live.light, ctrl: light,
           want: [Math.min(spec.wind * s.wind, spec.wind_max), s.sun] };
};
const r = {};
run(1); r.start = snap();
live.seek(21); run(1.5); r.cloud = snap();
live.pause(); const t0 = live.time; run(1); r.paused = snap(); r.pausedT0 = t0;
live.setWind(5); live.setLight(1.3); run(0.5); r.hand = snap();
live.play(); run(1.5); r.again = snap();
live.setLight(0.8); r.touched = snap();
console.log(JSON.stringify(r));
""")
    near = lambda a, b, tol: abs(a - b) <= tol  # noqa: E731
    st, cl = out["start"], out["cloud"]
    assert st["playing"] and near(st["t"], 1.0, 0.02), "the sky loop does not play from 0"
    assert near(st["wind"], st["want"][0], 1e-6) and near(st["light"], st["want"][1], 1e-6)
    assert near(cl["t"], 22.5, 0.02) and cl["want"][1] < 0.6, "seek to 21 s should land under a cloud"
    assert near(cl["wind"], cl["want"][0], 0.01) and near(cl["light"], cl["want"][1], 0.01), "sliders lag the loop"
    assert near(cl["ctrl"][0], cl["light"], 1e-3) and cl["ctrl"][1] == 0, "the page writes the light itself"
    pa = out["paused"]
    assert not pa["playing"] and pa["t"] == out["pausedT0"], "the loop moves while paused"
    hd = out["hand"]
    assert not hd["playing"] and hd["wind"] == 5 and hd["light"] == 1.3 and near(hd["ctrl"][0], 1.3, 1e-3)
    ag = out["again"]
    assert ag["playing"] and near(ag["light"], ag["want"][1], 0.01) and near(ag["wind"], ag["want"][0], 0.02)
    assert not out["touched"]["playing"], "moving a slider must pause the loop"


def _rgb(png: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGB"), dtype=np.float64) / 255


@needs_node
def test_posa_iniziale_come_il_poster_e_luce(harness) -> None:
    """La pagina parte dallo stato all'istante 0 del loop: il fotogramma dal vivo somiglia a quello del poster
    (cambia solo quello che modi e armoniche approssimano); la luce al 50% scurisce il muro al sole."""
    payload = build_payload(json.loads((EXAMPLES / "komorebi.timeline.json").read_text(encoding="utf-8")),
                            EXAMPLES, do_minify=True)
    res = harness.load(payload)
    assert res["ok"], "\n".join(res["errors"])[:1500]
    baked, baked1 = (_rgb(png) @ LUMA for png in harness.capture([0.0, 1.0], W, H))

    out = _node("""
const sim = new Sim(spec, 1);
const w = new Writer(spec);
const live = Array.from(w.write(sim)); // write riusa lo stesso array: copia prima di cambiare la luce
w.light = 0.5;
const dim = Array.from(w.write(sim));
console.log(JSON.stringify({ base: w.base, live, dim }));
""")
    base = out["base"]
    harness.page.evaluate("(o) => window.__demogen.setData(o)", {"offset": base, "values": out["live"]})
    live = _rgb(harness.capture([0.0], W, H)[0]) @ LUMA
    diff = float(np.abs(live - baked).mean())
    moved = float(np.abs(baked1 - baked).mean())  # un secondo di vento nel loop
    assert diff < 0.03, f"live start differs from the poster frame by {diff:.4f}"
    assert diff < moved, f"live start ({diff:.4f}) further from the poster than one second of wind ({moved:.4f})"

    harness.page.evaluate("(o) => window.__demogen.setData(o)", {"offset": base, "values": out["dim"]})
    dim = _rgb(harness.capture([0.0], W, H)[0]) @ LUMA
    lit = live > 0.6
    assert lit.mean() > 0.1
    ratio = float(dim[lit].mean() / live[lit].mean())
    assert 0.45 < ratio < 0.85, f"light at 50% leaves the sunlit wall at {ratio:.2f} of its brightness"
