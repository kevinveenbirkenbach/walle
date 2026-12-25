import importlib
import json
import os
import sys
import urllib.parse
import urllib.request

SERVER = "https://microblog.veen.world"
ACCOUNT = "117799485158936521"
KEY_ENTRY = "Mastodon/api"
SSO_ENTRY = "Wall-E"
sys.path.insert(0, "/opt/data/skills/charter/walle-matrix-login")

login = importlib.import_module("login")
sso_core = importlib.import_module("sso_core")


class ApiError(Exception):
    pass


class Refused(ApiError):
    pass


def vault_access() -> login.VaultAccess:
    """Returns:
        The vault. Use it for KEY_ENTRY and SSO_ENTRY only and never print a value.
    """
    store = login.load_store(login.PLUGIN_DIR)
    settings = store.Settings(login.vault_environment(os.environ))
    return login.VaultAccess(store.Vault(settings), store.VaultError)


class Client:
    server = SERVER

    def __init__(self, token: str, opener) -> None:
        """Args:
            token: the access token.
            opener: follows no redirect, so the token never reaches another server.
        """
        self._token = token
        self._opener = opener

    def _send(self, path: str, body: bytes | None, headers: dict):
        url = f"{self.server}/api/{path}"
        sent = {"Authorization": f"Bearer {self._token}", "User-Agent": "walle", **headers}
        request = urllib.request.Request(url, data=body, headers=sent)
        try:
            status, _, raw = sso_core.fetch(lambda: self._opener.open(request, timeout=sso_core.REQUEST_TIMEOUT), url)
        except sso_core.LoginError as error:
            raise ApiError(str(error)) from None
        if status == 401:
            raise Refused("the Mastodon key is refused")
        if status != 200:
            raise ApiError(f"{path.split('?')[0]} HTTP {status}")
        return json.loads(raw)

    def get(self, path: str, **query):
        return self._send(path + "?" + urllib.parse.urlencode(query), None, {})

    def post(self, path: str, key: str, body: dict):
        """Args:
            path: the address below /api/.
            key: the idempotency key; the same key never posts twice within an hour.
            body: the JSON body.

        Returns:
            The answer of the server.
        """
        headers = {"Content-Type": "application/json", "Idempotency-Key": key}
        return self._send(path, json.dumps(body).encode(), headers)

    def require_account(self) -> None:
        if self.get("v1/accounts/verify_credentials")["id"] != ACCOUNT:
            raise ApiError("the Mastodon key belongs to another account")
