from __future__ import annotations

import re
import unittest

import yaml

from tests.household.tv_games._box import BOX, ROOT, SKILL


class SkillTest(unittest.TestCase):
    def test_the_unit_reads_only_settings_the_example_names(self):
        named = set(re.findall(r"^(GAMES_\w+)=", (BOX / "games.env.example").read_text(encoding="utf-8"), re.MULTILINE))
        used = set()
        for path in [SKILL / "install.sh", *BOX.glob("*.sh"), *BOX.glob("tvgames/*.py")]:
            used |= set(re.findall(r"\bGAMES_[A-Z_]+\b", path.read_text(encoding="utf-8")))
        self.assertEqual(used, named)

    def test_the_games_get_the_projector_the_sound_and_the_gamepads_only(self):
        passed = [device["path"] for device in yaml.safe_load((ROOT / "access.yml").read_text(encoding="utf-8"))["devices"]["unix_char"]]
        cards = {card[1]: path for path in passed if (card := re.fullmatch(r"/dev/snd/pcmC(\d+)D\d+p", path))}
        sound = {"/dev/snd/timer", *cards.values(), *(f"/dev/snd/controlC{number}" for number in cards)}
        unit = (BOX / "units/menu.service").read_text(encoding="utf-8")
        given = {path.removeprefix("-") for line in re.findall(r"^BindPaths=(.*)$", unit, re.MULTILINE) for path in line.split()}
        self.assertEqual(given, sound | {"/dev/dri", "/dev/input"})
        self.assertLessEqual({"PrivateDevices=yes", "DeviceAllow=char-input", "DeviceAllow=char-drm", "DeviceAllow=char-alsa"}, set(unit.splitlines()))


if __name__ == "__main__":
    unittest.main()
