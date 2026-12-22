import http.client
import unittest
import unittest.mock
import urllib.error

from tests.matrix_sso import (
    CODE_AT_59,
    CONFIRM,
    CREDENTIALS,
    FIXED_CLOCK,
    HOME,
    LOGIN_FORM,
    OTP_FORM,
    OTPAUTH,
    SECRET,
    SEED,
    SSO,
    BrokenResponse,
    FakeOpener,
    html,
    redirect,
    signin,
    sso_core,
    sso_routes,
    with_login_token,
)


def login_token(opener, clock):
    browser = signin.Browser(opener, HOME, SSO)
    return signin.headless_login_token(browser, HOME, CREDENTIALS, clock)


class TotpTest(unittest.TestCase):
    def test_rfc6238_vector_eight_digits(self):
        spec = sso_core.OtpSpec(SECRET, 8, 30, "SHA1")
        self.assertEqual(sso_core.totp(spec, 59), "94287082")

    def test_six_digit_truncation_and_zero_padding(self):
        spec = sso_core.parse_seed(SEED)
        self.assertEqual(sso_core.totp(spec, 59), CODE_AT_59)
        self.assertEqual(sso_core.totp(spec, 1111111109), "081804")

    def test_otpauth_uri_and_spaced_lowercase_base32(self):
        from_uri = sso_core.parse_seed(OTPAUTH)
        spaced = sso_core.parse_seed(" ".join(SEED[i : i + 4] for i in range(0, 32, 4)).lower())
        self.assertEqual(from_uri.secret, SECRET)
        self.assertEqual(spaced, from_uri)
        self.assertEqual((from_uri.digits, from_uri.period), (6, 30))

    def test_otpauth_parameters_are_honoured(self):
        spec = sso_core.parse_seed(
            f"otpauth://totp/x?secret={SEED}&digits=8&period=60&algorithm=sha256"
        )
        self.assertEqual((spec.digits, spec.period, spec.algorithm), (8, 60, "SHA256"))

    def test_bad_seed_is_refused_without_echo(self):
        with self.assertRaises(sso_core.LoginError) as raised:
            sso_core.parse_seed("not base32 !!")
        self.assertNotIn("not base32", str(raised.exception))
        with self.assertRaisesRegex(sso_core.LoginError, "holds no secret"):
            sso_core.parse_seed("otpauth://totp/x?issuer=y")


class ParserTest(unittest.TestCase):
    def test_login_form_fields_and_decoded_action(self):
        parsed = signin.parse_page(LOGIN_FORM)
        form = parsed.forms[0]
        self.assertIn("session=1&tab=2", form["action"])
        self.assertEqual(
            [f["name"] for f in form["inputs"]],
            ["credentialId", "username", "password", "rememberMe", "login"],
        )
        self.assertEqual(signin._kind(form), "login")
        self.assertEqual(parsed.title, "Sign in")

    def test_otp_form_is_recognised_by_its_field(self):
        self.assertEqual(signin._kind(signin.parse_page(OTP_FORM).forms[0]), "otp")

    def test_confirmation_page_link_carries_the_token(self):
        parsed = signin.parse_page(CONFIRM)
        self.assertEqual(parsed.forms, [])
        page = signin.Page(200, f"{HOME}/x", CONFIRM, None)
        self.assertEqual(signin._link_token(page, parsed), "syt_fake_login")


class AddressTest(unittest.TestCase):
    def test_token_from_location_is_never_fetched(self):
        opener = FakeOpener(
            [(HOME, [redirect("https://walle.invalid/b?loginToken=abc")])]
        )
        page = signin.Browser(opener, HOME, SSO).navigate(f"{HOME}/start")
        self.assertEqual(page.token, "abc")
        self.assertEqual(len(opener.seen), 1)

    def test_every_redirect_to_an_unpinned_address_is_refused(self):
        for target in ("https://evil.example.net/x", f"{SSO}:8443/x", f"{HOME}:8448/x"):
            away = [redirect(target)]
            to_sso = [redirect(f"{SSO}/auth/start")]
            for routes in ([(HOME, away)], [(HOME, to_sso), (SSO, away)]):
                opener = FakeOpener(routes)
                with (
                    self.subTest(target=target, hops=len(routes)),
                    self.assertRaisesRegex(sso_core.LoginError, "not one of the pinned"),
                ):
                    signin.Browser(opener, HOME, SSO).navigate(f"{HOME}/start")
                self.assertEqual(len(opener.seen), len(routes))

    def test_credentials_go_to_the_single_sign_on_only(self):
        for action in (
            f"{HOME}/login",
            "/login",
            f"{SSO}:8443/login",
            "https://evil.example.net/login",
        ):
            for form in (LOGIN_FORM, OTP_FORM):
                body = form.replace(f'action="{SSO}/auth/', f'action="{action}/')
                opener = FakeOpener([(HOME, [html(body)])])
                with (
                    self.subTest(action=action, form=form),
                    self.assertRaisesRegex(sso_core.LoginError, "not one of the pinned"),
                ):
                    login_token(opener, FIXED_CLOCK)
                self.assertEqual([data for _, data in opener.seen if data], [])

    def test_an_address_that_is_no_plain_https_is_refused(self):
        for url in (
            "https://matrix.example.org@evil.example.net/x",
            "http://matrix.example.org/x",
            "matrix.example.org",
            "https://matrix.example.org:0/x",
            "https://matrix.example.org:99999/x",
        ):
            with self.subTest(url=url), self.assertRaises(sso_core.LoginError):
                sso_core.https_origin(url)
        self.assertEqual(
            sso_core.https_origin("https://Matrix.example.org/x"),
            sso_core.https_origin("https://matrix.example.org:443"),
        )

    def test_a_broken_answer_is_a_login_error(self):
        for error in (TimeoutError("timed out"), http.client.IncompleteRead(b"half")):
            broken = BrokenResponse(error)
            refused = urllib.error.HTTPError(HOME, 502, "bad", {}, broken)
            for answer in ({"return_value": broken}, {"side_effect": refused}):
                open_answer = unittest.mock.Mock(**answer)
                with (
                    self.subTest(error=error, open_answer=open_answer),
                    self.assertRaisesRegex(sso_core.LoginError, "cannot read from"),
                ):
                    sso_core.fetch(open_answer, HOME)

    def test_an_unreachable_server_is_reported_without_the_text_of_the_error(self):
        refused = urllib.error.URLError(ConnectionRefusedError("code=secret"))
        with self.assertRaises(sso_core.LoginError) as caught:
            sso_core.fetch(unittest.mock.Mock(side_effect=refused), HOME)
        self.assertNotIn("secret", str(caught.exception))


class CodeTest(unittest.TestCase):
    def test_refused_otp_retries_on_the_next_step(self):
        waits = []
        opener = FakeOpener(sso_routes([html(OTP_FORM), with_login_token("t")], []))
        token = login_token(opener, sso_core.Clock(lambda: 59, waits.append))
        self.assertEqual(token, "t")
        self.assertEqual(waits, [2])

    def test_otp_refused_three_times_fails(self):
        opener = FakeOpener(sso_routes([html(OTP_FORM)], []))
        with self.assertRaisesRegex(sso_core.LoginError, "refused 3 times"):
            login_token(opener, FIXED_CLOCK)
