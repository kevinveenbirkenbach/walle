from __future__ import annotations

from dataclasses import asdict, dataclass

HOME = "go-home"


@dataclass(frozen=True)
class Action:
    name: str
    order: str
    argument: str
    icon: str
    button: str
    en: str
    de: str


ACTIONS = (
    Action("happy", "face", "happy", "😊", "A", "Happy face", "Fröhliches Gesicht"),
    Action("sound", "sound", "", "🎵", "X", "Make a sound", "Ton machen"),
    Action("home", HOME, "", "🏠", "Y", "Go home", "Nach Hause fahren"),
    Action("sad", "face", "sad", "😢", "Up", "Sad face", "Trauriges Gesicht"),
    Action("surprised", "face", "surprised", "😮", "Right", "Surprised face", "Überraschtes Gesicht"),
    Action("tired", "face", "sleepy", "😴", "Down", "Tired face", "Müdes Gesicht"),
    Action("love", "face", "love", "😍", "Left", "Face in love", "Verliebtes Gesicht"),
)
BY_NAME = {action.name: action for action in ACTIONS}


def listed() -> list[dict[str, str]]:
    return [asdict(action) for action in ACTIONS]
