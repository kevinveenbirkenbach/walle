from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from scripts.household.voice.sound.microphone import RATE, WIDTH

ENCODER = "encoder-epoch-13-avg-2-chunk-16-left-64.int8.onnx"
DECODER = "decoder-epoch-13-avg-2-chunk-16-left-64.onnx"
JOINER = "joiner-epoch-13-avg-2-chunk-16-left-64.int8.onnx"
PATHS = 32
TRAILING_BLANKS = 0
WINDOW = 512
MUTES = "@mute"
CHUNK_SECONDS, CHUNK_TOKENS, TOKEN_SECONDS = 0.32, 8, 0.04


class ModelError(Exception):
    pass


def _need(path: Path) -> str:
    if not path.is_file():
        raise ModelError(f"the model file {path} is missing; run make deploy-voice again")
    return str(path)


def samples(frame: bytes) -> Any:
    """Args:
        frame: sound as 16 bit samples.

    Returns:
        The same sound as numbers between -1 and 1, the form the models want.
    """
    import numpy

    return numpy.frombuffer(frame, "<i2").astype(numpy.float32) / 32768


def _engine(model_dir: Path, keywords: Path) -> Any:
    import sherpa_onnx

    return sherpa_onnx.KeywordSpotter(
        tokens=_need(model_dir / "tokens.txt"),
        encoder=_need(model_dir / ENCODER),
        decoder=_need(model_dir / DECODER),
        joiner=_need(model_dir / JOINER),
        keywords_file=_need(keywords),
        max_active_paths=PATHS,
        num_trailing_blanks=TRAILING_BLANKS,
        num_threads=1,
    )


def _mutes(keywords: Path) -> str:
    lines = [line for line in keywords.read_text(encoding="utf-8").splitlines() if line.split()[-1:] == [MUTES]]
    if not lines:
        raise ModelError(f"{keywords} names no phrase with {MUTES}")
    return "".join(f"{line}\n" for line in lines)


class Spotter:
    def __init__(self, model_dir: Path, keywords: Path) -> None:
        """Args:
            model_dir: folder of the keyword model.
            keywords: the phrases as sounds, each with its boost, its threshold and the name it answers with.

        Raises:
            ModelError: a file is missing, or no phrase mutes him.
        """
        self.every = _engine(model_dir, keywords)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt") as file:
            file.write(_mutes(keywords))
            file.flush()
            self.mutes = _engine(model_dir, Path(file.name))
        self.behind = 0.0
        self.forget()

    def forget(self) -> None:
        self._start(self.every)

    def follow(self, sound: bytes) -> str:
        """Args:
            sound: the wake phrase and what came after it.

        Returns:
            mute when his name and mute are already in it, else an empty text; until forget, feed answers only with mute too.
        """
        self._start(self.mutes)
        return self.feed(sound)

    def _start(self, model: Any) -> None:
        self.model = model
        self.stream = model.create_stream()
        self.given = 0
        self.chunks = 0

    def feed(self, frame: bytes) -> str:
        """Args:
            frame: the next piece of sound.

        Returns:
            wake or mute when that phrase just ended, else an empty text; behind then holds how many seconds ago it began.
        """
        self.stream.accept_waveform(RATE, samples(frame))
        self.given += len(frame) // WIDTH
        heard = ""
        while self.model.is_ready(self.stream):
            self.model.decode_stream(self.stream)
            self.chunks += 1
            result = self.model.keyword_spotter.get_result(self.stream)
            if result.keyword:
                heard = str(result.keyword).strip()
                self.behind = self._began(list(result.timestamps))
                self.model.reset_stream(self.stream)
        return heard

    def _began(self, times: list[float]) -> float:
        last = (self.chunks - 1) * CHUNK_SECONDS + round(times[-1] / TOKEN_SECONDS) % CHUNK_TOKENS * TOKEN_SECONDS
        return self.given / RATE - last + times[-1] - times[0]


class Ear:
    def __init__(self, model: Path) -> None:
        """Args:
            model: the file of the model that tells speech from noise.

        Raises:
            ModelError: the file is missing.
        """
        import sherpa_onnx

        config = sherpa_onnx.VadModelConfig()
        config.silero_vad.model = _need(model)
        config.silero_vad.min_silence_duration = 0.1
        config.silero_vad.min_speech_duration = 0.1
        config.sample_rate = RATE
        self.model = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=5)
        self.rest = b""

    def speech(self, frame: bytes) -> bool:
        """Args:
            frame: the next piece of sound.

        Returns:
            True while somebody speaks.
        """
        self.rest += frame
        size = WINDOW * 2
        while len(self.rest) >= size:
            self.model.accept_waveform(samples(self.rest[:size]))
            self.rest = self.rest[size:]
        while not self.model.empty():
            self.model.pop()
        return bool(self.model.is_speech_detected())
