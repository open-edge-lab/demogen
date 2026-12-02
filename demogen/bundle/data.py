"""Blocco dati del payload (`data`): texel RGBA precalcolati che lo shader legge con `dataAt(i)`.

Serve a portare nello shader risultati calcolati fuori dal player, per esempio una simulazione fisica
(`scripts/komorebi_sim.py`). Nella timeline:

    "data": {"src": "file.bin", "format": "f16"}      (oppure solo "data": "file.bin", f16)

`src` è un file grezzo di texel RGBA little-endian, half float (`f16`, default) o float (`f32`), con
percorso relativo alla timeline. Nel payload diventa `{"format", "texels", "b64"}`; il player lo carica in
una texture larga 1024 texel e l'header della scena dichiara `uData`, `DATA_LEN` e `dataAt(int i)`.
"""

from __future__ import annotations

import base64
from pathlib import Path

import numpy as np

DATA_FORMATS = {"f16": "<f2", "f32": "<f4"}
MAX_DATA_TEXELS = 65536  # come player/src/format.ts
_F16_MAX = 65504.0


def encode_texels(texels: np.ndarray, fmt: str = "f16") -> bytes:
    """Byte little-endian di un array (N, 4) di texel RGBA nel formato `fmt`."""
    if fmt not in DATA_FORMATS:
        raise ValueError(f"data: format must be one of {sorted(DATA_FORMATS)}, not {fmt!r}")
    arr = np.asarray(texels, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[1] != 4:
        raise ValueError(f"data: expected an array of shape (N, 4), got {arr.shape}")
    if not 1 <= arr.shape[0] <= MAX_DATA_TEXELS:
        raise ValueError(f"data: {arr.shape[0]} texels, expected 1..{MAX_DATA_TEXELS}")
    if not np.isfinite(arr).all():
        raise ValueError("data: NaN or Inf values")
    if fmt == "f16" and np.abs(arr).max() > _F16_MAX:
        raise ValueError(f"data: values beyond ±{_F16_MAX:g} do not fit in f16 (use f32)")
    return arr.astype(DATA_FORMATS[fmt]).tobytes()


def write_data_bin(path: Path, texels: np.ndarray, fmt: str = "f16") -> int:
    """Scrive il file dati per la timeline; ritorna il numero di texel."""
    raw = encode_texels(texels, fmt)
    Path(path).write_bytes(raw)
    return len(raw) // (4 * np.dtype(DATA_FORMATS[fmt]).itemsize)


def data_block(raw: bytes, fmt: str = "f16") -> dict:
    """Blocco `data` del payload dai byte grezzi, controllati come fa il player."""
    if fmt not in DATA_FORMATS:
        raise ValueError(f"data: format must be one of {sorted(DATA_FORMATS)}, not {fmt!r}")
    dtype = np.dtype(DATA_FORMATS[fmt])
    texel_bytes = 4 * dtype.itemsize
    if len(raw) == 0 or len(raw) % texel_bytes:
        raise ValueError(f"data: {len(raw)} bytes is not a whole number of {fmt} RGBA texels ({texel_bytes} B)")
    texels = len(raw) // texel_bytes
    if texels > MAX_DATA_TEXELS:
        raise ValueError(f"data: {texels} texels > {MAX_DATA_TEXELS}")
    if not np.isfinite(np.frombuffer(raw, dtype=dtype)).all():
        raise ValueError("data: NaN or Inf values")
    return {"format": fmt, "texels": texels, "b64": base64.b64encode(raw).decode("ascii")}


def load_data_block(spec: dict, base_dir: Path) -> dict | None:
    """Blocco `data` del payload per la timeline `spec` (None se non ne dichiara)."""
    d = spec.get("data")
    if d is None:
        return None
    if isinstance(d, str):
        d = {"src": d}
    if not isinstance(d, dict) or not isinstance(d.get("src"), str):
        raise ValueError('data: expected {"src": "file.bin", "format": "f16" | "f32"}')
    path = Path(base_dir) / d["src"]
    try:
        raw = path.read_bytes()
    except OSError as e:
        raise ValueError(f"data: cannot read {d['src']}: {e.strerror or e}") from None
    return data_block(raw, d.get("format", "f16"))
