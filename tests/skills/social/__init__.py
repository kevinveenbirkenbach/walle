import sys
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[3] / "inner/skills"
sys.path[:0] = [str(SKILLS / "care/walle-mastodon-login/scripts"), str(SKILLS / "walle-matrix-login")]
