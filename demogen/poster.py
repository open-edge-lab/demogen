"""Poster per l'embed web: il primo frame della demo come immagine leggera (WebP, JPEG o PNG).

`<demogen-player poster="...">` la mostra subito, prima del fetch e della compilazione degli shader, e la toglie
con una dissolvenza al primo frame del player; se WebGL2 manca o lo shader non compila resta al suo posto.
L'immagine è il frame che il player disegna al tempo t a quella dimensione (stesso render del realtime, bloom
compreso; il retro con le sue bande nere): al tempo 0, quello da cui parte il player, il passaggio non si vede.
"""

from __future__ import annotations

import io
from typing import Any

from .engine import CompileFailed

FORMATS = ("webp", "jpg", "png")
MAX_SIDE = 4096


def validate_poster_args(width: int, height: int, fmt: str, quality: int) -> None:
    if not (16 <= width <= MAX_SIDE and 16 <= height <= MAX_SIDE):
        raise ValueError(f"width and height must be between 16 and {MAX_SIDE} pixels")
    if fmt not in FORMATS:
        raise ValueError(f"format must be one of: {', '.join(FORMATS)}")
    if not 1 <= quality <= 100:
        raise ValueError("quality must be between 1 and 100")


def encode_poster(png: bytes, fmt: str = "webp", quality: int = 80) -> bytes:
    """Ricodifica il PNG catturato dal player nel formato del poster."""
    from PIL import Image

    img = Image.open(io.BytesIO(png)).convert("RGB")
    buf = io.BytesIO()
    if fmt == "webp":
        img.save(buf, "WEBP", quality=quality, method=6)
    elif fmt == "jpg":
        img.save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
    else:
        img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def render_poster(h: Any, payload: dict, *, t: float = 0.0, width: int = 1280, height: int = 720,
                  fmt: str = "webp", quality: int = 80) -> bytes:
    """Carica il payload nell'harness `h` e rende il frame al tempo t come poster (bytes del file)."""
    validate_poster_args(width, height, fmt, quality)
    res = h.load(payload)
    if not res["ok"]:
        raise CompileFailed(res["errors"])
    return poster_from_loaded(h, t=t, width=width, height=height, fmt=fmt, quality=quality)


def poster_from_loaded(h: Any, *, t: float = 0.0, width: int = 1280, height: int = 720,
                       fmt: str = "webp", quality: int = 80) -> bytes:
    """Come render_poster, con il payload già caricato nell'harness."""
    return encode_poster(h.capture([t], width, height)[0], fmt, quality)
