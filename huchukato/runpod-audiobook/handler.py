"""RunPod serverless handler — audiobook segment TTS (Qwen3-TTS).

Job input:
  {
    "text":            "...",            # one segment (1-3 min of audio), required
    "voice":           "narratore",      # preset name (voices/chatterbox/<name>.wav on HF)
    "clone_url":       "https://...",    # arbitrary reference audio, overrides voice
    "ref_text":        "...",            # transcript of the reference (ICL mode, better clone)
    "design_instruct": "deep male narrator, slow, warm",  # VoiceDesign, overrides voice/clone_url
    "language":        "it",             # it|en|es|fr|de|pt|ru|ja|zh|ko (or full name)
    "speed":           1.0               # 0.5-2.0 playback speed
  }

Output: {"audio_b64": "...", "duration_s": 123.4, "chunks": 3, "ref_b64": "..."?}
"""

import runpod

from tts import synthesize

MAX_TEXT_CHARS = 8000


def handler(job):
    job_input = job.get("input") or {}
    text = str(job_input.get("text") or "").strip()
    if not text:
        return {"error": "empty text"}
    if len(text) > MAX_TEXT_CHARS:
        return {"error": f"text too long ({len(text)} chars, max {MAX_TEXT_CHARS}) — split into segments"}

    try:
        return synthesize(
            text,
            voice=job_input.get("voice"),
            clone_url=job_input.get("clone_url"),
            design_instruct=job_input.get("design_instruct"),
            ref_text=job_input.get("ref_text"),
            language=job_input.get("language") or "it",
            speed=job_input.get("speed") or 1.0,
        )
    except Exception as exc:  # surface a clean error to the client
        return {"error": f"{type(exc).__name__}: {exc}"}


runpod.serverless.start({"handler": handler})
