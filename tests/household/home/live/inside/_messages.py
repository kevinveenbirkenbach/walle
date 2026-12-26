from unittest import mock

from _common import RESIDENT, Inside
from walle_home import chat


def reply(event_id: str) -> dict:
    return {"m.in_reply_to": {"event_id": event_id}}


def in_thread(event_id: str, falls_back: bool) -> dict:
    thread = {"rel_type": "m.thread", "event_id": event_id}
    return reply(event_id) | thread | {"is_falling_back": falls_back}


class Messages(Inside):
    async def test_what_was_not_sent_survives_a_restart_and_questions_do_not(
        self,
    ) -> None:
        box = self.home._outbox
        box.put("smoke", None)
        box.put("may I?", self.clock.now)
        await box._store.async_save(box._store._data["data_func"]())
        again = chat.Outbox(self.hass)
        await again.load()
        self.assertEqual(again.texts(), ["smoke"])
        again.drop(await again.first())
        self.assertEqual(again.texts(), [])

    async def test_a_late_message_says_when_it_was_written(self) -> None:
        now = chat.time.time()
        for age, late in ((10, False), (3600, True)):
            line = chat.Line("smoke", None, now - age, "1")
            self.assertEqual(chat._dated(line) != "smoke", late)

    async def test_one_bad_message_does_not_end_the_listening(self) -> None:
        heard: list[tuple[str, str | None]] = []

        async def hear(_sender: str, text: str, line: str | None) -> None:
            if text == "boom":
                raise ValueError(text)
            heard.append((text, line))

        box = self.home._outbox
        box.put("may I?", self.clock.now * 2)
        question = await box.first()
        box.sent(question, "$question")

        now = chat.time.time() * 1000
        content = {"msgtype": "m.text", "body": "yes"}
        good = {"type": "m.room.message", "origin_server_ts": now, "sender": RESIDENT}
        for event in (
            {},
            good | {"content": None},
            good | {"content": content | {"body": "boom"}},
            good | {"content": content | {"m.relates_to": {"rel_type": "m.replace"}}},
            good | {"content": content, "origin_server_ts": now - 3_600_000},
            good | {"content": content | {"m.relates_to": None}},
            good | {"content": content | {"m.relates_to": reply("$question")}},
            good | {"content": content | {"m.relates_to": reply("$walle")}},
        ):
            await chat._pass_on(event, hear, box)
        self.assertEqual(
            heard, [("yes", None), ("yes", question.number), ("yes", None)]
        )

    async def test_a_message_in_a_thread_counts_only_when_it_is_a_reply(self) -> None:
        heard: list[str | None] = []

        async def hear(_sender: str, _text: str, line: str | None) -> None:
            heard.append(line)

        box = self.home._outbox
        box.put("may I?", self.clock.now * 2)
        question = await box.first()
        box.sent(question, "$question")
        good = {"type": "m.room.message", "sender": RESIDENT}
        good["origin_server_ts"] = chat.time.time() * 1000
        for falls_back in (True, False):
            related = {"m.relates_to": in_thread("$question", falls_back)}
            content = {"msgtype": "m.text", "body": "yes"} | related
            await chat._pass_on(good | {"content": content}, hear, box)
        self.assertEqual(heard, [None, question.number])

    async def test_waiting_messages_that_cannot_be_read_stop_nothing(self) -> None:
        for broken in (
            mock.AsyncMock(side_effect=OSError),
            mock.AsyncMock(return_value=[{"another": "layout"}]),
        ):
            box = chat.Outbox(self.hass)
            with mock.patch.object(box._store, "async_load", broken):
                await box.load()
            box.put("smoke", None)
            self.assertEqual(box.texts(), ["smoke"])

    async def test_many_questions_push_no_alarm_out(self) -> None:
        box = self.home._outbox
        box.put("smoke", None)
        for minute in range(200):
            now = mock.Mock(return_value=minute * 60.0)
            with mock.patch.object(chat.time, "time", now):
                box.put("may I?", minute * 60.0 + 300)
        self.assertIn("smoke", box.texts())
        self.assertLess(len(box.texts()), 10)


class Files(Inside):
    async def test_the_rules_are_known_before_the_first_alarm(self) -> None:
        order: list[str] = []

        def note(name: str) -> mock.AsyncMock:
            return mock.AsyncMock(side_effect=lambda: order.append(name))

        with (
            mock.patch.object(self.home, "_reload", note("rules")),
            mock.patch.object(self.home._guard, "start", note("alarms")),
            mock.patch.object(self.home._door, "start", note("door")),
            mock.patch.object(self.home._door, "stop", mock.AsyncMock()),
        ):
            await self.home.start()
            self.addAsyncCleanup(self.home.stop)
        self.assertEqual(order, ["rules", "alarms", "door"])

    async def test_a_file_that_cannot_be_read_lets_nothing_through(self) -> None:
        folder = self.home._folder
        folder.mkdir()
        for text in (b"\xff\xfe", b"version: 2026-13-45", b"[" * 5000):
            with self.subTest(text[:12]):
                (folder / "policy.yml").write_bytes(text)
                (folder / "secrets.yml").write_bytes(text)
                self.home.policy = self.home._last_good
                self.home.token_hash = "old"
                await self.home._reload()
                self.assertEqual((self.home.policy, self.home.token_hash), (None, None))
