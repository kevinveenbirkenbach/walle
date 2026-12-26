import contextlib
import io
import unittest
import unittest.mock

from tests.signin._matrix_sso import (
    CODE_AT_59,
    CONFIRM,
    FAKE_PASSWORD,
    FIXED_CLOCK,
    HOME,
    LOGIN_FORM,
    OTP_FORM,
    OTPAUTH,
    SSO,
    FakeOpener,
    accepting_sso,
    html,
    login,
    redirect,
    sso_core,
    sso_routes,
)

USER = "@walle:example.org"
TARGET = login.Target(HOME, USER, "Sso/walle", "Matrix")
ARGUMENTS = {"--user": USER, "--entry": "Sso/walle", "--token-entry": "Matrix"}


class VaultError(Exception):
    pass


class FakeVault:
    def __init__(self, token, seed, store_fails):
        self.token = token
        self.seed = seed
        self.store_fails = store_fails
        self.written = {}

    def show(self, entry):
        return {"UserName": "walle", "URL": SSO}

    def secret(self, entry):
        if entry == "Matrix":
            if self.token is None:
                raise VaultError("no such entry")
            return self.token
        return FAKE_PASSWORD

    def _read(self, *args):
        if self.seed is None:
            raise VaultError("no such attribute")
        return self.seed + "\n"

    def set_secrets(self, action, values):
        if self.store_fails:
            raise VaultError("write failed")
        self.written.update(values)


class FakeSend:
    def __init__(self, user_id, whoami_id, logout_status):
        self.user_id = user_id
        self.whoami_id = whoami_id
        self.logout_status = logout_status
        self.whoami_status = 200
        self.whoami_body = {"user_id": whoami_id}
        self.calls = []

    def __call__(self, url, data=None, headers=None, method=None):
        self.calls.append((url, data, headers))
        if url.endswith("/login"):
            return 200, {"user_id": self.user_id, "access_token": "new-token"}
        if url.endswith("/whoami"):
            return self.whoami_status, self.whoami_body
        if url.endswith("/logout"):
            return self.logout_status, {}
        raise AssertionError(url)

    def logouts(self):
        return [c[2]["Authorization"] for c in self.calls if c[0].endswith("/logout")]


def run_login(vault, opener, send):
    return login.login(
        TARGET,
        login.VaultAccess(vault, VaultError),
        login.Runtime(opener, send, FIXED_CLOCK),
    )


class QuietTest(unittest.TestCase):
    def setUp(self):
        self.err = io.StringIO()
        quiet = contextlib.redirect_stderr(self.err)
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)


class FlowTest(QuietTest):
    def test_full_flow_via_confirmation_page_stores_token_and_revokes_old(self):
        opener = FakeOpener(
            sso_routes(
                [redirect(f"{HOME}/_synapse/client/oidc/callback?s=1")],
                [html(CONFIRM)],
            )
        )
        vault, send = FakeVault("old-token", OTPAUTH, False), FakeSend(USER, USER, 200)
        result = run_login(vault, opener, send)
        self.assertEqual(vault.written, {"Matrix": "new-token"})
        self.assertEqual(result, {"user_id": USER, "old_token_revoked": True})
        self.assertEqual(send.logouts(), ["Bearer old-token"])
        posts = [data for _, data in opener.seen if data]
        self.assertEqual(posts[0]["username"], ["walle"])
        self.assertEqual(posts[0]["password"], [FAKE_PASSWORD])
        self.assertEqual(posts[0]["credentialId"], [""])
        self.assertNotIn("rememberMe", posts[0])
        self.assertEqual(posts[1]["otp"], [CODE_AT_59])
        self.assertEqual(posts[1]["selectedCredentialId"], ["c1"])

    def test_token_in_final_redirect_without_confirmation_page(self):
        vault = FakeVault(None, OTPAUTH, False)
        result = run_login(vault, accepting_sso(), FakeSend(USER, USER, 200))
        self.assertIsNone(result["old_token_revoked"])
        self.assertEqual(vault.written, {"Matrix": "new-token"})

    def test_missing_otp_attribute_fails_clearly(self):
        opener = FakeOpener(sso_routes([html(OTP_FORM)], []))
        with self.assertRaisesRegex(sso_core.LoginError, "no otp attribute"):
            run_login(FakeVault(None, None, False), opener, FakeSend(USER, USER, 200))

    def test_refused_password_fails(self):
        routes = sso_routes([], [])
        routes[2] = (routes[2][0], [html(LOGIN_FORM)])
        with self.assertRaisesRegex(sso_core.LoginError, "user name or password"):
            run_login(FakeVault(None, OTPAUTH, False), FakeOpener(routes), FakeSend(USER, USER, 200))

    def test_user_mismatch_logs_out_and_stores_nothing(self):
        vault, send = FakeVault(None, OTPAUTH, False), FakeSend("@kevin:example.org", USER, 200)
        with self.assertRaisesRegex(sso_core.LoginError, "not @walle"):
            run_login(vault, accepting_sso(), send)
        self.assertEqual(send.logouts(), ["Bearer new-token"])
        self.assertEqual(vault.written, {})

    def test_user_mismatch_names_a_session_that_stays_valid(self):
        for status, named in ((500, True), (401, False), (200, False)):
            send = FakeSend("@kevin:example.org", USER, status)
            with (
                self.subTest(status=status),
                self.assertRaisesRegex(sso_core.LoginError, "not @walle") as raised,
            ):
                run_login(FakeVault(None, OTPAUTH, False), accepting_sso(), send)
            self.assertEqual("still valid" in str(raised.exception), named)
            self.assertNotIn("new-token", str(raised.exception))

    def test_whoami_mismatch_logs_out(self):
        send = FakeSend(USER, "@kevin:example.org", 200)
        with self.assertRaisesRegex(sso_core.LoginError, "whoami says"):
            run_login(FakeVault(None, OTPAUTH, False), accepting_sso(), send)
        self.assertEqual(send.logouts(), ["Bearer new-token"])

    def test_failed_store_logs_the_new_token_out(self):
        send = FakeSend(USER, USER, 200)
        with self.assertRaisesRegex(sso_core.LoginError, "storing the token") as raised:
            run_login(FakeVault(None, OTPAUTH, True), accepting_sso(), send)
        self.assertEqual(send.logouts(), ["Bearer new-token"])
        self.assertNotIn("write failed", str(raised.exception))

    def test_refused_whoami_logs_the_new_token_out(self):
        vault, send = FakeVault(None, OTPAUTH, False), FakeSend(USER, USER, 200)
        send.whoami_status = 503
        with self.assertRaisesRegex(sso_core.LoginError, "whoami refused"):
            run_login(vault, accepting_sso(), send)
        self.assertEqual(send.logouts(), ["Bearer new-token"])
        self.assertEqual(vault.written, {})

    def test_whoami_list_body_logs_the_new_token_out(self):
        vault, send = FakeVault(None, OTPAUTH, False), FakeSend(USER, USER, 200)
        send.whoami_body = ["x"]
        with self.assertRaises(sso_core.LoginError):
            run_login(vault, accepting_sso(), send)
        self.assertEqual(send.logouts(), ["Bearer new-token"])
        self.assertEqual(vault.written, {})

    def test_refused_cleanup_logout_warns(self):
        send = FakeSend(USER, USER, 500)
        send.whoami_status = 503
        with self.assertRaisesRegex(sso_core.LoginError, "whoami refused"):
            run_login(FakeVault(None, OTPAUTH, False), accepting_sso(), send)
        self.assertEqual(send.logouts(), ["Bearer new-token"])
        self.assertIn("could not be logged out", self.err.getvalue())

    def test_failed_logout_of_old_token_is_not_fatal(self):
        vault = FakeVault("old-token", OTPAUTH, False)
        result = run_login(vault, accepting_sso(), FakeSend(USER, USER, 500))
        self.assertFalse(result["old_token_revoked"])

    def test_unexpected_page_names_its_title_only(self):
        opener = FakeOpener(
            [(HOME, [html("<title>Maintenance</title><p>secret text</p>")])]
        )
        with self.assertRaisesRegex(sso_core.LoginError, "Maintenance") as raised:
            run_login(FakeVault(None, OTPAUTH, False), opener, FakeSend(USER, USER, 200))
        self.assertNotIn("secret text", str(raised.exception))


class InputTest(QuietTest):
    def refused(self, args):
        argv = [part for pair in args.items() for part in pair]
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            login.parse_args(argv)
        return err.getvalue()

    def test_missing_arguments_name_the_input(self):
        for missing in ARGUMENTS:
            with self.subTest(missing=missing):
                given = {name: value for name, value in ARGUMENTS.items() if name != missing}
                self.assertIn(missing, self.refused(given))

    def test_nobody_can_name_another_server_in_the_command(self):
        self.assertIn(
            "--homeserver",
            self.refused(ARGUMENTS | {"--homeserver": "https://matrix.example.com"}),
        )

    def test_the_server_is_the_one_the_gateway_uses(self):
        self.assertEqual(login.gateway_homeserver({"MATRIX_HOMESERVER": f"{HOME}/"}), HOME)
        with self.assertRaisesRegex(sso_core.LoginError, "MATRIX_HOMESERVER"):
            login.gateway_homeserver({"HERMES_VAULT_URL": "u"})

    def test_bad_values_fail_early(self):
        access = login.VaultAccess(FakeVault(None, OTPAUTH, False), VaultError)
        cases = [
            ("http://matrix.example.org", USER, "Sso/walle", "Matrix", "MATRIX_HOMESERVER"),
            (HOME, "walle", "Sso/walle", "Matrix", "--user"),
            (HOME, USER, " ", "Matrix", "--entry"),
            (HOME, USER, "Sso/walle", "", "--token-entry"),
            (HOME, USER, "Matrix", "Matrix", "same vault entry"),
        ]
        runtime = login.Runtime(FakeOpener([]), FakeSend(USER, USER, 200), FIXED_CLOCK)
        for case in cases:
            with (
                self.subTest(text=case[4]),
                self.assertRaisesRegex(sso_core.LoginError, case[4]),
            ):
                login.login(login.Target(*case[:4]), access, runtime)

    def test_only_vault_variables_reach_the_plugin(self):
        environ = {"HERMES_VAULT_URL": "u", "API_KEY": "x", "HERMES_VAULT_USER": "w"}
        self.assertEqual(
            login.vault_environment(environ),
            {"HERMES_VAULT_URL": "u", "HERMES_VAULT_USER": "w"},
        )

    def test_missing_vault_plugin_is_a_clear_error(self):
        with self.assertRaisesRegex(sso_core.LoginError, "vault plugin is missing"):
            login.load_store("/nonexistent/plugin-dir")

    def test_missing_fields_in_entry(self):
        for fields, name in (({"URL": SSO}, "no user name"), ({"UserName": "walle"}, "no URL")):
            vault = FakeVault(None, OTPAUTH, False)
            vault.show = unittest.mock.Mock(return_value=fields)
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(sso_core.LoginError, name),
            ):
                login.VaultAccess(vault, VaultError).account("Sso/walle")
