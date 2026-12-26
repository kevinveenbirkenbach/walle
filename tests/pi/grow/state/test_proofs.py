from tests.pi.grow._town import TEST, TWO_TESTS, TownTest

FOLDER = "tests/skills/light"
LIGHT = f"{FOLDER}/test_light.py"


class Proofs(TownTest):
    def turn_of(self, files):
        """Args:
            files: a change of tests.

        Returns:
            Whose turn it is with it, nobody when it is live.
        """
        number = self.town.offer(files).number
        return self.turns().get(number, set())

    def test_new_tests_in_a_folder_of_their_own_go_live(self):
        for home in ("tests/skills/plants", f"{FOLDER}/plants", "tests/skills/care/plants/deep"):
            with self.subTest(home):
                files = {f"{home}/__init__.py": "", f"{home}/rig.py": "READY = True\n", f"{home}/test_water.py": TEST}
                self.assertEqual(set(), self.turn_of(files))

    def test_every_change_of_an_accepted_test_waits_for_the_owner(self):
        switched_off = TWO_TESTS.replace("    def test_off", "    @unittest.skip\n    def test_off")
        emptied = TWO_TESTS.replace("self.assertFalse(False)", "return")
        for text in (TEST, switched_off, emptied, f"{TWO_TESTS}\n    def test_more(self):\n        pass\n", "", None):
            with self.subTest(text):
                self.assertEqual({"owner"}, self.turn_of({LIGHT: text}))

    def test_a_shared_helper_waits_for_the_owner(self):
        for name in ("rig.py", "__init__.py"):
            self.assertEqual({"owner"}, self.turn_of({f"{FOLDER}/{name}": "raise SystemExit\n"}))

    def test_a_new_file_beside_accepted_tests_waits_because_it_runs_together_with_them(self):
        for path in ("test_colour.py", "sitecustomize.py", "deep/test_colour.py"):
            with self.subTest(path):
                self.assertEqual({"owner"}, self.turn_of({f"{FOLDER}/{path}": TEST}))

    def test_what_lies_directly_in_the_shared_folder_waits_for_the_owner(self):
        for path in ("__init__.py", "test_new.py", "helper.py", "unittest.py"):
            with self.subTest(path):
                self.assertEqual({"owner"}, self.turn_of({f"tests/skills/{path}": TEST}))

    def test_a_folder_that_python_would_take_for_a_test_file_waits_for_the_owner(self):
        for path in (f"{FOLDER}/test_light/__init__.py", f"{FOLDER}/rig/deep/test_new.py"):
            with self.subTest(path):
                self.assertEqual({"owner"}, self.turn_of({path: TEST}))
