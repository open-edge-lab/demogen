"""Canale dati del payload (`data` → `uData`/`dataAt`): dal file della timeline al texel letto dallo shader.

Lo usano le scene che leggono risultati calcolati fuori dal player (es. la simulazione di vento e foglie
di `scripts/komorebi_sim.py`).
"""

from __future__ import annotations

import base64
import io
import json

import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

from demogen.bundle.build import build_payload
from demogen.bundle.data import encode_texels, load_data_block, write_data_bin
from demogen.spec.models import DataBlock

# texel 0..3 nella prima riga, 1024..1027 nella seconda: dataAt deve andare a capo ogni 1024 texel
SHADER = """
void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    int x = int(fragCoord.x);
    vec4 d = dataAt(x < 4 ? x : 1020 + x);
    fragColor = vec4(d.rgb, 1.0);
}
"""


def _timeline(tmp_path, texels: np.ndarray, fmt: str) -> dict:
    (tmp_path / "s.glsl").write_text(SHADER, encoding="utf-8")
    write_data_bin(tmp_path / "d.bin", texels, fmt)
    spec = {"name": "data", "bpm": 120, "beats_per_bar": 4, "loop": True, "data": {"src": "d.bin", "format": fmt},
            "scenes": [{"id": "s1", "src": "s.glsl", "start_bar": 0, "bars": 1}]}
    (tmp_path / "t.timeline.json").write_text(json.dumps(spec), encoding="utf-8")
    return spec


def _texels() -> np.ndarray:
    rng = np.random.default_rng(3)
    t = np.zeros((1030, 4))
    t[:4] = [[0.25, 0.5, 0.75, 1.0], [1.0, 0.0, 0.5, 0.125], [0.1, 0.9, 0.3, 0.0], [0.6, 0.4, 0.2, 2.0]]
    t[1024:1028] = rng.uniform(0.0, 1.0, (4, 4))
    return t


@pytest.mark.parametrize("fmt", ["f16", "f32"])
def test_blocco_dati_nel_payload(tmp_path, fmt: str) -> None:
    texels = _texels()
    spec = _timeline(tmp_path, texels, fmt)
    payload = build_payload(spec, tmp_path, do_minify=False)
    d = payload["data"]
    assert d["format"] == fmt and d["texels"] == 1030
    raw = base64.b64decode(d["b64"])
    assert raw == (tmp_path / "d.bin").read_bytes()
    back = np.frombuffer(raw, dtype="<f2" if fmt == "f16" else "<f4").reshape(-1, 4)
    np.testing.assert_allclose(back, texels, atol=1e-3 if fmt == "f16" else 1e-7)


def test_timeline_senza_dati_e_forma_breve(tmp_path) -> None:
    assert load_data_block({"scenes": []}, tmp_path) is None
    write_data_bin(tmp_path / "d.bin", np.ones((2, 4)))
    assert load_data_block({"data": "d.bin"}, tmp_path)["format"] == "f16"


def test_errori_chiari(tmp_path) -> None:
    with pytest.raises(ValueError, match="cannot read"):
        load_data_block({"data": {"src": "manca.bin"}}, tmp_path)
    (tmp_path / "corto.bin").write_bytes(b"\x00" * 12)
    with pytest.raises(ValueError, match="whole number"):
        load_data_block({"data": {"src": "corto.bin"}}, tmp_path)
    with pytest.raises(ValueError, match="format"):
        load_data_block({"data": {"src": "corto.bin", "format": "u8"}}, tmp_path)
    with pytest.raises(ValueError, match="expected"):
        load_data_block({"data": {"file": "corto.bin"}}, tmp_path)
    with pytest.raises(ValueError, match="f16"):
        encode_texels(np.full((1, 4), 1e6), "f16")
    with pytest.raises(ValueError, match="NaN"):
        encode_texels(np.array([[0.0, np.nan, 0.0, 0.0]]))
    with pytest.raises(ValueError, match="shape"):
        encode_texels(np.zeros((3, 3)))


def test_modello_rifiuta_lunghezza_incoerente() -> None:
    b64 = base64.b64encode(encode_texels(np.zeros((2, 4)))).decode()
    assert DataBlock(format="f16", texels=2, b64=b64).texels == 2
    with pytest.raises(ValidationError, match="expected 3"):
        DataBlock(format="f16", texels=3, b64=b64)
    with pytest.raises(ValidationError, match="expected 2"):
        DataBlock(format="f32", texels=2, b64=b64)


@pytest.mark.parametrize("fmt", ["f16", "f32"])
def test_lo_shader_legge_i_texel(harness, tmp_path, fmt: str) -> None:
    texels = _texels()
    payload = build_payload(_timeline(tmp_path, texels, fmt), tmp_path, do_minify=True)
    res = harness.load(payload)
    assert res["ok"], "\n".join(res["errors"])[:1500]
    png = harness.capture([0.0], 8, 2)[0]
    row = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"), dtype=np.float64)[-1] / 255  # fragCoord.y = 0.5
    want = np.concatenate([texels[:4, :3], texels[1024:1028, :3]])
    np.testing.assert_allclose(row, np.clip(want, 0.0, 1.0), atol=1.5 / 255)
