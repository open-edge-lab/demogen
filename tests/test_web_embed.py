"""Embed nelle pagine web: poster, pausa fuori dallo schermo, uMouse/uScroll, fps e DPR massimi.

Pagina, payload e poster sono serviti con page.route su un percorso locale del server della sessione (stessa
origine del player in dist/); la rete esterna resta bloccata. Il contesto ha devicePixelRatio 2, così max-dpr
ha qualcosa da limitare.
"""

from __future__ import annotations

import io
import json
from collections.abc import Iterator
from urllib.parse import urlparse

import pytest

from demogen.browser.session import is_local_url
from demogen.bundle.build import build_payload_from_sources

SCENE_PLAIN = "void mainImage(out vec4 c, in vec2 p){ c = vec4(fract(iTime), p.x / iResolution.x, 0.5, 1.0); }\n"
# il colore riporta i valori degli uniform: si leggono con readPixels
SCENE_MOUSE = "void mainImage(out vec4 c, in vec2 p){ c = vec4(uMouse.xy / iResolution.xy, uMouse.z, 1.0); }\n"
SCENE_SCROLL = ("void mainImage(out vec4 c, in vec2 p){"
                " c = vec4(uScroll.x, uScroll.y / 4.0, clamp(0.5 + 0.05 * uScroll.z, 0.0, 1.0), 1.0); }\n")
SCENE_BROKEN = "void mainImage(out vec4 c, in vec2 p){ c = vec4(nope, 1.0); }\n"

EL = "document.querySelector('demogen-player')"
READ_PIXEL = f"""() => {{
  const p = {EL}.player;
  p.renderFrameAt(p.currentTime());
  const gl = p.gl, px = new Uint8Array(4);
  gl.readPixels(1, 1, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px);
  return Array.from(px);
}}"""
COUNT_DRAWS = f"""() => {{
  const p = {EL}.player, f = p.renderFrameAt.bind(p);
  window.__draws = 0;
  p.renderFrameAt = (...a) => {{ window.__draws++; return f(...a); }};
}}"""


def _payload(scene: str, bars: int = 8) -> dict:
    spec = {"name": "embed", "bpm": 120, "beats_per_bar": 4, "loop": True,
            "scenes": [{"id": "s1", "start_bar": 0, "bars": bars, "transition_in": "cut", "transition_bars": 0}]}
    return build_payload_from_sources(spec, {"s1": scene}, do_minify=False)


def _poster_png() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (64, 32), (255, 0, 255)).save(buf, "PNG")
    return buf.getvalue()


class Web:
    """Una pagina con devicePixelRatio 2 che serve i file di prova sotto /__t/."""

    def __init__(self, harness) -> None:
        sess = harness.sess
        self.base = sess.base_url
        port = int(urlparse(self.base).port or 0)
        self.ctx = sess.browser.new_context(device_scale_factor=2, viewport={"width": 800, "height": 600})
        self.page = self.ctx.new_page()
        self.page.set_default_timeout(30_000)
        self.page.on("pageerror", lambda err: print(f"[pageerror] {err}"))
        self.files: dict[str, tuple[bytes, str]] = {}
        self.held: set[str] = set()  # percorsi la cui risposta aspetta release()
        self.pending: list = []

        def block_external(route, request) -> None:
            if is_local_url(request.url, port):
                route.continue_()
            else:
                route.abort()

        def serve(route, request) -> None:
            path = urlparse(request.url).path
            if path in self.held:
                self.pending.append((route, path))
            elif path in self.files:
                body, ctype = self.files[path]
                route.fulfill(status=200, body=body, content_type=ctype)
            else:
                route.fulfill(status=404, body="")

        # l'ultima route registrata ha la precedenza
        self.page.route("**/*", block_external)
        self.page.route(f"{self.base}/__t/**", serve)

    def open(self, body: str, payload: dict | None = None, css: str = "") -> None:
        if payload is not None:
            self.files["/__t/demo.json"] = (json.dumps(payload).encode(), "application/json")
        self.files["/__t/poster.png"] = (_poster_png(), "image/png")
        html = f"""<!doctype html><html><head><meta charset="utf-8">
<style>body {{ margin: 0; }} demogen-player {{ display: block; width: 400px; height: 200px; }} {css}</style>
<script>
  for (const ev of ["demogen-ready", "demogen-first-frame", "demogen-error"]) {{
    document.addEventListener(ev, () => {{ window["__" + ev.slice(8).replace("-", "_")] = true; }}, true);
  }}
</script>
<script src="{self.base}/dist/demogen-player.min.js"></script></head>
<body>{body}</body></html>"""
        self.files["/__t/page.html"] = (html.encode(), "text/html")
        self.page.goto(f"{self.base}/__t/page.html")

    def release(self) -> None:
        """Risponde alle richieste trattenute (es. il payload, per vedere il poster prima del primo frame)."""
        self.held.clear()
        for route, path in self.pending:
            body, ctype = self.files[path]
            route.fulfill(status=200, body=body, content_type=ctype)
        self.pending.clear()

    def wait_ready(self) -> None:
        self.page.wait_for_function("() => window.__ready === true")

    def close(self) -> None:
        self.ctx.close()


@pytest.fixture
def web(harness) -> Iterator[Web]:
    w = Web(harness)
    try:
        yield w
    finally:
        w.close()


def test_poster_subito_e_tolto_al_primo_frame(web: Web) -> None:
    web.held.add("/__t/demo.json")  # payload in arrivo: il player non ha ancora niente da disegnare
    web.open('<demogen-player src="/__t/demo.json" poster="/__t/poster.png"></demogen-player>',
             _payload(SCENE_PLAIN))
    # il poster copre tutto il player
    web.page.wait_for_function(f"() => {EL}.querySelector('img') && {EL}.querySelector('img').complete")
    st = web.page.evaluate(f"""() => {{
      const el = {EL}, img = el.querySelector('img'), a = el.getBoundingClientRect(), b = img.getBoundingClientRect();
      return {{ same: a.x === b.x && a.y === b.y && a.width === b.width && a.height === b.height,
               opacity: getComputedStyle(img).opacity, alt: img.alt, first: !!window.__first_frame,
               z: getComputedStyle(img).zIndex, events: getComputedStyle(img).pointerEvents }};
    }}""")
    assert st == {"same": True, "opacity": "1", "alt": "", "first": False, "z": "1", "events": "none"}, st
    shot = web.page.screenshot(clip={"x": 0, "y": 0, "width": 400, "height": 200})
    from PIL import Image

    r, g, b = Image.open(io.BytesIO(shot)).convert("RGB").getpixel((200, 100))
    assert r > 240 and g < 15 and b > 240, (r, g, b)  # il magenta del poster

    # arriva il payload: primo frame, dissolvenza e poster tolto
    web.page.wait_for_function("() => true")  # lascia arrivare la richiesta trattenuta
    web.release()
    web.page.wait_for_function("() => window.__first_frame === true")
    web.page.wait_for_function(f"() => !{EL}.querySelector('img')", timeout=3000)


def test_poster_resta_se_lo_shader_non_compila(web: Web) -> None:
    web.open('<demogen-player src="/__t/demo.json" poster="/__t/poster.png"></demogen-player>',
             _payload(SCENE_BROKEN))
    web.page.wait_for_function("() => window.__error === true")
    web.page.wait_for_timeout(600)  # oltre la durata della dissolvenza
    st = web.page.evaluate(f"""() => {{ const el = {EL}, img = el.querySelector('img');
      return {{ img: !!img, opacity: img && getComputedStyle(img).opacity, err: el.hasAttribute('data-error') }}; }}""")
    assert st == {"img": True, "opacity": "1", "err": True}, st


def test_fuori_dallo_schermo_si_ferma_e_riparte(web: Web) -> None:
    web.open('<demogen-player src="/__t/demo.json"></demogen-player><div style="height:3000px"></div>',
             _payload(SCENE_PLAIN))
    web.wait_ready()
    web.page.evaluate(COUNT_DRAWS)
    web.page.wait_for_function("() => window.__draws > 5")

    web.page.evaluate("() => window.scrollTo(0, 1500)")
    web.page.wait_for_function(f"() => {EL}.player.suspended")
    t0, n0 = web.page.evaluate(f"() => [{EL}.player.currentTime(), window.__draws]")
    web.page.wait_for_timeout(500)
    st = web.page.evaluate(f"() => {{ const p = {EL}.player;"
                           " return [p.currentTime(), window.__draws, p.isPlaying, p.suspended]; }")
    # fermo davvero (né frame né tempo che scorre), ma per chi lo guida è ancora in riproduzione
    assert st[0] == pytest.approx(t0, abs=1e-6) and st[1] == n0 and st[2] is True and st[3] is True, st

    web.page.evaluate("() => window.scrollTo(0, 0)")
    web.page.wait_for_function(f"() => !{EL}.player.suspended")
    web.page.wait_for_function(f"() => window.__draws > {n0 + 5}")
    assert web.page.evaluate(f"() => {EL}.player.currentTime()") > t0


def test_scheda_nascosta_e_pausa_dell_utente(web: Web) -> None:
    web.open('<demogen-player src="/__t/demo.json"></demogen-player>', _payload(SCENE_PLAIN))
    web.wait_ready()
    hide = ("(h) => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => h });"
            " document.dispatchEvent(new Event('visibilitychange')); }")
    web.page.evaluate(hide, True)
    assert web.page.evaluate(f"() => {EL}.player.suspended") is True
    web.page.evaluate(hide, False)
    assert web.page.evaluate(f"() => [{EL}.player.suspended, {EL}.player.isPlaying]") == [False, True]
    # una pausa voluta mentre è nascosta resta tale anche quando torna visibile
    web.page.evaluate(hide, True)
    web.page.evaluate(f"() => {EL}.player.pause()")
    web.page.evaluate(hide, False)
    assert web.page.evaluate(f"() => [{EL}.player.suspended, {EL}.player.isPlaying]") == [False, False]


def test_keep_playing_non_si_ferma_fuori_dallo_schermo(web: Web) -> None:
    web.open('<demogen-player src="/__t/demo.json" keep-playing></demogen-player><div style="height:3000px"></div>',
             _payload(SCENE_PLAIN))
    web.wait_ready()
    web.page.evaluate(COUNT_DRAWS)
    web.page.evaluate("() => window.scrollTo(0, 1500)")
    web.page.wait_for_timeout(400)
    n = web.page.evaluate("() => window.__draws")
    web.page.wait_for_function(f"() => window.__draws > {n + 5}")
    assert web.page.evaluate(f"() => {EL}.player.suspended") is False


def test_fps_e_max_dpr_anche_cambiati_al_volo(web: Web) -> None:
    web.open('<demogen-player src="/__t/demo.json" fps="20" max-dpr="1"></demogen-player>', _payload(SCENE_PLAIN))
    web.wait_ready()
    size = web.page.evaluate(f"() => {{ const c = {EL}.querySelector('canvas'); return [c.width, c.height]; }}")
    assert web.page.evaluate("() => devicePixelRatio") == 2
    assert size == [400, 200], size  # dpr 2 limitato a 1

    def rate() -> float:
        web.page.evaluate(COUNT_DRAWS)
        web.page.wait_for_timeout(1000)
        return web.page.evaluate("() => window.__draws")

    assert 14 <= rate() <= 22
    web.page.evaluate(f"() => {{ {EL}.setAttribute('fps', '60'); {EL}.setAttribute('max-dpr', '2'); }}")
    assert web.page.evaluate(f"() => {EL}.player.targetFps") == 60
    size = web.page.evaluate(f"() => {{ const c = {EL}.querySelector('canvas'); return [c.width, c.height]; }}")
    assert size == [800, 400], size
    assert rate() >= 35
    # attributo tolto: torna al default del payload (60) e del player (dpr 2)
    web.page.evaluate(f"() => {{ {EL}.setAttribute('fps', '20'); {EL}.removeAttribute('fps'); }}")
    assert web.page.evaluate(f"() => {EL}.player.targetFps") == 60


def test_umouse_segue_il_puntatore_anche_sotto_ai_contenuti(web: Web) -> None:
    # sfondo sotto a un testo che prende gli eventi (come una hero): il player li riceve dalla finestra
    web.open('<div style="position:relative;width:400px;height:200px">'
             '<demogen-player src="/__t/demo.json" style="position:absolute;inset:0;pointer-events:none">'
             '</demogen-player><div style="position:absolute;inset:0;z-index:1">text over the player</div></div>'
             '<div style="height:1000px"></div>',
             _payload(SCENE_MOUSE))
    web.wait_ready()
    rest = web.page.evaluate(READ_PIXEL)
    assert abs(rest[0] - 128) <= 2 and abs(rest[1] - 128) <= 2 and rest[2] == 0, rest  # a riposo: centro, fuori

    web.page.mouse.move(100, 150)  # 1/4 da sinistra, 1/4 dal basso
    web.page.wait_for_timeout(900)
    px = web.page.evaluate(READ_PIXEL)
    assert abs(px[0] - 64) <= 4 and abs(px[1] - 64) <= 4 and px[2] >= 250, px

    web.page.mouse.move(600, 400)  # fuori dal player: "sopra" si spegne
    web.page.wait_for_timeout(900)
    assert web.page.evaluate(READ_PIXEL)[2] <= 5


def test_uscroll_passaggio_e_pagina(web: Web) -> None:
    web.open('<div style="height:600px"></div><demogen-player src="/__t/demo.json"></demogen-player>'
             '<div style="height:2000px"></div>',
             _payload(SCENE_SCROLL))
    web.wait_ready()
    # player di 200 px sotto 600 px di pagina, finestra alta 600: alla partenza il bordo alto è sul fondo
    for y, expect in ((0, 0.0), (200, 200 / 800), (400, 400 / 800), (800, 1.0)):
        web.page.evaluate(f"() => window.scrollTo(0, {y})")
        web.page.wait_for_timeout(250)
        if y == 0:
            continue  # x = 0: il player è fuori dallo schermo, fermo (sospeso)
        px = web.page.evaluate(READ_PIXEL)
        assert abs(px[0] / 255 - expect) <= 0.02, (y, px)
        assert abs(px[1] / 255 - y / 600 / 4) <= 0.02, (y, px)


def test_harness_uniform_a_riposo(harness) -> None:
    # frame, gate e golden non dipendono dal mouse: nell'harness uMouse/uScroll restano ai valori di riposo
    from PIL import Image

    assert harness.load(_payload(SCENE_MOUSE))["ok"]
    r, g, b = Image.open(io.BytesIO(harness.capture([0.5], 64, 36)[0])).convert("RGB").getpixel((10, 10))
    assert abs(r - 128) <= 2 and abs(g - 128) <= 2 and b == 0, (r, g, b)
    assert harness.load(_payload(SCENE_SCROLL))["ok"]
    r, g, b = Image.open(io.BytesIO(harness.capture([0.5], 64, 36)[0])).convert("RGB").getpixel((10, 10))
    assert abs(r - 128) <= 2 and g == 0 and abs(b - 128) <= 2, (r, g, b)
