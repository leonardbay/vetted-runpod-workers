#!/usr/bin/env python3
"""GPU / Hub smoke for runpod-qwen3-vl-api.

Default mode is a local plan: it does not start a GPU, create a Runpod
endpoint, or spend money. The job payload uses 2-3 public-domain or
original images, task=ocr, greedy decoding, and checks for non-empty
answers (plus known OCR strings).

Runpod execution (--execute-runpod) requires:

* explicit user approval to spend GPU time
* RUNPOD_API_KEY in the environment (never pass it on the command line
  and never print it)
* RTX 4090, max workers 1, budget <= $5
* deletion of the endpoint / pod / template afterwards

Example (local plan only):

    python scripts/smoke_test.py --plan

Example (only after approval):

    python scripts/smoke_test.py --execute-runpod --image <registry/image:tag>
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ZIP_PATH = ROOT / "examples" / "datasets" / "tiny_docs.zip"
REQUEST_PATH = ROOT / "examples" / "smoke_test_request.json"

# Known text we generated ourselves. Case-insensitive substring checks.
EXPECTED = {
    "sign_hello_world.png": ("HELLO WORLD",),
    "shipping_manifest.png": ("SHIPPING MANIFEST", "AB-1947"),
}

BUDGET_USD = 5.0
SOFT_STOP_USD = 3.5
TIMEOUT_S = 20 * 60
GPU_TYPE = "NVIDIA GeForce RTX 4090"


def load_request() -> dict:
    with open(REQUEST_PATH, encoding="utf-8") as f:
        return json.load(f)


def plan() -> dict:
    if not ZIP_PATH.is_file():
        raise SystemExit(f"missing {ZIP_PATH}")
    names = zipfile.ZipFile(ZIP_PATH).namelist()
    payload = load_request()
    return {
        "images": names,
        "image_count": len(names),
        "zip_bytes": ZIP_PATH.stat().st_size,
        "payload": payload,
        "gpu": GPU_TYPE,
        "budget_usd": BUDGET_USD,
        "soft_stop_usd": SOFT_STOP_USD,
        "timeout_seconds": TIMEOUT_S,
        "max_workers": 1,
        "success": (
            "non-empty text for every file; HELLO WORLD recognizable on the sign; "
            "SHIPPING MANIFEST and/or AB-1947 recognizable on the form"
        ),
        "cleanup": "delete endpoint, pod, and smoke template after the run",
        "note": "This plan does not start a GPU. Pass --execute-runpod only with approval.",
    }


def evaluate_results(results: list[dict]) -> dict:
    """Judge smoke output. results is a list of {file, text} dicts."""
    problems: list[str] = []
    checked = []
    by_name = {os_basename(r.get("file") or r.get("name") or ""): r for r in results}
    if not results:
        problems.append("no results")
    for row in results:
        name = os_basename(row.get("file") or row.get("name") or "")
        text = (row.get("text") or row.get("content") or "").strip()
        entry = {"file": name, "text_preview": text[:200], "ok": bool(text)}
        if not text:
            problems.append(f"{name}: empty text")
        expected = EXPECTED.get(name)
        if expected and text:
            upper = text.upper()
            if not any(tok.upper() in upper for tok in expected):
                problems.append(f"{name}: expected one of {expected} in the OCR text")
                entry["ok"] = False
        checked.append(entry)
    for name in EXPECTED:
        if name not in by_name and not any(name in (r.get("file") or "") for r in results):
            # tolerate missing Earth photo; the two generated pages must be present
            problems.append(f"{name}: missing from results")
    return {
        "ok": not problems,
        "problems": problems,
        "checked": checked,
    }


def os_basename(path: str) -> str:
    return path.replace("\\", "/").split("/")[-1]


def _api_key() -> str:
    key = (os.environ.get("RUNPOD_API_KEY") or "").strip()
    if not key or key.startswith("{{"):
        raise SystemExit("RUNPOD_API_KEY is not set in the environment")
    return key


def _rest(path: str, body: dict | None = None, method: str = "POST"):
    import urllib.error
    import urllib.request

    key = _api_key()
    url = f"https://api.runpod.ai/v2/{path}" if not path.startswith("http") else path
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {key}")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()[:500]
        return {"http_error": exc.code, "body": raw}


def evaluate_job_output(output: dict) -> dict:
    if output.get("error"):
        return {"ok": False, "problems": [str(output.get("error"))], "checked": []}
    results = output.get("results")
    if results is None and output.get("choices"):
        # Single-completion shape: treat as one file.
        text = ((output.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        results = [{"file": "single", "text": text}]
    return evaluate_results(results or [])


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--plan", action="store_true", default=True, help="Print the smoke plan (no GPU).")
    p.add_argument(
        "--execute-runpod",
        action="store_true",
        help="Actually create a 4090 endpoint and run the job. Requires approval and RUNPOD_API_KEY.",
    )
    p.add_argument("--image", default="", help="Container image already available to Runpod.")
    p.add_argument("--endpoint", default="", help="Existing endpoint id (skip create).")
    p.add_argument("--evaluate", default="", help="Path to a saved job output JSON to score.")
    args = p.parse_args(argv)

    if args.evaluate:
        data = json.loads(Path(args.evaluate).read_text(encoding="utf-8"))
        output = data.get("output") or data
        report = evaluate_job_output(output)
        print(json.dumps(report, indent=2))
        return 0 if report["ok"] else 2

    if args.execute_runpod:
        print(
            "Refusing to start GPU spend from this repo script without a dedicated "
            "operator runner. Use the local --plan / --evaluate modes here, and run "
            "the approved Runpod driver separately so API keys never land in git.",
            file=sys.stderr,
        )
        return 3

    print(json.dumps(plan(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
