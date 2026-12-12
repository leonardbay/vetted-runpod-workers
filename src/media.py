"""Inspect a produced MP4 without requiring a GPU."""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any


def probe_mp4(path: str) -> dict[str, Any]:
    info: dict[str, Any] = {
        "path": path,
        "exists": os.path.isfile(path),
        "size_bytes": os.path.getsize(path) if os.path.isfile(path) else 0,
        "fps": None,
        "duration_seconds": None,
        "frames": None,
        "width": None,
        "height": None,
    }
    if not info["exists"] or info["size_bytes"] <= 0:
        return info
    if _probe_with_av(path, info):
        return info
    _probe_with_ffprobe(path, info)
    return info


def _probe_with_av(path: str, info: dict[str, Any]) -> bool:
    try:
        import av
    except Exception:
        return False
    try:
        with av.open(path) as container:
            stream = next((s for s in container.streams if s.type == "video"), None)
            if stream is None:
                return True
            info["width"] = int(stream.width or 0) or None
            info["height"] = int(stream.height or 0) or None
            if stream.average_rate:
                info["fps"] = float(stream.average_rate)
            if stream.duration and stream.time_base:
                info["duration_seconds"] = float(stream.duration * stream.time_base)
            elif container.duration:
                info["duration_seconds"] = float(container.duration) / av.time_base
            frames = stream.frames or 0
            if not frames:
                # Count packets as a fallback for short clips.
                frames = sum(1 for _ in container.decode(stream))
            info["frames"] = int(frames) if frames else None
        return True
    except Exception:
        return False


def _probe_with_ffprobe(path: str, info: dict[str, Any]) -> bool:
    bin_path = shutil.which("ffprobe")
    if not bin_path:
        return False
    try:
        cmd = [
            bin_path, "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,nb_frames,avg_frame_rate,duration",
            "-of", "default=noprint_wrappers=1", path,
        ]
        out = subprocess.check_output(cmd, text=True, timeout=30)
    except Exception:
        return False
    fields: dict[str, str] = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            fields[k.strip()] = v.strip()
    if fields.get("width", "N/A") not in {"N/A", ""}:
        info["width"] = int(float(fields["width"]))
    if fields.get("height", "N/A") not in {"N/A", ""}:
        info["height"] = int(float(fields["height"]))
    if fields.get("duration", "N/A") not in {"N/A", ""}:
        info["duration_seconds"] = float(fields["duration"])
    if fields.get("nb_frames", "N/A") not in {"N/A", ""}:
        info["frames"] = int(fields["nb_frames"])
    rate = fields.get("avg_frame_rate") or ""
    if "/" in rate:
        a, b = rate.split("/", 1)
        if float(b):
            info["fps"] = float(a) / float(b)
    return True
