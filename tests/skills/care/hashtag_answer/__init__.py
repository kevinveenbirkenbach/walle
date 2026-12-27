import sys
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[4] / "inner/skills"
RESHARE = SKILLS / "care/walle-mastodon-reshare"
sys.path[:0] = [
    str(SKILLS / "care/walle-mastodon-login/scripts"),
    str(SKILLS / "care/walle-comment-reply/scripts"),
    str(SKILLS / "walle-matrix-login"),
    str(RESHARE / "walle-daily-post/scripts"),
    str(RESHARE / "walle-hashtag-answer/scripts"),
]
