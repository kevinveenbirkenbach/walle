import json
import threading
import time
import unittest
import unittest.mock

from scripts.household.voice.services import (
    Brain,
    Client,
    Gateway,
    Household,
    ServiceError,
    Unsure,
    in_box,
)
from scripts.household.voice.sound.speaker import Speaker
from tests.household.voice._room import CAMERA, QUESTION, Room
from tests.household.voice._service import House, StandIn

SOUND = b"\x01\x00" * 1600


def agreed():
    pass


class Loudness(Room):
    def words(self):
        yield SOUND * 20
        self.ready.wait(10)

    def play(self):
        self.ended.append(Speaker(CAMERA, self.path / "asound").play(16000, self.words(), lambda: self.loud, self.stop))

    def test_the_sound_ends_at_once_while_the_next_words_are_not_ready(self):
        for how in ("quiet hours", "stop"):
            with self.subTest(how):
                (self.path / "slow").touch()
                (self.path / "played").unlink(missing_ok=True)
                self.ready, self.stop, self.loud, self.ended = threading.Event(), threading.Event(), 1.0, []
                player = threading.Thread(target=self.play)
                player.start()
                self.until((self.path / "played").exists)
                if how == "stop":
                    self.stop.set()
                else:
                    self.loud = 0.0
                time.sleep(0.3)
                played = (self.path / "played").stat().st_size
                time.sleep(0.3)
                self.assertEqual((self.path / "played").stat().st_size, played)
                self.ready.set()
                player.join()
                self.assertEqual(self.ended, [how == "stop"])


class SpeechStaysHome(Room):
    def gateway(self):
        return Gateway(self.config().speech)

    def test_sends_no_sound_when_the_gateway_would_hand_it_on(self):
        for elsewhere in ("https://api.openai.com/v1", "http://93.184.216.34/v1", "http://192.168.7.7:8080/v1", "http://10.8.0.1/v1", "http://other:8080/v1", "", None):
            with self.subTest(elsewhere):
                self.services.api_base = elsewhere
                with self.assertRaises(ServiceError):
                    self.gateway().hear(SOUND, agreed)
                with self.assertRaises(ServiceError):
                    self.gateway().speak("Hallo", "german")
        self.assertEqual({body for _, body in self.services.seen}, {b""})

    def test_sends_no_sound_when_the_gateway_has_a_second_choice(self):
        self.services.fallbacks = ["cloud-whisper"]
        with self.assertRaises(ServiceError):
            self.gateway().hear(SOUND, agreed)
        self.assertEqual(self.services.asked("/v1/audio/transcriptions"), [])

    def test_sends_no_sound_when_the_gateway_does_not_know_the_model(self):
        self.settings["speech"]["hear_model"] = "whisper-9"
        with self.assertRaises(ServiceError):
            self.gateway().hear(SOUND, agreed)
        self.assertEqual(self.services.asked("/v1/audio/transcriptions"), [])

    def test_the_owner_may_allow_a_service_outside(self):
        self.services.api_base = "https://api.openai.com/v1"
        self.settings["speech"]["cloud"] = True
        self.assertEqual(self.gateway().hear(SOUND, agreed).language, "de")

    def test_follows_no_redirect(self):
        other = StandIn()
        self.addCleanup(other.close)
        self.services.redirect = other.url.removesuffix("/v1")
        self.settings["speech"]["cloud"] = True
        with self.assertRaises(ServiceError):
            self.gateway().hear(SOUND, agreed)
        self.assertEqual(other.seen, [])

    def test_names_the_language_by_its_code(self):
        for name, code in (("english", "en"), ("German", "de"), ("de", "de"), ("klingon", "")):
            with self.subTest(name):
                self.services.language = name
                self.assertEqual(self.gateway().hear(SOUND, agreed).language, code)

    def test_tells_the_box_from_every_other_place(self):
        for url in ("http://127.0.0.1:8081/v1", "http://localhost/v1", "http://speech:8080/v1", "http://[::1]/v1"):
            self.assertTrue(in_box(url, ("speech",)), url)
        for url in ("https://api.openai.com/v1", "http://192.168.7.7/v1", "http://134744072/v1", "http://0.0.0.0/v1", "http://[/v1", "speech", ""):
            self.assertFalse(in_box(url, ("speech",)), url)


class Answers(Room):
    def brain(self):
        return Brain(self.config().agent)

    def test_every_question_stands_alone(self):
        self.assertEqual([self.brain().ask(text, "rules", agreed) for text in ("Hallo", "Und jetzt?")], [self.services.answer] * 2)
        for body, text in zip(self.services.asked("/v1/responses"), ("Hallo", "Und jetzt?"), strict=True):
            asked = json.loads(body)
            self.assertEqual((asked["input"], asked["instructions"], asked["store"]), (text, "rules", False))
            self.assertFalse({"conversation", "previous_response_id", "conversation_history"} & set(asked))

    def test_says_nothing_when_he_had_no_answer(self):
        for answer in ("None", "(empty)", "[SILENT]", "[SILENT] nothing new", "NO_REPLY", "⚠️ No reply: try /model.", "No reply: the turn stopped.", " "):
            with self.subTest(answer), self.assertRaises(ServiceError):
                self.services.answer = answer
                self.brain().ask("Hallo", "rules", agreed)
        for answer in ("Nobody replied.", "None of them.", "Silent night is a song."):
            with self.subTest(answer):
                self.services.answer = answer
                self.assertEqual(self.brain().ask("Hallo", "rules", agreed), answer)

    def test_a_question_points_to_no_file(self):
        self.brain().ask("lies @file:notes.md und @diff", "rules", agreed)
        self.assertNotIn("@", json.loads(self.services.asked("/v1/responses")[0])["input"])

    def test_asks_nobody_who_may_do_more_than_the_room(self):
        self.services.toolsets[1]["enabled"] = True
        for toolsets in (self.services.toolsets, None, [{"name": "web"}]):
            with self.subTest(toolsets):
                self.services.toolsets = toolsets
                with self.assertRaises(ServiceError):
                    self.brain().ask("Hallo", "rules", agreed)
        self.services.broken = {"/v1/toolsets"}
        with self.assertRaises(ServiceError):
            self.brain().ask("Hallo", "rules", agreed)
        self.assertEqual(self.services.asked("/v1/responses"), [])

    def test_an_answer_he_could_not_finish_is_an_error(self):
        self.services.status = "failed"
        with self.assertRaises(ServiceError) as caught:
            self.brain().ask("Hallo", "rules", agreed)
        self.assertNotIn(self.services.answer, str(caught.exception))

    def test_an_empty_or_failed_answer_is_an_error(self):
        self.services.answer = " "
        with self.assertRaises(ServiceError):
            self.brain().ask("Hallo", "rules", agreed)
        self.services.broken = {"/v1/responses"}
        with self.assertRaises(ServiceError):
            self.brain().ask("Hallo", "rules", agreed)

    def test_a_missing_or_wrong_header_file_is_named(self):
        for name, content in (("gone", None), ("wrong", "just-a-key")):
            path = self.path / name
            if content:
                path.write_text(content)
            with self.assertRaises(ServiceError) as caught:
                Client(self.services.url, str(path), 1)
            self.assertIn(str(path), str(caught.exception))


class Orders(Room):
    def setUp(self):
        super().setUp()
        self.house = House(self.path / "orders.sock")
        self.addCleanup(self.house.close)
        self.words = self.settings["voice"]["de"]

    def hears(self, text):
        self.services.text = f"Hey Walle, {text}"
        self.start()
        self.say(QUESTION)

    def spoken(self):
        return [json.loads(body)["input"] for body in self.services.asked("/v1/audio/speech")]

    def guests_come(self):
        self.until(lambda: self.device() == "closed" and self.shown() == "muted")
        self.found = [path.name for path in (self.path / "run").iterdir() if path.name == "mute"]
        (self.path / "run/mute").write_text("walle-guest")
        self.guest()

    def test_guest_mode_comes_without_his_model_and_he_is_deaf_before_it_is_on(self):
        self.house.came = self.guests_come
        self.hears("Privatmodus.")
        self.until(self.played)
        self.assertEqual((self.house.seen, self.found, self.spoken()), ([{"order": "guests"}], [], [self.words["guests"]]))
        self.until(lambda: self.device() == "closed" and self.shown() == "guest")
        self.assertEqual(self.services.asked("/v1/responses"), [])

    def test_he_hears_again_when_guest_mode_ends(self):
        self.house.came = self.guests_come
        self.hears("Privatmodus.")
        self.until(self.played)
        (self.path / "run/mute").unlink()
        self.sign("idle")
        self.until(lambda: self.device() != "closed" and self.shown() == "idle")

    def test_guest_mode_nobody_confirms_is_never_claimed_and_he_stays_muted(self):
        self.settings["orders"]["socket"] = str(self.path / "gone.sock")
        self.hears("Privatmodus!")
        self.until(self.played)
        self.until(lambda: self.device() == "closed" and self.shown() == "muted")
        self.assertEqual(self.spoken(), [self.words["alone"]])
        self.assertTrue((self.path / "keep/mute").exists() and (self.path / "run/mute").exists())
        self.assertTrue(any("gone.sock" in line for line in self.logs))

    def test_a_thing_goes_on_the_list_without_his_model_and_without_a_word_in_the_log(self):
        self.hears("zwei Milch auf die Einkaufsliste.")
        self.until(self.played)
        self.assertEqual(self.house.seen, [{"order": "shopping", "thing": "zwei Milch"}])
        self.assertEqual(self.spoken(), [self.words["noted"].replace("{thing}", "zwei Milch")])
        self.assertEqual((self.services.asked("/v1/responses"), self.mute.on()), ([], False))
        self.assertNotIn("Milch", "".join(self.logs))

    def test_a_thing_nobody_confirms_may_be_on_the_list_and_stays_out_of_the_log(self):
        self.house.answer = b'{"done": false, "why": "no room for zwei Milch"}\n'
        self.hears("zwei Milch auf die Einkaufsliste.")
        self.until(self.played)
        self.assertEqual(self.spoken(), [self.words["unsure"]])
        self.assertIn("no room", "".join(self.logs))
        self.assertNotIn("Milch", "".join(self.logs))

    def test_a_thing_nobody_takes_is_not_on_the_list(self):
        self.settings["orders"]["socket"] = str(self.path / "gone.sock")
        self.hears("Milch auf die Einkaufsliste.")
        self.until(self.played)
        self.assertEqual(self.spoken(), [self.words["failed"]])
        self.assertNotIn("Milch", "".join(self.logs))

    def test_a_question_his_model_does_not_answer_stays_out_of_the_log(self):
        self.services.broken = {"/v1/responses"}
        self.hears("wann hat Karla Geburtstag?")
        self.until(self.played)
        self.assertEqual(self.spoken(), [self.words["sorry"]])
        self.assertTrue(self.logs)
        self.assertNotIn("Karla", "".join(self.logs))

    def test_a_sound_without_the_wake_phrase_stays_out_of_the_log(self):
        self.services.text = "Karla hat morgen Geburtstag."
        self.start()
        self.say(QUESTION)
        self.until(lambda: self.logs)
        self.assertNotIn("Karla", "".join(self.logs))

    def test_a_thing_that_is_too_long_is_not_sent(self):
        self.hears(f"{'Marmelade ' * 9}auf die Einkaufsliste.")
        self.until(self.played)
        self.assertEqual((self.house.seen, self.spoken()), ([], [self.words["long"]]))
        self.assertNotIn("Marmelade", "".join(self.logs))

    def test_a_question_about_the_list_goes_to_his_model(self):
        self.hears("was kommt auf die Einkaufsliste?")
        self.until(lambda: self.services.asked("/v1/responses"))
        self.assertEqual(self.house.seen, [])

    def muted_before(self, text):
        self.services.held = "/v1/audio/transcriptions"
        self.services.hold.clear()
        self.hears(text)
        self.until(lambda: self.services.asked("/v1/audio/transcriptions"))
        (self.path / "run/mute").touch()
        self.until(lambda: self.shown() == "muted")
        self.services.hold.set()
        time.sleep(0.5)

    def test_a_mute_keeps_a_thing_off_the_list(self):
        self.muted_before("Milch auf die Einkaufsliste.")
        self.assertEqual((self.house.seen, self.spoken()), ([], []))

    def test_guest_mode_comes_also_when_somebody_muted_him_meanwhile(self):
        self.muted_before("Privatmodus.")
        self.assertEqual(self.house.seen, [{"order": "guests"}])

    def test_the_next_call_silences_the_confirmation(self):
        self.house.hold.clear()
        self.hears("Milch auf die Einkaufsliste.")
        self.until(lambda: self.house.seen)
        self.services.text = "Hey Walle, stopp."
        self.say(QUESTION)
        self.until(lambda: self.shown() == "listening")
        self.house.hold.set()
        self.until(lambda: self.shown() == "idle")
        time.sleep(0.3)
        self.assertEqual(self.spoken(), [])

    def test_only_a_clear_yes_counts(self):
        household = Household(self.house.path, time.monotonic)
        for answer in (b'{"done": false, "why": "no list"}\n', b'{"done": 1}\n', b'{"why": ""}\n', b"[]\n", b"yes\n", b""):
            self.house.answer = answer
            with self.subTest(answer), self.assertRaises(Unsure):
                household.welcome()
        self.house.answer = b'{"done": true}'
        household.welcome()

    def test_waits_only_a_while(self):
        self.house.hold.clear()
        start = time.monotonic()
        with unittest.mock.patch("scripts.household.voice.services.ORDER_SECONDS", 0.2), self.assertRaises(Unsure):
            Household(self.house.path, time.monotonic).welcome()
        self.assertLess(time.monotonic() - start, 2)

    def test_a_yes_after_twenty_seconds_comes_too_late(self):
        self.house.hold.clear()
        late = threading.Timer(3, self.house.hold.set)
        self.addCleanup(late.cancel)
        late.start()
        clock = iter((0.0, 19.9))
        with self.assertRaises(Unsure):
            Household(self.house.path, lambda: next(clock)).welcome()

    def test_the_sixth_thing_in_ten_minutes_has_to_be_written(self):
        now = [0.0]
        household = Household(self.house.path, lambda: now[0])
        things = ["Milch", "Käse", 'Brot "hell"', "$(reboot)", "Eis; ls"]
        for thing in things:
            household.note(thing)
        with self.assertRaises(ServiceError):
            household.note("Tee")
        household.welcome()
        now[0] = 600.0
        household.note("Saft")
        self.assertEqual(self.house.seen, [*({"order": "shopping", "thing": thing} for thing in things), {"order": "guests"}, {"order": "shopping", "thing": "Saft"}])


if __name__ == "__main__":
    unittest.main()
