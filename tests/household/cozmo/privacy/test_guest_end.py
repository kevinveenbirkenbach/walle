from unittest import main

from tests.household.daily_life.test_guest import GuestCase


class TestGuestModeAnswersTheGuard(GuestCase):
    def guard_keeps_the_state(self):
        rule = self.root / "etc/systemd/walle-mute.service.d/alone.conf"
        rule.parent.mkdir(parents=True)
        rule.touch()

    def test_absent_is_only_true_without_a_guest(self):
        self.works("absent")
        self.works("on")
        self.fails("absent")
        self.off()
        self.works("absent")

    def test_absent_fails_with_a_broken_config(self):
        self.config.write_text("run_dir = [", encoding="utf-8")
        self.fails("absent")

    def test_a_deleted_sign_does_not_hide_a_guest(self):
        self.works("on")
        self.state_file.unlink()
        self.fails("absent")

    def test_the_end_of_guest_mode_leaves_the_word_to_the_guard(self):
        self.guard_keeps_the_state()
        self.works("on")
        self.assertEqual("guest", self.state())
        self.off()
        self.assertFalse(self.state_file.exists())


if __name__ == "__main__":
    main()
