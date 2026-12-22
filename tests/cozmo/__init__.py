import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path[:0] = [str(SCRIPTS / name) for name in ("setup/cozmo", "setup", "check", "agent/cozmo")]
