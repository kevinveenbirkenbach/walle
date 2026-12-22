#!/usr/bin/env python3
import argparse
import json
import re
import subprocess
from pathlib import Path


def probe(path: Path) -> dict:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        text=True,
    )
    return json.loads(out)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--date", required=True)
    parser.add_argument("--min-seconds", type=float, required=True)
    parser.add_argument("--max-seconds", type=float, required=True)
    return parser.parse_args()


def validate_files(directory: Path, date: str) -> list[Path]:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise SystemExit("invalid ISO date")
    files = list(directory.glob("*.md")) + list(directory.glob("*.ogg")) + list(directory.glob("*.mp4"))
    if len(files) < 3 or any(file.stat().st_size == 0 for file in files):
        raise SystemExit("missing or empty artifact")
    return files


def validate_media(directory: Path, min_seconds: float, max_seconds: float) -> tuple[float, float]:
    audio = probe(next(directory.glob("*.ogg")))
    video = probe(next(directory.glob("*.mp4")))
    audio_seconds = float(audio["format"]["duration"])
    video_seconds = float(video["format"]["duration"])
    if not min_seconds <= audio_seconds <= max_seconds:
        raise SystemExit(f"audio duration out of range: {audio_seconds}")
    if abs(audio_seconds - video_seconds) > 1:
        raise SystemExit(f"duration mismatch: {audio_seconds} vs {video_seconds}")
    if not any(stream.get("codec_name") == "opus" for stream in audio["streams"]):
        raise SystemExit("audio is not Opus")
    if not any(stream.get("codec_name") == "h264" for stream in video["streams"]):
        raise SystemExit("video is not H.264")
    return audio_seconds, video_seconds


def main() -> None:
    args = parse_args()
    files = validate_files(args.directory, args.date)
    audio_seconds, video_seconds = validate_media(
        args.directory, args.min_seconds, args.max_seconds
    )
    print(json.dumps({
        "date": args.date,
        "audio_seconds": round(audio_seconds, 3),
        "video_seconds": round(video_seconds, 3),
        "files": sorted(file.name for file in files),
    }))


if __name__ == "__main__":
    main()
