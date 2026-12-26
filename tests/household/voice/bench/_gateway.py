from __future__ import annotations

import io
import json
import sys
import threading
import wave
from pathlib import Path
from typing import Any

from scripts.household.voice.services import LANGUAGES
from scripts.household.voice.wake.spotter import samples
from tests.household.voice._service import StandIn
from tests.household.voice.bench._waves import speak

ANSWERS = {"de": "Heute gibt es Linsensuppe mit Brot.", "en": "Tonight there is lentil soup with bread."}


class Gateway(StandIn):
    def __init__(self, whisper: Path, english: Path) -> None:
        """Args:
            whisper: folder of a whisper model for sherpa-onnx.
            english: piper voice that stands in for tts-1.
        """
        import sherpa_onnx

        super().__init__()
        name = next(whisper.glob("*-tokens.txt")).name.removesuffix("-tokens.txt")
        self.english = english
        self.turn = threading.Lock()
        self.model: Any = sherpa_onnx.OfflineRecognizer.from_whisper(
            encoder=str(whisper / f"{name}-encoder.int8.onnx"),
            decoder=str(whisper / f"{name}-decoder.int8.onnx"),
            tokens=str(whisper / f"{name}-tokens.txt"),
            language="",
            task="transcribe",
            num_threads=4,
        )

    def _transcribe(self, body: bytes) -> bytes:
        with wave.open(io.BytesIO(body[body.index(b"RIFF") :])) as file:
            sound = file.readframes(file.getnframes())
        with self.turn:
            stream = self.model.create_stream()
            stream.accept_waveform(16000, samples(sound))
            self.model.decode_stream(stream)
        result = stream.result
        self.language = result.lang
        language = LANGUAGES[result.lang] if result.lang in LANGUAGES else result.lang
        return json.dumps({"text": result.text.strip(), "language": language}).encode()

    def reply(self, path: str) -> bytes:
        """Args:
            path: path of the request.

        Returns:
            What the gateway or his API would answer.
        """
        body = self.seen[-1][1]
        if path == "/v1/audio/transcriptions":
            return self._transcribe(body)
        if path == "/v1/audio/speech":
            return speak(self.english, "0", json.loads(body)["input"])
        if path == "/v1/responses":
            self.answer = ANSWERS["en" if "English" in json.loads(body)["instructions"] else "de"]
        answer: bytes = super().reply(path)
        return answer


def main(argv: list[str]) -> int:
    """Args:
        argv: folder of a whisper model and an English piper voice.

    Returns:
        2 when an argument is missing; else it serves until it is stopped.
    """
    if len(argv) != 2:
        sys.stderr.write("usage: python3 -m tests.household.voice.bench._gateway <whisper folder> <piper voice>\n")
        return 2
    print(Gateway(Path(argv[0]), Path(argv[1])).url, flush=True)
    threading.Event().wait()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
