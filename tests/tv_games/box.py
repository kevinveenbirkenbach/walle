from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "inner/skills/home/tv-games"
BOX = SKILL / "box"
NAMES = Path(__file__).parent / "names"

if str(BOX) not in sys.path:
    sys.path.insert(0, str(BOX))
