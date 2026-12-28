from ._support import LARGE, NOW, SMALL, Bench


class NumbersTest(Bench):
    def test_the_list_price_knows_the_cache_and_the_long_prompt(self):
        cached = "cache=500000/1000000 (50%) write=100000"
        self.call(60, "chat", SMALL, f"in=1000000 out=100000 total=1 latency=2.0s {cached}")
        self.call(50, "chat", LARGE, "in=100000 out=10000 total=1 latency=2.0s")
        self.call(40, "chat", LARGE, "in=300000 out=10000 total=1 latency=2.0s")
        models = self.day()["models"]
        self.assertEqual((models[SMALL]["usd"], models[LARGE]["usd"]), (1.15, 8.5))

    def test_a_call_without_a_price_is_counted_and_not_free(self):
        self.call(60, "chat", "local-model", "in=1000 out=10 total=1 latency=2.0s")
        self.call(50, "chat", SMALL, "in=? out=? total=? latency=2.0s usage=unavailable")
        self.assertEqual(self.day()["unpriced_calls"], 2)

    def test_a_rotated_log_and_an_old_line_count_nothing_twice(self):
        self.call(2 * 86400, "chat", SMALL, "in=1000 out=10 total=1 latency=2.0s")
        self.call(60, "chat", SMALL, "in=1000 out=10 total=1 latency=2.0s")
        self.log.with_name("agent.log.1").write_bytes(self.log.read_bytes())
        self.assertEqual(self.day()["models"][SMALL]["calls"], 1)

    def test_a_dear_job_is_found_under_its_name_without_the_time(self):
        self.call(60, "run", LARGE, "in=150000 out=20000 total=1 latency=2.0s")
        found = self.day()
        self.assertEqual((found["jobs"], found["usd_by_source"]), ({"Water the plants": 2.5}, {"cron": 2.5}))
        self.assertIn("job:Water the plants", found["found"])

    def test_a_slow_chat_is_found_only_with_enough_calls(self):
        for age in range(19):
            self.call(60 + age, "chat", SMALL, "in=10 out=1 total=1 latency=40.0s")
        self.assertNotIn("slow-chat", self.day()["found"])
        self.call(59, "chat", SMALL, "in=10 out=1 total=1 latency=40.0s")
        self.assertIn("slow-chat", self.day()["found"])

    def test_many_lines_about_one_refusal_are_one_hour(self):
        minute = NOW % 3600 + 1800
        for second in range(50):
            self.write(minute + second, "hermes_cli.runtime_provider: Primary provider rate-limited (429)")
        self.write(minute, "[chat] agent.chat_completion_helpers: Fallback activated: a to b")
        day = self.day()
        self.assertEqual((day["limited_hours"], day["switches"], day["found"]), (1, 1, {}))
        for hour in range(1, 6):
            self.write(minute + hour * 3600, "hermes_cli.runtime_provider: Primary provider rate-limited (429)")
        self.assertIn("limited", self.day()["found"])
