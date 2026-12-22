import re
from datetime import UTC, date, datetime, time, timedelta
from functools import partial
from zoneinfo import ZoneInfo

from . import Away, DailyError, ical, weather

KIND = "VEVENT"
LENGTH = re.compile(
    r"\+?P(?:(?P<weeks>\d+)W)?(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?"
)


def moment(prop, zone):
    """
    Args:
        prop: DTSTART or DTEND of an event.
        zone: time zone of the household.

    Returns:
        A date for a whole day, else a datetime in that zone.
    """
    if len(prop.value) == 8:
        return datetime.strptime(prop.value, "%Y%m%d").date()
    if prop.value.endswith("Z"):
        return datetime.strptime(prop.value, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC).astimezone(zone)
    named = prop.params.get("TZID")
    try:
        origin = ZoneInfo(named) if named else zone
    except (ValueError, OSError, LookupError):
        origin = zone
    return datetime.strptime(prop.value, "%Y%m%dT%H%M%S").replace(tzinfo=origin).astimezone(zone)


def end_of(event, start, zone):
    if "DTEND" in event:
        end = moment(event["DTEND"], zone)
        if isinstance(start, datetime) == isinstance(end, datetime):
            return end
        return midnight(end, zone) if isinstance(start, datetime) else end.date()
    if "DURATION" in event and (match := LENGTH.fullmatch(event["DURATION"].value)):
        return start + timedelta(**{unit: int(number) for unit, number in match.groupdict().items() if number})
    return start if isinstance(start, datetime) else start + timedelta(days=1)


def midnight(day, zone):
    return datetime.combine(day, time(), zone)


def on_day(event, day, zone):
    """
    Args:
        event: properties of one event.
        day: the local day asked for.
        zone: time zone of the household.

    Returns:
        A dict with title, whole_day, start and end as clock times, or None when the event is not on that day.
    """
    start = moment(event["DTSTART"], zone)
    end = end_of(event, start, zone)
    title = event["SUMMARY"].text.strip() if "SUMMARY" in event else ""
    if not isinstance(start, datetime):
        # Exception: servers answer whole days in UTC, so the neighbours of the day slip in.
        if not start <= day < max(end, start + timedelta(days=1)):
            return None
        return {"title": title, "whole_day": True, "start": None, "end": None}
    first, last = midnight(day, zone), midnight(day + timedelta(days=1), zone)
    if start >= last or max(end, start + timedelta(seconds=1)) <= first:
        return None
    return {
        "title": title,
        "whole_day": False,
        "start": start.strftime("%H:%M") if start >= first else None,
        "end": end.strftime("%H:%M") if end < last else None,
    }


def cancelled(event):
    return "STATUS" in event and event["STATUS"].value.upper() == "CANCELLED"


class Day:
    def __init__(self, config, cloud, now):
        self.config = config
        self.cloud = cloud
        self.now = now.astimezone(config.timezone)
        self.missing = []
        self.failed = 0

    def entries(self, calendar, day, *, own=False):
        """
        Args:
            calendar: name in the address of the cloud.
            day: local day.
            own: True for the calendar of one person, whose private entries are wanted.

        Returns:
            The events of that day, whole days first, then by time.

        Raises:
            Away: the cloud does not answer or does not split repeated events.
            Refused: walle may not read the calendar.
        """
        zone = self.config.timezone
        edges = (midnight(day, zone), midnight(day + timedelta(days=1), zone))
        span = [edge.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ") for edge in edges]
        found = []
        for entry in self.cloud.query(calendar, KIND, span):
            for event in ical.components(entry.data, KIND):
                if "RRULE" in event or "DTSTART" not in event:
                    raise Away("The cloud does not split repeated events.")
                if not cancelled(event) and (own or ical.public(event)):
                    found.append(self.line(event, day, calendar))
        found = list(filter(None, found))
        return sorted(found, key=lambda line: (line["start"] or "", line["title"]))

    def line(self, event, day, calendar):
        try:
            return on_day(event, day, self.config.timezone)
        except (ValueError, OverflowError):
            self.missing.append(f"one entry of calendar {calendar}")
            return None

    def attempt(self, name, read, otherwise):
        try:
            return read()
        except DailyError:
            self.missing.append(name)
            self.failed += 1
            return otherwise

    def ahead(self, calendar, *, own=False):
        clock = self.now.strftime("%H:%M")
        lines = self.entries(calendar, self.now.date(), own=own)
        return [line for line in lines if line["whole_day"] or line["end"] is None or line["end"] > clock or (line["start"] or "") >= clock]

    def titles(self, calendar, day):
        return [line["title"] for line in self.entries(calendar, day)]

    def shared(self, shopping):
        """
        Args:
            shopping: the Shopping list, for its length.

        Returns:
            What everybody may hear aloud, as a dict for JSON.

        Raises:
            DailyError: no source answered at all.
        """
        today, tomorrow = self.now.date(), self.now.date() + timedelta(days=1)
        events = []
        for calendar in self.config.shared_calendars:
            events += self.attempt(f"calendar {calendar}", partial(self.ahead, calendar), [])
        result = {
            "date": today.isoformat(),
            "weekday": today.strftime("%A"),
            "time": self.now.strftime("%H:%M"),
            "events": sorted(events, key=lambda line: (line["start"] or "", line["title"])),
            "birthdays": self.attempt("birthdays", lambda: self.titles(self.config.birthday_calendar, today), []),
            "bins_today": self.attempt("bins", lambda: self.titles(self.config.bin_calendar, today), []),
            "bins_tomorrow": self.attempt("bins", lambda: self.titles(self.config.bin_calendar, tomorrow), []),
            "weather": self.attempt("weather", self.weather, None),
        }
        items, copied_at, *_rest = self.attempt("shopping", shopping.refresh, (None, None))
        result |= {"shopping": None if items is None else len(items), "shopping_copy_from": copied_at}
        result["missing"] = list(dict.fromkeys(self.missing))
        if self.failed == len(self.config.shared_calendars) + 5:
            raise DailyError("Neither the cloud nor the weather service answers.")
        return result

    def weather(self):
        answer = weather.fetch(self.config.weather, self.config.timezone, self.now.date())
        return weather.summary(answer, self.now)

    def private(self, nickname):
        """
        Args:
            nickname: name of the person in the config.

        Returns:
            The own entries of that person and the chat they belong to, as a dict for JSON.

        Raises:
            DailyError: the config has no such person or no calendar answered.
        """
        person = self.config.people.get(nickname.casefold())
        if person is None:
            raise DailyError("The config has no person with that nickname.")
        events = []
        for calendar in person.calendars:
            events += self.attempt(f"calendar {calendar}", partial(self.ahead, calendar, own=True), [])
        if person.calendars and self.failed == len(person.calendars):
            raise DailyError("The cloud does not answer.")
        day: date = self.now.date()
        return {"chat": person.chat, "date": day.isoformat(), "events": events, "missing": self.missing}
