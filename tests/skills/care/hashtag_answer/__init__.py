import sys
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[4] / "inner/skills"
FOLDERS = (
    "care/walle-mastodon-login/scripts",
    "care/walle-comment-reply/scripts",
    "walle-matrix-login",
    "care/walle-mastodon-reshare/walle-daily-post/scripts",
    "care/walle-mastodon-reshare/walle-hashtag-answer/scripts",
)
sys.path[:0] = [str(SKILLS / folder) for folder in FOLDERS]
