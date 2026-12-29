import argparse
import base64
import fnmatch
import importlib
import json
import os
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

sys.path.append(str(Path(__file__).resolve().parents[3] / "walle-matrix-login"))

login = importlib.import_module("login")
core = login.sso_core

ADDRESS = "HERMES_VAULT_URL"
FILES = "/remote.php/dav/files/"
ACCOUNT = "/ocs/v2.php/cloud/user"
SHARES = "/ocs/v2.php/apps/files_sharing/api/v1/shares"
DAV = "{DAV:}"
FILE_ID = "{http://owncloud.org/ns}fileid"
QUESTION = (
    b'<d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns">'
    b"<d:prop><d:resourcetype/><oc:fileid/></d:prop></d:propfind>"
)
USER, LINK, FEDERATED = 0, 3, 6
KINDS = {USER: "user", 1: "group", LINK: "public link", 4: "mail", FEDERATED: "federated", 7: "team", 10: "chat"}
READ, CHANGE, CREATE, DELETE, PASS_ON = 1, 2, 4, 8, 16
RIGHTS = {READ: "read", CHANGE: "change", CREATE: "create", DELETE: "delete", PASS_ON: "pass on"}
SECRET = ("credentials", "*.kdbx", "*.kdbx.*", "*.key")


class ShareError(core.LoginError):
    pass


@dataclass(frozen=True)
class Node:
    path: str
    id: str
    is_folder: bool


@dataclass(frozen=True)
class Wish:
    path: str
    kind: int
    name: str
    may_change: bool

    def rights(self, node):
        if not self.may_change:
            return READ
        return READ | CHANGE | CREATE | DELETE if node.is_folder else READ | CHANGE

    def meets(self, share):
        """Returns:
            Whether the share is of the wished kind and for the wished person. A link with a password or for uploads is another wish.
        """
        if share["share_type"] != self.kind:
            return False
        if self.kind == LINK:
            return not share.get("password") and share["permissions"] & ~PASS_ON == READ
        return share["share_with"].casefold() == self.name.casefold()


def clean(path):
    parts = [part for part in path.split("/") if part]
    if not parts or {".", ".."} & set(parts):
        raise ShareError("name one file or folder below the top folder, without . and ..")
    return "/" + "/".join(parts)


def require_harmless(path):
    if any(fnmatch.fnmatchcase(part.casefold(), pattern) for part in path.split("/") for pattern in SECRET):
        raise ShareError(f"{path} belongs to the credentials, which are never shared")


def words(rights):
    return ", ".join(word for bit, word in RIGHTS.items() if rights & bit)


class Cloud:
    def __init__(self, address, key):
        """Args:
            address: https address of the Nextcloud. The key goes there and nowhere else.
            key: user and password, an app password of walle's own account.
        """
        core.https_origin(address)
        self.address = address.rstrip("/")
        pair = base64.b64encode(f"{key['user']}:{key['password']}".encode()).decode()
        self._headers = {"Authorization": f"Basic {pair}", "OCS-APIRequest": "true", "User-Agent": "walle"}
        self.user = self.ocs(ACCOUNT, {}, None)["id"]

    def ocs(self, path, query, form):
        """Args:
            path: the address below the cloud.
            query: what is asked for.
            form: the fields to send, None to only read.

        Raises:
            ShareError: the cloud refuses.
        """
        url = f"{self.address}{path}?{urllib.parse.urlencode({**query, 'format': 'json'})}"
        body = None if form is None else urllib.parse.urlencode(form).encode()
        status, answer = core.request(url, body, self._headers)
        if status != 200 or answer is None:
            reason = answer["ocs"]["meta"]["message"] if answer and "ocs" in answer else "no reason given"
            raise ShareError(f"the cloud refuses with HTTP {status}: {reason}")
        return answer["ocs"]["data"]

    def look(self, path):
        """Returns:
            The Node at the path, and a list of those directly in it.
        """
        url = self.address + FILES + urllib.parse.quote(self.user, safe="") + urllib.parse.quote(path)
        headers = {**self._headers, "Depth": "1", "Content-Type": "application/xml"}
        request = urllib.request.Request(url, data=QUESTION, headers=headers, method="PROPFIND")
        status, _, raw = core.fetch(lambda: core.make_opener().open(request, timeout=core.REQUEST_TIMEOUT), url)
        if status != 207:
            raise ShareError(f"there is no {path}" if status == 404 else f"{path} cannot be read, HTTP {status}")
        found = {node.path: node for node in map(self.node, ET.fromstring(raw).iter(f"{DAV}response"))}
        return found.pop(path), list(found.values())

    def node(self, response):
        href = urllib.parse.unquote(urllib.parse.urlsplit(response.findtext(f"{DAV}href")).path)
        path = href.partition(FILES + self.user)[2].rstrip("/")
        return Node(path, response.findtext(f".//{FILE_ID}"), response.find(f".//{DAV}collection") is not None)

    def below(self, path):
        for child in self.look(path)[1]:
            yield child
            if child.is_folder:
                yield from self.below(child.path)

    def shares(self, path):
        """Returns:
            The shares on the path and on every folder above it, by path, the path itself first.
        """
        places = [path, *(str(place) for place in PurePosixPath(path).parents if place.name)]
        return {place: self.ocs(SHARES, {"path": place, "reshares": "true"}, None) for place in places}

    def create(self, wish, rights):
        person = {} if wish.kind == LINK else {"shareWith": wish.name}
        self.ocs(SHARES, {}, {"path": wish.path, "shareType": wish.kind, "permissions": rights, **person})


def granted(share, node):
    """Returns:
        The rights the share gives on the node. Create and delete mean nothing on a file, and a link always may be passed on.
    """
    ignored = (PASS_ON if share["share_type"] == LINK else 0) | (0 if node.is_folder else CREATE | DELETE)
    return share["permissions"] & ~ignored


def candidates(wish, found):
    """Returns:
        Path and share of everything the person has there already. A link of a folder above does not count as a link of the file.
    """
    places = [wish.path] if wish.kind == LINK else list(found)
    return [(place, share) for place in places for share in found[place] if wish.meets(share)]


def carrier(wish, node, found):
    """Args:
        wish: what is wanted.
        node: the file or folder.
        found: the answer of Cloud.shares.

    Returns:
        Path and share that already fulfil the wish, None when a share is missing.

    Raises:
        ShareError: the person has other rights there than the wished ones.
    """
    rights = wish.rights(node)
    fitting = []
    for place, share in candidates(wish, found):
        has = granted(share, node)
        if has & ~rights or (place == wish.path and has != rights):
            raise ShareError(f"the share on {place} gives {wish.name} the rights: {words(has)}. Wanted: {words(rights)}. Change it by hand")
        if has == rights:
            fitting.append((place, share))
    return fitting[0] if fitting else None


def settle(cloud, wish):
    """Args:
        cloud: the Cloud.
        wish: what is wanted.

    Returns:
        The lines to print, after the share was read back and compared.

    Raises:
        ShareError: something is refused or differs from the wish.
    """
    require_harmless(wish.path)
    node, _ = cloud.look(wish.path)
    if node.is_folder:
        for child in cloud.below(wish.path):
            require_harmless(child.path)
    found = cloud.shares(wish.path)
    fitting = carrier(wish, node, found)
    is_new = fitting is None
    if is_new:
        cloud.create(wish, wish.rights(node))
        found = cloud.shares(wish.path)
        fitting = carrier(wish, node, found)
    if fitting is None:
        raise ShareError("the new share cannot be read back as wanted; look at it in the cloud")
    place, share = fitting
    target = node if place == wish.path else cloud.look(place)[0]
    if str(share["file_source"]) != target.id:
        raise ShareError(f"the share on {place} belongs to another file")
    return [
        f"OK: {'shared now' if is_new else 'shared already'}, on {place}: {KINDS[wish.kind]} {wish.name}".rstrip() + f", rights: {words(wish.rights(node))}",
        f"LINK: {cloud.address}/index.php/f/{node.id}",
        *notes(wish, share),
        *others(share, found),
    ]


def notes(wish, share):
    if wish.kind == FEDERATED:
        return ["NOTE: the person has to accept the share in their own cloud and opens it there, not with the link"]
    if wish.kind == LINK:
        return [f"PUBLIC: {share['url']}", f"ENDS: {share['expiration'] if share['expiration'] else 'never'}"]
    return []


def others(own, found):
    """Returns:
        One line for every other share that opens the file too, without the address of a public link.
    """
    rest = [(place, share) for place, shares in found.items() for share in shares if share["id"] != own["id"]]
    return [f"ALSO: {who(share)}, on {place}, rights: {words(share['permissions'])}" for place, share in rest]


def who(share):
    kind = share["share_type"]
    if kind == LINK:
        return KINDS[LINK]
    return f"{KINDS[kind] if kind in KINDS else f'kind {kind}'} {share['share_with']}"


def stored_key(entry):
    """Args:
        entry: the vault entry with the app password, as JSON with user and password.
    """
    store = login.load_store(login.PLUGIN_DIR)
    vault = store.Vault(store.Settings(login.vault_environment(os.environ)))
    value = login.VaultAccess(vault, store.VaultError).token(entry)
    if value is None:
        raise ShareError(f"the vault entry {entry} is missing or cannot be read")
    return json.loads(value)


def wish_from(args):
    if args.public:
        if args.edit:
            raise ShareError("a public link is for reading only")
        return Wish(clean(args.path), LINK, "", False)
    if args.federated is not None:
        name, _, server = args.federated.rpartition("@")
        if not name or not server:
            raise ShareError("write a person on another cloud as name@server")
        return Wish(clean(args.path), FEDERATED, args.federated, args.edit)
    return Wish(clean(args.path), USER, args.user, args.edit)


def parse_args(argv):
    parser = argparse.ArgumentParser(prog="file_share.py")
    parser.add_argument("path")
    parser.add_argument("--entry", required=True)
    receiver = parser.add_mutually_exclusive_group(required=True)
    receiver.add_argument("--user")
    receiver.add_argument("--federated")
    receiver.add_argument("--public", action="store_true")
    parser.add_argument("--edit", action="store_true")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        wish = wish_from(args)
        require_harmless(wish.path)
        if not os.environ.get(ADDRESS):
            raise ShareError(f"unset: {ADDRESS}, the address of your Nextcloud")
        lines = settle(Cloud(os.environ[ADDRESS], stored_key(args.entry)), wish)
    except core.LoginError as error:
        print(f"FAIL: {error}. Send no link; fix this and run the same command again", file=sys.stderr)
        return 1
    except Exception as error:
        print(f"FAIL: unexpected {type(error).__name__}; no detail is printed. Send no link; check the shares in the cloud and run the same command again", file=sys.stderr)
        return 1
    print(*lines, sep="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
