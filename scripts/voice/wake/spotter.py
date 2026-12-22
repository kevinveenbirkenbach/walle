from __future__ import annotations

from pathlib import Path
from typing import Any

from scripts.voice.sound.microphone import RATE

ENCODER = "encoder-epoch-13-avg-2-chunk-16-left-64.int8.onnx"
DECODER = "decoder-epoch-13-avg-2-chunk-16-left-64.onnx"
JOINER = "joiner-epoch-13-avg-2-chunk-16-left-64.int8.onnx"
PATHS = 32
TRAILING_BLANKS = 0
WINDOW = 512


class ModelError(Exception):
    pass


def _need(path: Path) -> str:
    if not path.is_file():
        raise ModelError(f"the model file {path} is missing; run make voice-install again")
    return str(path)


def samples(frame: bytes) -> Any:
    """Args:
        frame: sound as 16 bit samples.

    Returns:
        The same sound as numbers between -1 and 1, the form the models want.
    """
    import numpy

    return numpy.frombuffer(frame, "<i2").astype(numpy.float32) / 32768


class Spotter:
    def __init__(self, model_dir: Path, keywords: Path) -> None:
        """Args:
            model_dir: folder of the keyword model.
            keywords: the phrases as sounds, each with its boost, its threshold and the name it answers with.

        Raises:
            ModelError: a file is missing.
        """
        import sherpa_onnx

        self.model = sherpa_onnx.KeywordSpotter(
            tokens=_need(model_dir / "tokens.txt"),
            encoder=_need(model_dir / ENCODER),
            decoder=_need(model_dir / DECODER),
            joiner=_need(model_dir / JOINER),
            keywords_file=_need(keywords),
            max_active_paths=PATHS,
            num_trailing_blanks=TRAILING_BLANKS,
            num_threads=1,
        )
        self.stream = self.model.create_stream()

    def forget(self) -> None:
        self.stream = self.model.create_stream()

    def feed(self, frame: bytes) -> str:
        """Args:
            frame: the next piece of sound.

        Returns:
            wake or mute when that phrase just ended, else an empty text.
        """
        self.stream.accept_waveform(RATE, samples(frame))
        heard = ""
        while self.model.is_ready(self.stream):
            self.model.decode_stream(self.stream)
            result = self.model.get_result(self.stream)
            if result:
                heard = str(result)
                self.model.reset_stream(self.stream)
        return heard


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
