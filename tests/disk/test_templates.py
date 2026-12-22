import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CORE_APPS = "web-app-hermes svc-ai-robot"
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


def render(template, **values):
    """
    Args:
        template: file under inventory/host_vars.
        values: variables that differ from inventory/vars.example.yml.

    Returns:
        The rendered inventory file as a mapping.
    """
    source = ROOT / "inventory" / "host_vars" / template
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder, "rendered.yml")
        command = ["ansible", "localhost", "-i", "localhost,", "-c", "local"]
        module = ["-m", "ansible.builtin.template", "-a", f"src={source} dest={target}"]
        example = f"@{ROOT / 'inventory' / 'vars.example.yml'}"
        extra = ["-e", example, "-e", json.dumps({**NAMES, **values})]
        subprocess.run([*command, *module, *extra], check=True, capture_output=True)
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

    def test_the_film_page_is_an_option(self):
        for apps, listed in (
            (CORE_APPS, False),
            (f"{CORE_APPS} web-app-jellyfin", True),
        ):
            with self.subTest(apps=apps):
                rendered = render("instance.yml.j2", INSTANCE_APPS=apps)
                self.assertEqual("web-app-jellyfin" in rendered, listed)


if __name__ == "__main__":
    unittest.main()
