import unittest

from ._support import BODY, DAY, NAMES, TITLE, WORDS, NightCase, run_alone, step

TOKENS = (
    "sk4tQ9zLm2Xc8Vb1Nn",
    "aB3dE-fG4hJ-kL5mN-pQ6rS",
    "0123456789",
    "deadbeefdeadbeef0123",
)


class TextTest(NightCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(0, self.start(DAY)[0])

    def assert_refused(self, line, title, body):
        code, output, errors = self.text(title, body)
        self.assertEqual((1, ""), (code, output))
        self.assertRegex(errors, rf"line {line}\b")
        self.assertEqual([], list(self.run_path.glob("*.md")))
        return errors

    def test_a_good_text_becomes_the_transcript_unchanged(self):
        code, _output, errors = self.text(TITLE, BODY)
        self.assertEqual((0, ""), (code, errors))
        transcript = self.result(".md")
        self.assertEqual(f"{DAY}-the-patient-lamp-en.md", transcript.name)
        text = transcript.read_text(encoding="utf-8")
        self.assertEqual(f"{TITLE}\n\n{BODY}\n", text)

    def test_ordinary_prose_is_not_mistaken_for_private_data(self):
        for body in (
            "At 3.30 p.m. the well-known, much-loved, seventy-year-old clock said",
            "It was 1984. The rug (e.g. the red one) cost 1,200 coins at 12:30:15",
            "“Wait… what?” said the half-asleep, not-quite-convinced houseplant",
            "On 2020-02-29 the internationalisation of cushions took 1/2 an hour",
            "Note:: the lamp said nothing to std::add",
            "An early-20th-century lamp met a late-1980s-style chair",
        ):
            with self.subTest(body=body):
                code, _output, errors = self.text(TITLE, f"{body}, and all was well.")
                self.assertEqual((0, ""), (code, errors))

    def test_a_listed_name_is_found_and_never_repeated(self):
        for spelling in (
            "Quillon",
            "QUILLON's",
            "quillon_7",
            "Quíllon",
            "Zephyra Wrenfield",
            "zéphyra-wrenfield",
            "Zéphyra\nWrenfield",
            "Tamsin,",
            "tamsin_7",
            "zephyrawrenfield",
            "𝕋𝕒𝕞𝕤𝕚𝕟",
            "ＴＡＭＳＩＮ",
            "Tam\u034fsin",
            "Tam\ufe0fsin",
            "Tam\u20ddsin",
        ):
            with self.subTest(spelling=spelling):
                errors = self.assert_refused(
                    4, TITLE, f"{BODY}\nThen {spelling} slept."
                )
                for name in NAMES:
                    for word in name.split():
                        self.assertNotIn(word.lower(), errors.lower())

    def test_a_listed_name_in_the_title_is_found(self):
        self.assert_refused(1, "Good Night, Tamsin", BODY)

    def test_an_entry_with_a_number_in_it_is_found(self):
        for entry, line in (
            ("Straße des 17. Juni", "Lamps line the Strasse des 17. Juni."),
            ("Tamsin 0170 0000000", "Then Tamsin slept."),
        ):
            with self.subTest(entry=entry):
                self.names.write_text(f"{entry}\n", encoding="utf-8")
                self.assert_refused(4, TITLE, f"{BODY}\n{line}")

    def test_a_name_inside_a_longer_word_is_no_hit(self):
        self.assertEqual(0, self.text(TITLE, f"{BODY} Tamsinite is a stone.")[0])

    def test_private_data_is_found_in_its_line(self):
        for secret in (
            "write to lamp@example.org",
            "ask @lamp about it",
            "ask @lamp:example.org about it",
            "see https://example.org/x",
            "see lamp.example.org",
            "call +49 170 0000000",
            "call 0170 0000000",
            "ping 192.0.2.7.",
            "ping 2001:db8::1",
            "from 2001:db8::1: no answer",
            "address:2001:db8::1",
            "a zero\u200bwidth sign",
            *TOKENS,
        ):
            with self.subTest(secret=secret):
                errors = self.assert_refused(4, TITLE, f"{BODY}\n{secret}")
                self.assertNotIn(secret, errors)

    def test_markup_is_found_in_its_line(self):
        for line in (
            "# Night",
            "a *soft* light",
            "- one",
            "1. one",
            "---",
            "<b>",
            "`x`",
        ):
            with self.subTest(line=line):
                self.assert_refused(4, TITLE, f"{BODY}\n{line}")

    def test_the_title_has_rules_of_its_own(self):
        for title in ("", "...", "Salt & Pepper <3", "# Night", "Lamp " * 13):
            with self.subTest(title=title):
                self.assert_refused(1, title, BODY)
        self.assertEqual(0, self.text("Salt & Pepper", BODY)[0])

    def test_the_title_needs_an_empty_line_below(self):
        self.draft.write_text(f"{TITLE}\n{BODY}\n", encoding="utf-8")
        paths = ("--run", self.run_path, "--names", self.names, "--draft", self.draft)
        words = ("--min-words", "1", "--max-words", "99")
        self.assertEqual(1, step("text", *paths, *words)[0])

    def test_the_word_range_holds_at_both_ends(self):
        for count, code in ((9, 1), (10, 0), (40, 0), (41, 1)):
            with self.subTest(count=count):
                self.assertEqual(code, self.text(TITLE, "word " * count)[0])

    def test_notices_of_hermes_above_the_title_are_never_spoken(self):
        notice = "  ⚠ scanner enabled but not available"
        self.assertEqual(0, self.text(f"{notice}\n{notice}\n{TITLE}", BODY)[0])
        spoken = self.result(".md").read_text(encoding="utf-8")
        self.assertEqual(f"{TITLE}\n\n{BODY}\n", spoken)

    def test_a_draft_with_notices_alone_is_refused(self):
        self.assertEqual(1, self.text("⚠ scanner enabled but not available", "")[0])

    def test_a_new_text_replaces_everything_made_from_the_old_one(self):
        self.text(TITLE, BODY)
        for suffix in (".ogg", ".png", ".mp4"):
            self.result(".md").with_suffix(suffix).write_text("old", encoding="utf-8")
        (self.run_path / f"{DAY}-manifest.json").write_text("{}", encoding="utf-8")
        self.assertEqual(0, self.text("The Second Lamp", BODY)[0])
        names = {path.name for path in self.run_path.iterdir()}
        self.assertEqual(
            {".run", ".sealed", "scratch", f"{DAY}-the-second-lamp-en.md"}, names
        )

    def test_a_wrong_path_destroys_nothing(self):
        self.text(TITLE, BODY)
        self.result(".md").with_suffix(".mp4").write_text("done", encoding="utf-8")
        before = set(self.run_path.iterdir())
        limits = ("--min-words", WORDS[0], "--max-words", WORDS[1])
        absent = self.base / "absent.txt"
        for names, draft in ((absent, self.draft), (self.names, absent)):
            with self.subTest(names=names.name, draft=draft.name):
                paths = ("--run", self.run_path, "--names", names, "--draft", draft)
                self.assertEqual(1, step("text", *paths, *limits)[0])
                self.assertEqual(before, set(self.run_path.iterdir()))


class PromptTest(NightCase):
    def prompt(self, text):
        path = self.base / "prompt.txt"
        path.write_text(text, encoding="utf-8")
        return step("prompt", "--names", self.names, "--prompt", path)

    def test_neutral_facts_pass(self):
        for fact in (
            "The snapshot at 03:10 worked and had 1.2 GB.",
            "The check of the cloud ran on 2020-02-29 at 04:00:12 UTC.",
            "Use at most 60 characters, no *lists* and no # signs.",
        ):
            with self.subTest(fact=fact):
                code, _output, errors = self.prompt(f"Rules.\n{fact}\n")
                self.assertEqual((0, ""), (code, errors))

    def test_names_and_private_data_never_reach_the_outside_model(self):
        for fact in ("Tamsin called.", "Mail from lamp@example.org.", TOKENS[0]):
            with self.subTest(fact=fact):
                code, _output, errors = self.prompt(f"One test ran.\n{fact}\n")
                self.assertEqual(1, code)
                self.assertRegex(errors, r"line 2\b")
                self.assertNotIn(fact, errors)

    def test_a_prompt_with_an_endless_word_is_refused_at_once(self):
        path = self.base / "prompt.txt"
        for unit in ("_", "a-", "aaaa-", "0_", "a.", "a="):
            with self.subTest(unit=unit):
                path.write_text(f"One test ran.\n{unit * 9000}\n", encoding="utf-8")
                code, errors = run_alone(
                    "prompt", "--names", self.names, "--prompt", path
                )
                self.assertEqual(1, code)
                self.assertRegex(errors, r"line 2\b")

    def test_only_a_word_of_200_characters_has_no_end(self):
        self.assertEqual(0, self.prompt(f"One {'a' * 199} well.")[0])
        self.assertEqual(1, self.prompt(f"One {'a' * 200} well.")[0])

    def test_an_empty_prompt_is_refused(self):
        self.assertEqual(1, self.prompt("")[0])


if __name__ == "__main__":
    unittest.main()
