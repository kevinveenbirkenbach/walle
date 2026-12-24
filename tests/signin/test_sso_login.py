import contextlib
import io
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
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

PROGRAMS = {
    "keepassxc-cli": "",
    "ansible-vault": "cat >/dev/null; printf '%s: !vault |\\n  1\\n' \"${@: -1}\"",
    "curl": """body="$(sed -n 's/^output = "\\(.*\\)"$/\\1/p')"
echo '<d:href>/remote.php/dav/files/walle/%1B%5B31mkeys.kdbx</d:href>' >"$body"
printf 207""",
}


def run_wizard(name, typed, answers, inventory):
    """Args:
        name: the wizard, account or vault.
        typed: the lines the operator types.
        answers: what the stand-in for sso_login.py prints per service; it
            fails for every service that is missing.
        inventory: text of the inventory file of the box.

    Returns:
        What the wizard shows on the terminal until it ends.
    """
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        shutil.copytree(ROOT / "scripts", root / "scripts")
        shutil.copy(ROOT / "inventory/config.env.example", root / "config.env")
        (root / "scripts" / "setup" / "sso_login.py").write_text(
            STAND_IN.format(answers=answers)
        )
        (root / "vault").write_text("invented")
        live = root / "inventory" / "live" / "host_vars"
        live.mkdir(parents=True)
        (live / "walle-robot.yml").write_text(inventory)
        (root / "bin").mkdir()
        for program, text in PROGRAMS.items():
            path = root / "bin" / program
            path.write_text(f"#!/usr/bin/env bash\n{text}\n")
            path.chmod(0o755)
        result = subprocess.run(
            ["script", "-qec", f"bash {root}/scripts/setup/{name}.sh", "/dev/null"],
            input="".join(f"{line}\n" for line in typed),
            env={
                "HOME": folder,
                "PATH": f"{root}/bin:{os.environ['PATH']}",
                "XDG_RUNTIME_DIR": folder,
                "PYTHON_BIN": sys.executable,
                "ANSIBLE_VAULT_BIN": f"{root}/bin/ansible-vault",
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
    way = "/invented"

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
        address = f"http://127.0.0.1:{server.server_address[1]}{server.way}"
        worker = threading.Thread(target=server.handle_request)
        worker.start()
        with urllib.request.urlopen(f"{address}?loginToken=abc") as page:
            self.assertEqual(page.status, 200)
        worker.join()
        server.server_close()
        self.assertEqual(sso_login.TokenCatcher.token, "abc")

    def test_only_an_answer_to_the_own_return_address_ends_the_sign_in(self):
        sent = []

        def visit(*pages):
            for page in pages:
                with contextlib.suppress(OSError):
                    urllib.request.urlopen(page).close()

        def browser(url, _account):
            (back,) = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["redirectUrl"]
            foreign = urllib.parse.urljoin(back, "/?loginToken=foreign")
            pages = (foreign, foreign, f"{back}?loginToken=own")
            threading.Thread(target=visit, args=pages).start()

        def answer(_url, data):
            sent.append(data)
            return 200, {"user_id": "@walle:example.org", "access_token": "t"}

        with (
            mock.patch.object(sso_login, "open_in_private_window", side_effect=browser),
            mock.patch.object(sso_login, "request", side_effect=answer),
        ):
            sso_login.matrix_login(MATRIX, "@walle:example.org")
        self.assertEqual([data["token"] for data in sent], ["own"])

    def test_a_silent_connection_does_not_hold_up_the_sign_in(self):
        server = sso_login.catch_login_token()
        self.addCleanup(server.server_close)
        with socket.create_connection(server.server_address):
            worker = threading.Thread(target=server.handle_request, daemon=True)
            worker.start()
            worker.join(timeout=30)
            self.assertFalse(worker.is_alive())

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

    def test_an_odd_answer_of_the_nextcloud_is_a_login_error(self):
        flow = {
            "login": f"{CLOUD}/login/v2/flow/x",
            "poll": {"token": "p", "endpoint": f"{CLOUD}/login/v2/poll"},
        }
        odd_flows = ({"login": 1}, {**flow, "poll": "p"}, {**flow, "poll": {"token": "p"}})
        for answers in (
            *([(200, odd)] for odd in odd_flows),
            [(200, flow), (200, {"loginName": "walle", "appPassword": None})],
            [(200, flow), (200, {"loginName": "\ud800", "appPassword": "invented"})],
            [(200, flow), (200, {"loginName": "\x1b[31mwalle", "appPassword": "invented"})],
        ):
            with (
                self.subTest(answers=answers),
                mock.patch.object(sso_login, "request", side_effect=answers),
                self.assertRaisesRegex(sso_login.LoginError, "answer of the Nextcloud"),
            ):
                sso_login.nextcloud_login(CLOUD, "walle")

    def test_a_stopped_sign_in_ends_in_a_plain_sentence(self):
        with (
            mock.patch.object(sso_login, "request", side_effect=KeyboardInterrupt),
            contextlib.redirect_stderr(io.StringIO()) as shown,
        ):
            self.assertEqual(sso_login.main(["nextcloud", "--url", CLOUD, "--account", "walle"]), 1)
        self.assertIn("you stopped the sign-in", shown.getvalue())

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
                shown = run_wizard("account", ["", MATRIX, CLOUD, "walle", ""], answers, "")
                self.assertIn(f"end the newest entry under {named}", shown)
                self.assertNotIn(f"end the newest entry under {silent}", shown)

    def test_the_account_wizard_keeps_the_password_that_opens_the_database(self):
        answers = {"matrix": '{"access_token": "invented"}', "nextcloud": '{"app_password": "invented"}'}
        typed = ["", MATRIX, CLOUD, "walle", "", "@alice:example.org", ""]
        for held, new in (
            ("", True),
            ('        vault_master_password: "<vault: empty>"\n', True),
            ("        vault_master_password: !vault |\n          1\n", False),
        ):
            with self.subTest(held=held):
                shown = run_wizard("account", typed, answers, held)
                self.assertIn("vault_nextcloud_app_password: !vault |", shown)
                self.assertIn("OK: account walle set up", shown)
                self.assertEqual("vault_master_password: !vault |" in shown, new)

    def test_the_vault_wizard_ends_the_app_password_it_leaves_unused(self):
        granted = {"nextcloud": '{"app_password": "invented"}', "revoke": "all ended"}
        named = f"end the newest entry under {sso_login.CLOUD_PASSWORDS}"
        for answers, expected, silent in (
            ({}, named, "all ended"),
            (granted, "all ended", named),
        ):
            with self.subTest(answers=answers):
                shown = run_wizard("vault", ["", CLOUD, "walle", "9"], answers, "")
                self.assertIn(expected, shown)
                self.assertNotIn(silent, shown)
                self.assertNotIn("invented", shown)

    def test_the_name_of_a_shared_file_never_writes_into_the_terminal(self):
        answers = {"nextcloud": '{"app_password": "invented"}', "revoke": "all ended"}
        shown = run_wizard("vault", ["", CLOUD, "walle", "1"], answers, "")
        self.assertIn("1. /[31mkeys.kdbx", shown)
        self.assertNotIn("\x1b", shown)
        self.assertIn("rename the file", shown)
        self.assertIn("all ended", shown)


if __name__ == "__main__":
    unittest.main()
