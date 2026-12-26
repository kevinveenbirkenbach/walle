import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import mastodon_login as module

APP = {"client_id": "app", "client_secret": "hidden"}
SSO = "https://sso.example.org"
CONSENT = (
    '<form action="/oauth/authorize" method="post"><input type="hidden" name="client_id" value="app">'
    '<input type="hidden" name="scope" value="read"></form>'
    '<form action="/oauth/authorize" method="post"><input type="hidden" name="_method" value="delete">'
    '<input type="hidden" name="client_id" value="app"></form>'
)
CLOCK = module.sso_core.Clock(lambda: 59, lambda seconds: None)


def page(path, body):
    return module.signin.Page(200, module.api.SERVER + path, body, None)


class ConsentTest(unittest.TestCase):
    def test_only_the_approval_of_our_app_is_sent(self):
        self.assertEqual(module.consent_fields(page("/oauth/authorize", CONSENT), "app"), {"client_id": "app", "scope": "read"})
        self.assertIsNone(module.consent_fields(page("/oauth/authorize", CONSENT), "other"))

    def test_the_code_is_read_from_mastodon_only(self):
        path = "/oauth/authorize/native?code=abc"
        self.assertEqual(module.code_in(module.api.SERVER + path), "abc")
        self.assertIsNone(module.code_in("https://evil.test" + path))

    def test_the_whole_way_to_the_code(self):
        login = f'<meta name="csrf-token" content="t"><a href="{module.SSO_PATH}">'
        pages = [page("/auth/sign_in", login), page("/home", ""), page("/oauth/authorize", CONSENT), page("/oauth/authorize/native?code=abc", "")]
        browser = Mock(sso=module.sso_core.https_origin(SSO))
        browser.navigate.side_effect = pages
        credentials = module.sso_core.Credentials("walle", "x", None, SSO)
        self.assertEqual(module.authorization_code(browser, credentials, CLOCK, "app"), "abc")


class SignInTest(unittest.TestCase):
    def run_sign_in(self, account_error):
        access = Mock()
        access.token.return_value = json.dumps({**APP, "access_token": "old", "scopes": module.SCOPES})
        access.account.return_value = SimpleNamespace(sso=SSO)
        client = Mock()
        client.require_account.side_effect = account_error
        with patch.object(module, "authorization_code", return_value="code"), \
                patch.object(module, "oauth", return_value={"access_token": "new"}), \
                patch.object(module.api, "Client", return_value=client), patch.object(module, "revoke") as revoke:
            try:
                module.sign_in(access, CLOCK)
            except module.api.ApiError:
                access.vault.set_secrets.assert_not_called()
        return revoke.call_args.args[1]

    def test_the_previous_key_ends_after_the_new_one_is_stored(self):
        self.assertEqual(self.run_sign_in(None), "old")

    def test_a_key_of_another_account_is_ended_and_not_stored(self):
        self.assertEqual(self.run_sign_in(module.api.ApiError("other")), "new")


class RightsTest(unittest.TestCase):
    def test_other_rights_need_a_new_app(self):
        key = {**APP, "access_token": "old"}
        with patch.object(module, "oauth", return_value={"client_id": "new", "client_secret": "x"}) as oauth:
            self.assertEqual(module.app_of({**key, "scopes": module.SCOPES}), APP)
            oauth.assert_not_called()
            self.assertEqual(module.app_of(key)["client_id"], "new")
            self.assertEqual(module.app_of({**key, "scopes": "read"})["client_id"], "new")


class ClientTest(unittest.TestCase):
    def answer(self, status):
        client = module.api.Client("secret-token", None)
        with patch.object(module.api.sso_core, "fetch", return_value=(status, {}, b"{}")):
            return client.get("v1/x", limit=1)

    def test_errors_never_name_the_token(self):
        for status, kind in ((401, module.api.Refused), (302, module.api.ApiError), (500, module.api.ApiError)):
            with self.subTest(status), self.assertRaises(kind) as raised:
                self.answer(status)
            self.assertNotIn("secret-token", str(raised.exception))
