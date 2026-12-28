import contextlib
import io
import unittest

import access

from ._server import API, PLUGIN, SSO, Answer, ServerCase


class AccessTest(ServerCase):
    def ended(self):
        return self.server.count("POST", f"{API}users/revoke-token")

    def test_the_whole_way_to_an_access_that_ends(self):
        with access.signed_in():
            self.assertEqual(self.ended(), 0)
        self.assertEqual(self.ended(), 1)
        self.assertEqual(self.server.form(f"{PLUGIN}/router/code-cb"), {"code": ["once"], "state": ["s"]})
        self.assertEqual(self.server.form(f"{API}users/token")["externalAuthToken"], ["proof"])

    def test_the_access_ends_when_the_work_fails(self):
        with self.assertRaises(ZeroDivisionError), access.signed_in():
            raise ZeroDivisionError
        self.assertEqual(self.ended(), 1)

    def test_an_access_that_does_not_end_is_told(self):
        self.server.pages["POST", f"{API}users/revoke-token"] = Answer(500)
        with contextlib.redirect_stderr(io.StringIO()) as told, access.signed_in():
            pass
        self.assertTrue(told.getvalue())
        self.assertNotIn("key", told.getvalue())

    def test_another_account_is_refused_and_its_access_ends(self):
        self.server.pages["GET", f"{API}users/me"] = Answer(200, {"username": "other"})
        with self.assertRaises(access.core.LoginError), access.signed_in():
            self.fail("the work began")
        self.assertEqual(self.ended(), 1)

    def test_only_the_sign_in_account_is_read_and_nothing_is_stored(self):
        with access.signed_in():
            pass
        self.assertEqual([call[0] for call in self.vault.mock_calls], ["account"])
        self.vault.account.assert_called_once_with("Wall-E")

    def test_password_and_key_reach_only_their_own_server(self):
        with access.signed_in():
            pass
        self.assertEqual({url for _, url, body, _ in self.server.calls if b"password-of-walle" in body}, {f"{SSO}/login"})
        self.assertTrue(all(url.startswith(API) for _, url, _, key in self.server.calls if key))
        with self.assertRaises(access.core.LoginError):
            access.Door("key", self.server)("GET", "@evil.test/")

    def test_a_refused_exchange_does_not_repeat_the_answer(self):
        self.server.pages["POST", f"{API}users/token"] = Answer(400, {"detail": "hidden"})
        with self.assertRaises(access.core.LoginError) as raised, access.signed_in():
            self.fail("the work began")
        self.assertNotIn("hidden", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
