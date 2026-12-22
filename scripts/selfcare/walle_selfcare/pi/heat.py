COOL, WARM, HOT, TOO_HOT = range(4)
NAMES = ("cool", "warm", "hot", "too hot")


def begin():
    """Returns:
        The state of a computer that just started.
    """
    return {"step": COOL, "over": None}


def advance(state, temperature, up, limits):
    """Args:
        state: result of begin or of the last call.
        temperature: degrees, or None when the sensor says nothing.
        up: seconds since the start; it never jumps, unlike the clock.
        limits: the table [heat] of the config.

    Returns:
        The new state. A step begins at its on value and ends only below its off value.
    """
    if temperature is None:
        return dict(state)
    over = None
    if temperature >= limits["too_hot_on"]:
        over = up if state["over"] is None else state["over"]
    goal = COOL
    if temperature >= limits["warm_on"]:
        goal = WARM
    if temperature >= limits["hot_on"]:
        goal = HOT
    if over is not None and round((up - over) / 60) >= limits["too_hot_minutes"]:
        goal = TOO_HOT
    step = max(state["step"], goal)
    ends = (None, limits["warm_off"], limits["hot_off"], limits["too_hot_off"])
    while step > COOL and temperature < ends[step]:
        step -= 1
    return {"step": step, "over": over}
