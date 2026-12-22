import http.client
import json
import math
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from typing import NamedTuple

from . import Away

TIMEOUT = 8
MAX_BYTES = 1024 * 1024
KM_PER_DEGREE = 111.0
STEP = 0.1
MIN_CELL_KM = 10.0
RAIN_CHANCE = 50
RAIN_MM = 0.2
LATE_HOUR = 22
HOURS = 24
FIELDS = ("temperature_2m", "precipitation_probability", "precipitation", "snowfall", "wind_gusts_10m")


def coarse(latitude, longitude):
    """
    Args:
        latitude: exact or coarse latitude.
        longitude: exact or coarse longitude.

    Returns:
        The middle of a grid cell that is at least ten kilometres wide in both directions.
    """
    row = round(latitude / STEP)
    width = KM_PER_DEGREE * math.cos(math.radians(abs(row * STEP) + STEP))
    step = math.ceil(MIN_CELL_KM / width / STEP) * STEP
    return round(row * STEP, 1), round(round(longitude / step) * step, 1)


def fetch(weather, timezone, day):
    latitude, longitude = coarse(weather.latitude, weather.longitude)
    query = {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": ",".join(FIELDS),
        "timezone": timezone.key,
        "start_date": day.isoformat(),
        "end_date": (day + timedelta(days=1)).isoformat(),
    }
    request = urllib.request.Request(f"{weather.url}?{urllib.parse.urlencode(query)}", headers={"User-Agent": "walle-daily-life"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.loads(response.read(MAX_BYTES))
    except urllib.error.HTTPError as error:
        with error:
            raise Away("The weather service does not answer.") from error
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise Away("The weather service does not answer.") from error


class Hour(NamedTuple):
    end: int
    temperature: float
    chance: float
    rain: float
    snow: float
    gusts: float

    @property
    def wet(self):
        return self.end <= LATE_HOUR and self.chance >= RAIN_CHANCE and self.rain >= RAIN_MM


def hours(answer, day):
    hourly = answer["hourly"]
    columns = [hourly[field] for field in FIELDS]
    for time, *values in zip(hourly["time"], *columns, strict=True):
        moment = datetime.fromisoformat(time)
        end = (moment.date() - day).days * HOURS + moment.hour
        if 0 <= end <= HOURS:
            yield Hour(end, *[0 if value is None else value for value in values])


def rain(wet):
    if not wet:
        return {"umbrella": False, "rain_from": None, "rain_until": None}
    return {"umbrella": True, "rain_from": f"{wet[0] - 1:02}:00", "rain_until": f"{wet[-1]:02}:00"}


def summary(answer, now):
    """
    Args:
        answer: JSON of Open-Meteo for one day.
        now: local time; rain that is over does not count.

    Returns:
        Lowest and highest temperature, the rain hours of the rest of the day, umbrella, snow and gusts.

    Raises:
        Away: the answer has another form than expected.
    """
    try:
        table = list(hours(answer, now.date()))
        temperatures = [hour.temperature for hour in table if now.hour <= hour.end < HOURS]
        # Exception: Open-Meteo gives rain, snow and gusts for the hour before the time stamp, temperatures for the stamp itself.
        rest = [hour for hour in table if hour.end > now.hour]
        return {
            "low": round(min(temperatures)),
            "high": round(max(temperatures)),
            **rain([hour.end for hour in rest if hour.wet]),
            "snow": any(hour.snow > 0 for hour in rest),
            "gusts_kmh": round(max(hour.gusts for hour in rest)),
        }
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise Away("The weather service does not answer properly.") from error
