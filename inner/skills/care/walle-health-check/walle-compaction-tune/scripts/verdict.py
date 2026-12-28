import statistics
from dataclasses import dataclass

OUTSIDE = "outside the bounds"
FEW = "too few cases"
OFTEN = "too often"
TOP = "too often, but at the highest limit"
FITS = "fits"
BOTTOM = "room to spare, but at the lowest limit"
SWING = "room to spare, but the lower limit was too low before"
ROOM = "room to spare"


@dataclass(frozen=True)
class Verdict:
    """Args:
        limit: the limit from now on.
        why: one of the fixed reasons above.
        floor: median size of a prompt right after a compaction, or None.
        runway: median number of calls between two compactions, or None.
    """

    limit: int
    why: str
    floor: float | None
    runway: float | None


def middle(values, least):
    return statistics.median(values) if len(values) >= least else None


def is_tight(limit, floor, runway, rules):
    is_full = floor is not None and floor > rules["full_share"] * limit
    return is_full or (runway is not None and runway < rules["short_runway"])


def is_roomy(lower, floor, runway, rules):
    if floor is None or runway is None:
        return False
    return runway > rules["long_runway"] and floor <= rules["full_share"] * lower


def step(limit, floor, runway, tight, rules):
    """Args:
        limit: the limit now.
        floor: median size right after a compaction, or None.
        runway: median number of calls between two compactions, or None.
        tight: limits that were too low not long ago.
        rules: the limits of the settings.

    Returns:
        The next limit and the reason.
    """
    if not rules["lowest"] <= limit <= rules["highest"]:
        return limit, OUTSIDE
    if floor is None and runway is None:
        return limit, FEW
    if is_tight(limit, floor, runway, rules):
        higher = min(limit + rules["step"], rules["highest"])
        return higher, OFTEN if higher > limit else TOP
    lower = max(limit - rules["step"], rules["lowest"])
    if not is_roomy(lower, floor, runway, rules):
        return limit, FITS
    if lower == limit:
        return limit, BOTTOM
    return (limit, SWING) if tight and max(tight) >= lower else (lower, ROOM)


def judged(limit, cases, tight, rules):
    """Args:
        limit: the limit now.
        cases: compactions that this limit caused.
        tight: limits that were too low not long ago.
        rules: the limits of the settings.

    Returns:
        The verdict. A compaction without effect does not count, because a higher limit does not mend it.
    """
    floors = [case["floor"] for case in cases if case["floor"] is not None and case["floor"] < limit]
    runways = [case["runway"] for case in cases if case["runway"] is not None]
    floor, runway = middle(floors, rules["least_cases"]), middle(runways, rules["least_cases"])
    return Verdict(*step(limit, floor, runway, tight, rules), floor, runway)
