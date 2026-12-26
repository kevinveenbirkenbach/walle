import hashlib
import json
import re
import uuid
from pathlib import Path
from urllib.parse import quote, urlencode

import page

ORIGIN = "https://cloud.veen.world"
FILES, UPLOADS = "/remote.php/dav/files/walle/", "/remote.php/dav/uploads/walle/"
SHARES = "/ocs/v2.php/apps/files_sharing/api/v1/shares"
MAILBOX, ORDERS, RESULTS = "walle/postfach/an-robots", "walle/podcast/render/auftraege", "walle/podcast/render/ergebnisse"
PREVIEWS, OPERATOR = "Podcast", "kevinveenbirkenbach"
BLOCK = 2 * 1024 * 1024
MOST_BYTES = 4_000_000_000
DONE, FAILED, SUMS = "FERTIG", "FEHLER.txt", "SHA256SUMS"
JSON = {"OCS-APIRequest": "true", "Accept": "application/json"}


def ask(js, method: str, path: str, **more) -> dict:
    return page.ask(js, ORIGIN, method, path, **more)


def there(js, name: str) -> int | None:
    """Returns:
        The size of the file in the cloud, 0 for a folder, None when nothing has this name.
    """
    answer = page.need(ask(js, "PROPFIND", FILES + quote(name), headers={"Depth": "0"}), 207, 404)
    if answer["status"] == 404:
        return None
    size = re.search(rb"<d:getcontentlength>(\d+)<", answer["body"])
    return int(size[1]) if size else 0


def blocks(path: Path):
    with path.open("rb") as file:
        while data := file.read(BLOCK):
            yield data


def is_same(js, path: Path, name: str) -> bool:
    if there(js, name) != path.stat().st_size:
        return False
    start = 0
    for data in blocks(path):
        span = {"Range": f"bytes={start}-{start + len(data) - 1}"}
        answer = page.need(ask(js, "GET", FILES + quote(name), headers=span, digest=True), 200, 206)
        if answer["body"] != hashlib.sha256(data).hexdigest():
            return False
        start += len(data)
    return True


def sent_parts(js, folder: str) -> set[int]:
    """Returns:
        The numbers of the parts of a large file that arrived whole. The last one is sent again when it is shorter.
    """
    answer = page.need(ask(js, "PROPFIND", folder, headers={"Depth": "1"}), 207)
    found = re.findall(rb"/(\d{5})</d:href>.*?<d:getcontentlength>(\d+)<", answer["body"], re.DOTALL)
    return {int(number) for number, size in found if int(size) == BLOCK}


def put_large(js, path: Path, name: str, until: float) -> None:
    """Send a large file in parts. The next call goes on with the parts that are missing."""
    with path.open("rb") as file:
        mark = hashlib.file_digest(file, "sha256").hexdigest()[:32]
    folder, target = f"{UPLOADS}walle-{mark}", {"Destination": ORIGIN + FILES + quote(name)}
    page.need(ask(js, "MKCOL", folder, headers=target), 201, 405)
    done = sent_parts(js, folder)
    for number, data in enumerate(blocks(path), 1):
        if number not in done:
            page.in_time(until)
            page.need(ask(js, "PUT", f"{folder}/{number:05}", headers=target, data=data), 201, 204)
    page.need(ask(js, "MOVE", f"{folder}/.file", headers=target | {"Overwrite": "F"}), 201)


def put(js, path: Path, name: str, until: float) -> None:
    """Put a file into the cloud. The same file is left alone, another file of this name is never replaced."""
    page.in_time(until)
    if there(js, name) is None:
        if path.stat().st_size > BLOCK:
            put_large(js, path, name, until)
            page.in_time(until)
        else:
            new = {"If-None-Match": "*", "Content-Type": "application/octet-stream"}
            page.need(ask(js, "PUT", FILES + quote(name), headers=new, data=path.read_bytes()), 201, 204)
    if not (there(js, name) == 0 if not path.stat().st_size else is_same(js, path, name)):
        raise page.PageError(f"{name} in the cloud is another file")


def make_folders(js, base: str, folders: set[str]) -> None:
    for folder in sorted(folders):
        page.need(ask(js, "MKCOL", FILES + quote(f"{base}/{folder}")), 201, 405)


def send_letter(js, path: str) -> str:
    """Returns:
        Where the letter lies. That proves the delivery, not that Robots has read it.
    """
    name = f"{MAILBOX}/{Path(path).name}"
    put(js, Path(path), name, page.deadline())
    return name


def send_order(js, path: str) -> str:
    """Args:
        js: the helper of the page.
        path: a packed order.

    Returns:
        Where the order lies, with its mark FERTIG, which is set after every other file was compared.
    """
    folder, until = Path(path), page.deadline()
    base = f"{ORDERS}/{folder.name}"
    if there(js, ORDERS) is None:
        raise page.PageError("the folder of the film station is missing")
    if there(js, f"{base}/{DONE}") is not None:
        return base
    files = sorted(file for file in folder.rglob("*") if file.is_file())
    names = {file: file.relative_to(folder).as_posix() for file in files}
    parents = {parent.as_posix() for name in names.values() for parent in Path(name).parents if parent != Path()}
    make_folders(js, ORDERS, {folder.name})
    make_folders(js, base, parents)
    for file, name in names.items():
        put(js, file, f"{base}/{name}", until)
    page.need(ask(js, "PUT", FILES + quote(f"{base}/{DONE}"), headers={"If-None-Match": "*"}, data=b""), 201, 204)
    return base


def get(js, name: str, path: Path, until: float) -> None:
    """Fetch a file in parts. The next call goes on behind the part that is there."""
    size = there(js, name)
    if size is None or size > MOST_BYTES:
        raise page.PageError(f"{name} is missing or too large")
    draft = path.with_suffix(".part")
    with draft.open("ab") as file:
        for start in range(file.tell(), size, BLOCK):
            page.in_time(until)
            span = {"Range": f"bytes={start}-{min(start + BLOCK, size) - 1}"}
            file.write(page.need(ask(js, "GET", FILES + quote(name), headers=span), 200, 206)["body"])
    if draft.stat().st_size != size:
        draft.unlink()
        raise page.PageError(f"{name} came incomplete")
    draft.replace(path)


def fetch_result(js, path: str) -> str:
    """Args:
        js: the helper of the page.
        path: results/ORDER of the queue. The checks of its files follow in the next tick.

    Returns:
        fetched, failed or pending.
    """
    folder, until = Path(path), page.deadline()
    base = f"{RESULTS}/{folder.name}"
    is_failed = there(js, f"{base}/{FAILED}") is not None
    if not is_failed and there(js, f"{base}/{DONE}") is None:
        return "pending"
    folder.mkdir(parents=True, exist_ok=True)
    for name in (FAILED,) if is_failed else (SUMS, "protokoll.json", "bilder.mp4"):
        if not (folder / name).exists():
            get(js, f"{base}/{name}", folder / name, until)
    if is_failed:
        return "failed"
    (folder / DONE).touch()
    return "fetched"


def file_number(js, name: str) -> str:
    wish = b'<d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns"><d:prop><oc:fileid/></d:prop></d:propfind>'
    answer = page.need(ask(js, "PROPFIND", FILES + quote(name), headers={"Depth": "0"}, data=wish), 207)
    return re.search(rb"<oc:fileid>(\d+)<", answer["body"])[1].decode("ascii")


def shares(js, name: str) -> list[dict]:
    query = urlencode({"path": f"/{name}", "format": "json"})
    answer = page.need(ask(js, "GET", f"{SHARES}?{query}", headers=JSON), 200)
    return json.loads(answer["body"])["ocs"]["data"]


def preview(js, path: str) -> str:
    """Args:
        js: the helper of the page.
        path: a finished film or sound.

    Returns:
        A link that only the operator can open. He may read the file and not change it.
    """
    name = f"{PREVIEWS}/{Path(path).name}"
    put(js, Path(path), name, page.deadline())
    if not shares(js, name):
        wish = urlencode({"path": f"/{name}", "shareType": 0, "shareWith": OPERATOR, "permissions": 1}).encode()
        kind = {"Content-Type": "application/x-www-form-urlencoded"}
        page.need(ask(js, "POST", SHARES, headers=JSON | kind, data=wish), 200)
    found = [(share["share_type"], share["share_with"], share["permissions"]) for share in shares(js, name)]
    if found != [(0, OPERATOR, 1)]:
        raise page.PageError(f"{name} has other shares than one for the operator")
    return f"{ORIGIN}/index.php/f/{file_number(js, name)}"
