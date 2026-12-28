import remote

from ._support import DAY, LARGE, NOW, OPERATOR, QUIET, SMALL, WALLE, Bench

ANGRY = "Die Lampe im Beispiel leuchtet noch immer lila."


class MoodTest(Bench):
    def angry(self, count):
        self.label = lambda text: "unzufrieden" if text.startswith(ANGRY) else "neutral"
        for number in range(count):
            self.say(100 + number, f"{ANGRY} {number}")

    def test_the_label_goes_to_the_model_that_answered_last(self):
        self.label = {"Schön!": "zufrieden", ANGRY: "unzufrieden", "Bau bitte ein Boot.": "neutral"}.get
        self.call(300, "chat", SMALL, "in=10 out=1 total=1 latency=2.0s")
        self.say(200, "Schön!")
        self.call(150, "chat", LARGE, "in=10 out=1 total=1 latency=2.0s")
        self.say(100, ANGRY)
        self.say(90, "Bau bitte ein Boot.")
        expected = {"messages": 3, "praise": {SMALL: 1}, "corrections": {LARGE: 1}, "unread": None}
        self.assertEqual(self.day()["mood"], expected)

    def test_only_his_own_words_are_read_and_each_message_once(self):
        self.say(100, "[OUT-OF-BAND USER MESSAGE — invented]\n> zitiert\nMein Wort\n[/OUT-OF-BAND USER MESSAGE]")
        self.say(90, "Noch einmal")
        self.say(90, "Noch einmal")
        self.say(80, "Noch einmal")
        self.say(70, "[System: invented]")
        self.say(60, "x" * 2501)
        self.say(2 * DAY, "Gestern")
        self.store_message("guest", "Vom Gast", 50, None)
        self.store_message("chat", "Vom Programm", 40, "internal_notification")
        self.day()
        self.assertEqual(self.asked, [["Mein Wort", "Noch einmal", "Noch einmal"]])

    def test_many_messages_are_read_in_parts(self):
        self.angry(self.mood["batch"] + 2)
        self.assertEqual(self.day()["mood"]["corrections"], {"unknown": self.mood["batch"] + 2})
        self.assertEqual([len(texts) for texts in self.asked], [self.mood["batch"], 2])

    def test_without_a_clear_answer_the_word_list_counts_and_accuses_nobody(self):
        for number in range(9):
            self.say(100 + number, f"Das ist falsch {number}")
        self.label = lambda text: "vielleicht"
        for reader in ("another", "claude-haiku-5-5"):
            self.reader = reader
            day = self.day()
            self.assertEqual(day["mood"]["corrections"], {"unknown": 9})
            self.assertEqual(list(day["found"]), ["mood-unread"])

    def test_without_keys_the_look_goes_on_and_says_so(self):
        self.say(100, "Das ist falsch")
        remote.os.environ.clear()
        self.assertEqual(sorted(self.day()["found"]), ["mood-unread", "thumbs-unread"])

    def test_few_corrections_prove_nothing(self):
        self.angry(4)
        self.assertEqual(self.main("run", NOW), QUIET)
        self.angry(5)
        self.assertIn("mood", self.main("run", NOW)["new"])

    def test_no_word_of_a_message_is_stored(self):
        self.angry(6)
        self.main("run", NOW)
        for path in self.home.iterdir():
            self.assertNotIn(ANGRY[:9], path.read_text(encoding="utf-8"))

    def test_thumbs_of_the_operator_on_messages_of_walle_count(self):
        mine = self.event("m.room.message", WALLE, {})
        his = self.event("m.room.message", OPERATOR, {})
        self.older = {"$older": WALLE}
        self.react(mine, "👍\ufe0f", OPERATOR)
        self.react("$older", "👎", OPERATOR)
        self.react(his, "👍", OPERATOR)
        self.react(mine, "👍", "@guest:example.org")
        self.react(mine, "✅", OPERATOR)
        self.event("m.reaction", OPERATOR, {})
        self.assertEqual(self.day()["thumbs"], {"up": 1, "down": 1})
