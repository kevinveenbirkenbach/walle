from __future__ import annotations

import http.client
import io
import ipaddress
import json
import re
import secrets
import socket
import threading
import urllib.error
import urllib.request
import wave
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from scripts.household.voice.config import Agent, Speech
from scripts.household.voice.sound.microphone import RATE, WIDTH

LANGUAGES = {
    "ar": "arabic",
    "de": "german",
    "en": "english",
    "es": "spanish",
    "fr": "french",
    "it": "italian",
    "nl": "dutch",
    "pl": "polish",
    "pt": "portuguese",
    "ru": "russian",
    "tr": "turkish",
    "uk": "ukrainian",
}
ANSWER_BYTES = 50_000_000
JSON_TYPE = "application/json"
FALLBACKS = "/models?include_metadata=true&fallback_type=general"
ORDER_SECONDS = 20.0
REPLY_BYTES = 4096
MOST_REASON = 200
MOST_THINGS = 5
THINGS_SECONDS = 600.0


class ServiceError(Exception):
    pass


class Unsure(ServiceError):
    pass


@dataclass(frozen=True)
class Heard:
    text: str
    language: str


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_: Any) -> None:
        return None


def in_box(url: str, containers: tuple[str, ...]) -> bool:
    """Args:
        url: address of a service.
        containers: names of the containers of this box that may hear.

    Returns:
        True when it names this machine or one of the containers.
    """
    try:
        host = urlsplit(url).hostname
        return bool(host) and (host in (*containers, "localhost") or ipaddress.ip_address(str(host)).is_loopback)
    except ValueError:
        return False


class Client:
    def __init__(self, url: str, header_file: str, seconds: float) -> None:
        """Args:
            url: address up to and including /v1.
            header_file: file with one Authorization header line, as curl reads it.
            seconds: longest wait for an answer.

        Raises:
            ServiceError: the header file is missing or holds no Authorization header.
        """
        self.url = url.rstrip("/")
        self.seconds = seconds
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stay())
        try:
            name, colon, value = Path(header_file).read_text(encoding="utf-8").strip().partition(":")
        except OSError as error:
            raise ServiceError(f"{header_file} cannot be read: {error.strerror}") from error
        if not colon or name.lower() != "authorization" or not value.strip():
            raise ServiceError(f"{header_file} must hold one line that starts with Authorization:")
        self.headers = {"Authorization": value.strip()}

    def call(self, path: str, body: bytes | None, kind: str) -> bytes:
        """Args:
            path: path after /v1.
            body: what to send, or None to only read.
            kind: content type of the body.

        Returns:
            The answer.

        Raises:
            ServiceError: no answer, or not a good one.
        """
        headers = self.headers if body is None else {**self.headers, "Content-Type": kind}
        request = urllib.request.Request(self.url + path, data=body, headers=headers)
        try:
            with self.opener.open(request, timeout=self.seconds) as answer:
                return bytes(answer.read(ANSWER_BYTES))
        except urllib.error.HTTPError as error:
            raise ServiceError(f"{self.url}{path} answers HTTP {error.code}") from error
        except (OSError, http.client.HTTPException) as error:
            raise ServiceError(f"{self.url}{path} gives no answer: {type(error).__name__}") from error

    def json(self, path: str, data: Any) -> Any:
        """Args:
            path: path after /v1.
            data: what to send as JSON, or None to only read.

        Returns:
            The decoded answer.

        Raises:
            ServiceError: no answer, or no JSON.
        """
        body = None if data is None else json.dumps(data).encode()
        try:
            return json.loads(self.call(path, body, JSON_TYPE))
        except ValueError as error:
            raise ServiceError(f"{self.url}{path} answers no JSON") from error


def _form(fields: dict[str, str], sound: bytes) -> tuple[bytes, str]:
    mark = secrets.token_hex(16)
    parts = [f'--{mark}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode() for name, value in fields.items()]
    head = f'--{mark}\r\nContent-Disposition: form-data; name="file"; filename="question.wav"\r\nContent-Type: audio/wav\r\n\r\n'
    return b"".join(parts) + head.encode() + sound + f"\r\n--{mark}--\r\n".encode(), f"multipart/form-data; boundary={mark}"


def to_wave(sound: bytes) -> bytes:
    """Args:
        sound: samples of the microphone.

    Returns:
        The same sound as a WAV file, in memory.
    """
    file = io.BytesIO()
    with wave.open(file, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(WIDTH)
        out.setframerate(RATE)
        out.writeframes(sound)
    return file.getvalue()


class Gateway:
    def __init__(self, speech: Speech) -> None:
        """Args:
            speech: the table [speech] of the config.

        Raises:
            ServiceError: the header file is missing.
        """
        self.speech = speech
        self.client = Client(speech.url, speech.header_file, speech.timeout_seconds)

    def _ways(self, model: str) -> tuple[list[str], list[Any]]:
        try:
            routes = [str(row["litellm_params"]["api_base"]) for row in self.client.json("/model/info", None)["data"] if row["model_name"] == model]
            others = [row["metadata"]["fallbacks"] for row in self.client.json(FALLBACKS, None)["data"] if row["id"] == model]
        except (KeyError, TypeError) as error:
            raise ServiceError(f"the gateway hides where {model} leads, and speech.cloud is false") from error
        if not routes or not others:
            raise ServiceError(f"the gateway has no speech model {model}; deploy the core role svc-ai-speech")
        return routes, others

    def stays_here(self, model: str) -> None:
        """Args:
            model: name the gateway knows the speech model by.

        Raises:
            ServiceError: the gateway would hand the sound or the answer to a service outside, and speech.cloud is false.
        """
        if self.speech.cloud:
            return
        if not in_box(self.speech.url, ()):
            raise ServiceError("speech.url is not on this machine, and speech.cloud is false")
        routes, others = self._ways(model)
        if any(others) or not all(in_box(route, self.speech.containers) for route in routes):
            raise ServiceError(f"the gateway may send {model} to a service that is not in speech.containers, and speech.cloud is false")

    def hear(self, sound: bytes, allowed: Callable[[], None]) -> Heard:
        """Args:
            sound: samples of the question.
            allowed: called right before the sound goes out; it raises an error of its own when nobody may have it any more.

        Returns:
            The words and the code of their language, empty when the service names none.

        Raises:
            ServiceError: the speech service does not answer or may not be used.
        """
        self.stays_here(self.speech.hear_model)
        body, kind = _form({"model": self.speech.hear_model, "response_format": "verbose_json"}, to_wave(sound))
        allowed()
        try:
            data = json.loads(self.client.call("/audio/transcriptions", body, kind))
            name = str(data["language"]).lower()
            return Heard(str(data["text"]), name if name in LANGUAGES else {full: code for code, full in LANGUAGES.items()}.get(name, ""))
        except (ValueError, KeyError, TypeError) as error:
            raise ServiceError(f"{self.speech.hear_model} answers no text with its language") from error

    def speak(self, text: str, voice: str) -> tuple[int, bytes]:
        """Args:
            text: what to say.
            voice: name of the voice the service should use.

        Returns:
            Samples per second, and mono samples of 16 bits.

        Raises:
            ServiceError: the speech service does not answer, may not be used or sends another format.
        """
        self.stays_here(self.speech.speak_model)
        wanted = {"model": self.speech.speak_model, "input": text, "voice": voice, "response_format": "wav"}
        answer = self.client.call("/audio/speech", json.dumps(wanted).encode(), JSON_TYPE)
        try:
            with wave.open(io.BytesIO(answer)) as file:
                if file.getnchannels() != 1 or file.getsampwidth() != WIDTH:
                    raise ServiceError(f"{self.speech.speak_model} answers sound that is not mono with 16 bits")
                return file.getframerate(), file.readframes(file.getnframes())
        except (wave.Error, EOFError) as error:
            raise ServiceError(f"{self.speech.speak_model} answers no WAV file") from error


NO_ANSWER = re.compile(r"\s*(?:None|\(empty\)|\W*(?:SILENT|NO[ _]REPLY)\b.*|⚠.*|No reply:.*)?\s*", re.DOTALL)


class Brain:
    def __init__(self, agent: Agent) -> None:
        """Args:
            agent: the table [agent] of the config.

        Raises:
            ServiceError: the header file is missing.
        """
        self.agent = agent
        self.client = Client(agent.url, agent.header_file, agent.timeout_seconds)

    def may_only(self) -> None:
        """Raises:
            ServiceError: he does not answer, or he may use a tool that agent.tools does not name.
        """
        try:
            found = {str(tool) for row in self.client.json("/toolsets", None)["data"] if row["enabled"] for tool in row["tools"]}
        except (KeyError, TypeError) as error:
            raise ServiceError(f"{self.agent.url} hides which tools he may use, so no spoken question goes there") from error
        more = sorted(found - set(self.agent.tools))
        if more:
            raise ServiceError(f"{self.agent.url} may use {', '.join(more)}, which agent.tools does not name, so no spoken question goes there")

    def ask(self, text: str, instructions: str, wanted: Callable[[], None]) -> str:
        """Args:
            text: the question; he knows nothing of the questions before it.
            instructions: how to answer in the room.
            wanted: called right before the question goes out; it raises an error of its own when nobody wants the answer any more.

        Returns:
            His answer.

        Raises:
            ServiceError: he does not answer, or he may do more than the room may ask for.
        """
        self.may_only()
        plain = text.replace("@", " at ")
        wanted()
        data = self.client.json("/responses", {"model": "hermes-agent", "input": plain, "store": False, "instructions": instructions})
        try:
            if data["status"] != "completed":
                raise ServiceError("walle could not finish his answer")
            messages = [item for item in data["output"] if item["type"] == "message"]
            answer = "\n".join(part["text"] for item in messages for part in item["content"] if "text" in part).strip()
        except (KeyError, TypeError) as error:
            raise ServiceError("walle answers without a message") from error
        if NO_ANSWER.fullmatch(answer):
            raise ServiceError("walle answers without words")
        return answer


class Household:
    def __init__(self, path: str, clock: Callable[[], float]) -> None:
        """Args:
            path: the socket of the program for daily life; it takes one order per connection.
            clock: answers seconds that never jump back.
        """
        self.path = path
        self.clock = clock
        self.noted: deque[float] = deque(maxlen=MOST_THINGS)
        self.lock = threading.Lock()

    def welcome(self) -> None:
        """Raises:
            ServiceError: nobody said that guest mode is on.
        """
        self._order({"order": "guests"})

    def note(self, thing: str) -> None:
        """Args:
            thing: what shall go on the shopping list, as plain text.

        Raises:
            Unsure: the order went out, but nobody said that it is done; it may still be.
            ServiceError: no order went out, because nobody takes it or there were too many things in a short time.
        """
        with self.lock:
            if len(self.noted) == MOST_THINGS and self.clock() - self.noted[0] < THINGS_SECONDS:
                raise ServiceError(f"{MOST_THINGS} things for the shopping list in {THINGS_SECONDS / 60:.0f} minutes, so he takes no more by voice for now")
            self.noted.append(self.clock())
        self._order({"order": "shopping", "thing": thing})

    def _order(self, order: dict[str, str]) -> None:
        end = self.clock() + ORDER_SECONDS
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as line:
            line.settimeout(ORDER_SECONDS)
            try:
                line.connect(self.path)
            except OSError as error:
                raise ServiceError(f"{self.path} takes no order: {type(error).__name__}") from error
            try:
                data = json.loads(self._answer(line, json.dumps(order, ensure_ascii=False).encode() + b"\n", end))
                done, why = data["done"], str(data["why"]) if "why" in data else ""
            except (OSError, ValueError, KeyError, TypeError) as error:
                raise Unsure(f"{self.path} leaves open whether the order is done: {type(error).__name__}") from error
        if done is not True:
            words = why.replace(order["thing"], "...") if "thing" in order else why
            raise Unsure(f"{self.path} did not do the order: {''.join(filter(str.isprintable, words[:MOST_REASON]))}")

    def _answer(self, line: socket.socket, order: bytes, end: float) -> bytes:
        line.sendall(order)
        line.shutdown(socket.SHUT_WR)
        answer = b""
        while b"\n" not in answer and len(answer) < REPLY_BYTES:
            line.settimeout(max(0.0, end - self.clock()))
            piece = line.recv(REPLY_BYTES)
            if not piece:
                break
            answer += piece
        return answer
