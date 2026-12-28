import unittest
from pathlib import Path

import yaml

INNER = Path(__file__).resolve().parents[2] / "inner"
GOALS = yaml.safe_load((INNER / "goals.yml").read_text(encoding="utf-8"))
FIELDS = {"what", "unit", "better", "baseline", "target", "target_from", "source", "review"}
RESULTS = {
    f"{goal}.{name}": result
    for goal, objective in GOALS["objectives"].items()
    for name, result in objective["key_results"].items()
}


def is_number(value):
    return isinstance(value, int | float) and not isinstance(value, bool)


def breaking(rule):
    """Args:
        rule: what must hold for a key result.

    Returns:
        The names of those for which it does not.
    """
    return [name for name, result in RESULTS.items() if not rule(result)]


def is_share(result):
    known = [value for value in (result["baseline"], result["target"]) if is_number(value)]
    return result["unit"] != "percent" or all(0 <= value <= 100 for value in known)


class GoalsTest(unittest.TestCase):
    def test_every_key_result_is_complete(self):
        self.assertEqual([], breaking(lambda result: result.keys() == FIELDS))

    def test_direction_and_rhythm_are_known(self):
        self.assertEqual([], breaking(lambda result: result["better"] in {"higher", "lower"}))
        self.assertEqual([], breaking(lambda result: result["review"] == "monthly"))

    def test_the_time_limit_follows_the_usual_time(self):
        self.assertIn("Ten times the usual time", GOALS["rules"]["time_limit"])
        self.assertIn("ten times the usual time", (INNER / "SOUL.md").read_text(encoding="utf-8"))

    def test_other_devices_are_no_way_out(self):
        for text in (GOALS["rules"]["limits"], (INNER / "SOUL.md").read_text(encoding="utf-8")):
            self.assertIn("never to escape being switched off, paused or corrected by the operator", text)

    def test_a_value_is_a_number_or_openly_missing(self):
        for field, missing in (("baseline", {None, "withheld"}), ("target", {None})):
            values = {name: result[field] for name, result in RESULTS.items()}
            unknown = {name: value for name, value in values.items() if not is_number(value) and value not in missing}
            self.assertEqual({}, unknown)

    def test_every_target_says_who_set_it(self):
        origins = {"operator", "interpretation", "proposal"}
        self.assertEqual([], breaking(lambda result: result["target"] is None or result["target_from"] in origins))
        self.assertEqual([], breaking(lambda result: result["target"] is not None or result["target_from"] is None))

    def test_what_has_a_baseline_says_where_it_comes_from(self):
        self.assertEqual([], breaking(lambda result: result["source"] or result["baseline"] is None))

    def test_a_share_stays_between_nothing_and_all(self):
        self.assertEqual([], breaking(is_share))

    def test_what_the_operator_pays_stays_private(self):
        paid = {name for name, result in RESULTS.items() if "dollar" in result["unit"]}
        self.assertEqual([], [name for name in paid if is_number(RESULTS[name]["baseline"])])

    def test_the_ranks_have_no_gap(self):
        ranks = [objective["rank"] for objective in GOALS["objectives"].values()]
        self.assertEqual(ranks, sorted(ranks))
        self.assertEqual(set(range(1, max(ranks) + 1)), set(ranks))
