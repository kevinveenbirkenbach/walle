import sys
import unittest
from pathlib import Path

from ruamel.yaml import YAML

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "setup"))

import verify_keys

HOST_VARS = """\
API:
  anthropic:
    api_key: key-a
    api_keys:
      - key-b
      - {third}
  openrouter:
    api_key: key-r
applications:
  svc-ai-litellm:
    services:
      litellm:
        quotas:
          anthropic:
            - label: "a"
            - label: "b"
            - label: "c"
          openrouter:
            - label: "r"
"""
ALL_WORK = {}
KEYS = ("key-a", "key-b", "key-c", "key-r")


def _verify(third, answers):
    data = YAML().load(HOST_VARS.format(third=third))
    statuses = {key: 200 for key in KEYS} | answers
    return verify_keys.verify(data, str, lambda _provider, key: statuses[key])


class TestVerify(unittest.TestCase):
    def test_distinct_working_keys_pass(self):
        lines, good = _verify("key-c", ALL_WORK)
        self.assertTrue(good)
        self.assertEqual(4, len(lines))

    def test_a_repeated_key_fails_and_names_its_twin(self):
        lines, good = _verify("key-a", ALL_WORK)
        self.assertFalse(good)
        self.assertIn("anthropic[0] 'a'", lines[2])

    def test_a_refused_key_fails(self):
        lines, good = _verify("key-c", {"key-r": 401})
        self.assertFalse(good)
        self.assertTrue(lines[3].startswith("FAIL"))

    def test_the_report_never_carries_a_key(self):
        lines, _good = _verify("key-c", ALL_WORK)
        for key in ("key-a", "key-b", "key-c", "key-r"):
            with self.subTest(key=key):
                self.assertFalse(any(key in line for line in lines))


if __name__ == "__main__":
    unittest.main()
