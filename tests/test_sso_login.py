import contextlib
import io
import sys
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "setup"))

import sso_login

CLOUD = "https://cloud.example.org"
MATRIX = "https://matrix.example.org"


class FakeServer:
    server_address = ("127.0.0.1", 1)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def handle_request(self):
        sso_login.TokenCatcher.token = "login-token"  # noqa: S105


class SsoLoginTest(unittest.TestCase):
    def setUp(self):
        sso_login.TokenCatcher.token = None
        quiet = contextlib.redirect_stderr(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def test_listener_catches_login_token(self):
        server = sso_login.catch_login_token()
        port = server.server_address[1]
        worker = threading.Thread(target=server.handle_request)
        worker.start()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/?loginToken=abc") as page:
            self.assertEqual(page.status, 200)
        worker.join()
        server.server_close()
        self.assertEqual(sso_login.TokenCatcher.token, "abc")

    def test_matrix_wrong_account_logs_out_and_fails(self):
        calls = []

        def answer(url, data=None, headers=None, method=None):
            calls.append(url)
            if url.endswith("/login"):
                return 200, {"user_id": "@kevin:example.org", "access_token": "t"}
            return 200, {}

        with (
            mock.patch.object(
                sso_login, "catch_login_token", return_value=FakeServer()
            ),
            mock.patch.object(sso_login, "request", side_effect=answer),
            self.assertRaisesRegex(sso_login.LoginError, "not @walle"),
        ):
            sso_login.matrix_login(MATRIX, "@walle:example.org")
        self.assertTrue(calls[-1].endswith("/logout"))

    def test_matrix_right_account_returns_token(self):
        def answer(url, data=None, headers=None, method=None):
            return 200, {"user_id": "@walle:example.org", "access_token": "t"}

        with (
            mock.patch.object(
                sso_login, "catch_login_token", return_value=FakeServer()
            ),
            mock.patch.object(sso_login, "request", side_effect=answer),
        ):
            result = sso_login.matrix_login(MATRIX, "@walle:example.org")
        self.assertEqual(result["access_token"], "t")

    def test_nextcloud_wrong_account_revokes_and_fails(self):
        calls = []

        def answer(url, data=None, headers=None, method=None):
            calls.append((url, method))
            if url.endswith("/login/v2"):
                return 200, {
                    "login": f"{CLOUD}/login/v2/flow/x",
                    "poll": {"token": "p", "endpoint": f"{CLOUD}/login/v2/poll"},
                }
            if url.endswith("/poll"):
                return 200, {"loginName": "kevin", "appPassword": "a"}
            return 200, {}

        with (
            mock.patch.object(sso_login, "request", side_effect=answer),
            self.assertRaisesRegex(sso_login.LoginError, "not walle"),
        ):
            sso_login.nextcloud_login(CLOUD, "walle")
        self.assertEqual(calls[-1], (f"{CLOUD}/ocs/v2.php/core/apppassword", "DELETE"))


if __name__ == "__main__":
    unittest.main()
