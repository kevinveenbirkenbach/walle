import importlib.util
import json
import unittest
from pathlib import Path
from types import SimpleNamespace

PATH = Path(__file__).resolve().parents[3] / "inner/skills/care/walle-comment-reply/walle-thread-reply/plugin/__init__.py"
SPEC = importlib.util.spec_from_file_location("thread_reply", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

OWN = "@robot:example.org"
GUEST = "@guest:example.org"
RESIDENT = "@resident:example.org"


def message(sender, body):
    return {"type": "m.room.message", "sender": sender, "content": {"body": body}}


class Model:
    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    async def acomplete(self, **call):
        self.calls.append(call)
        if isinstance(self.answer, Exception):
            raise self.answer
        return SimpleNamespace(text=self.answer)


class ThreadReplyTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.sent = []
        self.thread = [message(OWN, "Which context size do you use for your local model at home?")]
        adapter = SimpleNamespace(_user_id=OWN, _client=None, send=self.send)
        self.gateway = SimpleNamespace(
            _is_user_authorized_for_source=lambda source: source.user_id == RESIDENT,
            _delivery_adapter_for=lambda source: adapter,
        )

    async def send(self, room, text, reply_to, metadata):
        self.sent.append((room, text, reply_to, metadata))
        return SimpleNamespace(success=True)

    async def read(self, client, room, thread):
        return self.thread

    def replier(self, answer):
        return MODULE.ThreadReply(Model(answer), self.read, lambda: 0)

    def event(self, **changes):
        source = {"platform": SimpleNamespace(value="matrix"), "chat_type": "group", "thread_id": "$root",
                  "chat_id": "!room", "user_id": GUEST}
        text = changes.pop("text", "About 32K")
        return SimpleNamespace(text=text, media_urls=[], message_id="$new", source=SimpleNamespace(**source | changes))

    async def test_guest_gets_an_answer_in_the_thread(self):
        result = await self.replier("Thank you!").handle(self.event(), self.gateway)
        self.assertEqual(result["action"], "skip")
        self.assertEqual(self.sent, [("!room", "Thank you!", "$new", {"thread_id": "$root"})])

    async def test_model_gets_no_tools(self):
        replier = self.replier("Hi")
        await replier.handle(self.event(), self.gateway)
        self.assertNotIn("tools", replier.llm.calls[0])

    async def test_everything_else_takes_the_normal_way(self):
        for changes in ({"user_id": RESIDENT}, {"chat_type": "dm"}, {"thread_id": None}, {"text": "/stop"}):
            with self.subTest(changes=changes):
                self.assertIsNone(await self.replier("Hi").handle(self.event(**changes), self.gateway))
        self.assertEqual(self.sent, [])

    async def test_thread_without_the_agent_stays_closed(self):
        self.thread = [message(GUEST, "Hello")]
        self.assertIsNone(await self.replier("Hi").handle(self.event(), self.gateway))

    async def test_skip_sends_nothing(self):
        await self.replier("SKIP").handle(self.event(), self.gateway)
        self.assertEqual(self.sent, [])

    async def test_failure_is_told_without_details(self):
        await self.replier(RuntimeError("private detail")).handle(self.event(), self.gateway)
        self.assertEqual(self.sent[0][1], MODULE.FAILED)

    async def test_limit_per_thread(self):
        replier = self.replier("Hi")
        for _ in range(MODULE.PER_THREAD + 3):
            await replier.handle(self.event(), self.gateway)
        self.assertEqual(len(self.sent), MODULE.PER_THREAD)

    def test_limits_open_again(self):
        budget = MODULE.Budget()
        taken = [budget.take(str(number), 0) for number in range(MODULE.PER_DAY + 1)]
        self.assertEqual(taken.count(True), MODULE.PER_DAY)
        self.assertTrue(budget.take("0", 24 * MODULE.HOUR))

    def test_progress_lines_are_left_out(self):
        lines = MODULE.transcript([message(OWN, "terminal"), message(GUEST, "Hi")], OWN)
        self.assertEqual(json.loads(json.dumps(lines)), [{"from": GUEST, "text": "Hi"}])


if __name__ == "__main__":
    unittest.main()
