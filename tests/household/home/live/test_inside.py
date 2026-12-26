import unittest

from ._stand import HERE, IMAGE, ROOT, docker


@unittest.skipUnless(IMAGE, "set HOME_LIVE_IMAGE, or run make test-home")
class InsideHomeAssistant(unittest.TestCase):
    def test_questions_and_alarms_over_time(self) -> None:
        part = ROOT / "scripts" / "household" / "home" / "walle_home"
        docker(
            "run",
            "--rm",
            "--network=none",
            "--entrypoint=python3",
            "-v",
            f"{part}:/part/walle_home:ro",
            "-v",
            f"{HERE}/inside:/inside:ro",
            IMAGE,
            *("-B", "-m", "unittest", "discover", "-s", "/inside", "-p", "*.py"),
        )
