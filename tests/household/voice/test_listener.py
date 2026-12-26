import errno
import fcntl
import io
import json
import os
import signal
import time
import wave
from unittest import main, mock

from scripts.household.voice.sound.microphone import (
    CARD_MICROSECONDS,
    RATE,
    RAW_BYTES,
    RAW_WIDTH,
    WIDTH,
    Microphone,
)
from tests.household.voice._room import CAMERA, MUTE, QUESTION, SPEECH, WAKE, Room


def full_disk():
    return mock.patch("tempfile.mkstemp", side_effect=OSError(errno.ENOSPC, "No space left on device"))


class Talking(Room):
    def speaks_long(self):
        (self.path / "slow").touch()
        self.services.spoken_seconds = 20
        self.start()
        self.say(QUESTION)
        self.until(lambda: self.shown() == "speaking" and self.played())


class Round(Talking):
    def test_answers_aloud_and_shows_every_step(self):
        self.start()
        self.until(lambda: self.shown() == "idle")
        self.say(QUESTION)
        self.until(lambda: "speaking" in self.states and self.states[-1] == "idle")
        self.assertEqual([state for state in self.states if state != "muted"], ["idle", "listening", "thinking", "speaking", "idle"])
        self.assertTrue((self.path / "played").stat().st_size)
        asked = json.loads(self.services.asked("/v1/responses")[0])
        self.assertTrue(asked["input"].endswith("was gibt es heute zu essen?"))
        self.assertIn("German", asked["instructions"])
        self.assertIn("Saturday, 31 January 2026, 12:00", asked["instructions"])

    def test_answers_an_english_question_in_english(self):
        self.services.text, self.services.language = "Hey Wally, what is for dinner?", "english"
        self.start()
        self.say(QUESTION)
        self.until(lambda: self.services.asked("/v1/audio/speech"))
        self.assertIn("English", json.loads(self.services.asked("/v1/responses")[0])["instructions"])

    def test_takes_the_fallback_for_a_language_nobody_speaks_here(self):
        self.services.language = "hungarian"
        self.start()
        self.say(QUESTION)
        self.until(lambda: self.services.asked("/v1/responses"))
        self.assertIn("German", json.loads(self.services.asked("/v1/responses")[0])["instructions"])

    def test_sends_nothing_before_the_wake_phrase(self):
        self.start()
        self.say("speech*60 silence*20")
        self.until(lambda: not (self.path / "say").exists())
        time.sleep(0.5)
        self.assertEqual(self.services.seen, [])

    def test_talk_without_the_wake_phrase_never_reaches_the_agent(self):
        self.services.text = "Hey Walter, was gibt es heute?"
        self.start()
        self.say(QUESTION)
        self.until(lambda: self.logs)
        self.until(lambda: self.shown() == "idle")
        self.assertEqual(self.services.asked("/v1/responses"), [])

    def test_talk_before_the_wake_phrase_never_leaves_the_program(self):
        self.start()
        self.until(lambda: self.shown() == "idle")
        self.say("speech*12 wake*2 silence*2 speech*8 silence*14")
        self.until(lambda: self.services.asked("/v1/audio/transcriptions"))
        body = self.services.asked("/v1/audio/transcriptions")[0]
        with wave.open(io.BytesIO(body[body.index(b"RIFF") :])) as file:
            sound = file.readframes(file.getnframes())
        self.assertEqual(sound[:2], WAKE)
        self.assertEqual((sound.count(SPEECH), sound.count(WAKE)), (8 * RATE * 8 // 100, 2 * RATE * 8 // 100))

    def test_waits_for_the_question_after_the_wake_phrase_alone(self):
        self.start()
        self.say("wake*2 silence*25 speech*8 silence*14")
        self.until(lambda: self.services.asked("/v1/audio/transcriptions"))
        self.assertEqual(len(self.services.asked("/v1/audio/transcriptions")), 1)

    def test_the_wake_phrase_ends_an_answer(self):
        self.speaks_long()
        self.services.text = "Hey Walle, stop."
        self.say(QUESTION)
        self.until(lambda: self.shown() == "listening")
        self.until(lambda: self.shown() == "idle")
        self.assertLess((self.path / "played").stat().st_size, 16000 * 2 * 20)

    def test_says_so_when_the_agent_does_not_answer(self):
        self.services.broken = {"/v1/responses"}
        self.start()
        self.say(QUESTION)
        self.until(lambda: self.services.asked("/v1/audio/speech"))
        said = json.loads(self.services.asked("/v1/audio/speech")[0])["input"]
        self.assertEqual(said, self.settings["voice"]["de"]["sorry"])


class QuietHours(Talking):
    def test_speaks_softly(self):
        self.hour = 23
        self.start()
        self.say(QUESTION)
        self.until(lambda: (self.path / "played").exists() and (self.path / "played").stat().st_size > 100)
        loudest = max(abs(int.from_bytes(self.path.joinpath("played").read_bytes()[i : i + 2], "little", signed=True)) for i in range(0, 100, 2))
        self.assertAlmostEqual(loudest, 0x1000 * self.settings["quiet"]["volume"], delta=1)

    def test_only_shows_the_answer(self):
        self.hour = 3
        self.settings["quiet"]["mode"] = "text"
        self.start()
        self.say(QUESTION)
        self.until(self.cards)
        self.assertEqual(self.cards(), [self.services.answer])
        self.assertFalse((self.path / "played").exists())

    def test_only_shows_an_answer_that_comes_after_they_began(self):
        self.settings["quiet"]["mode"] = "text"
        self.services.hold.clear()
        self.start()
        self.say(QUESTION)
        self.until(lambda: self.services.asked("/v1/responses"))
        self.hour = 23
        self.services.hold.set()
        self.until(self.cards)
        self.assertEqual(self.cards(), [self.services.answer])
        self.assertFalse((self.path / "played").exists())

    def test_an_answer_falls_silent_when_they_begin(self):
        self.settings["quiet"]["mode"] = "text"
        self.speaks_long()
        self.hour = 23
        self.until(self.cards)
        self.until(lambda: self.shown() == "idle")
        self.assertLess((self.path / "played").stat().st_size, 16000 * 2 * 20)
        self.assertEqual(self.cards(), [self.services.answer])


class Deaf(Talking):
    def closes(self, how):
        self.start()
        self.until(lambda: self.device() != "closed" and self.shown() == "idle")
        how()
        took = self.until(lambda: self.device() == "closed" and self.shown() == "muted")
        self.assertLess(took, 1.0)
        return took

    def name_mute(self, words):
        (self.path / "run/new").write_text(words)
        (self.path / "run/new").rename(self.path / "run/mute")

    def test_the_file_closes_the_device(self):
        self.closes((self.path / "run/mute").touch)
        opened = (self.path / "opened").stat().st_size
        time.sleep(0.3)
        self.assertEqual((self.path / "opened").stat().st_size, opened)

    def test_the_spoken_word_closes_the_device(self):
        self.closes(lambda: self.say("mute*3"))
        self.until((self.path / "run/mute").exists)
        self.assertEqual(self.services.seen, [])

    def test_the_word_after_the_wake_phrase_closes_the_device(self):
        self.services.text = "Hey Walle, stumm!"
        self.start()
        self.say(QUESTION)
        self.until(lambda: self.device() == "closed" and (self.path / "run/mute").exists())
        self.assertEqual(self.services.asked("/v1/responses"), [])

    def test_mute_in_one_breath_with_the_wake_phrase_needs_no_speech_service(self):
        self.closes(lambda: self.say("wake*2 word*1 silence*30"))
        self.until((self.path / "run/mute").exists)
        self.assertEqual(self.services.seen, [])

    def test_he_stays_deaf_when_the_speech_service_fails_after_the_wake_phrase(self):
        self.services.broken = {"/v1/audio/transcriptions"}
        self.closes(lambda: self.say(QUESTION))
        self.until(lambda: (self.path / "run/mute").exists() and self.cards())
        self.assertEqual((self.cards(), self.services.asked("/v1/responses")), ([self.settings["sound"]["unsure"]], []))

    def test_the_spoken_word_counts_in_the_middle_of_a_question(self):
        self.closes(lambda: self.say("wake*2 speech*12 mute*1 speech*60"))
        self.until((self.path / "run/mute").exists)
        self.assertEqual(self.services.seen, [])

    def test_the_button_closes_and_opens_the_device(self):
        self.settings["panel"] = {"chip": "gpiochip0", "button": 17, "light": -1}
        self.closes((self.path / "press").touch)
        (self.path / "press").touch()
        self.until(lambda: self.device() != "closed" and self.shown() == "idle")

    def test_mute_survives_a_restart_of_the_box(self):
        self.closes((self.path / "run/mute").touch)
        self.until((self.path / "keep/mute").exists)
        self.finish()
        for left in (self.path / "run").iterdir():
            left.unlink()
        (self.path / "opened").unlink()
        self.start()
        self.until(lambda: self.shown() == "muted")
        time.sleep(0.3)
        self.assertFalse((self.path / "opened").exists())
        self.assertTrue((self.path / "run/mute").exists())

    def test_waits_quietly_until_the_guard_opens_the_device(self):
        node = self.path / "pcmC2D0c"
        self.closes((self.path / "run/mute").touch)
        logs = len(self.logs)
        node.chmod(0)
        (self.path / "run/mute").unlink()
        time.sleep(0.5)
        self.assertEqual((self.device(), self.shown(), len(self.logs)), ("closed", "muted", logs))
        node.chmod(0o660)
        self.until(lambda: self.device() != "closed" and self.shown() == "idle")
        self.assertEqual((len(self.logs), self.cards()), (logs, []))

    @mock.patch("scripts.household.voice.listener.BARRED_SECONDS", 0.2)
    def test_says_so_when_the_guard_never_opens_the_device(self):
        (self.path / "pcmC2D0c").chmod(0)
        self.start()
        self.until(lambda: len(self.logs) == 1 and self.cards())
        self.assertFalse((self.path / "opened").exists())

    def test_hears_again_when_the_file_is_gone(self):
        self.closes((self.path / "run/mute").touch)
        (self.path / "run/mute").unlink()
        self.until(lambda: self.device() != "closed" and self.shown() == "idle")
        self.assertFalse((self.path / "keep/mute").exists())

    def test_mute_drops_a_question_that_is_not_over(self):
        self.start()
        self.say("wake*2 speech*200")
        self.until(lambda: self.shown() == "listening")
        (self.path / "run/mute").touch()
        self.until(lambda: self.shown() == "muted")
        (self.path / "run/mute").unlink()
        self.until(lambda: self.shown() == "idle")
        self.assertEqual(self.services.seen, [])

    def test_mute_drops_a_question_that_ends_at_that_moment(self):
        self.settings["listen"]["silence_seconds"] = 0.05
        self.start()
        self.until(lambda: self.shown() == "idle")
        read = self.senses.microphone.read

        def reads(seconds):
            frame = read(seconds)
            if self.listener.question is not None and frame is not None and frame[:2] == bytes(2):
                (self.path / "run/mute").touch()
            return frame

        self.senses.microphone.read = reads
        self.say("wake*2 speech*8 silence*2")
        self.until(lambda: self.shown() == "muted" and self.device() == "closed")
        time.sleep(0.3)
        self.assertEqual(self.services.seen, [])

    def test_an_answer_that_has_begun_may_end_while_the_microphone_is_closed(self):
        self.speaks_long()
        (self.path / "run/mute").touch()
        self.until(lambda: self.shown() == "muted" and self.device() == "closed")
        played = self.played()
        self.until(lambda: self.played() > played + 16000)
        self.assertEqual((self.shown(), self.device()), ("muted", "closed"))

    def test_the_spoken_word_also_ends_an_answer(self):
        self.speaks_long()
        self.say("mute*3")
        self.until(lambda: self.device() == "closed" and self.shown() == "muted")
        self.until(lambda: self.listener.turn is None)
        time.sleep(0.2)
        played = (self.path / "played").stat().st_size
        time.sleep(0.3)
        self.assertEqual((self.path / "played").stat().st_size, played)

    def test_mute_works_when_its_copy_cannot_be_written(self):
        (self.path / "keep").rmdir()
        self.closes((self.path / "run/mute").touch)
        time.sleep(1.5)
        self.assertEqual(sum("restart" in line for line in self.logs), 1)
        (self.path / "run/mute").unlink()
        self.until(lambda: self.device() != "closed")

    def test_a_state_nobody_can_read_closes_the_device(self):
        self.start()
        self.until(lambda: self.device() != "closed" and self.shown() == "idle")
        (self.path / "run/link").symlink_to(self.path / "run/state.json")
        (self.path / "run/link").rename(self.path / "run/state.json")
        self.until(lambda: self.device() == "closed")
        self.assertTrue((self.path / "run/state.json").is_symlink())
        self.assertFalse(self.mute.open())
        self.listener.board.mend()
        self.until(lambda: self.device() != "closed" and self.shown() == "idle")

    def test_a_guest_closes_the_device_and_keeps_the_sign(self):
        self.start()
        self.until(lambda: self.device() != "closed")
        guest = self.guest()
        self.assertLess(self.until(lambda: self.device() == "closed"), 1.0)
        time.sleep(0.2)
        self.assertEqual((self.path / "run/state.json").read_text(), guest)

    def test_the_button_does_not_end_guest_mode(self):
        self.settings["panel"] = {"chip": "gpiochip0", "button": 17, "light": -1}
        self.closes((self.path / "run/mute").touch)
        self.guest()
        (self.path / "press").touch()
        self.until(lambda: not (self.path / "press").exists())
        time.sleep(0.2)
        self.assertTrue((self.path / "run/mute").exists())
        self.assertEqual(self.device(), "closed")

    def test_the_mute_file_of_another_service_is_not_his_to_bring_back(self):
        self.closes(lambda: self.name_mute("walle-guest"))
        time.sleep(0.3)
        self.assertEqual(list((self.path / "keep").iterdir()), [])
        self.assertFalse(self.mute.toggle())
        self.assertEqual((self.path / "run/mute").read_text(), "walle-guest")

    def test_the_button_does_not_end_a_mute_nobody_can_read(self):
        self.closes(lambda: self.name_mute("two words"))
        self.assertFalse(self.mute.toggle())
        (self.path / "run/mute").unlink()
        (self.path / "run/mute").mkdir()
        self.assertFalse(self.mute.toggle())
        self.assertEqual(self.device(), "closed")

    def test_a_full_disk_keeps_the_spoken_mute(self):
        self.start()
        self.until(lambda: self.shown() == "idle")
        with full_disk():
            self.say("mute*3")
            self.until(lambda: self.device() == "closed" and (self.path / "run/mute").exists())
        self.until(lambda: self.shown() == "muted")

    @mock.patch("scripts.household.voice.listener.SIGN_RETRY_SECONDS", 0.2)
    def test_without_room_for_the_sign_he_does_not_hear(self):
        self.closes((self.path / "run/mute").touch)
        opened = (self.path / "opened").read_text()
        with full_disk():
            (self.path / "run/mute").unlink()
            self.until(lambda: any("state.json" in line for line in self.logs))
            time.sleep(0.5)
            self.assertEqual((self.path / "opened").read_text(), opened)
            self.assertEqual(sum("state.json" in line for line in self.logs), 1)
        self.until(lambda: self.shown() == "idle")

    def test_a_copy_that_fails_leaves_nothing_behind(self):
        with mock.patch("os.fsync", side_effect=OSError(errno.EIO, "Input/output error")):
            self.closes((self.path / "run/mute").touch)
            time.sleep(0.5)
        self.assertLessEqual(len(list((self.path / "keep").iterdir())), 1)
        self.until((self.path / "keep/mute").exists)
        self.assertEqual(len(list((self.path / "keep").iterdir())), 1)


class Hot(Room):
    def test_stays_until_somebody_asks(self):
        self.start()
        self.until(lambda: self.shown() == "idle")
        self.sign("hot")
        time.sleep(0.2)
        self.assertEqual(self.shown(), "hot")
        self.say(QUESTION)
        self.until(lambda: self.shown() == "speaking")
        self.until(lambda: self.shown() == "idle")


class Unplugged(Room):
    def test_a_slow_screen_holds_nothing_up(self):
        (self.path / "slow-card").touch()
        self.start()
        self.until(lambda: self.shown() == "idle")
        self.unplug()
        self.assertLess(self.until(lambda: self.shown() == "muted"), 0.5)
        self.plug(5)
        self.assertLess(self.until(lambda: self.shown() == "idle"), 3)

    def test_says_it_once_and_hears_again_under_another_number(self):
        self.start()
        self.until(lambda: self.shown() == "idle" and self.device() != "closed")
        self.unplug()
        self.until(lambda: self.shown() == "muted")
        self.until(self.cards)
        time.sleep(2.5)
        self.assertEqual((len(self.logs), len(self.cards())), (1, 1))
        self.plug(5)
        self.until(lambda: self.shown() == "idle" and self.device() != "closed")
        self.say(QUESTION)
        self.until(lambda: (self.path / "played").exists())

    def test_waits_while_another_program_owns_the_microphone(self):
        (self.path / "busy").touch()
        self.start()
        self.until(lambda: self.logs)
        time.sleep(2.5)
        self.assertEqual(self.states, ["muted"])
        (self.path / "busy").unlink()
        self.until(lambda: self.shown() == "idle")
        self.assertEqual(len(self.logs), 2)

    def test_the_sign_follows_a_device_that_gives_no_sound(self):
        (self.path / "silent").touch()
        self.start()
        self.until(lambda: self.device() != "closed")
        self.assertLess(self.until(lambda: self.shown() == "idle"), 0.5)
        self.until(lambda: self.device() == "closed" and self.shown() == "muted")

    def test_the_device_closes_when_the_listener_dies(self):
        self.start()
        self.until(lambda: self.device() != "closed")
        self.senses.microphone.close = lambda: None
        self.ended.set()
        self.until(lambda: self.device() == "closed")

    def test_notices_a_microphone_that_falls_silent(self):
        self.start()
        self.until(lambda: self.shown() == "idle")
        recorder = self.senses.microphone.recorder
        os.kill(recorder.pid, signal.SIGSTOP)
        self.addCleanup(recorder.kill)
        self.until(lambda: self.shown() == "muted")
        self.until(lambda: self.shown() == "idle")


class Memory(Room):
    def test_every_piece_of_sound_arrives_once(self):
        microphone = Microphone(CAMERA, self.path / "asound", self.path)
        microphone.open()
        self.addCleanup(microphone.close)
        self.say("wake*4 mute*3")
        frames = [microphone.read(1) for _ in range(60)]
        self.assertEqual([frames.count(mark * (RATE * 8 // 100)) for mark in (WAKE, MUTE)], [4, 3])

    def test_holds_at_most_two_seconds_before_the_wake_phrase(self):
        self.start()
        self.until(lambda: self.shown() == "idle")
        self.say("speech*200")
        self.until(lambda: len(self.listener.before) == self.listener.before.maxlen)
        pipe = fcntl.fcntl(self.senses.microphone.recorder.stdout, fcntl.F_GETPIPE_SZ)
        self.assertGreaterEqual(pipe, 16384)
        kept = sum(map(len, self.listener.before)) / WIDTH / RATE + (pipe + RAW_BYTES) / RAW_WIDTH / RATE + CARD_MICROSECONDS / 1e6
        self.assertLessEqual(kept, 2)
        self.assertGreaterEqual(kept, 1.9)

    def test_a_muted_listener_holds_no_sound(self):
        self.start()
        self.until(lambda: len(self.listener.before) > 3)
        (self.path / "run/mute").touch()
        self.until(lambda: self.shown() == "muted")
        self.assertEqual((len(self.listener.before), self.senses.microphone.rest), (0, b""))


if __name__ == "__main__":
    main()
