import tomllib
import unittest
from pathlib import Path

import yaml
from jinja2 import Environment, StrictUndefined, UndefinedError

ROOT = Path(__file__).resolve().parents[2]
INVENTORY = ROOT / "inventory"
PLACES = ROOT / "inner/skills/care/walle-skill-grow/places.toml"


def charter(values):
    template = (INVENTORY / "host_vars/instance.yml.j2").read_text(encoding="utf-8")
    section = template.split("        charter:\n", 1)[1].split("{% if terminal_mode", 1)[0]
    environment = Environment(undefined=StrictUndefined, autoescape=False, trim_blocks=True)
    environment.globals["undef"] = lambda message: StrictUndefined(hint=message)
    rendered = environment.from_string(section).render(values)
    return yaml.safe_load(rendered)


class TestInnerSource(unittest.TestCase):
    def test_example_keeps_upstream(self):
        example = yaml.safe_load((INVENTORY / "vars.example.yml").read_text(encoding="utf-8"))
        self.assertEqual(charter({"WALLE_INNER_SOURCE": "upstream"}), charter(example))
        places = tomllib.loads(PLACES.read_text(encoding="utf-8"))
        self.assertEqual(charter(example)["repository"], f"{places['site']}/{places['owner']}.git")
        self.assertEqual(charter(example)["branch"], places["main"])

    def test_only_the_source_changes(self):
        expected = charter({"WALLE_INNER_SOURCE": "upstream"})
        expected.update(repository="https://github.com/wallededomo/walle.git", branch="inner-live")
        self.assertEqual(charter({"WALLE_INNER_SOURCE": "fork"}), expected)

    def test_unknown_sources_are_not_silently_deployed(self):
        with self.assertRaisesRegex(UndefinedError, "inventory/vars.yml"):
            charter({})
        for value in ("", None, False, "forked", "https://example.org", "keys", "__class__"):
            with self.subTest(value=value), self.assertRaisesRegex(UndefinedError, "WALLE_INNER_SOURCE"):
                charter({"WALLE_INNER_SOURCE": value})
