import base64
import binascii
import json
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


job = json.load(sys.stdin)
print(json.dumps(shape(job.get("output")), ensure_ascii=False))
