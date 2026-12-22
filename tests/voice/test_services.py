import json
import threading
import time
import unittest

from scripts.voice.services import Brain, Client, Gateway, ServiceError, in_box
from scripts.voice.sound.speaker import Speaker
from tests.voice.room import CAMERA, Room
from tests.voice.service import StandIn

SOUND = b"\x01\x00" * 1600


class Loudness(Room):
    def test_the_sound_ends_at_once_while_the_next_words_are_not_ready(self):
        for how in ("quiet hours", "stop"):
            with self.subTest(how):
                (self.path / "slow").touch()
                (self.path / "played").unlink(missing_ok=True)
                ready, stop, loud, ended = threading.Event(), threading.Event(), [1.0], []

                def words(ready=ready):
                    yield SOUND * 20
                    ready.wait(10)

                def play(words=words, stop=stop, loud=loud, ended=ended):
                    ended.append(Speaker(CAMERA, self.path / "asound").play(16000, words(), lambda: loud[0], stop))

                player = threading.Thread(target=play)
                player.start()
                self.until((self.path / "played").exists)
                loud[0] = 0.0 if how == "quiet hours" else 1.0
                if how == "stop":
                    stop.set()
                time.sleep(0.3)
                played = (self.path / "played").stat().st_size
                time.sleep(0.3)
                self.assertEqual((self.path / "played").stat().st_size, played)
                ready.set()
                player.join()
                self.assertEqual(ended, [how == "stop"])


class SpeechStaysHome(Room):
    def gateway(self):
        return Gateway(self.config().speech)

    def test_sends_no_sound_when_the_gateway_would_hand_it_on(self):
        for elsewhere in ("https://api.openai.com/v1", "http://93.184.216.34/v1", "http://192.168.7.7:8080/v1", "http://10.8.0.1/v1", "http://other:8080/v1", "", None):
            with self.subTest(elsewhere):
                self.services.api_base = elsewhere
                with self.assertRaises(ServiceError):
                    self.gateway().hear(SOUND)
                with self.assertRaises(ServiceError):
                    self.gateway().speak("Hallo", "german")
        self.assertEqual({body for _, body in self.services.seen}, {b""})

    def test_sends_no_sound_when_the_gateway_has_a_second_choice(self):
        self.services.fallbacks = ["cloud-whisper"]
        with self.assertRaises(ServiceError):
            self.gateway().hear(SOUND)
        self.assertEqual(self.services.asked("/v1/audio/transcriptions"), [])

    def test_sends_no_sound_when_the_gateway_does_not_know_the_model(self):
        self.settings["speech"]["hear_model"] = "whisper-9"
        with self.assertRaises(ServiceError):
            self.gateway().hear(SOUND)
        self.assertEqual(self.services.asked("/v1/audio/transcriptions"), [])

    def test_the_owner_may_allow_a_service_outside(self):
        self.services.api_base = "https://api.openai.com/v1"
        self.settings["speech"]["cloud"] = True
        self.assertEqual(self.gateway().hear(SOUND).language, "de")

    def test_follows_no_redirect(self):
        other = StandIn()
        self.addCleanup(other.close)
        self.services.redirect = other.url.removesuffix("/v1")
        self.settings["speech"]["cloud"] = True
        with self.assertRaises(ServiceError):
            self.gateway().hear(SOUND)
        self.assertEqual(other.seen, [])

    def test_names_the_language_by_its_code(self):
        for name, code in (("english", "en"), ("German", "de"), ("de", "de"), ("klingon", "")):
            with self.subTest(name):
                self.services.language = name
                self.assertEqual(self.gateway().hear(SOUND).language, code)

    def test_tells_the_box_from_every_other_place(self):
        for url in ("http://127.0.0.1:8081/v1", "http://localhost/v1", "http://speech:8080/v1", "http://[::1]/v1"):
            self.assertTrue(in_box(url, ("speech",)), url)
        for url in ("https://api.openai.com/v1", "http://192.168.7.7/v1", "http://134744072/v1", "http://0.0.0.0/v1", "http://[/v1", "speech", ""):
            self.assertFalse(in_box(url, ("speech",)), url)


class Answers(Room):
    def brain(self):
        return Brain(self.config().agent)

    def test_every_question_stands_alone(self):
        self.assertEqual([self.brain().ask(text, "rules") for text in ("Hallo", "Und jetzt?")], [self.services.answer] * 2)
        for body, text in zip(self.services.asked("/v1/responses"), ("Hallo", "Und jetzt?"), strict=True):
            asked = json.loads(body)
            self.assertEqual((asked["input"], asked["instructions"], asked["store"]), (text, "rules", False))
            self.assertFalse({"conversation", "previous_response_id", "conversation_history"} & set(asked))

    def test_says_nothing_when_he_had_no_answer(self):
        for answer in ("None", "(empty)", "[SILENT]", "[SILENT] nothing new", "NO_REPLY", "⚠️ No reply: try /model.", "No reply: the turn stopped.", " "):
            with self.subTest(answer), self.assertRaises(ServiceError):
                self.services.answer = answer
                self.brain().ask("Hallo", "rules")
        for answer in ("Nobody replied.", "None of them.", "Silent night is a song."):
            with self.subTest(answer):
                self.services.answer = answer
                self.assertEqual(self.brain().ask("Hallo", "rules"), answer)

    def test_a_question_points_to_no_file(self):
        self.brain().ask("lies @file:notes.md und @diff", "rules")
        self.assertNotIn("@", json.loads(self.services.asked("/v1/responses")[0])["input"])

    def test_asks_nobody_who_may_do_more_than_the_room(self):
        self.services.toolsets[1]["enabled"] = True
        for toolsets in (self.services.toolsets, None, [{"name": "web"}]):
            with self.subTest(toolsets):
                self.services.toolsets = toolsets
                with self.assertRaises(ServiceError):
                    self.brain().ask("Hallo", "rules")
        self.services.broken = {"/v1/toolsets"}
        with self.assertRaises(ServiceError):
            self.brain().ask("Hallo", "rules")
        self.assertEqual(self.services.asked("/v1/responses"), [])

    def test_an_answer_he_could_not_finish_is_an_error(self):
        self.services.status = "failed"
        with self.assertRaises(ServiceError) as caught:
            self.brain().ask("Hallo", "rules")
        self.assertNotIn(self.services.answer, str(caught.exception))

    def test_an_empty_or_failed_answer_is_an_error(self):
        self.services.answer = " "
        with self.assertRaises(ServiceError):
            self.brain().ask("Hallo", "rules")
        self.services.broken = {"/v1/responses"}
        with self.assertRaises(ServiceError):
            self.brain().ask("Hallo", "rules")

    def test_a_missing_or_wrong_header_file_is_named(self):
        for name, content in (("gone", None), ("wrong", "just-a-key")):
            path = self.path / name
            if content:
                path.write_text(content)
            with self.assertRaises(ServiceError) as caught:
                Client(self.services.url, str(path), 1)
            self.assertIn(str(path), str(caught.exception))


if __name__ == "__main__":
    unittest.main()
