import hashlib
import json
import re


def observe(book, row):
    url = row["html_url"]
    content = [row.get(key) for key in ("body", "state", "updated_at", "submitted_at")]
    revision = hashlib.sha256(json.dumps(content, ensure_ascii=False).encode()).hexdigest()
    entry = {"url": url, "revision": revision, "status": "pending"}
    return book.setdefault(f"{url}@{revision}", entry)


def finish(record, status, reply, commit):
    if status not in ("answered", "fixed") or not reply:
        raise ValueError("a verified reply is required")
    if status == "fixed" and not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("a fix needs a commit")
    if record["status"] == "fixed" and record.get("commit") != commit:
        raise ValueError("a fixed revision already has evidence")
    record.update(status=status, reply=reply, commit=commit)
