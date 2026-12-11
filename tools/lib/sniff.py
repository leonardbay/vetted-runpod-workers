import base64
import binascii
import json
import math
import os
import re
import struct
import sys


def media(raw):
    if raw[:8] == b"\x89PNG\r\n\x1a\n" and raw[12:16] == b"IHDR":
        w, h = struct.unpack(">II", raw[16:24])
        return "png %dx%d" % (w, h)
    if raw[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(raw):
            if raw[i] != 0xFF:
                i += 1
                continue
            marker = raw[i + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3):
                h, w = struct.unpack(">HH", raw[i + 5:i + 9])
                return "jpeg %dx%d" % (w, h)
            i += 2 + struct.unpack(">H", raw[i + 2:i + 4])[0]
        return "jpeg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        chunk = raw[12:16]
        if chunk == b"VP8X":
            w = 1 + int.from_bytes(raw[24:27], "little")
            h = 1 + int.from_bytes(raw[27:30], "little")
            return "webp %dx%d" % (w, h)
        if chunk == b"VP8 ":
            w, h = struct.unpack("<HH", raw[26:30])
            return "webp %dx%d" % (w & 0x3FFF, h & 0x3FFF)
        if chunk == b"VP8L":
            b = int.from_bytes(raw[21:25], "little")
            return "webp %dx%d" % ((b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1)
        return "webp"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WAVE":
        return "wav"
    if raw[:3] == b"ID3" or raw[:2] in (b"\xff\xfb", b"\xff\xf3"):
        return "mp3"
    if raw[4:8] == b"ftyp" and raw[8:12] in (b"avif", b"avis"):
        i = raw.find(b"ispe")
        if i > 0 and len(raw) >= i + 16:
            w, h = struct.unpack(">II", raw[i + 8:i + 16])
            return "avif %dx%d" % (w, h)
        return "avif"
    if raw[4:8] == b"ftyp":
        return "mp4"
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if raw[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    return None


def decode(s):
    m = re.match(r"data:[^;,]+;base64,", s)
    body = s[m.end():] if m else s
    try:
        return base64.b64decode(body[:4096 - 4096 % 4] if len(body) > 4096 else body, validate=False), len(body) * 3 // 4
    except (binascii.Error, ValueError):
        return None, 0


def shape(v, depth=0):
    if isinstance(v, dict):
        if depth > 6:
            return "{…}"
        simple = lambda x: not isinstance(x, (dict, list)) and not (isinstance(x, str) and len(x) > 200)
        items = sorted(list(v.items())[:40], key=lambda kv: not simple(kv[1]))
        return {k: shape(x, depth + 1) for k, x in items}
    if isinstance(v, list):
        if v and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v):
            kind = "float" if any(isinstance(x, float) for x in v) else "int"
            return "<list of %d %s>" % (len(v), kind) if len(v) > 8 else v
        if len(v) > 3:
            return [shape(v[0], depth + 1), "… %d items" % len(v)]
        return [shape(x, depth + 1) for x in v]
    if isinstance(v, str) and len(v) > 200:
        raw, size = decode(v)
        kind = media(raw) if raw else None
        if kind:
            return "<%s, %d KB>" % (kind, size // 1024)
        return v[:200] + "… (%d chars)" % len(v)
    return v


IMAGES = ("png", "jpeg", "webp", "avif", "gif")


def is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def walk(v, path, vectors, files):
    if isinstance(v, dict):
        for k, x in v.items():
            walk(x, "%s.%s" % (path, k), vectors, files)
    elif isinstance(v, list):
        if len(v) >= 8 and all(is_number(x) or x is None for x in v) and any(isinstance(x, float) or x is None for x in v):
            vectors.append((path, v))
        else:
            for i, x in enumerate(v):
                walk(x, "%s[%d]" % (path, i), vectors, files)
    elif isinstance(v, str) and len(v) > 40:
        raw, _ = decode(v)
        kind = media(raw) if raw else None
        if kind:
            files.append((path, kind.split()[0], v))


def extract(job, out):
    vectors, files = [], []
    walk(job.get("output"), "output", vectors, files)
    for path, v in vectors:
        if any(x is None or math.isnan(x) or math.isinf(x) for x in v):
            print("%s: %d numbers with NaN, infinite or null values" % (path, len(v)))
        elif all(x == 0 for x in v):
            print("%s: all %d numbers are 0" % (path, len(v)))
    with open(os.path.join(out, "media.tsv"), "w") as m:
        for n, (path, kind, s) in enumerate(files):
            d = re.match(r"data:[^;,]+;base64,", s)
            name = "m%d.%s" % (n, kind)
            with open(os.path.join(out, name), "wb") as f:
                f.write(base64.b64decode(s[d.end():] if d else s, validate=False))
            m.write("%s\t%s\t%s\n" % (name, kind, path))


def read(out, name):
    try:
        return open(os.path.join(out, name), errors="replace").read()
    except FileNotFoundError:
        return ""


def verdict(out):
    for line in read(out, "media.tsv").splitlines():
        name, kind, path = line.split("\t", 2)
        streams = read(out, name + ".streams").split()
        if read(out, name + ".rc").strip() not in ("", "0") or not streams:
            print("%s: the %s doesn't decode" % (path, kind))
            continue
        if "video" in streams:
            frames, cur = [], {}
            for k, val in re.findall(r"lavfi\.signalstats\.([YUV](?:MIN|MAX))=(\d+)", read(out, name + ".stats")):
                cur[k] = val
                if len(cur) == 6:
                    frames.append(all(cur[c + "MIN"] == cur[c + "MAX"] for c in "YUV"))
                    cur = {}
            sums = {l.rsplit(",", 1)[-1].strip() for l in read(out, name + ".md5").splitlines() if l and not l.startswith("#")}
            if kind in IMAGES and (not frames or frames[0]):
                print("%s: %s %s, every pixel the same" % (path, kind, "of no frame" if not frames else "image"))
            elif kind not in IMAGES and len(sums) < 2:
                print("%s: %s with %d frames, %s" % (path, kind, len(frames), "all the same" if frames else "none decoded"))
        elif "audio" in streams:
            peaks = re.findall(r"Peak_level=(\S+)", read(out, name + ".astats"))
            peak = peaks[-1] if peaks else "-inf"
            if peak in ("-inf", "nan") or float(peak) < -90:
                print("%s: %s audio is silent (peak %s dB)" % (path, kind, peak))


if len(sys.argv) > 2 and sys.argv[1] == "extract":
    extract(json.load(sys.stdin), sys.argv[2])
elif len(sys.argv) > 2 and sys.argv[1] == "verdict":
    verdict(sys.argv[2])
else:
    job = json.load(sys.stdin)
    print(json.dumps(shape(job.get("output")), ensure_ascii=False))
