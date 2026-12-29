import contextlib
import io
import os
import secrets
import unittest
from unittest.mock import patch

from ._cloud import ADDRESS, KEY, TREE, CloudCase, module

FILE = "/Work/Plans/a ü.pdf"
LINK = f"LINK: {ADDRESS}/index.php/f/{TREE.index(FILE)}"
READ, EDIT_FILE, EDIT_FOLDER = 1, 3, 15


class ShareTest(CloudCase):
    def test_a_missing_share_is_created_for_reading_and_only_once(self):
        said = self.works(FILE, "--user", "ada")
        self.assertIn("shared now", said)
        self.assertIn(LINK, said.splitlines())
        self.assertEqual([{"path": FILE, "shareType": "0", "shareWith": "ada", "permissions": "1"}], self.cloud.created())
        self.assertIn("shared already", self.works(FILE.strip("/"), "--user", "Ada"))
        self.assertEqual(1, len(self.cloud.created()))

    def test_a_share_for_somebody_else_does_not_count(self):
        self.cloud.add(FILE, module.USER, "bob", READ)
        self.assertIn("ALSO: user bob", self.works(FILE, "--user", "ada"))
        self.assertEqual(1, len(self.cloud.created()))

    def test_editing_gives_a_file_and_a_folder_their_own_rights(self):
        self.works(FILE, "--user", "ada", "--edit")
        self.works("Work/Plans", "--user", "bob", "--edit")
        self.assertEqual([str(EDIT_FILE), str(EDIT_FOLDER)], [form["permissions"] for form in self.cloud.created()])

    def test_a_person_on_another_cloud_has_to_accept(self):
        self.assertIn("NOTE", self.works(FILE, "--federated", "ada@other.example.org"))
        self.assertEqual("6", self.cloud.created()[0]["shareType"])
        self.fails(FILE, "--federated", "ada")

    def test_everything_goes_to_the_one_cloud(self):
        self.works(FILE, "--user", "ada")
        self.assertEqual({ADDRESS}, {place for _, place, _ in self.cloud.calls})


class FolderAboveTest(CloudCase):
    def test_a_folder_shared_above_is_enough(self):
        self.cloud.add("/Work", module.USER, "ada", READ)
        said = self.works(FILE, "--user", "ada")
        self.assertIn("on /Work:", said)
        self.assertIn(LINK, said.splitlines())
        self.assertEqual([], self.cloud.created())

    def test_editing_a_folder_includes_editing_its_files(self):
        self.cloud.add("/Work", module.USER, "ada", EDIT_FOLDER)
        self.works(FILE, "--user", "ada", "--edit")
        self.assertEqual([], self.cloud.created())

    def test_more_rights_above_are_told_and_nothing_is_created(self):
        self.cloud.add("/Work", module.USER, "ada", EDIT_FOLDER)
        self.fails(FILE, "--user", "ada")
        self.assertEqual([], self.cloud.created())

    def test_reading_above_does_not_stop_a_share_for_editing(self):
        self.cloud.add("/Work", module.USER, "ada", READ)
        self.works(FILE, "--user", "ada", "--edit")
        self.assertEqual(1, len(self.cloud.created()))


class MismatchTest(CloudCase):
    def test_other_rights_on_the_file_are_never_changed(self):
        for has, words in ((EDIT_FILE, ()), (READ, ("--edit",))):
            with self.subTest(has=has):
                self.cloud.shares.clear()
                self.cloud.add(FILE, module.USER, "ada", has)
                self.fails(FILE, "--user", "ada", *words)
                self.assertEqual([], self.cloud.created())

    def test_what_the_cloud_stored_is_compared(self):
        for wrong in ({"share_with": "eve"}, {"permissions": EDIT_FILE}, {"file_source": 0}):
            with self.subTest(wrong=wrong):
                self.cloud.shares.clear()
                self.cloud.stores = wrong
                self.assertNotIn("LINK", self.fails(FILE, "--user", "ada"))

    def test_a_refusal_names_the_reason(self):
        self.cloud.refuses = 403
        self.assertIn("a reason", self.fails(FILE, "--user", "ada"))

    def test_a_missing_file_is_told(self):
        self.fails("/Work/none.pdf", "--user", "ada")
        self.assertEqual([], self.cloud.created())


class CredentialsTest(CloudCase):
    def test_credentials_are_refused_before_the_vault_opens(self):
        for path in ("Credentials/a.txt", "/x/CREDENTIALS", "a.kdbx", "a.kdbx.old", "server.KEY"):
            with self.subTest(path=path):
                self.fails(path, "--user", "ada")
        self.key.assert_not_called()
        self.assertEqual([], self.cloud.calls)

    def test_a_folder_with_credentials_deep_inside_is_refused(self):
        self.fails("/Safe", "--user", "ada")
        self.assertEqual([], self.cloud.created())

    def test_the_top_folder_and_ways_out_are_refused(self):
        for path in ("", "/", "Work/../Safe", "."):
            with self.subTest(path=path):
                self.fails(path, "--user", "ada")
        self.assertEqual([], self.cloud.calls)


class PublicTest(CloudCase):
    def test_a_link_needs_its_own_word_and_is_made_once(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            module.main([FILE, "--entry", "Some/entry"])
        self.assertIn("PUBLIC: ", self.works(FILE, "--public"))
        self.assertIn("ENDS: never", self.works(FILE, "--public"))
        self.assertEqual([{"path": FILE, "shareType": "3", "permissions": "1"}], self.cloud.created())

    def test_a_link_is_for_reading_only(self):
        self.fails(FILE, "--public", "--edit")
        self.assertEqual([], self.cloud.calls)

    def test_an_existing_link_is_told_without_its_address(self):
        share = self.cloud.add("/Work", module.LINK, None, READ)
        said = self.works(FILE, "--user", "ada")
        self.assertIn("ALSO: public link, on /Work", said)
        self.assertNotIn(share["url"], said)

    def test_a_link_with_a_password_is_not_taken_for_an_open_one(self):
        self.cloud.add(FILE, module.LINK, None, READ)["password"] = secrets.token_urlsafe()
        self.works(FILE, "--public")
        self.assertEqual(1, len(self.cloud.created()))


class SettingsTest(CloudCase):
    def test_the_address_must_be_there_and_safe(self):
        for address in ("", "http://cloud.example.org"):
            with self.subTest(address=address), patch.dict(os.environ, {module.ADDRESS: address}):
                self.fails(FILE, "--user", "ada")
        self.assertEqual([], self.cloud.calls)

    def test_an_unexpected_error_shows_no_detail(self):
        self.key.side_effect = ValueError(KEY["password"])
        code, said = self.run_it(FILE, "--user", "ada")
        self.assertEqual(1, code)
        self.assertIn("ValueError", said)


if __name__ == "__main__":
    unittest.main()
