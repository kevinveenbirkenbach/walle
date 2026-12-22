import unittest
from unittest import mock

from scripts.voice import phrase
from scripts.voice.sound.microphone import RATE
from scripts.voice.sound.mouth import MOST, speakable
from scripts.voice.sound.speaker import softer
from scripts.voice.wake.spotter import Spotter


class Engine:
    def __init__(self, chunks, times):
        self.keyword_spotter = self
        self.chunks = chunks
        self.times = times

    def create_stream(self, _stream=None):
        return mock.Mock()

    def is_ready(self, _stream):
        self.chunks -= 1
        return self.chunks >= 0

    def get_result(self, _stream):
        return mock.Mock(keyword="" if self.chunks else "wake", timestamps=self.times)

    decode_stream = reset_stream = create_stream


class Began(unittest.TestCase):
    def test_knows_when_the_phrase_began_also_at_the_border_of_a_chunk(self):
        for times, behind in (([0.6, 0.88], 0.68), ([0.6, 0.96], 0.68), ([0.6, 1.0], 0.68)):
            with self.subTest(times), mock.patch("scripts.voice.wake.spotter.samples"):
                spotter = Spotter.__new__(Spotter)
                spotter.model = Engine(3 if times[1] < 0.96 else 4, times)
                spotter.forget()
                self.assertEqual(spotter.feed(bytes(2 * round(1.28 * RATE))), "wake")
                self.assertAlmostEqual(spotter.behind, behind, delta=0.001)


class WakePhrase(unittest.TestCase):
    def test_finds_the_question_behind_every_spelling(self):
        for spelling in ("Hey Walle, ", "Hey, Wall-E, ", "Hey Wally. ", "Hi, Walle! ", "Hei, Walle, ", "Heiwalle, ", "Eivalle, ", "Kaiwale ", "Hey Warley, ", "Hey, Wal, Lee, ", "K. Wally, ", "Hey Wall, "):
            with self.subTest(spelling):
                self.assertEqual(phrase.request(spelling + "was gibt es heute?"), "was gibt es heute?")

    def test_keeps_the_first_word_of_the_question(self):
        for heard, question in (
            ("Hey Walle, I need help.", "I need help."),
            ("Hey Wally, I'm hungry.", "I'm hungry."),
            ("Hey Walle, E-Mail an Anna schreiben.", "E-Mail an Anna schreiben."),
            ("Hey Wall, I need help.", "I need help."),
            ("Hey Wall E, what time is it?", "what time is it?"),
        ):
            with self.subTest(heard):
                self.assertEqual(phrase.request(heard), question)

    def test_drops_words_spoken_just_before(self):
        self.assertEqual(phrase.request("und dann. Hey Walle, wie spät ist es?"), "wie spät ist es?")

    def test_the_wake_phrase_alone_is_an_empty_question(self):
        self.assertEqual(phrase.request("Hey Walle!"), "")

    def test_refuses_what_only_sounds_close(self):
        for text in (
            "Hey Alexa, mach das Licht an.",
            "Hey Walter, bist du da?",
            "Hey Valerie, good to see you.",
            "Walle kommt heute später.",
            "OK, Wally, let us go.",
            "The way Wally walks is funny.",
            "That is a high value target.",
            "Hey, warte mal kurz.",
            "Hey, voll gut!",
            "Hey, was ist denn hier los?",
            "Wir haben lange geredet und dann rief sie laut hey Walle durch den Flur.",
            "The paywall is down.",
            "A high wall is nearby.",
            "Hey wallet, transfer money.",
            "Hey, wallets are expensive.",
            "Hey Wallace, open the door.",
            "Hey Waller, come in.",
            "Hey Val, how are you?",
            "Hey Wolle, komm mal her.",
            "Hey, Wally's late again.",
            "Hey, Wally’s late again.",
            "Hi, Wale sind groß.",
            "Hey, wall paint is cheap.",
            "Hey, wall-mounted lamps are cheap.",
            "Hey, walls have ears.",
            "Hey, Wahl ist am Sonntag.",
            "Highwall mining is loud.",
            "Pay Wally the money.",
            "Pay Walle das Geld.",
            "A Wally like him never learns.",
            "Hey! Walle kommt gleich.",
            "Ich sagte hey Walle zu ihm.",
            "Er rief: hey Walle, komm!",
            "Hey Walle-Express ist da.",
            "Hey, Wale! Da drüben!",
            "Hey, wall? What wall?",
            "",
        ):
            with self.subTest(text):
                self.assertIsNone(phrase.request(text))

    def test_tells_mute_and_stop_from_a_question(self):
        self.assertTrue(phrase.is_mute(phrase.request("Hey Walle, mute!")))
        self.assertTrue(phrase.is_mute(phrase.request("Hey Walle, hör weg.")))
        self.assertTrue(phrase.is_mute(phrase.request("Hey Walle, mute. Und nun zum Wetter.")))
        self.assertTrue(phrase.is_stop(phrase.request("Hey Walle, stopp!")))
        self.assertFalse(phrase.is_mute("mute the television in the kitchen"))
        self.assertFalse(phrase.is_stop("stop the washing machine at nine"))


class Speech(unittest.TestCase):
    def test_leaves_out_markup_and_addresses(self):
        self.assertEqual(speakable("**Suppe** mit `Brot`, siehe [Rezept](https://example.org/a)"), "Suppe mit Brot, siehe Rezept")

    def test_cuts_a_very_long_answer_after_a_sentence(self):
        cut = speakable("Das ist ein Satz. " * 200)
        self.assertLessEqual(len(cut), MOST)
        self.assertTrue(cut.endswith("Satz."))

    def test_makes_sound_softer(self):
        self.assertEqual(softer(b"\x00\x10\x00\xf0", 0.5), b"\x00\x08\x00\xf8")


if __name__ == "__main__":
    unittest.main()
