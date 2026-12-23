import contextlib
import io
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from ruamel.yaml import YAML

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "setup"))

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


def _verify_first(plain):
    stored = {key: key for key in KEYS} | {"key-a": plain}
    sent = []

    def check(_provider, key):
        sent.append(key)
        return 200

    lines, good = verify_keys.verify(YAML().load(HOST_VARS.format(third="key-c")), stored.__getitem__, check)
    return lines, good, sent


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

    def test_a_value_that_is_not_vaulted_fails_without_a_crash(self):
        data = YAML().load(HOST_VARS.format(third="key-c"))
        lines, good = verify_keys.verify(data, lambda value: None if value == "key-a" else str(value), lambda _p, _k: 200)
        self.assertFalse(good)
        self.assertIn("not vault-encrypted", lines[0])
        self.assertEqual(4, len(lines))

    def test_a_key_that_fits_no_header_is_named_and_never_sent(self):
        for bad in ("key-a\n", "key a", "", "kéy-a"):
            with self.subTest(bad=bad):
                lines, good, sent = _verify_first(bad)
                self.assertFalse(good)
                self.assertEqual(["key-b", "key-c", "key-r"], sent)
                self.assertIn("store it again", lines[0])

    def test_the_report_never_carries_a_key(self):
        lines, _good = _verify("key-c", ALL_WORK)
        for key in ("key-a", "key-b", "key-c", "key-r"):
            with self.subTest(key=key):
                self.assertFalse(any(key in line for line in lines))


class TestMain(unittest.TestCase):
    def test_a_file_that_is_no_yaml_is_named_without_its_text(self):
        with tempfile.TemporaryDirectory() as folder:
            broken = Path(folder) / "host.yml"
            for text in ("API:\n  api_key: 'key-a\n", "API: key-a\nAPI: key-a\n", "a: \x07key-a"):
                broken.write_text(text, encoding="utf-8")
                with self.subTest(text=text), contextlib.redirect_stdout(io.StringIO()) as shown:
                    self.assertEqual(1, verify_keys.main([str(broken), str(broken)]))
                self.assertIn("no valid YAML", shown.getvalue())
                self.assertNotIn("key-a", shown.getvalue())

    def _shown(self, text):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()) as shown:
            stored, password = Path(folder) / "host.yml", Path(folder) / "password"
            stored.write_text(text, encoding="utf-8")
            password.write_text("another one", encoding="utf-8")
            self.assertEqual(1, verify_keys.main([str(stored), str(password)]))
        return shown.getvalue()

    def test_a_file_without_a_key_says_so(self):
        for text in ("", "key-a\n", "- key-a\n", "API: {}\n", "API:\n  anthropic:\n"):
            with self.subTest(text=text):
                self.assertIn("holds no key", self._shown(text))

    @unittest.skipUnless(find_spec("ansible"), "ansible is not installed, so there is no vault to try")
    def test_an_odd_layout_is_named_without_a_key(self):
        for text in ("API:\n  anthropic: key-a\n", "API: 1\n", "API: anthropic key-a\n"):
            with self.subTest(text=text):
                shown = self._shown(text)
                self.assertIn("another layout", shown)
                self.assertNotIn("key-a", shown)

    @unittest.skipUnless(find_spec("ansible"), "ansible is not installed, so there is no vault to try")
    def test_a_key_under_another_vault_password_says_so(self):
        from ansible.parsing.vault import VaultLib, VaultSecret

        locked = VaultLib([("default", VaultSecret(b"the right one"))]).encrypt("key-a").decode()
        lines = "".join(f"      {line}\n" for line in locked.splitlines())
        self.assertIn("does not open", self._shown(f"API:\n  anthropic:\n    api_key: !vault |\n{lines}"))


class _Redirector(BaseHTTPRequestHandler):
    hits: list[tuple[str, str | None]] = []

    def do_GET(self) -> None:
        self.hits.append((self.path, self.headers.get("x-api-key")))
        if self.path == "/drop":
            self.close_connection = True
            return
        self.send_response(302 if self.path == "/start" else 200)
        if self.path == "/start":
            self.send_header("Location", "/elsewhere")
        self.end_headers()

    def log_message(self, *args: object) -> None:
        return None


class TestProbe(unittest.TestCase):
    def _probe(self, path):
        _Redirector.hits = []
        server = HTTPServer(("127.0.0.1", 0), _Redirector)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}{path}"
        probes = {"anthropic": (url, lambda key: {"x-api-key": key})}
        with patch.dict(verify_keys.PROBES, probes), patch.dict(os.environ, {"no_proxy": "*", "NO_PROXY": "*"}):
            return verify_keys.probe("anthropic", "key-a")

    def test_a_redirect_is_answered_and_the_key_stays_home(self):
        self.assertEqual(self._probe("/start"), 302)
        self.assertEqual(_Redirector.hits, [("/start", "key-a")])

    def test_a_dropped_answer_counts_as_unreachable(self):
        self.assertEqual(self._probe("/drop"), 0)


if __name__ == "__main__":
    unittest.main()
