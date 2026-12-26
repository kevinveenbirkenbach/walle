import hashlib
import json
import tempfile
import unittest
from pathlib import Path

NAME = "2026-12-26_probe"
PAPER = {
    "seite": "index.html",
    "erstes_bild": 1,
    "letztes_bild": 1200,
    "bilder_pro_sekunde": 24,
    "breite": 1280,
    "hoehe": 720,
}


def seal(folder):
    """Args:
        folder: an order; gets the sums of all its files and is finished then.
    """
    files = [each for each in sorted(folder.rglob("*")) if each.is_file() and each.name not in ("SHA256SUMS", "FERTIG")]
    lines = [f"{hashlib.sha256(each.read_bytes()).hexdigest()}  {each.relative_to(folder)}\n" for each in files]
    (folder / "SHA256SUMS").write_text("".join(lines), encoding="utf-8")
    (folder / "FERTIG").touch()


class CloudCase(unittest.TestCase):
    def setUp(self):
        place = tempfile.TemporaryDirectory()
        self.addCleanup(place.cleanup)
        self.home = Path(place.name)
        self.cloud, self.work = self.home / "cloud", self.home / "work"
        (self.cloud / "ergebnisse").mkdir(parents=True)
        self.work.mkdir()

    def put(self, name, **changes):
        """Args:
            name: of the order.
            changes: values of the paper that differ from a good one.

        Returns:
            The folder of the order.
        """
        folder = self.cloud / "auftraege" / name
        (folder / "quelle/modelle").mkdir(parents=True)
        (folder / "quelle/index.html").write_text("<script src='film.js'></script>", encoding="utf-8")
        (folder / "quelle/modelle/figur.glb").write_bytes(b"glTF")
        (folder / "auftrag.json").write_text(json.dumps(PAPER | changes), encoding="utf-8")
        seal(folder)
        return folder
