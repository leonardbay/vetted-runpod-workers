"""Task presets for the Qwen3-VL API worker.

These are short official-style instructions, not LoRA caption templates and
not JoyCaption formal prompts. A custom prompt or OpenAI `messages` always
wins over a preset.
"""

from __future__ import annotations

# Official Qwen3-VL README OCR example.
OCR_PROMPT = "Read all the text in the image."

DOCUMENT_PROMPT = (
    "Extract the full content of this document. "
    "Preserve headings, lists, tables, and key fields. Transcribe all readable text."
)

SCREENSHOT_PROMPT = (
    "Describe this screenshot. Identify the application or website, "
    "the main UI elements, and transcribe any important on-screen text."
)

TASKS = ("ocr", "document", "vqa", "screenshot", "custom")

TASK_PROMPTS = {
    "ocr": OCR_PROMPT,
    "document": DOCUMENT_PROMPT,
    "screenshot": SCREENSHOT_PROMPT,
}


def assemble_prompt(
    task: str,
    custom_prompt: str | None = None,
    question: str | None = None,
) -> tuple[str, list[str]]:
    """Return (prompt_text, warnings) for the helper / batch path.

    OpenAI `messages` bypass this and are sent as-is (after media is resolved).
    """
    warnings: list[str] = []
    task = (task or "ocr").strip().lower()
    if task not in TASKS:
        raise ValueError(f"task: expected one of {TASKS}, got {task!r}")

    prompt = (custom_prompt or "").strip()
    question = (question or "").strip()

    if task == "vqa":
        if not question and not prompt:
            raise ValueError("question or prompt is required for task=vqa")
        if question and prompt and prompt != question:
            warnings.append("both question and prompt were set; the question is used for vqa")
        return (question or prompt), warnings

    if prompt:
        return prompt, warnings

    if task == "custom":
        raise ValueError("prompt is required for task=custom")

    if question:
        # A question with a non-vqa task: prefer the question, keep the preset as a hint.
        warnings.append(f"question was set with task={task}; the question is sent as the user text")
        return question, warnings

    return TASK_PROMPTS[task], warnings
