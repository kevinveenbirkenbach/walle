DAY = 86400


def of_mood(day, rules):
    """Args:
        day: the numbers of the day.
        rules: the limits of the settings.

    Returns:
        A finding about the mood. The word list alone is too weak for one.
    """
    if day["mood"]["unread"]:
        return {"mood-unread": f"the model could not read the messages: {day['mood']['unread']}"}
    thumbs = day["thumbs"] if "down" in day["thumbs"] else {"up": 0, "down": 0}
    down = sum(day["mood"]["corrections"].values()) + thumbs["down"]
    up = sum(day["mood"]["praise"].values()) + thumbs["up"]
    is_bad = down >= rules["least_corrections"] and down > up
    return {"mood": f"{down} corrections, {up} times praise"} if is_bad else {}


def of_day(day, rules):
    """Args:
        day: the numbers of the day.
        rules: the limits of the settings.

    Returns:
        What deserves a look, by a name that stays the same while the cause does.
    """
    jobs, chat = day["jobs"], day["chat"]
    found = {f"job:{name}": f"{usd} $ a day" for name, usd in jobs.items() if usd > rules["job_dollars"]}
    if chat["calls"] >= rules["least_calls"] and chat["median_s"] > rules["slow_seconds"]:
        found["slow-chat"] = f"median {chat['median_s']} s for a call"
    if day["limited_hours"] >= rules["limited_hours"]:
        found["limited"] = f"the main model was refused in {day['limited_hours']} hours"
    if day["switches"] >= rules["switches"]:
        found["switches"] = f"{day['switches']} switches to another model"
    if "unread" in day["thumbs"]:
        found["thumbs-unread"] = f"the reactions could not be read: {day['thumbs']['unread']}"
    return found | of_mood(day, rules)


def fresh(found, told, now, rules):
    oldest = now - rules["repeat_days"] * DAY
    return {name: text for name, text in found.items() if name not in told or told[name] <= oldest}
