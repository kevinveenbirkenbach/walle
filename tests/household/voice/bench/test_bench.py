import contextlib
import io
import wave
from unittest import main, mock

from tests.household.voice._room import SPEECH, WAKE, Marks, Room, speech
from tests.household.voice.bench import __main__ as bench
from tests.household.voice.bench._tape import Booth

FRAME = 1280
CLIP = WAKE * FRAME + SPEECH * FRAME * 8


class Bench(Room):
    def setUp(self):
        super().setUp()
        for name, stand_in in (("Spotter", lambda *_: Marks()), ("_ear", lambda *_: speech)):
            patched = mock.patch(f"tests.household.voice.bench._tape.{name}", stand_in)
            patched.start()
            self.addCleanup(patched.stop)

    def test_counts_only_what_the_service_would_send(self):
        for text, asked, muted in (
            ("Hey Walle, was gibt es heute?", ["was gibt es heute?"], False),
            ("Hey Walle!", [], False),
            ("Hey Walle, stop.", [], False),
            ("Hey Walle, stumm!", [], True),
            ("Hey Alexa, was gibt es heute?", [], False),
        ):
            with self.subTest(text), contextlib.redirect_stderr(io.StringIO()):
                self.services.text = text
                heard = Booth(self.config()).play(CLIP + bytes(2 * FRAME * 20))
                self.assertEqual(([question.partition("] ")[2] for question in heard.asked], heard.muted), (asked, muted))
                self.assertEqual(heard.found, 1)

    def test_the_table_counts_questions_and_not_calls(self):
        (self.path / "waves/german").mkdir(parents=True)
        for name in ("0-alone", "0-ask", "1-ask"):
            with wave.open(str(self.path / f"waves/german/{name}.wav"), "wb") as file:
                file.setnchannels(1)
                file.setsampwidth(2)
                file.setframerate(16000)
                file.writeframes(b"\x00\x20" * FRAME + CLIP)
        for text, row in (("Hey Walle, stop.", "0 of 2"), ("Hey Walle.", "0 of 2")):
            with self.subTest(text), contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
                self.services.text = text
                self.config()
                self.assertEqual(bench.main([str(self.path / "voice.toml"), str(self.path / "waves")]), 0)
                self.assertIn(f"| 3 | {row} |", out.getvalue())


if __name__ == "__main__":
    main()
