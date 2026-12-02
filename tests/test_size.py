"""Gate dimensione: player core ≤ 14,5 KB min+gzip (CI).

12 KB fino al 2026-11-28; poi +1,7 KB per l'embed web (pausa fuori schermo, uMouse/uScroll, poster,
fps e DPR massimi); il 2026-12-02 +0,5 KB per il canale dati (`data` → `uData`/`dataAt`) e +0,1 KB per
`Player.setData` (dati riscritti dalla pagina a ogni fotogramma, il vento dal vivo di komorebi): 14 381 B,
gate da 14 a 14,5 KB."""

from __future__ import annotations

import gzip
from pathlib import Path

import pytest

DIST = Path(__file__).resolve().parents[1] / "player" / "dist" / "demogen-player.min.js"
BUDGET = 14 * 1024 + 512


@pytest.mark.skipif(not DIST.exists(), reason="dist missing: run npm run build first")
def test_player_core_gzip_budget() -> None:
    gz = len(gzip.compress(DIST.read_bytes(), 9))
    assert gz <= BUDGET, f"player core {gz} B gzip > budget {BUDGET} B"
