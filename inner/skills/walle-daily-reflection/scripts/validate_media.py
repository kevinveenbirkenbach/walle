#!/usr/bin/env python3
"""Deterministic media and archive gate for a Walle nightly run."""
import argparse, json, re, subprocess, sys
from pathlib import Path

def probe(path: Path) -> dict:
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)], text=True)
    return json.loads(out)

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("directory", type=Path); ap.add_argument("--date", required=True); ap.add_argument("--min-seconds", type=float, required=True); ap.add_argument("--max-seconds", type=float, required=True)
    a=ap.parse_args(); d=a.directory
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.date): raise SystemExit("invalid ISO date")
    files=list(d.glob("*.md"))+list(d.glob("*.ogg"))+list(d.glob("*.mp4"))
    if len(files)<3 or any(f.stat().st_size==0 for f in files): raise SystemExit("missing or empty artifact")
    audio=next(d.glob("*.ogg")); video=next(d.glob("*.mp4")); af=probe(audio); vf=probe(video)
    ad=float(af["format"]["duration"]); vd=float(vf["format"]["duration"])
    if not (a.min_seconds <= ad <= a.max_seconds): raise SystemExit(f"audio duration out of range: {ad}")
    if abs(ad-vd)>1: raise SystemExit(f"duration mismatch:{ad} vs {vd}")
    if not any(s.get("codec_name")=="opus" for s in af["streams"]): raise SystemExit("audio is not Opus")
    if not any(s.get("codec_name")=="h264" for s in vf["streams"]): raise SystemExit("video is not H.264")
    print(json.dumps({"date":a.date,"audio_seconds":round(ad,3),"video_seconds":round(vd,3),"files":sorted(f.name for f in files)}))
if __name__ == "__main__": main()
