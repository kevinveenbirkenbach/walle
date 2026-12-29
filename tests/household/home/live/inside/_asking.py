import dataclasses
from unittest import mock

from _common import MINUTE, Inside
from walle_home import ask, policy, tools
from walle_home.things import Thing, Unit


class Questions(Inside):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.fan = self.socket("fan")
        self.switched: list[tuple[str, str]] = []

        async def switch(_hass: object, entity_id: str, action: str) -> dict:
            self.switched.append((entity_id, action))
            return {"result": "done", "state": action}

        for owner, name, new in (
            (ask.devices, "switch", switch),
            (self.home, "find_key", lambda _key: self.fan),
        ):
            patch = mock.patch.object(owner, name, new)
            patch.start()
            self.addCleanup(patch.stop)

    def socket(self, name: str) -> Thing:
        what = f"switch.{name}"
        unit = Unit(name, name, name, "socket", False, what, {}, None, None, (), ())
        return Thing(unit, "office", name, policy.ASK, cools=False)

    def begin(self) -> tuple[str, str]:
        answer = self.home.asks.ask(self.fan, "on")
        self.assertEqual(answer["result"], "waiting")
        return answer["request"], self.home.asks._requests[answer["request"]].line

    def result(self, number: str) -> str:
        return self.home.asks.check(number)["result"]

    async def test_a_no_holds_for_ten_minutes(self) -> None:
        number, line = self.begin()
        await self.says("No.", line=line)
        self.assertEqual(self.result(number), "no")
        self.assertEqual(self.home.asks.ask(self.fan, "on")["result"], "refused")
        self.clock.now += 10 * MINUTE
        self.begin()
        self.assertEqual(self.switched, [])

    async def test_no_answer_and_a_late_yes_switch_nothing(self) -> None:
        number, line = self.begin()
        self.clock.now += 5 * MINUTE
        self.assertEqual(self.result(number), "expired")
        await self.says("yes", line=line)
        self.assertEqual(self.result(number), "expired")
        self.assertEqual(self.switched, [])
        self.assertEqual(self.home.asks.ask(self.fan, "on")["result"], "refused")

    async def test_only_a_reply_to_the_question_itself_switches(self) -> None:
        number, line = self.begin()
        for text, wrong in (("yes", None), ("yes", "another"), ("oh yes", line)):
            await self.says(text, line=wrong)
        await self.writes("@walle:chat", "yes", line)
        self.assertEqual((self.result(number), self.switched), ("waiting", []))
        await self.says("Yes", line=line)
        self.assertEqual(self.switched, [("switch.fan", "on")])
        await self.says("yes", line=line)
        self.assertEqual(len(self.switched), 1)
        self.begin()

    async def test_the_power_of_a_projector_is_cut_only_after_a_yes(self) -> None:
        plug = self.socket("projector")
        self.fan = dataclasses.replace(plug, rule=policy.ALONE, cools=True)
        tool, place = tools.SwitchDevice(self.home), {"room": "a", "device": "b"}
        with mock.patch.object(self.home, "find", return_value=self.fan):
            on, off = [
                await tool.answer(self.home.policy, place | {"action": action})
                for action in ("on", "off")
            ]
        self.assertEqual((on["result"], off["result"]), ("done", "waiting"))
        self.assertEqual(self.switched, [("switch.projector", "on")])
        await self.says("yes", line=self.home.asks._requests[off["request"]].line)
        self.assertEqual(self.switched[-1], ("switch.projector", "off"))

    async def test_walle_cannot_ask_all_night(self) -> None:
        asked = 0
        for minute in range(60):
            self.fan = self.socket(f"plug {minute}")
            asked += self.home.asks.ask(self.fan, "on")["result"] == "waiting"
            self.clock.now += MINUTE
        self.assertLessEqual(asked, ask.MOST_UNANSWERED + ask.MOST_OPEN)

    async def test_walle_cannot_flood_the_residents(self) -> None:
        for name in ("one", "two", "three"):
            self.fan = self.socket(name)
            self.begin()
        fourth = self.home.asks.ask(self.socket("four"), "on")
        again = self.home.asks.ask(self.fan, "off")
        self.assertEqual((fourth["result"], again["result"]), ("refused", "refused"))
        self.assertEqual(len(self.chat.lines), 3)
