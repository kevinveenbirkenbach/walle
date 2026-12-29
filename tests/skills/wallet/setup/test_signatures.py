import contextlib
import io
import json
import sys

from tests.skills.wallet._wallet import PROGRAM, Desk

LISTS = PROGRAM / "box" / "hsd"
sys.path.insert(0, str(LISTS))
import check_signatures


class Signatures(Desk):
    def setUp(self):
        super().setUp()
        for name in ("package-lock.json", "signatures.json"):
            (self.folder / name).write_bytes((LISTS / name).read_bytes())

    def change(self, name, change):
        """Args:
            name: one of the two lists.
            change: a function that changes what it says.
        """
        path = self.folder / name
        found = json.loads(path.read_text(encoding="utf-8"))
        change(found)
        path.write_text(json.dumps(found), encoding="utf-8")

    def check(self):
        with contextlib.redirect_stderr(io.StringIO()) as said:
            return check_signatures.main(self.folder), said.getvalue()

    def test_each_part_of_hsd_has_a_good_signature(self):
        self.assertEqual((0, ""), self.check())

    def test_another_checksum_stops_the_install(self):
        self.change("package-lock.json", lambda lock: lock["packages"]["node_modules/hsd"].update(integrity="sha512-other"))
        status, said = self.check()
        self.assertEqual(1, status)
        self.assertIn("hsd 8.0.0", said)

    def test_the_signature_of_another_part_does_not_count(self):
        def swap(proof):
            first, second = proof["packages"][:2]
            first["sig"], second["sig"] = second["sig"], first["sig"]

        self.change("signatures.json", swap)
        status, said = self.check()
        self.assertEqual(1, status)
        self.assertEqual(2, len(said.splitlines()))

    def test_a_key_that_only_the_list_names_does_not_count(self):
        def swap(proof):
            proof["keys"] = {"SHA256:other": next(iter(check_signatures.KEYS.values()))}
            proof["packages"][0]["keyid"] = "SHA256:other"

        self.change("signatures.json", swap)
        status, said = self.check()
        self.assertEqual(1, status)
        self.assertEqual(1, len(said.splitlines()))

    def test_a_part_that_is_new_in_the_list_needs_a_signature(self):
        new = {"version": "1.0.0", "integrity": "sha512-new"}
        self.change("package-lock.json", lambda lock: lock["packages"].update({"node_modules/unknown": new}))
        self.assertEqual(1, self.check()[0])
