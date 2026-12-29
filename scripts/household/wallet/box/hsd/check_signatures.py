import base64
import json
import sys
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ec import ECDSA
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.serialization import load_der_public_key

FOLDER = "node_modules/"
KEYS = {
    "SHA256:jl3bwswu80PjjokCgh0o2w5c2U4LhQAE57gj9cz1kzA": "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE1Olb3zMAFFxXKHiIkQO5cJ3Yhl5i6UPp+IhuteBJbuHcA5UogKo0EWtlWwW6KSaKoTNEYL7JlCQiVnkhBktUgg==",
    "SHA256:DhQ8wR5APBvFHLF/+Tc+AYvPOdTpcIDqOhxsBHRwC7U": "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEY6Ya7W++7aUPzvMTrezH6Ycx3c+HOKYCcNGybJZSCJq/fd7Qa8uuAKtdIkUQtQiEKERhAmE5lMMJhP8OkDOa2g==",
}


def wanted(lock):
    """Args:
        lock: what package-lock.json says.

    Returns:
        Name, version and checksum of each package that gets installed.
    """
    parts = [(path, part) for path, part in lock["packages"].items() if path and not part.get("optional")]
    return {(path.rpartition(FOLDER)[2], part["version"], part["integrity"]) for path, part in parts}


def signed(proof):
    """Args:
        proof: what signatures.json says: the signature of the npm registry for each package, and the name of the key.

    Returns:
        Name, version and checksum of each package with a good signature.
    """
    keys = {name: load_der_public_key(base64.b64decode(key)) for name, key in KEYS.items()}
    good = set()
    for each in proof["packages"]:
        if each["keyid"] not in keys:
            continue
        said = f"{each['name']}@{each['version']}:{each['integrity']}".encode()
        try:
            keys[each["keyid"]].verify(base64.b64decode(each["sig"]), said, ECDSA(SHA256()))
        except InvalidSignature:
            continue
        good.add((each["name"], each["version"], each["integrity"]))
    return good


def main(folder):
    """Args:
        folder: where package-lock.json and signatures.json lie.

    Returns:
        The exit status: 0 when each package has a good signature.
    """
    lock, proof = (json.loads(Path(folder, name).read_text(encoding="utf-8")) for name in ("package-lock.json", "signatures.json"))
    bad = wanted(lock) - signed(proof)
    for name, version, _ in sorted(bad):
        print(f"{name} {version} has no good signature; read the lists of hsd anew from the npm registry", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
