import os
import re
import tomllib
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo

from . import DailyError

MAX_LATITUDE = 85
MAX_LONGITUDE = 180
CHOICES = {"yes": True, "no": False}
CHAT = re.compile(r"[a-z]+:\S+")
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
VARIABLES = ("WALLE_CLOUD_URL", "WALLE_CLOUD_USER", "WALLE_CLOUD_APP_PASSWORD")


@dataclass(frozen=True)
class Account:
    url: str
    user: str
    password: str = field(repr=False)


@dataclass(frozen=True)
class Weather:
    url: str
    latitude: float
    longitude: float


@dataclass(frozen=True)
class Person:
    chat: str
    calendars: tuple


@dataclass(frozen=True)
class Config:
    state_dir: Path
    timezone: ZoneInfo
    dav_path: str
    task_list: str
    shared_calendars: tuple
    birthday_calendar: str
    bin_calendar: str
    weather: Weather
    tell: tuple
    household: str
    titles_for_model: bool
    people: dict = field(repr=False)


class Section:
    def __init__(self, path, values, prefix=""):
        self.path = path
        self.values = values
        self.prefix = prefix

    def take(self, key, kind, label):
        """
        Args:
            key: name of the setting.
            kind: type or types the value must have.
            label: the kind in plain words, for the error.

        Returns:
            The value.

        Raises:
            DailyError: the setting is missing, of another kind or still a placeholder.
        """
        name = self.prefix + key
        if key not in self.values:
            raise DailyError(f"The setting {name} is missing in {self.path}.")
        value = self.values[key]
        if any(isinstance(part, str) and part.startswith("<set:") for part in (value if isinstance(value, list) else [value])):
            raise DailyError(f"The setting {name} in {self.path} still holds its placeholder.")
        if not isinstance(value, kind) or isinstance(value, bool):
            raise DailyError(f"The setting {name} in {self.path} must be {label}.")
        return value

    def text(self, key):
        value = self.take(key, str, "a text")
        if not value:
            raise DailyError(f"The setting {self.prefix}{key} in {self.path} is empty.")
        return value

    def texts(self, key):
        values = self.take(key, list, "a list of texts")
        if not all(isinstance(value, str) and value for value in values):
            raise DailyError(f"The setting {self.prefix}{key} in {self.path} must be a list of texts.")
        return tuple(values)

    def choice(self, key):
        value = self.text(key)
        if value not in CHOICES:
            raise DailyError(f"The setting {self.prefix}{key} in {self.path} must be yes or no.")
        return CHOICES[value]

    def section(self, key):
        return Section(self.path, self.take(key, dict, "a section"), f"{self.prefix}{key}.")


def read_people(section):
    people = {}
    for nickname in section.values:
        person = section.section(nickname)
        people[nickname.casefold()] = Person(person.text("chat"), person.texts("calendars"))
    return people


def check_address(name, url):
    """
    Args:
        name: setting or variable that holds the address.
        url: the address.

    Raises:
        DailyError: the address is not encrypted, not plain or holds a login.
    """
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in LOCAL_HOSTS):
        raise DailyError(f"The address in {name} must start with https://.")
    if not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise DailyError(f"The address in {name} must be a plain address without a login.")


def read_weather(section):
    latitude = section.take("latitude", (int, float), "a number")
    longitude = section.take("longitude", (int, float), "a number")
    if abs(latitude) > MAX_LATITUDE or abs(longitude) > MAX_LONGITUDE:
        raise DailyError(f"The place under weather in {section.path} is not on the map.")
    url = section.text("url")
    check_address("weather.url", url)
    return Weather(url, float(latitude), float(longitude))


def read_timezone(section):
    name = section.text("timezone")
    try:
        return ZoneInfo(name)
    except (ValueError, OSError, LookupError) as error:
        raise DailyError(f"The setting timezone in {section.path} names no known time zone.") from error


def load(path):
    """
    Args:
        path: the TOML file with the settings.

    Returns:
        The checked Config.

    Raises:
        DailyError: the file or a setting is missing or wrong; the message names it.
    """
    try:
        with open(path, "rb") as source:
            section = Section(path, tomllib.load(source))
    except OSError as error:
        raise DailyError(f"The config {path} cannot be read: {error.strerror}.") from error
    except ValueError as error:
        raise DailyError(f"The config {path} is no valid TOML: {error}.") from error
    config = Config(
        state_dir=Path(section.text("state_dir")),
        timezone=read_timezone(section),
        dav_path=section.text("dav_path"),
        task_list=section.text("task_list"),
        shared_calendars=section.texts("shared_calendars"),
        birthday_calendar=section.text("birthday_calendar"),
        bin_calendar=section.text("bin_calendar"),
        weather=read_weather(section.section("weather")),
        tell=section.texts("tell"),
        household=section.text("household"),
        titles_for_model=section.choice("titles_for_model"),
        people=read_people(section.section("people")),
    )
    refuse_mixed_calendars(config, path)
    refuse_odd_chats(config, path)
    return config


def refuse_mixed_calendars(config, path):
    aloud = {*config.shared_calendars, config.birthday_calendar, config.bin_calendar}
    for person in config.people.values():
        if aloud & set(person.calendars):
            raise DailyError(f"A calendar in {path} is listed as shared and as private; decide for one.")


def refuse_odd_chats(config, path):
    """
    Args:
        config: the settings.
        path: their file.

    Raises:
        DailyError: nothing would be sent, or an own chat is no chat of its own.
    """
    chats = [config.household, *(person.chat for person in config.people.values())]
    if not config.tell:
        raise DailyError(f"The setting tell in {path} is empty.")
    if not all(map(CHAT.fullmatch, chats)):
        raise DailyError(f"The chats in {path} must be written as platform:id.")
    if len(set(chats)) < len(chats):
        raise DailyError(f"Two people in {path} share a chat, or one has the chat of the household.")


def account(environ=None):
    """
    Args:
        environ: mapping to read from, the environment when left out.

    Returns:
        The Account of walle on the cloud.

    Raises:
        DailyError: a variable is missing or the address is not safe.
    """
    environ = os.environ if environ is None else environ
    for name in VARIABLES:
        if not environ.get(name):
            raise DailyError(f"The variable {name} is not set.")
    url, user, password = (environ[name] for name in VARIABLES)
    check_address("WALLE_CLOUD_URL", url)
    return Account(url.rstrip("/"), user, password)
