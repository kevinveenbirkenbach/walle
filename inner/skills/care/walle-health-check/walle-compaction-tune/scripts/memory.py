import json

NUMBER = (int, float)
TYPES = {"limit": int, "since": NUMBER, "checked": NUMBER, "is_told": bool, "tight": dict, "cases": list}
CASE = {"at", "limit", "is_by_limit", "floor", "runway"}


def is_state(state):
    if not isinstance(state, dict) or state.keys() != TYPES.keys():
        return False
    if not all(isinstance(state[key], kind) for key, kind in TYPES.items()):
        return False
    return all(isinstance(case, dict) and case.keys() == CASE for case in state["cases"])


def merged(old, new, keep):
    """Args:
        old: cases of the state.
        new: cases of the log, partly the same ones.
        keep: how many cases stay.

    Returns:
        Each case once, newest last. What was measured once stays, also when the log has lost the lines for it.
    """
    found = {case["at"]: case for case in new}
    for case in old:
        fresh = found[case["at"]] if case["at"] in found else case
        found[case["at"]] = fresh | {key: value for key, value in case.items() if value is not None}
    return [found[at] for at in sorted(found)][-keep:]


class Memory:
    def __init__(self, home):
        self.home = home
        self.path = home / "state.json"
        self.state = None
        self.is_damaged = False
        if self.path.exists():
            self.load()

    def load(self):
        try:
            state = json.loads(self.path.read_text(encoding="utf-8"))
        except ValueError:
            state = None
        self.is_damaged = not is_state(state)
        self.state = None if self.is_damaged else state

    def save(self, state):
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.is_damaged:
            self.path.replace(self.path.with_suffix(".damaged"))
        fresh = self.path.with_suffix(".new")
        fresh.write_text(json.dumps(state), encoding="utf-8")
        fresh.replace(self.path)

    def note(self, row):
        with (self.home / "history.jsonl").open("a", encoding="utf-8") as history:
            history.write(json.dumps(row) + "\n")
