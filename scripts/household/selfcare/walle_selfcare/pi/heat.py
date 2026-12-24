COOL, WARM, HOT, TOO_HOT = range(4)
NAMES = ("cool", "warm", "hot", "too hot")
EARLY = 5
GAP = 330


def begin():
    """Returns:
        The state of a computer that just started.
    """
    return {"step": COOL, "over": None, "felt": None}


def lasted(since, up, minutes):
    """Args:
        since: seconds since the start when it began.
        up: seconds since the start.
        minutes: how long it must last.

    Returns:
        True once it lasted that long. The timer may come a few seconds early.
    """
    return up - since >= minutes * 60 - EARLY


def begun(state, temperature, up, limits):
    """Args:
        state: result of begin or of the last call of advance.
        temperature: degrees.
        up: seconds since the start.
        limits: the table [heat] of the config.

    Returns:
        Seconds since the start when too hot began, or None while it is not. It begins anew
        after a time in which he felt nothing.
    """
    if temperature < limits["too_hot_on"]:
        return None
    anew = state["over"] is None or up - state["felt"] > GAP
    return up if anew else state["over"]


def advance(state, temperature, up, limits):
    """Args:
        state: result of begin or of the last call.
        temperature: degrees, or None when the sensor says nothing.
        up: seconds since the start; it never jumps, unlike the clock.
        limits: the table [heat] of the config.

    Returns:
        The new state. A step begins at its on value and ends only below its off value. A
        slow box can keep two runs five minutes apart, and that still counts as feeling it.
    """
    if temperature is None:
        return state | {"over": None}
    over = begun(state, temperature, up, limits)
    goal = COOL
    if temperature >= limits["warm_on"]:
        goal = WARM
    if temperature >= limits["hot_on"]:
        goal = HOT
    if over is not None and lasted(over, up, limits["too_hot_minutes"]):
        goal = TOO_HOT
    step = max(state["step"], goal)
    ends = (None, limits["warm_off"], limits["hot_off"], limits["too_hot_off"])
    while step > COOL and temperature < ends[step]:
        step -= 1
    return {"step": step, "over": over, "felt": up}
