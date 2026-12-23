import argparse
import importlib.util
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import signin
import sso_core

LoginError = sso_core.LoginError
PLUGIN_DIR = "/opt/data/plugins/infinito-vault"
STORE_FILE = "credential_store.py"
VAULT_ENV_KEYS = (
    "HERMES_VAULT_URL",
    "HERMES_VAULT_USER",
    "HERMES_VAULT_PATH",
    "HERMES_VAULT_BOOTSTRAP",
    "HERMES_VAULT_LOG",
    "HERMES_VAULT_IMPORTABLE_ENV",
    "HERMES_VAULT_EXPORTS",
)
HOMESERVER_ENV_KEY = "MATRIX_HOMESERVER"
OTP_ATTRIBUTE = "otp"
USER_ATTRIBUTE = "UserName"
URL_ATTRIBUTE = "URL"
MATRIX_ID = re.compile(r"^@[^:\s]+:[^\s]+$")
HOMESERVER = re.compile(r"^https://[A-Za-z0-9.-]+(:[0-9]{1,5})?$")


@dataclass(frozen=True)
class Target:
    homeserver: str
    user: str
    entry: str
    token_entry: str


@dataclass(frozen=True)
class Runtime:
    opener: object
    send: object
    clock: sso_core.Clock


def say(*lines):
    print(*lines, sep="\n", flush=True)


def warn(*lines):
    print(*lines, sep="\n", file=sys.stderr, flush=True)


def load_store(plugin_dir):
    """
    Args:
        plugin_dir: the directory of the Hermes vault plugin.

    Returns:
        The loaded credential_store module.

    Raises:
        LoginError: the plugin is missing, so no vault is available.
    """
    path = Path(plugin_dir, STORE_FILE)
    if not path.is_file():
        raise LoginError(f"the vault plugin is missing at {path}; the vault is off")
    spec = importlib.util.spec_from_file_location("infinito_credential_store", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def vault_environment(environ):
    """
    Args:
        environ: the process environment.

    Returns:
        Only the HERMES_VAULT_* variables the vault plugin reads.
    """
    return {key: environ[key] for key in VAULT_ENV_KEYS if key in environ}


def gateway_homeserver(environ):
    """
    Args:
        environ: the process environment.

    Returns:
        The address of the Matrix server the gateway uses, as the deploy set
        it. The previous token belongs to that server and goes to no other.

    Raises:
        LoginError: the environment names no server.
    """
    if HOMESERVER_ENV_KEY not in environ:
        raise LoginError(f"unset: {HOMESERVER_ENV_KEY}, the server your gateway uses")
    return environ[HOMESERVER_ENV_KEY].rstrip("/")


class VaultAccess:
    def __init__(self, vault, vault_error):
        """
        Args:
            vault: the Hermes credential_store.Vault.
            vault_error: the VaultError class of that module.
        """
        self.vault = vault
        self.vault_error = vault_error

    def account(self, entry):
        """
        Args:
            entry: the vault entry of the single sign-on account.

        Returns:
            The sso_core.Credentials: user name, password, otp attribute or
            None, and the URL of the single sign-on they belong to.

        Raises:
            LoginError: the entry is unreadable or lacks a user name, password
                or URL.
        """
        try:
            fields = self.vault.show(entry)
            password = self.vault.secret(entry)
            seed = self._optional_seed(entry)
        except self.vault_error:
            raise LoginError(f"vault entry {entry} is unreadable") from None
        username, sso = fields.get(USER_ATTRIBUTE, ""), fields.get(URL_ATTRIBUTE, "")
        missing = [
            name
            for name, value in (("user name", username), ("password", password), ("URL", sso))
            if not value
        ]
        if missing:
            raise LoginError(f"vault entry {entry} has no {' and no '.join(missing)}")
        return sso_core.Credentials(username, password, seed or None, sso)

    def _optional_seed(self, entry):
        try:
            return self.vault._read("show", "-s", "-a", OTP_ATTRIBUTE, entry).strip()
        except self.vault_error:
            return None

    def token(self, entry):
        """
        Args:
            entry: the vault entry that holds the Matrix access token.

        Returns:
            The stored token, or None when the entry does not exist yet.
        """
        try:
            return self.vault.secret(entry) or None
        except self.vault_error:
            return None

    def store_token(self, entry, token):
        """
        Args:
            entry: the vault entry that holds the Matrix access token.
            token: the new access token.

        Raises:
            LoginError: the write failed; the message never names the token.
        """
        try:
            self.vault.set_secrets("matrix-login", {entry: token})
        except self.vault_error:
            raise LoginError(f"storing the token in {entry} failed") from None


def check_inputs(target):
    if not HOMESERVER.match(target.homeserver):
        raise LoginError(
            f"{HOMESERVER_ENV_KEY} '{target.homeserver}' is no homeserver address; it starts with https:// and has no path"
        )
    if not MATRIX_ID.match(target.user):
        raise LoginError(
            f"--user '{target.user}' is no Matrix ID like @walle:example.org"
        )
    if not target.entry.strip():
        raise LoginError("--entry is empty")
    if not target.token_entry.strip():
        raise LoginError("--token-entry is empty")
    if target.entry == target.token_entry:
        raise LoginError("--entry and --token-entry name the same vault entry")


def revoke_previous(target, runtime, old_token, new_token):
    if not old_token or old_token == new_token:
        return None
    try:
        status = sso_core.logout(runtime.send, target.homeserver, old_token)
    except LoginError:
        status = None
    revoked = status in (200, 401)
    if not revoked:
        warn("WARN: the previous token could not be logged out; revoke its device")
    return revoked


def discard(target, runtime, new_token):
    try:
        status = sso_core.logout(runtime.send, target.homeserver, new_token)
    except LoginError:
        status = None
    if status not in (200, 401):
        warn("WARN: the new token could not be logged out; revoke its device")


def login(target, access, runtime):
    """
    Args:
        target: the Target: homeserver, Matrix ID and the two vault entries.
        access: the VaultAccess.
        runtime: the Runtime: opener, JSON request function and clock.

    Returns:
        dict with user_id and old_token_revoked (True, False, or None when no
        earlier token was stored).

    Raises:
        LoginError: any step fails; the new token is logged out when it
            cannot be verified or stored.
    """
    check_inputs(target)
    credentials = access.account(target.entry)
    old_token = access.token(target.token_entry)
    login_token = signin.headless_login_token(
        signin.Browser(runtime.opener, target.homeserver, credentials.sso),
        target.homeserver,
        credentials,
        runtime.clock,
    )
    result = sso_core.exchange_login_token(
        runtime.send, target.homeserver, target.user, login_token
    )
    new_token = result["access_token"]
    try:
        sso_core.verify_whoami(runtime.send, target.homeserver, target.user, new_token)
        access.store_token(target.token_entry, new_token)
    except LoginError:
        discard(target, runtime, new_token)
        raise
    return {
        "user_id": result["user_id"],
        "old_token_revoked": revoke_previous(target, runtime, old_token, new_token),
    }


def parse_args(argv):
    parser = argparse.ArgumentParser(prog="login.py")
    parser.add_argument("--user", required=True)
    parser.add_argument("--entry", required=True)
    parser.add_argument("--token-entry", required=True)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        target = Target(
            gateway_homeserver(os.environ), args.user, args.entry, args.token_entry
        )
        store = load_store(PLUGIN_DIR)
        vault = store.Vault(store.Settings(vault_environment(os.environ)))
        runtime = Runtime(
            sso_core.make_opener(),
            sso_core.request,
            sso_core.Clock(time.time, time.sleep),
        )
        result = login(target, VaultAccess(vault, store.VaultError), runtime)
    except LoginError as error:
        warn(f"FAIL: {error}")
        return 1
    except Exception as error:
        warn(f"FAIL: unexpected {type(error).__name__}; no detail is printed")
        return 1
    say(
        f"OK: signed in as {result['user_id']}",
        f"OK: the new token is stored in the vault entry {args.token_entry}",
    )
    if result["old_token_revoked"] is not None:
        say(
            "OK: the previous token is logged out"
            if result["old_token_revoked"]
            else "WARN: the previous token is still valid"
        )
    say("NEXT: restart your own Hermes so the gateway reads the new token")
    return 0


if __name__ == "__main__":
    sys.exit(main())
