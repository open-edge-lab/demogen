"""Sito per GitHub Pages (scripts/build-site.mts): homepage + pagine di examples/web con il player accanto."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "player" / "dist"
WEB = ROOT / "examples" / "web"


@pytest.mark.skipif(shutil.which("node") is None, reason="node non installato")
@pytest.mark.skipif(not (DIST / "demogen-player.min.js").exists(), reason="player non compilato (npm run build)")
def test_sito_homepage_e_pagine_con_il_player_accanto(tmp_path):
    out = tmp_path / "site"
    r = subprocess.run(["node", str(ROOT / "scripts" / "build-site.mts"), str(out)],
                       cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr

    assert (out / "player" / "demogen-player.min.js").read_bytes() == (DIST / "demogen-player.min.js").read_bytes()
    assert (out / "player" / "demogen-player.esm.js").exists()
    home = (out / "index.html").read_text(encoding="utf-8")
    assert home == (WEB / "index.html").read_text(encoding="utf-8")  # la homepage del repo, così com'è

    pages = sorted(p.name for p in WEB.glob("*.html"))
    assert "m1.html" in pages
    for name in pages:
        html = (out / name).read_text(encoding="utf-8")
        assert "../../" not in html, f"{name} punta fuori dal sito"
        if name != "index.html":
            assert f'href="{name}"' in home, f"{name} manca dalla homepage"
        # ogni script locale esiste nel sito
        for src in re.findall(r'<script[^>]*\ssrc="([^"]+)"', html):
            if not src.startswith(("http:", "https:", "data:")):
                assert (out / src).exists(), f"{name}: {src} non c'è"
    # ogni anteprima della homepage è nel sito
    previews = re.findall(r'<img[^>]*\ssrc="([^"]+)"', home)
    assert len(previews) == len(pages) - 1
    for src in previews:
        assert (out / src).is_file(), f"anteprima {src} non c'è"
    # sorgenti e documentazione restano fuori
    assert not (out / "README.md").exists()


def test_descrizioni_in_inglese_e_in_italiano_e_ritorno_alla_homepage():
    """Ogni pagina ha i testi in due lingue (lang="en"/"it"), il selettore EN/IT e, tranne la homepage, il link
    alla homepage. dead-channel.html e whisker-hunt.html vengono da `demogen bundle`: rigenerandole la schermata
    iniziale con la descrizione va rimessa (examples/web/README.md)."""
    for page in sorted(WEB.glob("*.html")):
        html = page.read_text(encoding="utf-8")
        en = len(re.findall(r'\slang="en"', html))
        it = len(re.findall(r'\slang="it"', html))
        assert 'data-lang="en"' in html, f"{page.name}: manca data-lang sull'<html>"
        assert it >= 2 and en >= it - 1, f"{page.name}: testi en {en}, it {it}"
        assert 'data-set-lang="en"' in html and 'data-set-lang="it"' in html, f"{page.name}: manca il selettore EN/IT"
        assert 'localStorage.getItem(KEY)' in html, f"{page.name}: manca lo script della lingua"
        if page.name != "index.html":
            assert 'href="index.html"' in html, f"{page.name}: manca il link alla homepage"
