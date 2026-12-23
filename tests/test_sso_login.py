import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "setup"))

import sso_login

CLOUD = "https://cloud.example.org"
MATRIX = "https://matrix.example.org"
STAND_IN = """import sys
answers = {answers!r}
service = sys.argv[1]
print(answers[service] if service in answers else "")
sys.exit(service not in answers)
"""


def run_account_wizard(answers):
    """Args:
        answers: what the stand-in for sso_login.py prints per service; it
            fails for every service that is missing.

    Returns:
        What the wizard shows on the terminal until it ends.
    """
    typed = ["", MATRIX, CLOUD, "walle", ""]
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        shutil.copytree(ROOT / "scripts", root / "scripts")
        shutil.copy(ROOT / "config.env.example", root / "config.env")
        (root / "scripts" / "setup" / "sso_login.py").write_text(
            STAND_IN.format(answers=answers)
        )
        (root / "vault").write_text("invented")
        result = subprocess.run(
            ["script", "-qec", f"bash {root}/scripts/setup/account.sh", "/dev/null"],
            input="".join(f"{line}\n" for line in typed),
            env={
                "HOME": folder,
                "PATH": os.environ["PATH"],
                "XDG_RUNTIME_DIR": folder,
                "PYTHON_BIN": sys.executable,
                "ANSIBLE_VAULT_BIN": sys.executable,
                "VAULT_PASSWORD_FILE": str(root / "vault"),
            },
            capture_output=True,
            check=False,
            text=True,
            timeout=60,
        )
    return result.stdout


class FakeServer:
    server_address = ("127.0.0.1", 1)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def handle_request(self):
        sso_login.TokenCatcher.token = "login-token"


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

    def test_a_sign_in_link_to_another_server_is_never_shown(self):
        flow = {
            "login": "https://evil.example.net/login",
            "poll": {"token": "p", "endpoint": f"{CLOUD}/login/v2/poll"},
        }
        with (
            mock.patch.object(sso_login, "request", return_value=(200, flow)),
            mock.patch.object(sso_login, "open_in_private_window") as shown,
            self.assertRaisesRegex(sso_login.LoginError, "not one of the pinned"),
        ):
            sso_login.nextcloud_login(CLOUD, "walle")
        shown.assert_not_called()

    def test_a_grant_for_the_wrong_account_that_stays_valid_is_named(self):
        flow = {
            "login": f"{CLOUD}/login/v2/flow/x",
            "poll": {"token": "p", "endpoint": f"{CLOUD}/login/v2/poll"},
        }
        granted = {"loginName": "kevin", "appPassword": "invented"}
        for end, named in (
            ((500, {}), True),
            (sso_login.LoginError("down"), True),
            ((401, {}), False),
        ):
            answers = [(200, flow), (200, granted), end]
            with (
                self.subTest(end=end),
                mock.patch.object(sso_login, "request", side_effect=answers),
                self.assertRaisesRegex(sso_login.LoginError, "not walle") as raised,
            ):
                sso_login.nextcloud_login(CLOUD, "walle")
            self.assertEqual(sso_login.CLOUD_PASSWORDS in str(raised.exception), named)
            self.assertNotIn("invented", str(raised.exception))

    def test_revoke_ends_what_was_granted_and_names_what_is_left(self):
        logout = f"{MATRIX}/_matrix/client/v3/logout"
        delete = f"{CLOUD}/ocs/v2.php/core/apppassword"
        done, refused = (200, {}), (500, {})
        cases = (
            ("t", "a", [done, done], [logout, delete], 0),
            ("t", "", [done], [logout], 0),
            ("", "a", [done], [delete], 0),
            ("t", "a", [refused, done], [logout, delete], 1),
            ("t", "a", [refused, refused], [logout, delete], 2),
            ("t", "a", [sso_login.LoginError("down"), done], [logout, delete], 1),
        )
        for token, app_password, answers, expected, left in cases:
            with (
                self.subTest(token=token, app_password=app_password, answers=answers),
                mock.patch.object(sso_login, "request", side_effect=answers) as request,
            ):
                result = sso_login.revoke(MATRIX, CLOUD, "walle", token, app_password)
                self.assertEqual([call.args[0] for call in request.call_args_list], expected)
                self.assertEqual(len(result), left)

    def test_the_wizard_names_the_access_a_cut_off_sign_in_may_leave(self):
        matrix, cloud = sso_login.sso_core.MATRIX_SESSIONS, sso_login.CLOUD_PASSWORDS
        signed_in = {"matrix": '{"access_token": "invented"}', "revoke": ""}
        for answers, named, silent in (({}, matrix, cloud), (signed_in, cloud, matrix)):
            with self.subTest(answers=answers):
                shown = run_account_wizard(answers)
                self.assertIn(f"end the newest entry under {named}", shown)
                self.assertNotIn(f"end the newest entry under {silent}", shown)


if __name__ == "__main__":
    unittest.main()
