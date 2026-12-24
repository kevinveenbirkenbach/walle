import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
sys.path[:0] = [str(SCRIPTS / name) for name in ("household/cozmo", "setup", "check", "agent/cozmo")]
