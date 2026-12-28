import json
import re
from unittest.mock import Mock, patch
from urllib.parse import parse_qs

import access
import films

from ..video_queue._support import QueueCase

UUID = "00000000-0000-4000-8000-000000000001"
SSO = "https://sso.example.org"
API = films.ORIGIN + films.API
VIDEO = f"{API}videos/{UUID}"
PLUGIN = f"{films.ORIGIN}/plugins/auth-openid-connect"
LOGIN = f'<form action="{SSO}/login"><input name="username"><input name="password" type="password"></form>'
HANDOVER = (
    f'<form action="{PLUGIN}/router/code-cb"><input name="code" value="once"><input name="state" value="s">'
    '<input type="submit" value="Continue"></form>'
)
CONFIG = {"plugin": {"registeredExternalAuths": [{"name": "auth-openid-connect", "version": "9.8.7", "authName": "openid-connect"}]}}


class Answer:
    def __init__(self, status, body="", **headers):
        self.status, self.headers = status, headers
        self.body = body if isinstance(body, str) else json.dumps(body)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def read(self):
        return self.body.encode()


class Server:
    def __init__(self):
        self.calls, self.got = [], b""
        self.video = {"uuid": UUID, "name": "a | Folge 1", "privacy": {"id": 3}, "state": {"id": 1}, "description": ""}
        self.keeps_changes = True
        self.pages = {
            ("GET", f"{API}config"): Answer(200, CONFIG),
            ("GET", f"{PLUGIN}/9.8.7/auth/openid-connect"): Answer(302, Location=f"{SSO}/start"),
            ("GET", f"{SSO}/start"): Answer(200, LOGIN),
            ("POST", f"{SSO}/login"): Answer(200, HANDOVER),
            ("POST", f"{PLUGIN}/router/code-cb"): Answer(302, Location="/login?externalAuthToken=proof&username=walle"),
            ("GET", f"{films.ORIGIN}/login"): Answer(200),
            ("GET", f"{API}oauth-clients/local"): Answer(200, {"client_id": "app", "client_secret": "hidden"}),
            ("POST", f"{API}users/token"): Answer(200, {"access_token": "key"}),
            ("GET", f"{API}users/me"): Answer(200, {"username": "walle", "videoChannels": [{"id": 5, "name": "strom_und_seele"}]}),
            ("GET", f"{API}users/me/videos"): Answer(200, {"data": [], "total": 0}),
            ("POST", f"{API}users/revoke-token"): Answer(200, {}),
        }

    def open(self, request, timeout):
        url, method = request.full_url.split("?")[0], request.get_method()
        self.calls.append((method, url, request.data or b"", request.get_header("Authorization")))
        if url.endswith("-resumable"):
            return self.take_film(request) if method == "PUT" else Answer(201, Location=f"{url.removeprefix('https:')}?upload_id=1")
        if method == "PUT":
            return self.change(request.data)
        return Answer(200, self.video) if url.startswith(f"{API}videos/") else self.pages[method, url]

    def take_film(self, request):
        self.got += request.data
        if len(self.got) == int(request.get_header("Content-range").rsplit("/", 1)[1]):
            return Answer(200, {"video": {"uuid": UUID}})
        return Answer(308, **({"Range": f"bytes=0-{len(self.got) - 1}"} if self.got else {}))

    def change(self, body):
        fields = {name.decode(): value.decode() for name, value in re.findall(rb'name="([^"]+)"\r\n\r\n(.*?)\r\n--', body, re.DOTALL)}
        if self.keeps_changes and "privacy" in fields:
            self.video["privacy"] = {"id": int(fields["privacy"])}
        if self.keeps_changes and "description" in fields:
            self.video["description"] = fields["description"]
        if self.keeps_changes and "scheduleUpdate[updateAt]" in fields:
            self.video["scheduledUpdate"] = {"updateAt": fields["scheduleUpdate[updateAt]"]}
        return Answer(204)

    def count(self, method, url):
        return [call[:2] for call in self.calls].count((method, url))

    def form(self, url):
        return next(parse_qs(body.decode()) for _, address, body, _ in self.calls if address == url)


class ServerCase(QueueCase):
    def setUp(self):
        super().setUp()
        self.server, self.vault = Server(), Mock()
        self.vault.account.return_value = access.core.Credentials("walle", "password-of-walle", None, SSO)
        for place, name, value in ((access.core, "make_opener", self.server), (access.login.api, "vault_access", self.vault)):
            patcher = patch.object(place, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
