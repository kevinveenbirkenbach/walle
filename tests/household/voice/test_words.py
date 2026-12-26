import tempfile
import tomllib
from dataclasses import replace
from pathlib import Path
from unittest import TestCase, main, mock

from scripts.household.voice import phrase
from scripts.household.voice.config import Orders
from scripts.household.voice.sound.microphone import RATE
from scripts.household.voice.sound.mouth import MOST, speakable
from scripts.household.voice.sound.speaker import softer
from scripts.household.voice.wake.spotter import ModelError, Spotter
from tests.household.voice._room import EXAMPLE

KEYWORDS = Path(__file__).resolve().parents[3] / "scripts/household/voice/wake/keywords.txt"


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


class Began(TestCase):
    def test_knows_when_the_phrase_began_also_at_the_border_of_a_chunk(self):
        for times, behind in (([0.6, 0.88], 0.68), ([0.6, 0.96], 0.68), ([0.6, 1.0], 0.68)):
            with self.subTest(times), mock.patch("scripts.household.voice.wake.spotter.samples"):
                spotter = Spotter.__new__(Spotter)
                spotter.every = Engine(3 if times[1] < 0.96 else 4, times)
                spotter.forget()
                self.assertEqual(spotter.feed(bytes(2 * round(1.28 * RATE))), "wake")
                self.assertAlmostEqual(spotter.behind, behind, delta=0.001)


class Phrases:
    def __init__(self, keywords_file, **_):
        self.keyword_spotter = self
        rows = [line.split() for line in Path(keywords_file).read_text(encoding="utf-8").splitlines()]
        self.names = {" ".join(word for word in row if word[0] not in ":#@"): row[-1][1:] for row in rows}

    def create_stream(self):
        stream = mock.Mock(coming=[], heard="", found="")
        stream.accept_waveform = lambda _rate, sounds: stream.coming.extend(sounds)
        return stream

    def is_ready(self, stream):
        return bool(stream.coming)

    def decode_stream(self, stream):
        stream.heard = f"{stream.heard} {stream.coming.pop(0)}"
        stream.found = next((name for sounds, name in self.names.items() if stream.heard.endswith(f" {sounds}")), "")

    def get_result(self, stream):
        return mock.Mock(keyword=stream.found, timestamps=[0.0, 0.04])

    def reset_stream(self, stream):
        stream.heard = ""


class MuteInAQuestion(TestCase):
    def setUp(self):
        engine = mock.Mock(KeywordSpotter=Phrases)
        for patched in (
            mock.patch.dict("sys.modules", {"sherpa_onnx": engine}),
            mock.patch("scripts.household.voice.wake.spotter._need", str),
            mock.patch("scripts.household.voice.wake.spotter.samples", lambda sounds: sounds.decode().split()),
        ):
            patched.start()
            self.addCleanup(patched.stop)
        self.spotter = Spotter(Path("models"), KEYWORDS)

    def test_mute_after_the_wake_phrase_counts_wherever_the_wake_phrase_was_found(self):
        self.assertEqual(self.spotter.feed(b"HH EY1 W AO1 L"), "wake")
        self.assertEqual(self.spotter.follow(b"HH EY1 W AO1 L"), "")
        self.assertEqual(self.spotter.feed(b"IY0 M Y UW1 T"), "mute")
        self.assertEqual(self.spotter.follow(b"HH EY1 W AO1 L IY0 M Y UW1 T"), "mute")

    def test_mute_as_one_word_of_a_question_does_not_count(self):
        self.assertEqual(self.spotter.follow(b"HH EY1 W AO1 L IY0"), "")
        self.assertEqual(self.spotter.feed(b"W AA1 N M Y UW1 T"), "")

    def test_the_wake_phrase_counts_again_after_the_question(self):
        self.spotter.follow(b"HH EY1 W AO1 L")
        self.assertEqual(self.spotter.feed(b"HH EY1 W AO1 L"), "")
        self.spotter.forget()
        self.assertEqual(self.spotter.feed(b"HH EY1 W AO1 L"), "wake")

    def test_a_list_without_a_mute_phrase_is_refused(self):
        with tempfile.NamedTemporaryFile("w", suffix=".txt") as file:
            file.write("HH EY1 W AO1 L :1.2 #0.1 @wake\n")
            file.flush()
            with self.assertRaises(ModelError):
                Spotter(Path("models"), Path(file.name))


class WakePhrase(TestCase):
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


class FixedSentences(TestCase):
    def setUp(self):
        table = tomllib.loads(EXAMPLE.read_text(encoding="utf-8"))["orders"]
        self.orders = Orders(**{name: tuple(value) if isinstance(value, list) else value for name, value in table.items()})

    def guests(self, text):
        return phrase.asks_for(phrase.request(f"Hey Walle, {text}"), self.orders.guests, self.orders.around)

    def thing(self, text):
        return phrase.thing(phrase.request(f"Hey Walle, {text}"), self.orders)

    def test_guest_mode_is_heard_in_every_spelling(self):
        for text in (
            "Privatmodus.",
            "Privat-Modus!",
            "privat modus an",
            "Schalte bitte den Privatmodus ein.",
            "Privatmodus. Kommt rein, schön dass ihr da seid!",
            "Privacy mode, please.",
            "Turn on privacy mode.",
        ):
            with self.subTest(text):
                self.assertTrue(self.guests(text))

    def test_talk_about_guest_mode_does_not_switch_it_on(self):
        for text in ("Privatmodus aus.", "Ist der Privatmodus an?", "Was ist der Privatmodus?", "Turn off privacy mode.", "Is privacy mode on?", "bitte", "..."):
            with self.subTest(text):
                self.assertFalse(self.guests(text))

    def test_finds_the_thing_before_and_after_the_fixed_words(self):
        for text, thing in (
            ("Milch auf die Einkaufsliste.", "Milch"),
            ("Setz bitte noch Vollmilch 3,8 auf die Einkaufsliste!", "Vollmilch 3,8"),
            ("2 Milch auf die Einkaufsliste, bitte.", "2 Milch"),
            ("Schreib mir mal Milch, Brot und Eier auf die Einkaufs-Liste.", "Milch, Brot und Eier"),
            ("Schreib auf die Einkaufsliste: Olivenöl.", "Olivenöl"),
            ("Milch. Auf die Einkaufsliste.", "Milch"),
            ("Füge Butter zur Einkaufsliste hinzu.", "Butter"),
            ("Put two milk on the shopping list.", "two milk"),
            ("Please add some oat milk to the shopping list.", "oat milk"),
        ):
            with self.subTest(text):
                self.assertEqual(self.thing(text), thing)

    def test_a_question_or_a_story_puts_nothing_on_the_list(self):
        for text in (
            "Was kommt auf die Einkaufsliste?",
            "Was steht auf der Einkaufsliste?",
            "Kannst du Milch auf die Einkaufsliste setzen?",
            "Wer hat Milch auf die Einkaufsliste geschrieben",
            "Setz keine Milch auf die Einkaufsliste.",
            "Schau mal auf die Einkaufsliste.",
            "Wir haben keine Milch mehr, setz sie auf die Einkaufsliste.",
            "Es war voll im Laden. Milch auf die Einkaufsliste.",
            "Eine Frage zur Einkaufsliste.",
            "Streich die Milch von der Einkaufsliste.",
            "Auf die Einkaufsliste.",
            "What is on the shopping list?",
            "Is milk on the shopping list",
            "Don't put milk on the shopping list.",
            "Wie spät ist es?",
        ):
            with self.subTest(text):
                self.assertEqual(self.thing(text), "")

    def test_a_thing_holds_only_letters_that_can_be_seen(self):
        self.assertEqual(self.thing("Mi\u202elch\u0007 auf die Einkaufsliste."), "Milch")

    def test_empty_lists_turn_both_orders_off(self):
        self.orders = replace(self.orders, guests=(), shopping=())
        self.assertEqual((self.guests("Privatmodus."), self.thing("Milch auf die Einkaufsliste.")), (False, ""))


class Speech(TestCase):
    def test_leaves_out_markup_and_addresses(self):
        self.assertEqual(speakable("**Suppe** mit `Brot`, siehe [Rezept](https://example.org/a)"), "Suppe mit Brot, siehe Rezept")

    def test_cuts_a_very_long_answer_after_a_sentence(self):
        cut = speakable("Das ist ein Satz. " * 200)
        self.assertLessEqual(len(cut), MOST)
        self.assertTrue(cut.endswith("Satz."))

    def test_makes_sound_softer(self):
        self.assertEqual(softer(b"\x00\x10\x00\xf0", 0.5), b"\x00\x08\x00\xf8")


if __name__ == "__main__":
    main()
