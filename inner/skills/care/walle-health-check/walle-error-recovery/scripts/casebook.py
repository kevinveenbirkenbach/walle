import fcntl
import hashlib
import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone

from history import SLACK

HOUR, DAY = 3600, 86400
TRANSIENT = ("network", "timeout", "limit", "interrupted")
RESULTS = ("fixed", "handed_over")
TOLD = ("told", "relapsed")
AFRESH = {"status": "open", "wakes": 0, "checks": 0, "checked_runs": 0, "is_stuck": False}
FIELDS = {
    "job", "kind", "http", "error", "first", "last", "runs", "status", "checks", "checked_runs", "wakes", "told",
    "openings", "healed", "is_stuck",
}


class Busy(Exception):
    pass


def stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="seconds")


def name_of(fault):
    return hashlib.sha256(f"{fault.job}:{fault.what.kind}".encode()).hexdigest()[:12]


def is_state(state):
    if not isinstance(state, dict) or state.keys() != {"scanned", "seen", "cases"}:
        return False
    if not isinstance(state["seen"], dict) or not isinstance(state["cases"], dict):
        return False
    return all(isinstance(case, dict) and case.keys() == FIELDS for case in state["cases"].values())


def opened(fault, told, openings):
    """Args:
        fault: the failed run that opens the incident.
        told: when the agent last heard of the same incident, or 0.
        openings: when it was opened before.

    Returns:
        A new incident.
    """
    return {
        "job": fault.job, "kind": fault.what.kind, "http": fault.what.http, "error": fault.what.error,
        "first": fault.end, "last": fault.end, "runs": 1, "status": "open", "checks": 0, "checked_runs": 0, "wakes": 0,
        "told": told, "openings": [*openings, fault.end], "healed": False, "is_stuck": False,
    }


def ran_clean(case, clean):
    return case["job"] in clean and clean[case["job"]] > case["last"]


class Casebook:
    def __init__(self, home, limits):
        self.path = home / "state.json"
        self.limits = limits
        self.is_damaged = False
        self.state = {"scanned": 0, "seen": {}, "cases": {}}
        if self.path.exists():
            self.load()

    def load(self):
        try:
            state = json.loads(self.path.read_text(encoding="utf-8"))
        except ValueError:
            state = None
        if is_state(state):
            self.state = state
        else:
            self.is_damaged = True

    def save(self):
        if self.is_damaged:
            self.path.replace(self.path.with_suffix(".damaged"))
        fresh = self.path.with_suffix(".new")
        fresh.write_text(json.dumps(self.state, indent=1), encoding="utf-8")
        fresh.replace(self.path)

    def since(self, now):
        """Args:
            now: the time of this scan.

        Returns:
            Where the scan begins, so that a long pause leaves no gap.
        """
        usual = now - self.limits["lookback_hours"] * HOUR
        return min(usual, self.state["scanned"] - HOUR) if self.state["scanned"] else usual

    def is_known(self, fault):
        """Args:
            fault: a failed run.

        Returns:
            Whether an earlier scan has counted it, whatever kind it had then.
        """
        ends = self.state["seen"].setdefault(fault.job, [])
        if any(fault.start - SLACK <= end <= fault.end + SLACK for end in ends):
            return True
        ends.append(fault.end)
        return False

    def take(self, fault):
        if self.is_known(fault):
            return
        cases, name = self.state["cases"], name_of(fault)
        if name not in cases:
            cases[name] = opened(fault, 0, [])
            return
        old = cases[name]
        if old["status"] == "recovered":
            cases[name] = opened(fault, old["told"], old["openings"])
            return
        if old["status"] == "told" and old["healed"] and not self.has_call_left(old):
            old["status"] = "relapsed"
        old["runs"] += 1
        old["last"] = max(old["last"], fault.end)
        if old["status"] == "fixed":
            old |= AFRESH

    def is_unanswered(self, case, now):
        return case["status"] in TOLD and now - case["told"] >= self.limits["answer_hours"] * HOUR

    def has_call_left(self, case):
        return case["wakes"] < self.limits["wakes"]

    def end_unanswered(self, clean, now):
        """Args:
            clean: the end of the newest clean run of each job.
            now: the time of this scan.
        """
        for case in self.state["cases"].values():
            case["healed"] = ran_clean(case, clean)
            if self.has_call_left(case) or not self.is_unanswered(case, now):
                continue
            if case["healed"]:
                case["status"] = "recovered"
            elif case["status"] == "relapsed":
                case |= AFRESH

    def settle(self, clean):
        """Args:
            clean: the end of the newest clean run of each job.
        """
        for case in self.state["cases"].values():
            case["healed"] = ran_clean(case, clean)
            heals_alone = case["status"] == "open" and case["kind"] in TRANSIENT and not self.is_flapping(case)
            if case["healed"] and (heals_alone or case["status"] in RESULTS):
                case["status"] = "recovered"

    def is_flapping(self, case):
        recent = [start for start in case["openings"] if case["last"] - start < DAY]
        return len(recent) >= self.limits["relapses_a_day"]

    def waiting(self, awake):
        """Args:
            awake: jobs that somebody still expects to work.

        Returns:
            Incidents that may heal without help, so that a look at the network is worth it.
        """
        return [
            case for case in self.state["cases"].values()
            if case["status"] == "open" and case["kind"] in TRANSIENT and not case["healed"] and case["job"] in awake
        ]

    def check(self, cases, is_reachable):
        """Args:
            cases: the result of waiting().
            is_reachable: whether every probe got an answer.
        """
        for case in cases:
            case["checks"] += 1
            failed_again = 0 < case["checked_runs"] < case["runs"]
            case["is_stuck"] = case["checks"] > self.limits["checks"] or (is_reachable and failed_again)
            case["checked_runs"] = case["runs"]

    def is_due(self, case, now):
        if case["status"] == "told":
            return self.is_unanswered(case, now) and self.has_call_left(case)
        if case["status"] != "open" or now - case["told"] < self.limits["quiet_hours"] * HOUR:
            return False
        return case["kind"] not in TRANSIENT or case["is_stuck"] or self.is_flapping(case)

    def tell(self, awake, now):
        """Args:
            awake: jobs that somebody still expects to work.
            now: the time of this scan.

        Returns:
            The incidents for the agent, in fixed words and numbers only. What does not fit stays open.
        """
        due = [
            (name, case) for name, case in self.state["cases"].items() if case["job"] in awake and self.is_due(case, now)
        ]
        told = sorted(due, key=lambda each: each[1]["first"])[: self.limits["incidents"]]
        for _, case in told:
            case |= {"status": "told", "told": now, "wakes": case["wakes"] + 1}
        return [self.shown(name, case) for name, case in told]

    def shown(self, name, case):
        return {
            "id": name, "job": case["job"], "kind": case["kind"], "http": case["http"], "error": case["error"],
            "first": stamp(case["first"]), "last": stamp(case["last"]), "runs": case["runs"], "status": case["status"],
            "clean_run_since": case["healed"], "last_call": not self.has_call_left(case),
        }

    def unsettled(self):
        return [self.shown(name, case) for name, case in self.state["cases"].items() if case["status"] != "recovered"]

    def close(self, name, result):
        cases = self.state["cases"]
        if result not in RESULTS or name not in cases or cases[name]["status"] not in (*TOLD, *RESULTS):
            raise SystemExit("Expected a reported incident and the result fixed or handed_over.")
        cases[name]["status"] = result

    def tidy(self, now):
        kept = now - self.limits["keep_days"] * DAY
        self.state["seen"] = {
            job: [end for end in ends if end >= kept or end == max(ends)] for job, ends in self.state["seen"].items()
        }
        self.state["cases"] = {
            name: case | {"openings": [start for start in case["openings"] if now - start < DAY]}
            for name, case in self.state["cases"].items() if max(case["last"], case["told"]) >= kept
        }
        self.state["scanned"] = now


@contextmanager
def locked(home):
    """Args:
        home: the private folder of the skill.

    Raises:
        Busy: another run holds it.
    """
    os.umask(0o077)
    home.mkdir(parents=True, exist_ok=True)
    with (home / "lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Busy from None
        yield
