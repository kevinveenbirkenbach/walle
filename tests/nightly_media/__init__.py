import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2] / "inner/skills/walle-nightly-media"
sys.path.insert(0, str(SKILL / "scripts"))
