#!/usr/bin/env python3
"""Build Chatterbox voice-reference samples from raw audio drops.

Input:  audio files (mp3/m4a/wav/opus/...) placed in VOICES_IN
Output: 24 kHz mono WAV references, 15-20 s of dense speech, loudness-normalized,
        written to VOICES_OUT as <basename>.wav

Usage:
  python3 scripts/build_voice_samples.py [input_dir] [output_dir]
Defaults: input  /Volumes/Storage/AI-Models/garage/voices/_incoming
          output /Volumes/Storage/AI-Models/garage/voices/chatterbox
"""

import json
import re
import subprocess
import sys
from pathlib import Path

DEFAULT_IN = "/Volumes/Storage/AI-Models/garage/voices/_incoming"
DEFAULT_OUT = "/Volumes/Storage/AI-Models/garage/voices/chatterbox"
TARGET_S = 18.0
MIN_RUN_S = 8.0
AUDIO_EXTS = {".mp3", ".m4a", ".wav", ".opus", ".ogg", ".flac", ".aac", ".wma"}


def ffmpeg(args: list[str]) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", *args], check=True)


def ffprobe_json(path: str) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout)


def speech_runs(path: str, duration: float) -> list[tuple[float, float]]:
    """Speech intervals via ffmpeg silencedetect (inverse of silence)."""
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", path,
         "-af", "silencedetect=noise=-32dB:d=0.6", "-f", "null", "-"],
        capture_output=True, text=True,
    ).stderr
    silences: list[tuple[float, float]] = []
    start = None
    for line in out.splitlines():
        m = re.search(r"silence_start:\s*([\d.]+)", line)
        if m:
            start = float(m.group(1))
        m = re.search(r"silence_end:\s*([\d.]+)", line)
        if m and start is not None:
            silences.append((start, float(m.group(1))))
            start = None
    if start is not None:
        silences.append((start, duration))
    runs, prev = [], 0.0
    for s, e in silences:
        if s - prev >= MIN_RUN_S:
            runs.append((prev, s))
        prev = e
    if duration - prev >= MIN_RUN_S:
        runs.append((prev, duration))
    return runs or [(0.0, duration)]


def cut_reference(src: Path, dst: Path) -> None:
    info = ffprobe_json(str(src))
    duration = float(info["format"]["duration"])
    runs = speech_runs(str(src), duration)
    # Prefer the run closest to TARGET_S, then the longest
    best = min(runs, key=lambda r: (abs((r[1] - r[0]) - TARGET_S), -(r[1] - r[0])))
    start, end = best
    cut_s = min(end - start, TARGET_S + 2)
    # Center the cut inside the run, skipping the first second (often a breath)
    lead = min(1.0, (end - start - cut_s) / 2)
    ss = start + lead
    ffmpeg(["-y", "-ss", f"{ss:.2f}", "-t", f"{cut_s:.2f}", "-i", str(src),
            "-af", "loudnorm=I=-23:TP=-2.0",
            "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(dst)])
    print(f"  ✅ {dst.name}  ({cut_s:.1f}s from {ss:.1f}s, run {start:.0f}-{end:.0f}s of {duration:.0f}s)")


def main() -> None:
    in_dir = Path(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_IN)
    out_dir = Path(sys.argv[2] if len(sys.argv) > 2 else DEFAULT_OUT)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in in_dir.iterdir() if p.suffix.lower() in AUDIO_EXTS) if in_dir.is_dir() else []
    if not files:
        print(f"No audio files in {in_dir} — drop samples there (any format, even full chapters).")
        return
    for src in files:
        name = re.sub(r"[^\w.-]+", "_", src.stem).strip("_") or "voice"
        dst = out_dir / f"{name}.wav"
        try:
            cut_reference(src, dst)
        except Exception as exc:
            print(f"  ❌ {src.name}: {exc}")


if __name__ == "__main__":
    main()
