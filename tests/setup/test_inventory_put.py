import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

from ruamel.yaml import YAML

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "setup"))

import inventory_put

HOST_VARS = """\
# walle robot
API:
  anthropic:
    api_key: !vault |
          $ANSIBLE_VAULT;1.1;AES256
          6f6c64
  openai:
    api_key: ""
applications:
  web-app-hermes:
    services:
      hermes:
        allowed:
          - one
          - two
  svc-ai-litellm:
    services:
      litellm:
        validation: true
    secrets:
        - kept
tail: end
"""

FRAGMENT = """\
API:
  anthropic:
    # account: a@example.org
    api_key: !vault |
          $ANSIBLE_VAULT;1.1;AES256
          6e657731
    api_keys:
      # account: b@example.org
      - !vault |
            $ANSIBLE_VAULT;1.1;AES256
            6e657732
applications:
  svc-ai-litellm:
    services:
      litellm:
        quotas:
          anthropic:
            # account: a@example.org
            - label: "a"
              renews: "*-*-04"
            # account: b@example.org
            - label: "b"
"""


def _load(text):
    return YAML().load(text)


def _unchanged_lines(before, after, block_words):
    return [line for line in before.splitlines() if not any(word in line for word in block_words)]


class TestMerge(unittest.TestCase):
    def test_the_anthropic_keys_and_quotas_land_in_place(self):
        merged = inventory_put.merge(HOST_VARS, FRAGMENT)
        data = _load(merged)
        self.assertEqual(1, len(data["API"]["anthropic"]["api_keys"]))
        quotas = data["applications"]["svc-ai-litellm"]["services"]["litellm"]["quotas"]
        self.assertEqual(["a", "b"], [entry["label"] for entry in quotas["anthropic"]])
        self.assertTrue(data["applications"]["svc-ai-litellm"]["services"]["litellm"]["validation"])

    def test_every_line_outside_the_two_blocks_stays_as_it_was(self):
        merged = inventory_put.merge(HOST_VARS, FRAGMENT)
        kept = _unchanged_lines(HOST_VARS, merged, ("6f6c64",))
        merged_lines = merged.splitlines()
        for line in kept:
            with self.subTest(line=line):
                self.assertIn(line, merged_lines)
        self.assertNotIn("6f6c64", merged)

    def test_the_account_comments_are_kept(self):
        merged = inventory_put.merge(HOST_VARS, FRAGMENT)
        self.assertEqual(4, merged.count("# account: "))

    def test_a_second_run_replaces_instead_of_adding(self):
        once = inventory_put.merge(HOST_VARS, FRAGMENT)
        self.assertEqual(once, inventory_put.merge(once, FRAGMENT))

    def test_a_missing_provider_and_api_block_are_created(self):
        fragment = FRAGMENT.replace("anthropic", "openrouter")
        merged = inventory_put.merge("other: 1\n", fragment)
        data = _load(merged)
        self.assertEqual(1, data["other"])
        self.assertIn("api_key", data["API"]["openrouter"])
        quotas = data["applications"]["svc-ai-litellm"]["services"]["litellm"]["quotas"]
        self.assertEqual(2, len(quotas["openrouter"]))

    def test_an_empty_mapping_is_opened_for_the_first_block(self):
        for empty in ("API: {}\n", "API: { }  # none yet\n"):
            with self.subTest(empty=empty):
                merged = inventory_put.put(empty + "tail: end\n", FRAGMENT, ("API", "anthropic"))
                data = _load(merged)
                self.assertIn("api_key", data["API"]["anthropic"])
                self.assertEqual("end", data["tail"])

    def test_other_providers_keep_their_quotas(self):
        with_openrouter = inventory_put.merge(HOST_VARS, FRAGMENT.replace("anthropic", "openrouter"))
        merged = inventory_put.merge(with_openrouter, FRAGMENT)
        quotas = _load(merged)["applications"]["svc-ai-litellm"]["services"]["litellm"]["quotas"]
        self.assertEqual({"anthropic", "openrouter"}, set(quotas))

    def test_list_items_at_the_key_column_are_replaced_not_left_behind(self):
        indentless = (
            "applications:\n"
            "  svc-ai-litellm:\n"
            "    services:\n"
            "      litellm:\n"
            "        quotas:\n"
            "          anthropic:\n"
            "          - label: old\n"
            "          - label: older\n"
            "tail: end\n"
        )
        merged = inventory_put.merge(indentless, FRAGMENT)
        quotas = _load(merged)["applications"]["svc-ai-litellm"]["services"]["litellm"]["quotas"]
        self.assertEqual(["a", "b"], [entry["label"] for entry in quotas["anthropic"]])
        self.assertEqual("end", _load(merged)["tail"])


class TestMain(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.target = Path(self.dir.name) / "walle-robot.yml"
        self.target.write_text(HOST_VARS, encoding="utf-8")
        os.chmod(self.target, 0o640)
        self.fragment = Path(self.dir.name) / "fragment.yml"

    def tearDown(self):
        self.dir.cleanup()

    def test_it_writes_the_file_and_keeps_its_mode(self):
        self.fragment.write_text(FRAGMENT, encoding="utf-8")
        self.assertEqual(0, inventory_put.main([str(self.target), str(self.fragment)]))
        self.assertIn("6e657732", self.target.read_text(encoding="utf-8"))
        self.assertEqual(0o640, stat.S_IMODE(self.target.stat().st_mode))
        self.assertEqual(["fragment.yml", "walle-robot.yml"], sorted(os.listdir(self.dir.name)))

    def test_keys_without_matching_quotas_leave_the_file_untouched(self):
        broken = FRAGMENT.replace('            # account: b@example.org\n            - label: "b"\n', "")
        self.fragment.write_text(broken, encoding="utf-8")
        with self.assertRaises(ValueError):
            inventory_put.main([str(self.target), str(self.fragment)])
        self.assertEqual(HOST_VARS, self.target.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
