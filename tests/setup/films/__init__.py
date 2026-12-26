import sys
from pathlib import Path

HOME = Path(__file__).resolve().parents[3] / "scripts/host/films"
sys.path[:0] = [str(HOME), str(HOME / "box")]
