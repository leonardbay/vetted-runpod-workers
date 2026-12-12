# rachfop/worker-mochi: vetted

Status: broken: it stops at start

RunPod Hub listing Mochi Video Generator (`cmah8funx000008la0ig50f8g`), release 0.05 = [446c9b6](https://github.com/rachfop/worker-mochi/commit/446c9b62542038fa1a8f32072229f4fccff1aac1) of 2025-05-29T17:50:22Z, brought in with `git subtree add --squash`. Vetted 2026-12-12.

## Why it doesn't work as released
- `src/handler.py` calls `execution.PromptQueue(server)` at import (line 19) but never imports ComfyUI's `execution`
  module (pyflakes: "undefined name 'execution'"), so the worker stops with a NameError before it takes a job.
- Its only output is a link from UploadThing: each video is uploaded with `UPLOADTHING_API_KEY`, which the listing
  doesn't ask for, and without it every job ends in an error.
