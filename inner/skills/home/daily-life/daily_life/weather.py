import http.client
import json
import math
import urllib.error
import urllib.parse
import urllib.request

from .errors import Away

TIMEOUT = 8
MAX_BYTES = 1024 * 1024
KM_PER_DEGREE = 111.0
STEP = 0.1
MIN_CELL_KM = 10.0
RAIN_CHANCE = 50
RAIN_MM = 0.2
LATE_HOUR = 22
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
        "end_date": day.isoformat(),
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


def hours(answer):
    hourly = answer["hourly"]
    columns = [hourly["time"], *(hourly[field] for field in FIELDS)]
    for time, *values in zip(*columns, strict=True):
        yield int(time[11:13]), *(0 if value is None else value for value in values)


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
        table = [row for row in hours(answer) if row[0] >= now.hour]
        temperatures = [row[1] for row in table]
        wet = [row[0] for row in table if row[0] < LATE_HOUR and row[2] >= RAIN_CHANCE and row[3] >= RAIN_MM]
        return {
            "low": round(min(temperatures)),
            "high": round(max(temperatures)),
            "umbrella": bool(wet),
            "rain_from": f"{wet[0]:02}:00" if wet else None,
            "rain_until": f"{wet[-1] + 1:02}:00" if wet else None,
            "snow": any(row[4] > 0 for row in table),
            "gusts_kmh": round(max(row[5] for row in table)),
        }
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise Away("The weather service does not answer properly.") from error
