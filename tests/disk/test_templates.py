import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "inventory" / "vars.example.yml"
CORE_APPS = "web-app-hermes svc-ai-robot"
ALL_APPS = f"{CORE_APPS} web-app-jellyfin"
NAMES = {
    "PI_HOST": "pi",
    "INSTANCE_HOST": "box",
    "PI_ADDRESS": "192.0.2.10",
    "PI_ADMIN_USER": "admin",
    "DOMAIN_PRIMARY": "example.test",
    "HERMES_FQDN": "hermes.example.test",
    "INCUS_REMOTE": "pi",
    "INCUS_PROJECT": "home-box",
    "HOSTS_SELF_RESOLVE": True,
    "ACCESS_FILE": str(ROOT / "access.yml"),
}


def fill(template, target, settings, **values):
    """
    Args:
        template: file under inventory/host_vars.
        target: where the inventory file is written.
        settings: file in place of inventory/vars.yml.
        values: variables that differ from it.

    Returns:
        The finished process.
    """
    source = ROOT / "inventory" / "host_vars" / template
    command = ["ansible", "localhost", "-i", "localhost,", "-c", "local"]
    module = ["-m", "ansible.builtin.template", "-a", f"src={source} dest={target}"]
    extra = ["-e", f"@{settings}", "-e", json.dumps({**NAMES, **values})]
    return subprocess.run(
        [*command, *module, *extra], check=False, capture_output=True, text=True
    )


def render(template, **values):
    """
    Args:
        template: file under inventory/host_vars.
        values: variables that differ from inventory/vars.example.yml.

    Returns:
        The rendered inventory file as a mapping.
    """
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder, "rendered.yml")
        fill(template, target, EXAMPLE, **values).check_returncode()
        return yaml.safe_load(target.read_text(encoding="utf-8"))["applications"]


@unittest.skipUnless(shutil.which("ansible"), "ansible renders the templates")
class TemplatesTest(unittest.TestCase):
    def shared(self, home_disk):
        apps = render("pi.yml.j2", INSTANCE_APPS=CORE_APPS, HOME_DISK=home_disk)
        instances = apps["svc-virt-incus"]["services"]["incus"]["instances"]
        return instances["box"]["shared_directory"]

    def test_the_box_gets_shared_read_only_and_nothing_above_it(self):
        expected = {
            "source": "/srv/homedisk/shared",
            "path": "/srv/shared",
            "readonly": True,
        }
        self.assertEqual(self.shared(True), expected)

    def test_without_a_home_disk_the_box_gets_nothing(self):
        self.assertIsNone(self.shared(False))

    def test_settings_from_before_are_told_the_line_they_need(self):
        lines = EXAMPLE.read_text(encoding="utf-8").splitlines()
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        settings = folder / "vars.yml"
        for template, name in (
            ("pi.yml.j2", "HOME_DISK"),
            ("instance.yml.j2", "JELLYFIN_MEM_LIMIT"),
        ):
            with self.subTest(name=name):
                (line,) = (line for line in lines if line.startswith(f"{name}:"))
                settings.write_text(
                    "\n".join(other for other in lines if other != line),
                    encoding="utf-8",
                )
                done = fill(
                    template, folder / "x.yml", settings, INSTANCE_APPS=ALL_APPS
                )
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(line, done.stdout + done.stderr)

    def test_the_film_page_is_an_option(self):
        for apps, listed in (
            (CORE_APPS, False),
            (ALL_APPS, True),
        ):
            with self.subTest(apps=apps):
                rendered = render("instance.yml.j2", INSTANCE_APPS=apps)
                self.assertEqual("web-app-jellyfin" in rendered, listed)


if __name__ == "__main__":
    unittest.main()
