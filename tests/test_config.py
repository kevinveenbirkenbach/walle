import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def start(name, overrides, more=""):
    """Args:
        name: the config.sh below scripts that is sourced.
        overrides: environment values set before it runs.
        more: lines at the end of config.env.

    Returns:
        The finished process; its output is the environment it exports.
    """
    with tempfile.TemporaryDirectory() as root:
        for file in {"config.sh", "lib.sh", name}:
            copy = Path(root) / "scripts" / file
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / "scripts" / file, copy)
        example = (ROOT / "inventory/config.env.example").read_text(encoding="utf-8")
        (Path(root) / "config.env").write_text(example + more, encoding="utf-8")
        environment = {
            "HOME": root,
            "PATH": os.environ["PATH"],
            "XDG_RUNTIME_DIR": root,
        }
        environment.update(overrides)
        return subprocess.run(
            [
                "bash",
                str(ROOT / "tests" / "print_config.sh"),
                str(Path(root) / "scripts" / name),
            ],
            env=environment,
            capture_output=True,
            check=False,
        )


def load(name, overrides, more=""):
    """Args:
        name: the config.sh below scripts that is sourced.
        overrides: environment values set before it runs.
        more: lines at the end of config.env.

    Returns:
        The environment it exports, as a dict.
    """
    result = start(name, overrides, more)
    result.check_returncode()
    pairs = (
        line.split("=", 1) for line in result.stdout.decode().split("\0") if "=" in line
    )
    return dict(pairs)


def load_config(overrides):
    """Args:
        overrides: environment values set before config.sh runs.

    Returns:
        The environment config.sh exports, as a dict.
    """
    return load("config.sh", overrides)


class ConfigTest(unittest.TestCase):
    def test_environment_value_feeds_derived_values(self):
        config = load_config({"PI_HOST": "other"})
        self.assertEqual(config["PI_HOST"], "other")
        self.assertEqual(config["INCUS_REMOTE"], "other")
        self.assertIn("other", config["BOOT_HOST_ALIAS"])

    def test_environment_value_wins_for_a_setting_of_a_later_step(self):
        given = {"HOME_HOST": "other", "BACKUP_DIR": "/elsewhere"}
        config = load_config(given)
        self.assertEqual({name: config[name] for name in given}, given)

    def test_environment_value_wins_in_the_steps_that_read_more_settings(self):
        home = load("household/home/config.sh", {"HOME_HOST": "other"})
        self.assertEqual((home["HOME_HOST"], home["HOME_PROJECT"]), ("other", "home-other"))
        example = (ROOT / "inventory/config.env.example").read_text(encoding="utf-8").splitlines()
        self.assertIn(f"HOME_IPV4={home['HOME_IPV4']}", example)
        copies = load("household/backup/config.sh", {"BACKUP_DIR": "/elsewhere"})
        self.assertEqual(copies["BACKUP_DIR"], "/elsewhere")

    def test_environment_value_wins_over_a_line_that_exports(self):
        for line in ("export HOME_HOST=written", "  export\tHOME_HOST=written", "  HOME_HOST=written"):
            with self.subTest(line):
                self.assertEqual(load("config.sh", {"HOME_HOST": "given"}, f"{line}\n")["HOME_HOST"], "given")
        self.assertEqual(load("config.sh", {}, "export PI_HOST=written\n")["PI_HOST"], "written")

    def test_a_line_that_would_win_over_the_environment_is_refused(self):
        lines = ("declare -x HOME_HOST=written", "export -- HOME_HOST=written", "export A=1 HOME_HOST=written", "unset HOME_HOST")
        for line in lines:
            with self.subTest(line):
                done = start("config.sh", {"HOME_HOST": "given"}, f"{line}\n")
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(b"changes HOME_HOST, which is already set in the environment", done.stderr)
                self.assertEqual(start("config.sh", {}, f"{line}\n").returncode, 0)

    def test_a_line_that_changes_no_setting_of_walle_is_taken(self):
        for line in ("PATH+=:/opt/x", "declare -x EDITOR=written", ": \"${EDITOR:=vi}\"", "cd /", ""):
            with self.subTest(line):
                given = {"EDITOR": "", "LINENO": "5", "RANDOM": "5", "SECONDS": "5"}
                done = start("config.sh", given, f"{line}\n")
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_environment_value_wins_over_derived_line(self):
        config = load_config({"INCUS_REMOTE": "fixed"})
        self.assertEqual(config["INCUS_REMOTE"], "fixed")
        self.assertIn("fixed", config["INCUS_SOCKET"])


if __name__ == "__main__":
    unittest.main()
