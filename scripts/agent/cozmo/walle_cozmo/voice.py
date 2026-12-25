from __future__ import annotations

import io
import json
import urllib.error
import urllib.request
import wave

import numpy as np

from .answers import Refused
from .settings import Settings

RATE = 22050
FRAME_SAMPLES = 744
MAX_TEXT = 300
MAX_SECONDS = 40
MAX_BYTES = 16 * 1024 * 1024
TIMEOUT = 60
TAPS = 63
CHIRP = ((520.0, 780.0, 0.12), (780.0, 640.0, 0.08), (660.0, 1180.0, 0.2))
LOUDNESS = 9000.0


def fetch(settings: Settings, key: str, text: str) -> bytes:
    """Args:
        settings: where the speech gateway is.
        key: the key of the gateway.
        text: what to say.

    Returns:
        The WAV file the gateway made.

    Raises:
        Refused: the gateway did not answer with sound.
    """
    body = {
        "model": settings.speech_model,
        "voice": settings.speech_voice,
        "input": text,
        "response_format": "wav",
    }
    request = urllib.request.Request(
        settings.speech_url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with _opener().open(request, timeout=TIMEOUT) as reply:
            sound = reply.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as error:
        raise Refused(f"The speech gateway answered with status {error.code}.") from None
    except (OSError, ValueError):
        raise Refused("The speech gateway does not answer.") from None
    if len(sound) > MAX_BYTES:
        raise Refused("The speech gateway sent more sound than Cozmo can play.")
    return sound


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_: object) -> None:
        return None


def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def to_robot(sound: bytes) -> bytes:
    """Args:
        sound: a WAV file with 16 bit samples.

    Returns:
        The same sound as a WAV file with one channel at 22050 Hz.

    Raises:
        Refused: the sound is no such WAV file, is empty or is too long.
    """
    try:
        with wave.open(io.BytesIO(sound)) as reader:
            channels, width, rate = reader.getnchannels(), reader.getsampwidth(), reader.getframerate()
            raw = reader.readframes(MAX_BYTES)
    except (wave.Error, EOFError, ValueError):
        raise Refused("The speech gateway sent no WAV sound.") from None
    if width != 2 or rate <= 0 or channels <= 0:
        raise Refused("The speech gateway sent a WAV sound that is not 16 bit.")
    whole = len(raw) - len(raw) % (2 * channels)
    samples = np.frombuffer(raw[:whole], dtype="<i2").reshape(-1, channels).mean(axis=1)
    if not samples.size:
        raise Refused("The speech gateway sent an empty sound.")
    if samples.size > MAX_SECONDS * rate:
        raise Refused(f"The message is longer than {MAX_SECONDS} seconds.")
    return _wav(_resample(samples, rate))


def chirp() -> bytes:
    """Returns:
        Three short rising notes, computed here, as a WAV file.
    """
    notes = [_glide(*note) for note in CHIRP]
    return _wav(np.concatenate(notes))


def _glide(first: float, last: float, seconds: float) -> np.ndarray:
    pitch = np.linspace(first, last, round(RATE * seconds))
    return LOUDNESS * np.sin(2 * np.pi * np.cumsum(pitch) / RATE) * np.hanning(pitch.size)


def _resample(samples: np.ndarray, rate: int) -> np.ndarray:
    if rate == RATE:
        return samples
    if rate > RATE:
        offsets = np.arange(TAPS) - TAPS // 2
        share = 0.9 * RATE / rate
        taps = share * np.sinc(share * offsets) * np.hamming(TAPS)
        samples = np.convolve(samples, taps / taps.sum(), mode="same")
    count = max(1, round(samples.size * RATE / rate))
    return np.interp(np.arange(count) * rate / RATE, np.arange(samples.size), samples)


def _wav(samples: np.ndarray) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(RATE)
        writer.writeframes(np.clip(np.rint(samples), -32768, 32767).astype("<i2").tobytes())
    return out.getvalue()
