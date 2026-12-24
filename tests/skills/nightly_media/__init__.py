import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[3] / "inner/skills/home/walle-media-render"
sys.path.insert(0, str(SKILL / "scripts"))
