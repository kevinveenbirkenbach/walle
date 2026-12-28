import sys
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[4] / "inner/skills"
sys.path.insert(0, str(SKILLS / "care/walle-health-check/walle-compaction-tune/scripts"))
