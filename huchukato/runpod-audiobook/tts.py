"""Long-form TTS pipeline: sentence chunking -> Qwen3-TTS synthesis -> concat -> mp3.

One job = one segment (1-3 minutes of audio). The caller (ForgeHub books panel)
splits the book into segments; this module only cares about prosody-quality
chunking inside a segment and consistent voice across chunks.

Voice sources (priority order):
  - design_instruct: VoiceDesign model renders a reference clip from a natural-
    language description, then it is cloned like any other reference
  - clone_url: arbitrary reference audio URL (ref_text optional, ICL if given)
  - voice: preset name -> voices/chatterbox/<name>.wav (+ optional <name>.txt
    transcript) on the huchukato/garage HF repo
"""

import base64
import io
import os
import re
import subprocess
import tempfile

import numpy as np
import soundfile as sf
import torch

from voices import resolve_voice

CLONE_MODEL_ID = os.environ.get("QWEN_CLONE_MODEL", "Qwen/Qwen3-TTS-12Hz-1.7B-Base")
DESIGN_MODEL_ID = os.environ.get("QWEN_DESIGN_MODEL", "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign")
MODEL_REVISIONS = {
    "Qwen/Qwen3-TTS-12Hz-1.7B-Base": "fd4b254389122332181a7c3db7f27e918eec64e3",
    "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign": "5ecdb67327fd37bb2e042aab12ff7391903235d3",
}

_MODELS: dict = {}
_PROMPTS: dict = {}

LANGUAGES = {
    "it": "Italian", "en": "English", "es": "Spanish", "fr": "French",
    "de": "German", "pt": "Portuguese", "ru": "Russian", "ja": "Japanese",
    "zh": "Chinese", "ko": "Korean", "auto": "Auto",
}

# Narration line the VoiceDesign model speaks to render a reference clip —
# the exact transcript is known, so the clone can use full ICL mode.
_DESIGN_SAMPLE = {
    "Italian": "Era una notte buia e tempestosa. Il vento ululava tra gli alberi e la pioggia batteva forte contro i vetri della finestra, mentre il fiume scorreva lento sotto il ponte di pietra.",
    "English": "It was a dark and stormy night. The wind howled through the trees and the rain beat hard against the window pane, while the river ran slow under the stone bridge.",
}

# Bare digits are language-neutral tokens: the model guesses their phonemes
# (often with a foreign accent), so spell them out before synthesis.
# num2words covers 7 of our languages; ja/zh/ko keep digits as-is.
_NUM2WORDS_LANGS = {"it", "en", "es", "fr", "de", "pt", "ru"}
_NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")

_SENTENCE_RE = re.compile(r"(?<=[.!?…])\s+(?=[A-ZÀ-Ý0-9«\"'])")
_MAX_CHUNK_CHARS = 1200
_CHUNK_SILENCE_S = 0.08


def get_model(model_id: str):
    if model_id not in _MODELS:
        from qwen_tts import Qwen3TTSModel

        _MODELS[model_id] = Qwen3TTSModel.from_pretrained(
            model_id,
            revision=MODEL_REVISIONS.get(model_id),
            device_map="cuda:0",
            dtype=torch.bfloat16,
            attn_implementation="sdpa",
        )
    return _MODELS[model_id]


def _normalize_numbers(text: str, lang_code: str) -> str:
    if lang_code not in _NUM2WORDS_LANGS:
        return text
    from num2words import num2words

    decimal = "," if lang_code != "en" else "."
    thousands = "." if decimal == "," else ","

    def repl(m: re.Match) -> str:
        tok = m.group(0)
        try:
            return num2words(int(tok), lang=lang_code)
        except ValueError:
            pass
        if thousands in tok:
            return tok  # ambiguous grouping ("1.000" it / "1,000" en): leave as-is
        try:
            return num2words(float(tok.replace(decimal, ".")), lang=lang_code)
        except ValueError:
            return tok

    return _NUM_RE.sub(repl, text)


def chunk_text(text: str, max_chars: int = _MAX_CHUNK_CHARS) -> list[str]:
    """Split into sentence-boundary chunks under max_chars (prosody quality)."""
    sentences = _SENTENCE_RE.split(text.strip())
    chunks: list[str] = []
    cur = ""
    for s in sentences:
        s = s.strip()
        if not s:
            continue
        if len(cur) + len(s) + 1 <= max_chars or not cur:
            cur = f"{cur} {s}".strip()
        else:
            chunks.append(cur)
            cur = s
        # A single overlong sentence (no punctuation) gets hard-split.
        while len(cur) > max_chars * 1.5:
            cut = cur.rfind(" ", 0, max_chars)
            cut = cut if cut > max_chars // 2 else max_chars
            chunks.append(cur[:cut].strip())
            cur = cur[cut:].strip()
    if cur:
        chunks.append(cur)
    return chunks


def _concat_wavs(wavs: list[np.ndarray], sr: int) -> np.ndarray:
    silence = np.zeros(int(sr * _CHUNK_SILENCE_S), dtype=np.float32)
    out: list[np.ndarray] = []
    for i, w in enumerate(wavs):
        if i:
            out.append(silence)
        out.append(np.asarray(w, dtype=np.float32).reshape(-1))
    return np.concatenate(out)


def _ffmpeg(args: list[str]) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", *args], check=True)


def _wav_b64(wav: np.ndarray, sr: int) -> str:
    buf = io.BytesIO()
    sf.write(buf, wav, sr, format="WAV")
    return base64.b64encode(buf.getvalue()).decode()


def _clone_prompt(ref_audio, ref_text: str | None):
    key = ("clone", ref_audio if isinstance(ref_audio, str) else id(ref_audio), ref_text or "")
    if key not in _PROMPTS:
        _PROMPTS[key] = get_model(CLONE_MODEL_ID).create_voice_clone_prompt(
            ref_audio=ref_audio,
            ref_text=ref_text or None,
            x_vector_only_mode=not ref_text,
        )
    return _PROMPTS[key]


def _design_prompt(instruct: str, language: str):
    key = ("design", instruct, language)
    if key not in _PROMPTS:
        sample = _DESIGN_SAMPLE.get(language, _DESIGN_SAMPLE["English"])
        wavs, sr = get_model(DESIGN_MODEL_ID).generate_voice_design(
            text=sample, language=language, instruct=instruct
        )
        wav = np.asarray(wavs[0], dtype=np.float32)
        prompt = get_model(CLONE_MODEL_ID).create_voice_clone_prompt(
            ref_audio=(wav, sr), ref_text=sample, x_vector_only_mode=False
        )
        _PROMPTS[key] = (prompt, _wav_b64(wav, sr))
    return _PROMPTS[key]


def synthesize(
    text: str,
    voice: str | None = None,
    clone_url: str | None = None,
    design_instruct: str | None = None,
    ref_text: str | None = None,
    language: str = "it",
    speed: float = 1.0,
) -> dict:
    """Generate one segment. Returns {"audio_b64", "duration_s", "chunks"[, "ref_b64"]}."""
    lang_name = LANGUAGES.get(language) or language
    chunks = chunk_text(_normalize_numbers(text, language))
    if not chunks:
        raise ValueError("empty text")

    ref_b64 = None
    if design_instruct:
        prompt, ref_b64 = _design_prompt(design_instruct.strip(), lang_name)
    else:
        ref_audio, sidecar_text = resolve_voice(voice, clone_url)
        prompt = _clone_prompt(ref_audio, ref_text or sidecar_text)

    model = get_model(CLONE_MODEL_ID)
    wavs: list[np.ndarray] = []
    sr = 24000
    for chunk in chunks:
        out, sr = model.generate_voice_clone(
            text=chunk, language=lang_name, voice_clone_prompt=prompt
        )
        wavs.append(out[0])

    with tempfile.TemporaryDirectory() as tmp:
        raw_wav = os.path.join(tmp, "raw.wav")
        full = _concat_wavs(wavs, sr)
        sf.write(raw_wav, full, sr)

        out_mp3 = os.path.join(tmp, "out.mp3")
        filters = ["loudnorm=I=-19:TP=-1.5"]
        speed = min(max(float(speed or 1.0), 0.5), 2.0)
        if abs(speed - 1.0) > 0.01:
            filters.append(f"atempo={speed}")
        _ffmpeg(["-y", "-i", raw_wav, "-af", ",".join(filters),
                 "-codec:a", "libmp3lame", "-b:a", "64k", "-ac", "1", out_mp3])

        with open(out_mp3, "rb") as f:
            audio_b64 = base64.b64encode(f.read()).decode()

    result = {"audio_b64": audio_b64, "duration_s": round(len(full) / sr, 2), "chunks": len(chunks)}
    if ref_b64:
        result["ref_b64"] = ref_b64
    return result
