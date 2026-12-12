# vetted-runpod-workers

RunPod Hub serverless workers, vetted for lanGPU: each one brought in from the exact commit RunPod's Hub lists for it,
pinned, fixed where it doesn't work, built, and run on local GPUs through lanGPU and then on RunPod through lanGPU
before it is called vetted.

## What "vetted" means here

A worker folder is vetted when all of this holds and its `VETTED.md` says so:

- **Exact upstream.** The folder is the listed release, brought in with `git subtree add --squash` at the full commit
  RunPod's Hub lists (resolved by lanGPU's `GET /library/hub/commit?listing=<id>`). `UPSTREAM` records repository,
  listing, tag, commit, the commit's time and the day it came in. A newer release is one `git subtree pull`, so our
  changes stay mergeable.
- **Every reference pinned.**
  - Base images by digest (`FROM image:tag@sha256:…`), the tag kept for reading.
  - apt reads `snapshot.ubuntu.com` (Ubuntu) or `snapshot.debian.org` (Debian) at one moment, so
    `apt-get install`/`upgrade` resolve the same on every build. Other system package managers (apk, dnf, …) are
    not pinned, and `VETTED.md` says so.
  - Every Python package the build installs, transitive ones included, is in `requirements.lock` with sha256 hashes and
    installed with `pip install --require-hashes --no-deps` before the worker's own install lines. Those lines stay as
    upstream wrote them; `PIP_CONSTRAINT`/`UV_CONSTRAINT` hold them to the locked versions, and the built image is
    checked against the lock afterwards. Packages the base image brings are pinned by its digest.
  - PyTorch at a deliberate version and CUDA build, recorded with the reason (Blackwell GPUs, sm_120, need a CUDA 12.8+
    build).
  - Model downloads at a fixed revision wherever the worker's code allows one.
  - One Python in the image.
- **CUDA as a floor.** `.runpod/hub.json` and `.runpod/tests.json` carry `minCudaVersion` (the highest of the image's
  `NVIDIA_REQUIRE_CUDA` and PyTorch's CUDA build) instead of an `allowedCudaVersions` list: RunPod matches a list
  exactly, and an old list matches no host today.
- **Reproducible build time.** Builds set `SOURCE_DATE_EPOCH` to the upstream commit's time (`committed=` in
  `UPSTREAM`) and rewrite every layer timestamp to it, so the image date and file times don't change between rebuilds.
  Byte-identical images also need every step to leave nothing time-dependent behind: in a no-cache rebuild of the
  infinity worker, 11 of its 14 layers came out identical; the three made by `apt-get` and `pip` differed only in
  caches those tools wrote during the build (ldconfig's `aux-cache`, pip's HTTP cache under `/root/.cache/pip`), so
  clearing those in the same steps is what is left to do. BuildKit also hashes file modes, so a checkout made with
  another umask (644 against 664 files) builds other layers.
- **It runs.** The worker's own `.runpod/tests.json` inputs complete on a local GPU through lanGPU
  (`policy.cloud: never`), and only then on RunPod through lanGPU (Make available, then `policy.cloud: force`).

## How lanGPU uses it

lanGPU's Hub Gets build a listing from its own repository and tag unless an admin sets a source for the listing:
a repository, a folder in it and a commit (`PUT /library/hub/sources` with
`{"listing": "<id>", "url": "<this repository's GitHub URL>", "folder": "<owner>/<repo>", "commit": "<40 hex>"}`).
The Get then reads `.runpod/hub.json`, `.runpod/tests.json` and the Dockerfile in that folder and builds with the folder
as its context, as `tools/vet` does. Folder names are the upstream `<owner>/<repo>` in lower case (lanGPU's folder
rule), which keeps two listings of the same repository name apart.

## Configuration

The tools take everything about your lanGPU from the environment and write none of it into the repository:

| Variable | Needed | What |
|---|---|---|
| `LANGPU_URL` | yes | lanGPU's API, e.g. `http://<coordinator>:8100` |
| `LANGPU_ADMIN_KEY` | yes | an admin key of that lanGPU (read from the environment only, never printed) |
| `LANGPU_REGISTRY_USER` | yes | the key's name, the user for lanGPU's registry |
| `REGISTRY_PUSH` | yes | lanGPU's registry as this machine reaches it for pushes, e.g. `<coordinator>:5000` |
| `REGISTRY_PULL` | no | the same registry as lanGPU's workers reach it (default: `REGISTRY_PUSH`) |
| `VET_KEEP` | no | folders whose endpoint, twin and images stay after vetting, space-separated |
| `VET_RUNS` | no | where run records go: logs, job outputs, ids, costs (default `$VET_STATE/runs`) |
| `VET_STATE` | no | builder settings, the registry login and the RunPod cap marker (default `~/.local/state/vetted-runpod-workers`) |
| `VET_BUILD_CPUS`, `VET_CPUS` | no | CPUs for the BuildKit builder (8) and for helper containers (4) |
| `VET_BUILD_CACHE_GB`, `VET_MAX_BUILD_GB` | no | BuildKit cache kept (300), largest container disk still built (400) |
| `VET_RUN_DEADLINE_MIN`, `VET_PREPARE_DEADLINE_MIN` | no | how long jobs (120) and Make available (300) may take |
| `VET_APT_SNAPSHOT` | no | the moment (`YYYYMMDDTHHMMSSZ`) apt reads the Ubuntu or Debian snapshot archive at, for workers not pinned yet (default: the build time of `--freeze-from`, else now). People vetting at once should share one: the archives answer slowly for a file nobody fetched at that moment yet |

Run records hold this install's endpoint ids, job ids and RunPod costs; they stay outside the repository.

## Adding a worker

```sh
tools/vet <listing-id>
```

`tools/vet` takes the listing ids lanGPU lists (`GET /library/hub/listings`) and:

1. resolves the listed commit through lanGPU and `git subtree add --squash`es it into `<owner>/<repo>/`, writing
   `UPSTREAM`;
2. pins the base images by digest and apt by snapshot;
3. builds the release once as it stands (a probe), or takes `--freeze-from <image>`, reads the Python packages
   installed in it, and writes `requirements.lock.in` (with the release build's PyTorch and CUDA package versions as
   `# release build:` lines) and `requirements.lock` (`tools/lock`);
4. adds the locked install to the Dockerfile, builds with a CPU-capped BuildKit and `SOURCE_DATE_EPOCH`, pushes
   `vetted/<owner>/<repo>:<upstream short commit>` to lanGPU's registry and checks the image: installed versions
   against the lock; torch, torchvision, torchaudio and every `nvidia-*` and `cuda-*` package against the release
   build, where a changed version fails the build with both versions named unless a `deliberate: <package>` line in
   VETTED.md's Changes and why names it (globs like `nvidia-*` work); the number of Pythons; PyTorch's CUDA build;
   the CUDA floor, flagged when it rises above the lowest CUDA version the release allows; model downloads without a
   revision;
5. creates the lanGPU endpoint `vetted-<owner>-<repo>` (pool, disk and env from hub.json and tests.json, the CUDA
   floor, workers 0 to 1, idle 5 s, as long to start as the longest `tests.json` timeout and at least 600 s) and sends
   every `tests.json` input with `policy.cloud: never`; when five of its workers exit within 2 minutes of starting
   (a crash loop), the jobs are cancelled and the worker is marked broken with the end of the last one's log;
6. when all of them completed: Make available on RunPod (`POST /v2/serverless/<id>/runpod/prepare`) and the same inputs
   one at a time with `policy.cloud: force` (`--no-runpod` skips this), so only the first carries the reserve for
   RunPod's first start of the image. When lanGPU refuses for its RunPod daily or monthly cap,
   the worker is marked "local OK, RunPod pending: cap" and every later `tools/vet` skips RunPod until
   `$VET_STATE/runpod-capped` is removed; `--runpod-pending <why>` skips it the same way for another reason (e.g.
   Docker Hub down, or a worker that downloads its model at start) and marks the worker "local OK, RunPod pending:
   <why>". One RunPod step runs at a time across all worktrees, taking a shared lock in queue order (RunPod counts
   every twin against the account's workers, and lanGPU holds each first start's reserve against the cap);
7. writes `VETTED.md` (versions, checks, and the runs by GPU type and pool; URLs, registry addresses and cost figures
   in quoted errors and logs replaced, and PC names, `pc-…` ids and 14-character worker ids replaced anywhere in it
   and in the commit message) and the worker's row below, the run record to `VET_RUNS`, and commits;
8. deletes the endpoint with its RunPod twin, the registry tag and the local image, unless the folder is in
   `VET_KEEP`; when the RunPod step is pending or Make available failed, the registry tag stays, so the RunPod step
   can be done later. Earlier builds of the same listing left dangling in the image store go too (their build time
   is the upstream commit's, which identifies them).

When a step needs a hand (a build that fails, a model revision to pin, a PyTorch that can't run on Blackwell), fix the
folder, write what and why under "Changes and why" in its `VETTED.md` (tools/vet keeps that section), and run
`tools/vet <listing-id>` again: it continues from what is there. Workers that need more GPU than the local GPUs have
are built and pinned, their registry tag stays, and they are marked "not runnable locally" with their RunPod step
pending, for one pass at the end. Workers whose container disk is over `VET_MAX_BUILD_GB` are not built.

tools/vet doesn't start while `$VET_STATE/pause` exists, and marks each run with `$VET_STATE/active/<pid>` until it
ends, so maintenance can wait for running vets.

A worker that still doesn't work as released after that isn't included: its folder is removed and a line in
`not-included.tsv` (repository, listing, release, the commit of our last attempt, the reason) puts it in "Workers not
included" above: `tools/vet <listing-id> --not-included "<reason>"` does this when the run ends broken, and
`tools/not-included <folder> "<reason>"` does it for a folder whose last attempt is committed. To evaluate it again,
run `tools/vet <listing-id>`; a run that doesn't end broken removes its line.

Other tools:

- `tools/lock <folder>`: regenerates `requirements.lock` from `requirements.lock.in` in a throwaway container: pins
  with a local version (`+cu128`) are hashed from the PyTorch index, the rest from PyPI; a pin without a hash fails.
  Source archives are built for their metadata with setuptools below 81, the last with `pkg_resources`, which older
  `setup.py` files import.
- `tools/bump <folder> <name>==<version> …`: changes pins in `requirements.lock.in` (e.g. a deliberate PyTorch) and relocks.
- `tools/update-from-upstream <folder> <tag>`: `git subtree pull --squash`es a newer release; then `tools/vet` again.
- `tools/status`: rebuilds the status table and the list of workers without a licence from every `VETTED.md` and
  `UPSTREAM`.
- `tools/not-included <folder> <reason>`: removes a worker that doesn't work as released and lists it in
  `not-included.tsv` with the reason and the commit of our last attempt.

Nothing runs on the host but git, docker and curl: Python, uv and jq run in throwaway containers with pinned images.
Several people or agents can vet at once, each in its own `git worktree` and branch; they share the BuildKit builder
and its CPU cap. Merging branches conflicts only in the generated lists below: take either side and run `tools/status`.

## Known patterns

**A later install moves a package that an earlier step pinned.** For example, a1111's gradio wants websockets below 12
and its later `pip install runpod` moves it on; longcat's `requirements.txt` pins psutil 6.0.0 and its later runpod
install wants 7.2.2. The lock records the final state, so under its constraints the earlier step can't resolve
(`ResolutionImpossible`). Fix it in the folder and say so in `VETTED.md`. Either run the earlier step without the
lock's constraints (`env -u PIP_CONSTRAINT pip install …`), which lets the later step put the locked version back as
the release always did, or pin the drifting package to the version that was current when the release came out (e.g.
flux2's transformers 5.16.1), when the drift breaks the worker. `tools/vet` doesn't do this by itself: it could hide a
real conflict.

The same drift can pass without an error when the moved package belongs to the base image. In huchukato's ComfyUI
workers a later `cuda-python` moves `cuda-bindings` past the base torch's exact pin, so under the lock an earlier
install replaced torch 2.10.0+cu130 with 2.15.0. The lock check doesn't see it, since base packages aren't in the
lock; `tools/vet`'s PyTorch/CUDA check (step 4 under "Adding a worker") catches it.

## Licence

Our own additions are under the MIT licence in [LICENSE](LICENSE): the tools, the `UPSTREAM` and `VETTED.md` files,
the pins, the lock files and our patches. Each worker folder keeps its upstream's licence: its licence files
(`LICENSE`, `LICENCE`, `COPYING`, `NOTICE`) stay exactly as brought in, and `UPSTREAM` names the licence (`license=`,
the SPDX id GitHub reports for the listed commit, else read from the licence file, or `none`). In Apache-2.0 folders,
every file we changed says so at its top and points to the folder's `VETTED.md`; files that can't hold a comment, such
as JSON, are listed there. Each `VETTED.md` lists the files changed from upstream and the files we added.

## Workers without a licence

These workers have no licence file upstream. They were added because they are publicly available to us as GitHub
users and RunPod customers, and we are prepared to swiftly remove any of them upon request: open an issue on this
repository.

<!-- nolicense:begin -->
- [abhishek02git/qwen-image-edit-runpod](https://github.com/abhishek02git/qwen-image-edit-runpod) (`abhishek02git/qwen-image-edit-runpod`)
- [adalouslife/anonimlifeforlife](https://github.com/adalouslife/anonimlifeforlife) (`adalouslife/anonimlifeforlife`)
- [ashwinsreedhar28/worker-decide](https://github.com/ashwinsreedhar28/worker-decide) (`ashwinsreedhar28/worker-decide`)
- [ChStark/glm-ocr-runpod](https://github.com/ChStark/glm-ocr-runpod) (`chstark/glm-ocr-runpod`)
- [Clication/runpod-serverless-apisr-upscaler](https://github.com/Clication/runpod-serverless-apisr-upscaler) (`clication/runpod-serverless-apisr-upscaler`)
- [ELABS-AI/sana-runpod-worker](https://github.com/ELABS-AI/sana-runpod-worker) (`elabs-ai/sana-runpod-worker`)
- [Eximius-Labs/ember](https://github.com/Eximius-Labs/ember) (`eximius-labs/ember`)
- [Eximius-Labs/tremor-g1](https://github.com/Eximius-Labs/tremor-g1) (`eximius-labs/tremor-g1`)
- [Eximius-Labs/tremor](https://github.com/Eximius-Labs/tremor) (`eximius-labs/tremor`)
- [guilecc/redbus-runpod-worker-ollama](https://github.com/guilecc/redbus-runpod-worker-ollama) (`guilecc/redbus-runpod-worker-ollama`)
- [hamonj555/porco-di-d](https://github.com/hamonj555/porco-di-d) (`hamonj555/porco-di-d`)
- [hexadi/bonsai2-runpod-serverless](https://github.com/hexadi/bonsai2-runpod-serverless) (`hexadi/bonsai2-runpod-serverless`)
- [huchukato/runpod-audiobook](https://github.com/huchukato/runpod-audiobook) (`huchukato/runpod-audiobook`)
- [huchukato/runpod-ltx-25](https://github.com/huchukato/runpod-ltx-25) (`huchukato/runpod-ltx-25`)
- [huchukato/runpod-minimax-h3](https://github.com/huchukato/runpod-minimax-h3) (`huchukato/runpod-minimax-h3`)
- [huchukato/runpod-qwen21](https://github.com/huchukato/runpod-qwen21) (`huchukato/runpod-qwen21`)
- [jaseemuddinn/capten-apex-worker](https://github.com/jaseemuddinn/capten-apex-worker) (`jaseemuddinn/capten-apex-worker`)
- [KAJdev/waifu2x-runpod](https://github.com/KAJdev/waifu2x-runpod) (`kajdev/waifu2x-runpod`)
- [Larsperceus/runpod-worker-ollama](https://github.com/Larsperceus/runpod-worker-ollama) (`larsperceus/runpod-worker-ollama`)
- [LarveyOfficial/waifu2x-runpod](https://github.com/LarveyOfficial/waifu2x-runpod) (`larveyofficial/waifu2x-runpod`)
- [Luke100000/runpod-worker-ollama](https://github.com/Luke100000/runpod-worker-ollama) (`luke100000/runpod-worker-ollama`)
- [lukepiette/worker-ollama](https://github.com/lukepiette/worker-ollama) (`lukepiette/worker-ollama`)
- [manyuanrong/comfyui](https://github.com/manyuanrong/comfyui) (`manyuanrong/comfyui`)
- [napatswift/runpod-easyocr](https://github.com/napatswift/runpod-easyocr) (`napatswift/runpod-easyocr`)
- [nobug-code/voxcpm-runpod-1.5B](https://github.com/nobug-code/voxcpm-runpod-1.5B) (`nobug-code/voxcpm-runpod-1.5b`)
- [peteratnsight/whisperx-runpod](https://github.com/peteratnsight/whisperx-runpod) (`peteratnsight/whisperx-runpod`)
- [profzeller/chatterbox-wellness-worker](https://github.com/profzeller/chatterbox-wellness-worker) (`profzeller/chatterbox-wellness-worker`)
- [runpod-serverless-templates/qwen3.8-27b-q8_0](https://github.com/runpod-serverless-templates/qwen3.8-27b-q8_0) (`runpod-serverless-templates/qwen3.8-27b-q8_0`)
- [runpod-workers/astabrief](https://github.com/runpod-workers/astabrief) (`runpod-workers/astabrief`)
- [runpod-workers/deep-cogito-cogito-671b-v2.1-FP8](https://github.com/runpod-workers/deep-cogito-cogito-671b-v2.1-FP8) (`runpod-workers/deep-cogito-cogito-671b-v2.1-fp8`)
- [runpod-workers/worker-clipstral](https://github.com/runpod-workers/worker-clipstral) (`runpod-workers/worker-clipstral`)
- [runpod-workers/worker-ollama](https://github.com/runpod-workers/worker-ollama) (`runpod-workers/worker-ollama`)
- [runpod-workers/worker-vllm-omni](https://github.com/runpod-workers/worker-vllm-omni) (`runpod-workers/worker-vllm-omni`)
- [samirmirani/flux-schnell-runpod](https://github.com/samirmirani/flux-schnell-runpod) (`samirmirani/flux-schnell-runpod`)
- [sebudev/runpod-paddleocr](https://github.com/sebudev/runpod-paddleocr) (`sebudev/runpod-paddleocr`)
- [Sharkoon1/code-complexity-llm-performance](https://github.com/Sharkoon1/code-complexity-llm-performance) (`sharkoon1/code-complexity-llm-performance`)
- [SvenBrnn/runpod-worker-ollama](https://github.com/SvenBrnn/runpod-worker-ollama) (`svenbrnn/runpod-worker-ollama`)
- [ujwaltheja/ImageGen](https://github.com/ujwaltheja/ImageGen) (`ujwaltheja/imagegen`)
- [ujwaltheja/VideoGen](https://github.com/ujwaltheja/VideoGen) (`ujwaltheja/videogen`)
- [Varshneyhars/Qwen3-ASR](https://github.com/Varshneyhars/Qwen3-ASR) (`varshneyhars/qwen3-asr`)
- [wlsdml1114/Flux-krea_Runpod_hub](https://github.com/wlsdml1114/Flux-krea_Runpod_hub) (`wlsdml1114/flux-krea_runpod_hub`)
- [wlsdml1114/Flux-tontext_Runpod_hub](https://github.com/wlsdml1114/Flux-tontext_Runpod_hub) (`wlsdml1114/flux-tontext_runpod_hub`)
- [wlsdml1114/generate_video](https://github.com/wlsdml1114/generate_video) (`wlsdml1114/generate_video`)
- [wlsdml1114/Infinitetalk_Runpod_hub](https://github.com/wlsdml1114/Infinitetalk_Runpod_hub) (`wlsdml1114/infinitetalk_runpod_hub`)
- [wlsdml1114/Multitalk_Runpod_hub](https://github.com/wlsdml1114/Multitalk_Runpod_hub) (`wlsdml1114/multitalk_runpod_hub`)
- [wlsdml1114/qwen_image_edit](https://github.com/wlsdml1114/qwen_image_edit) (`wlsdml1114/qwen_image_edit`)
- [wlsdml1114/upscale_interpolation_runpod_hub](https://github.com/wlsdml1114/upscale_interpolation_runpod_hub) (`wlsdml1114/upscale_interpolation_runpod_hub`)
- [wlsdml1114/Wan_Animate_Runpod_hub](https://github.com/wlsdml1114/Wan_Animate_Runpod_hub) (`wlsdml1114/wan_animate_runpod_hub`)
- [yevhenii-lebediev-quarks-tech/runpod-worker-ollama](https://github.com/yevhenii-lebediev-quarks-tech/runpod-worker-ollama) (`yevhenii-lebediev-quarks-tech/runpod-worker-ollama`)
<!-- nolicense:end -->

## Workers not included

We tried each of these workers at the release RunPod's Hub lists, and we couldn't get it to work as released, so we
haven't included it here. The reason is given for each. If you are the author and feel we got it wrong, or once you
have fixed the problem, please open an issue on this repository: we'd be happy to evaluate it again.

<!-- notincluded:begin -->
| Worker | Release | Why it isn't included | Tried |
|---|---|---|---|
| [averystormknight-hue/Wan22-t2v-runpod](https://github.com/averystormknight-hue/Wan22-t2v-runpod) (Wan2.2 TI2V Serverless) | v0.1.4 (`81fc204`) | Its workflow uses the ComfyUI node `WanVideoEnhancedBlockSwap`, which the ComfyUI-WanVideoWrapper version it installs (`bf1d77f`) doesn't have, so ComfyUI rejects the workflow. | 2026-12-11 |
| [aydinmyilmaz/Chatterbox-TTS-Server](https://github.com/aydinmyilmaz/Chatterbox-TTS-Server) (Chatterbox Multilingual TTS) | v1.0.4 (`4ea3737`) | Its handler imports `upload_output` from `runpod.serverless.utils`, which the RunPod SDK doesn't provide (checked 1.5 to 1.7 and the current 2.x), so the worker stops at start before it can take a job. | 2026-12-11 |
| [Chsengni/runpod-minimax-h3-selflift](https://github.com/Chsengni/runpod-minimax-h3-selflift) (MiniMax H3 SelfLift + Sharpness Upscaler) | v2.0.0 (`21a9ebc`) | The repository isn't publicly available on GitHub. | 2026-12-11 |
| [fortumblr007/generate_video](https://github.com/fortumblr007/generate_video) (Wan2.2 + 4step LoRA) | generate_video_ksampler_v1.19 (`e3dcddc`) | Four of the LoRA files it downloads come from Hugging Face repositories that are now disabled (HTTP 401), including the one its own test uses. | 2026-12-11 |
| [gelo6320/tribe-runpod](https://github.com/gelo6320/tribe-runpod) (TRIBE v2 — Brain-Encoding Video Scoring) | v0.1.2 (`6cd859a`) | Its GitHub repository is no longer public (HTTP 404 on 2026-12-11), so the release RunPod lists can't be brought in. | 2026-12-11 |
| [gfratmct/runpod-wan2.1-video-generation](https://github.com/gfratmct/runpod-wan2.1-video-generation) (Runpod Wan2.1 Video Generation) | v1.0.1-alpha (`6389406`) | It uploads every video to a Supabase project and fails the job when none is configured, and its tests carry placeholder credentials, so it can't complete a job without the author's own storage. | 2026-12-11 |
| [HaiderImtiaz/runpod-worker-ollama](https://github.com/HaiderImtiaz/runpod-worker-ollama) (Runpod Worker Ollama) | v1.0.0 (`1294ada`) | Its handler creates `OllamaEngine(model=…)`, but `OllamaEngine` takes no arguments, so every job fails with a TypeError. | 2026-12-11 |
| [hamonj555/porco-di-d](https://github.com/hamonj555/porco-di-d) (Mocky Standard Effects) | 1.0.3 (`b237df5`) | Its only test runs a placeholder effect that returns the input unchanged, a 759-byte MP4 with no video stream, so there is no output to check. | 2026-12-11 |
| [hapnan/whisperx-worker](https://github.com/hapnan/whisperx-worker) (WhisperX Worker) | v1.0.6 (`6c2dd67`) | At start-up it loads the gated Hugging Face model `pyannote/embedding`, so the worker exits before taking any job unless a Hugging Face token with access to that model is set, which the listing does not ask for. | 2026-12-11 |
| [hoblin/runpod-worker-ollama](https://github.com/hoblin/runpod-worker-ollama) (Runpod Worker Ollama) | ollama@0.30.10 (`aec8b83`) | The repository is no longer available on GitHub. | 2026-12-11 |
| [jdavidrsantosrunpod/stl-forge](https://github.com/jdavidrsantosrunpod/stl-forge) (STL Forge) | test (`248b00c`) | The repository isn't publicly available on GitHub. | 2026-12-12 |
| [jords1755/VibeVoice](https://github.com/jords1755/VibeVoice) (VibeVoice) | 2 (`abf3c58`) | Its handler imports `load_model` and `tts_generate` from `vibevoice.inference`, a module that neither its requirements nor any release of the `vibevoice` package provides, so the worker stops at start-up (`No module named 'vibevoice'`). | 2026-12-11 |
| [matthewdrulias/sglang-stream](https://github.com/matthewdrulias/sglang-stream) (SGLang StreamingLLM) | v0.1.6 (`8916498`) | On Blackwell GPUs SGLang cannot start: its kernels are compiled at start-up with the CUDA 12.4 compiler of its base image `lmsysorg/sglang:v0.4.5.post2-cu124`, which does not support that architecture (`nvcc fatal: Unsupported gpu architecture 'compute_120a'`), with the FlashInfer and the Triton attention backend alike. | 2026-12-11 |
| [mmhanda/runpod-worker-ollama](https://github.com/mmhanda/runpod-worker-ollama) (RunPod vLLM Gemma Translation Worker) | v1.0.22 (`29ca547`) | The repository is no longer available on GitHub. | 2026-12-11 |
| [NathanWhite-hub/runpod-invokeai-serverless](https://github.com/NathanWhite-hub/runpod-invokeai-serverless) (InvokeAI Serverless) | v2.0.2 (`3180fa4`) | Generating needs InvokeAI models installed by hand into a network volume; the image ships none, no setting points it at public models, and its only test pings the server. | 2026-12-11 |
| [nnivvvvvvvvvvvv/ofiam](https://github.com/nnivvvvvvvvvvvv/ofiam) (OFMIA Krea2 Worker) | v1.0.5 (`5a01eb9`) | Its workflows need models and LoRAs from the author's own network volume, which aren't publicly available; its only test renders a blank 64×64 image, so nothing of its purpose can run elsewhere. | 2026-12-11 |
| [paxonlee/madgraph-serverless](https://github.com/paxonlee/madgraph-serverless) (MadGraph5_aMC@NLO) | v0.2.4 (`79756db`) | The repository is no longer available on GitHub. | 2026-12-11 |
| [poiucoo/HunyuanVideo-Avatar](https://github.com/poiucoo/HunyuanVideo-Avatar) (HunyuanVideo-Avatar API) | v3.0.0 (`a817367`) | Its handler runs hymm_sp/inference.py with configs/hunyuan_avatar.yaml, but that file only defines a class, the repository has no configs folder, and nothing downloads the model weights, so no job can produce a video. | 2026-12-12 |
| [PrunaAI/runpod-worker-FLUX.1-dev](https://github.com/PrunaAI/runpod-worker-FLUX.1-dev) (FLUX.1-dev-juiced) | 1.0.3 (`287a292`) | The repository isn't publicly available on GitHub. | 2026-12-12 |
| [rachfop/worker-mochi](https://github.com/rachfop/worker-mochi) (Mochi Video Generator) | 0.05 (`446c9b6`) | Its handler uses ComfyUI's execution module without importing it (an undefined name), so the worker stops at start, and it returns videos only through UploadThing, with an UPLOADTHING_API_KEY that the listing doesn't ask for. | 2026-12-12 |
| [sneaky2x/sneaky-imagen](https://github.com/sneaky2x/sneaky-imagen) (Sneaky Imagen) | v0.0.4 (`2a61ce9`) | Its build downloads its VAE from Civitai with an API token written into the repository; the listing doesn't ask users for one, and we don't reuse the author's credential. | 2026-12-12 |
| [tanujdargan/runpod-worker-ollama](https://github.com/tanujdargan/runpod-worker-ollama) (Runpod Worker Ollama) | v2.0.0 (`4a4f16d`) | Its handler.py doesn't parse (an IndentationError at line 15, where part of a function is missing), so the worker exits at every start. | 2026-12-12 |
| [UnlikeAcorn/f](https://github.com/UnlikeAcorn/f) (Instareels) | 1 (`a5dfde7`) | The repository is no longer available on GitHub. | 2026-12-12 |
| [UnlikeAcorn/g](https://github.com/UnlikeAcorn/g) (Wan2.2-Animate Local GPU) | 0.01 (`44606c6`) | The repository is no longer available on GitHub. | 2026-12-12 |
| [usy-pawel/reeltoolkit-renderer](https://github.com/usy-pawel/reeltoolkit-renderer) (Reeltoolkit Renderer) | v0.3.5-bundle-overlay (`5607bee`) | Its GitHub repository is no longer public (HTTP 404 on 2026-12-12), so the release RunPod lists can't be brought in. | 2026-12-12 |
| [victorftrdba/ocr-endpoint](https://github.com/victorftrdba/ocr-endpoint) (RolmOCR Endpoint) | 0.5 (`54aea4a`) | The repository is no longer available on GitHub. | 2026-12-12 |
| [victorftrdba/olmocr-endpoint](https://github.com/victorftrdba/olmocr-endpoint) (Olmocr Endpoint) | 3.9 (`9acb6b6`) | The repository is no longer available on GitHub. | 2026-12-12 |
| [victorftrdba/rolmocr-endpoint](https://github.com/victorftrdba/rolmocr-endpoint) (RolmOCR Endpoint) | 2.2 (`6475b82`) | The repository is no longer available on GitHub. | 2026-12-12 |
<!-- notincluded:end -->

## Status

<!-- status:begin -->
| Listing | Folder | Release | Status | Local run | RunPod run | Vetted |
|---|---|---|---|---|---|---|
| [Qwen Image Edit](https://console.runpod.io/hub/abhishek02git/qwen-image-edit-runpod) | [abhishek02git/qwen-image-edit-runpod](abhishek02git/qwen-image-edit-runpod/VETTED.md) | v1.0.5 (`d14f43b`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-11 |
| [Anonimlifeforlife](https://console.runpod.io/hub/adalouslife/anonimlifeforlife) | [adalouslife/anonimlifeforlife](adalouslife/anonimlifeforlife/VETTED.md) | v.1.7.1 (`d0a76e3`) | not runnable locally: CPU listing: lanGPU runs GPU endpoints (built and pinned) | - | - | 2026-12-11 |
| [LongCat Video RunPod](https://console.runpod.io/hub/aivideoguy/LongCat-Video-RunPod) | [aivideoguy/longcat-video-runpod](aivideoguy/longcat-video-runpod/VETTED.md) | v1.0.1 (`609f51b`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-11 |
| [Face Swap](https://console.runpod.io/hub/ashleykleynhans/runpod-worker-inswapper) | [ashleykleynhans/runpod-worker-inswapper](ashleykleynhans/runpod-worker-inswapper/VETTED.md) | 7.0.18 (`0dbe21c`) | fixed | COMPLETED 6/6 | COMPLETED 6/6 | 2026-12-11 |
| [Real-ESRGAN (Upscaler)](https://console.runpod.io/hub/ashleykleynhans/runpod-worker-real-esrgan) | [ashleykleynhans/runpod-worker-real-esrgan](ashleykleynhans/runpod-worker-real-esrgan/VETTED.md) | 2.0.5 (`7bf5145`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-11 |
| [Clef-flash Decisions](https://console.runpod.io/hub/ashwinsreedhar28/worker-decide) | [ashwinsreedhar28/worker-decide](ashwinsreedhar28/worker-decide/VETTED.md) | v0.1.0 (`ce5017b`) | works as-is | COMPLETED 4/4 | COMPLETED 4/4 | 2026-12-11 |
| [MiniGPT4 RunPod](https://console.runpod.io/hub/azzarett/MiniGPT4-RunPod) | [azzarett/minigpt4-runpod](azzarett/minigpt4-runpod/VETTED.md) | v2.0.1 (`b5055ac`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-12 |
| [TokenSpeed](https://console.runpod.io/hub/cannibal3004/worker-tokenspeed) | [cannibal3004/worker-tokenspeed](cannibal3004/worker-tokenspeed/VETTED.md) | v0.1.3 (`b49d1c3`) | not runnable locally: needs 1× 180 GB GPUs (BLACKWELL_180), more than the local GPUs have (built and pinned; RunPod: not made available) | - | - | 2026-12-11 |
| [GLM-OCR Serverless](https://console.runpod.io/hub/ChStark/glm-ocr-runpod) | [chstark/glm-ocr-runpod](chstark/glm-ocr-runpod/VETTED.md) | v2.0.1 (`1194451`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-11 |
| [APISR and Real-CUGAN 4x Anime Upscaler](https://console.runpod.io/hub/Clication/runpod-serverless-apisr-upscaler) | [clication/runpod-serverless-apisr-upscaler](clication/runpod-serverless-apisr-upscaler/VETTED.md) | 0.0.8 (`d9ddd6e`) | works as-is | COMPLETED 9/9 | COMPLETED 9/9 | 2026-12-11 |
| [Qwen-Image-2.1 / Turbo Worker v0.0.1.2](https://console.runpod.io/hub/DodoBird-debian/qwen-image-2.1-worker) | [dodobird-debian/qwen-image-2.1-worker](dodobird-debian/qwen-image-2.1-worker/VETTED.md) | v0.0.1.2 (`ae2ad3c`) | works as-is | COMPLETED 3/3 | COMPLETED 3/3 | 2026-12-11 |
| [voxcpm Runpod](https://console.runpod.io/hub/earetaurus/runpod-voxcpm) | [earetaurus/runpod-voxcpm](earetaurus/runpod-voxcpm/VETTED.md) | v1.3c (`7bc3564`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-11 |
| [Sana 0.6B Text-to-Image](https://console.runpod.io/hub/ELABS-AI/sana-runpod-worker) | [elabs-ai/sana-runpod-worker](elabs-ai/sana-runpod-worker/VETTED.md) | v1.0.3 (`15a568d`) | fixed | COMPLETED 2/2 | COMPLETED 2/2 | 2026-12-11 |
| [llama.cpp](https://console.runpod.io/hub/eniewold/llama-cpp-runpod) | [eniewold/llama-cpp-runpod](eniewold/llama-cpp-runpod/VETTED.md) | b11723 (`0365854`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-11 |
| [Ember — thermal embedding](https://console.runpod.io/hub/Eximius-Labs/ember) | [eximius-labs/ember](eximius-labs/ember/VETTED.md) | v0.1.1 (`159bd50`) | fixed | COMPLETED 2/2 | COMPLETED 2/2 | 2026-12-12 |
| [Tremor — motion embedding](https://console.runpod.io/hub/Eximius-Labs/tremor) | [eximius-labs/tremor](eximius-labs/tremor/VETTED.md) | v0.1.0 (`fb7249f`) | fixed | COMPLETED 2/2 | COMPLETED 2/2 | 2026-12-12 |
| [Tremor-G1 — Unitree G1 motion embedding](https://console.runpod.io/hub/Eximius-Labs/tremor-g1) | [eximius-labs/tremor-g1](eximius-labs/tremor-g1/VETTED.md) | v0.1.0 (`480cf42`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 2/2 | pending: it downloads its model at start | 2026-12-11 |
| [FLUX.2 klein](https://console.runpod.io/hub/gevondyanerik/runpod-worker-flux2) | [gevondyanerik/runpod-worker-flux2](gevondyanerik/runpod-worker-flux2/VETTED.md) | v1.0.3 (`64766ba`) | fixed | COMPLETED 3/3 | COMPLETED 3/3 | 2026-12-11 |
| [Redbus RunPod Worker Ollama](https://console.runpod.io/hub/guilecc/redbus-runpod-worker-ollama) | [guilecc/redbus-runpod-worker-ollama](guilecc/redbus-runpod-worker-ollama/VETTED.md) | v1.0.0 (`c3d7886`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-11 |
| [Mocky Standard Effects](https://console.runpod.io/hub/hamonj555/porco-di-d) | [hamonj555/porco-di-d](hamonj555/porco-di-d/VETTED.md) | 1.0.3 (`b237df5`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-12 |
| [Bonsai 2 27B Serverless](https://console.runpod.io/hub/hexadi/bonsai2-runpod-serverless) | [hexadi/bonsai2-runpod-serverless](hexadi/bonsai2-runpod-serverless/VETTED.md) | v0.1.3 (`f56b50d`) | fixed | COMPLETED 2/2 | COMPLETED 2/2 | 2026-12-12 |
| [Audiobook TTS - Qwen3-TTS 1.7B](https://console.runpod.io/hub/huchukato/runpod-audiobook) | [huchukato/runpod-audiobook](huchukato/runpod-audiobook/VETTED.md) | v0.1.1 (`988aed8`) | works as-is | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-12 |
| [LTX 2.5 - Video & Audio Generation](https://console.runpod.io/hub/huchukato/runpod-ltx-25) | [huchukato/runpod-ltx-25](huchukato/runpod-ltx-25/VETTED.md) | v1.0.14 (`0d2d776`) | fixed | COMPLETED 2/2 | COMPLETED 2/2 | 2026-12-12 |
| [MiniMax H3 - Video & Audio Generation](https://console.runpod.io/hub/huchukato/runpod-minimax-h3) | [huchukato/runpod-minimax-h3](huchukato/runpod-minimax-h3/VETTED.md) | v1.1.20 (`42f5f56`) | fixed | COMPLETED 2/2 | FAILED | 2026-12-12 |
| [Qwen Image 2.1 - Generate & Edit](https://console.runpod.io/hub/huchukato/runpod-qwen21) | [huchukato/runpod-qwen21](huchukato/runpod-qwen21/VETTED.md) | v1.1.1 (`368ccca`) | fixed | COMPLETED 2/2 | COMPLETED 2/2 | 2026-12-12 |
| [Faster Whisper](https://console.runpod.io/hub/imuttley/worker-faster_whisper) | [imuttley/worker-faster_whisper](imuttley/worker-faster_whisper/VETTED.md) | latest (`bd500dc`) | works as-is | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-11 |
| [ivrit.ai speech-to-text inference](https://console.runpod.io/hub/ivrit-ai/runpod-serverless) | [ivrit-ai/runpod-serverless](ivrit-ai/runpod-serverless/VETTED.md) | 2026.05.31 (`fe85652`) | fixed | COMPLETED 2/2 | COMPLETED 2/2 | 2026-12-12 |
| [llama.cpp](https://console.runpod.io/hub/Jacob-ML/inference-worker) | [jacob-ml/inference-worker](jacob-ml/inference-worker/VETTED.md) | v1.2.3 (`029f37a`) | works as-is | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-12 |
| [Capten Apex Worker](https://console.runpod.io/hub/jaseemuddinn/capten-apex-worker) | [jaseemuddinn/capten-apex-worker](jaseemuddinn/capten-apex-worker/VETTED.md) | v1.0.24 (`29731bc`) | works as-is | COMPLETED 2/2 | COMPLETED 2/2 | 2026-12-11 |
| [waifu2x](https://console.runpod.io/hub/KAJdev/waifu2x-runpod) | [kajdev/waifu2x-runpod](kajdev/waifu2x-runpod/VETTED.md) | v1.0.2 (`73e51fd`) | works as-is | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-12 |
| [Decision 2.0](https://console.runpod.io/hub/kodxana/decision2-serverless) | [kodxana/decision2-serverless](kodxana/decision2-serverless/VETTED.md) | v0.3.1 (`62cf7a6`) | works as-is | COMPLETED 4/4 | COMPLETED 4/4 | 2026-12-11 |
| [Nemotron 3.5 Bolt 74B IQ2](https://console.runpod.io/hub/kodxana/nemotron-bolt-runpod) | [kodxana/nemotron-bolt-runpod](kodxana/nemotron-bolt-runpod/VETTED.md) | v.0.0.1 (`91ee131`) | fixed | COMPLETED 3/3 | COMPLETED 3/3 | 2026-12-11 |
| [Qwen-Image-2.1](https://console.runpod.io/hub/kodxana/qwen-image-2.1-worker) | [kodxana/qwen-image-2.1-worker](kodxana/qwen-image-2.1-worker/VETTED.md) | v.0.0.1 (`164c9cd`) | works as-is | COMPLETED 3/3 | COMPLETED 3/3 | 2026-12-11 |
| [K1: Qwen3-8B Inference](https://console.runpod.io/hub/kodxana/runpod-k1-qwen3-8b) | [kodxana/runpod-k1-qwen3-8b](kodxana/runpod-k1-qwen3-8b/VETTED.md) | v.0.0.1 (`d9e7b3e`) | works as-is | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-12 |
| [NuExtract3](https://console.runpod.io/hub/kodxana/runpod-worker-nuextract3) | [kodxana/runpod-worker-nuextract3](kodxana/runpod-worker-nuextract3/VETTED.md) | v0.0.2 (`5ae9518`) | works as-is | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-11 |
| [WhisperX Worker v2](https://console.runpod.io/hub/kodxana/whisperx-worker_v2) | [kodxana/whisperx-worker_v2](kodxana/whisperx-worker_v2/VETTED.md) | v1.0.7 (`cd51be6`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-11 |
| [Chatterbox TTS](https://console.runpod.io/hub/krishvadhani19/chatterbox_runpods) | [krishvadhani19/chatterbox_runpods](krishvadhani19/chatterbox_runpods/VETTED.md) | v0.2.6 (`57850ff`) | fixed | COMPLETED 3/3 | COMPLETED 3/3 | 2026-12-12 |
| [Runpod Worker Ollama](https://console.runpod.io/hub/Larsperceus/runpod-worker-ollama) | [larsperceus/runpod-worker-ollama](larsperceus/runpod-worker-ollama/VETTED.md) | 0.0.1 (`d92dc30`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-12 |
| [waifu2x](https://console.runpod.io/hub/LarveyOfficial/waifu2x-runpod) | [larveyofficial/waifu2x-runpod](larveyofficial/waifu2x-runpod/VETTED.md) | v1.2b (`f6d9b11`) | works as-is | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-11 |
| [Reflex: classify, route and extract JSON with GGUF models on scale-to-zero GPUs](https://console.runpod.io/hub/lateos-ai/reflex) | [lateos-ai/reflex](lateos-ai/reflex/VETTED.md) | v0.2.15-runpod-hub (`0591f57`) | works as-is | COMPLETED 4/4 | COMPLETED 4/4 | 2026-12-11 |
| [Runpod Worker Ollama](https://console.runpod.io/hub/Luke100000/runpod-worker-ollama) | [luke100000/runpod-worker-ollama](luke100000/runpod-worker-ollama/VETTED.md) | ollama@0.23.3-1 (`c950a81`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-12 |
| [Ollama](https://console.runpod.io/hub/lukepiette/worker-ollama) | [lukepiette/worker-ollama](lukepiette/worker-ollama/VETTED.md) | v1.0.9 (`f525a6b`) | fixed | COMPLETED 4/4 | COMPLETED 4/4 | 2026-12-12 |
| [MinerU PDF Parser](https://console.runpod.io/hub/magictutor-ai/mineru-runpod) | [magictutor-ai/mineru-runpod](magictutor-ai/mineru-runpod/VETTED.md) | v1.8.0-magitutor.3 (`ed55e52`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-11 |
| [Kera2](https://console.runpod.io/hub/manyuanrong/comfyui) | [manyuanrong/comfyui](manyuanrong/comfyui/VETTED.md) | 1.2.4 (`1d98e67`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-12 |
| [SEA-LION Gemma 4 vLLM](https://console.runpod.io/hub/marendra/sealionvllm) | [marendra/sealionvllm](marendra/sealionvllm/VETTED.md) | v1.0.5 (`e15919a`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 2/2 | pending: it downloads its model at start | 2026-12-11 |
| [Runpod Worker Fish Speech](https://console.runpod.io/hub/mguinhos/runpod-worker-fish-speech) | [mguinhos/runpod-worker-fish-speech](mguinhos/runpod-worker-fish-speech/VETTED.md) | v0.0.4 (`115a1b6`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-12 |
| [Fish Audio Drama 3 TTS (fish-speech api_server)](https://console.runpod.io/hub/mortedancer/fish-drama3-runpod-worker) | [mortedancer/fish-drama3-runpod-worker](mortedancer/fish-drama3-runpod-worker/VETTED.md) | v0.1.5 (`9b08dd6`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 2/2 | pending: it downloads its model at start | 2026-12-11 |
| [Runpod EasyOCR (PDF)](https://console.runpod.io/hub/napatswift/runpod-easyocr) | [napatswift/runpod-easyocr](napatswift/runpod-easyocr/VETTED.md) | v0.1.4 (`70675af`) | fixed | COMPLETED 3/3 | COMPLETED 3/3 | 2026-12-12 |
| [CosyVoice3 TTS Runpod](https://console.runpod.io/hub/nobug-code/voxcpm-runpod-1.5B) | [nobug-code/voxcpm-runpod-1.5b](nobug-code/voxcpm-runpod-1.5b/VETTED.md) | v1.0.0 (`0f9b1f5`) | fixed | COMPLETED 2/2 | FAILED | 2026-12-12 |
| [Whisperx Runpod](https://console.runpod.io/hub/peteratnsight/whisperx-runpod) | [peteratnsight/whisperx-runpod](peteratnsight/whisperx-runpod/VETTED.md) | v1 (`1beaa39`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-11 |
| [Qwen-Image](https://console.runpod.io/hub/pqhaz3925/qwen-image) | [pqhaz3925/qwen-image](pqhaz3925/qwen-image/VETTED.md) | lora (`d564b1c`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 4/4 | pending: it downloads its model at start | 2026-12-12 |
| [Diffusion-Pipe LoRA Trainer (SDXL, Wan, FLUX)](https://console.runpod.io/hub/prilojject/runpod-diffusion-pipe-trainer) | [prilojject/runpod-diffusion-pipe-trainer](prilojject/runpod-diffusion-pipe-trainer/VETTED.md) | v1.0.0 (`4f1dcb5`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-11 |
| [FramePack F1 Image-to-Video](https://console.runpod.io/hub/prilojject/runpod-framepack) | [prilojject/runpod-framepack](prilojject/runpod-framepack/VETTED.md) | v1.0.1 (`64a8243`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-11 |
| [GPT-SoVITS Voice Cloning Trainer](https://console.runpod.io/hub/prilojject/runpod-gpt-sovits-trainer) | [prilojject/runpod-gpt-sovits-trainer](prilojject/runpod-gpt-sovits-trainer/VETTED.md) | v1.0.0 (`8f5004d`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-11 |
| [Image LoRA Trainer (SDXL & FLUX.1)](https://console.runpod.io/hub/prilojject/runpod-image-lora-trainer) | [prilojject/runpod-image-lora-trainer](prilojject/runpod-image-lora-trainer/VETTED.md) | v1.0.1 (`eee9e1a`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-11 |
| [JoyCaption Batch Captioner](https://console.runpod.io/hub/prilojject/runpod-joycaption) | [prilojject/runpod-joycaption](prilojject/runpod-joycaption/VETTED.md) | v1.0.0 (`2da5ded`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-11 |
| [Kokoro TTS (OpenAI-compatible)](https://console.runpod.io/hub/prilojject/runpod-kokoro-tts) | [prilojject/runpod-kokoro-tts](prilojject/runpod-kokoro-tts/VETTED.md) | v1.0.2 (`032c869`) | fixed | COMPLETED 4/4 | COMPLETED 4/4 | 2026-12-12 |
| [LLaMA-Factory Trainer (SFT, DPO, ORPO, KTO)](https://console.runpod.io/hub/prilojject/runpod-llama-factory) | [prilojject/runpod-llama-factory](prilojject/runpod-llama-factory/VETTED.md) | v1.0.2 (`43b5a0e`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-12 |
| [Qwen3-VL Document / OCR API](https://console.runpod.io/hub/prilojject/runpod-qwen3-vl-api) | [prilojject/runpod-qwen3-vl-api](prilojject/runpod-qwen3-vl-api/VETTED.md) | v1.0.0 (`770b55a`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-12 |
| [Qwen Long Context 256K — Single GPU](https://console.runpod.io/hub/prilojject/runpod-qwen-longctx) | [prilojject/runpod-qwen-longctx](prilojject/runpod-qwen-longctx/VETTED.md) | v1.0.0 (`1f380b2`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-12 |
| [Qwen-VL Batch Captioner](https://console.runpod.io/hub/prilojject/runpod-qwen-vl-caption) | [prilojject/runpod-qwen-vl-caption](prilojject/runpod-qwen-vl-caption/VETTED.md) | v1.0.0 (`6554e44`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-12 |
| [RVC Voice Conversion Trainer](https://console.runpod.io/hub/prilojject/runpod-rvc-trainer) | [prilojject/runpod-rvc-trainer](prilojject/runpod-rvc-trainer/VETTED.md) | v1.0.2 (`9405a59`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-12 |
| [SeedVR2 Upscale](https://console.runpod.io/hub/prilojject/runpod-seedvr2-upscale) | [prilojject/runpod-seedvr2-upscale](prilojject/runpod-seedvr2-upscale/VETTED.md) | v1.0.4 (`79d4f6b`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-12 |
| [TabbyAPI EXL3 (OpenAI-compatible)](https://console.runpod.io/hub/prilojject/runpod-tabbyapi) | [prilojject/runpod-tabbyapi](prilojject/runpod-tabbyapi/VETTED.md) | v1.0.0 (`d356bca`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-12 |
| [Unsloth LoRA / QLoRA Fine-Tuning](https://console.runpod.io/hub/prilojject/runpod-unsloth-finetune) | [prilojject/runpod-unsloth-finetune](prilojject/runpod-unsloth-finetune/VETTED.md) | v1.0.2 (`1c33767`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 4/4 | pending: it downloads its model at start | 2026-12-12 |
| [Video LoRA Trainer (Wan 2.1 & Wan 2.2)](https://console.runpod.io/hub/prilojject/runpod-video-lora-trainer) | [prilojject/runpod-video-lora-trainer](prilojject/runpod-video-lora-trainer/VETTED.md) | v1.0.1 (`0a0986c`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-12 |
| [Chatterbox Wellness TTS](https://console.runpod.io/hub/profzeller/chatterbox-wellness-worker) | [profzeller/chatterbox-wellness-worker](profzeller/chatterbox-wellness-worker/VETTED.md) | v1.0.6 (`3d245f0`) | fixed | COMPLETED 2/2 | COMPLETED 2/2 | 2026-12-12 |
| [nano-vLLM Runpod Edition](https://console.runpod.io/hub/rachfop/nano-vllm-runpod) | [rachfop/nano-vllm-runpod](rachfop/nano-vllm-runpod/VETTED.md) | v0.4.15 (`309bd8f`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-12 |
| [Qwen3.8-27B-Q8_0 (48GB VRAM, 256k context, OpenAI API, llama.cpp) Qwen 3.8 27B](https://console.runpod.io/hub/runpod-serverless-templates/qwen3.8-27b-q8_0) | [runpod-serverless-templates/qwen3.8-27b-q8_0](runpod-serverless-templates/qwen3.8-27b-q8_0/VETTED.md) | b11723 (`686162b`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-12 |
| [AstaBrief 8B](https://console.runpod.io/hub/runpod-workers/astabrief) | [runpod-workers/astabrief](runpod-workers/astabrief/VETTED.md) | launch-20261007-4 (`f1ed202`) | works as-is | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-12 |
| [vLLM - DeepCogito Cogito-671B-V2.1-FP8](https://console.runpod.io/hub/runpod-workers/deep-cogito-cogito-671b-v2.1-FP8) | [runpod-workers/deep-cogito-cogito-671b-v2.1-fp8](runpod-workers/deep-cogito-cogito-671b-v2.1-fp8/VETTED.md) | v1.0.0 (`71b36e4`) | not runnable locally: needs 8× 141 GB GPUs (HOPPER_141), more than the local GPUs have (built and pinned; RunPod pending: one pass at the end) | - | pending: too big for the local GPUs, one pass at the end | 2026-12-11 |
| [Automatic1111 Stable Diffusion web UI](https://console.runpod.io/hub/runpod-workers/worker-a1111) | [runpod-workers/worker-a1111](runpod-workers/worker-a1111/VETTED.md) | 1.0.6 (`022c309`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-11 |
| [Mistral Multimodal Embed 1B (Clipstral)](https://console.runpod.io/hub/runpod-workers/worker-clipstral) | [runpod-workers/worker-clipstral](runpod-workers/worker-clipstral/VETTED.md) | v1.0.0 (`493e95f`) | works as-is | COMPLETED 3/3 | COMPLETED 3/3 | 2026-12-11 |
| [ComfyUI](https://console.runpod.io/hub/runpod-workers/worker-comfyui) | [runpod-workers/worker-comfyui](runpod-workers/worker-comfyui/VETTED.md) | 5.11.0 (`b7574c8`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-11 |
| [Faster Whisper](https://console.runpod.io/hub/runpod-workers/worker-faster_whisper) | [runpod-workers/worker-faster_whisper](runpod-workers/worker-faster_whisper/VETTED.md) | 1.0.10 (`bd500dc`) | works as-is | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-11 |
| [Holo4-35B-A3B](https://console.runpod.io/hub/runpod-workers/worker-holo4) | [runpod-workers/worker-holo4](runpod-workers/worker-holo4/VETTED.md) | launch-20261009 (`f489ba7`) | works as-is | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-12 |
| [Infinity Embedding](https://console.runpod.io/hub/runpod-workers/worker-infinity-embedding) | [runpod-workers/worker-infinity-embedding](runpod-workers/worker-infinity-embedding/VETTED.md) | 1.1.4 (`8ef2eed`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-11 |
| [Ollama](https://console.runpod.io/hub/runpod-workers/worker-ollama) | [runpod-workers/worker-ollama](runpod-workers/worker-ollama/VETTED.md) | v1.3.0 (`1848765`) | works as-is | COMPLETED 6/6 | COMPLETED 6/6 | 2026-12-12 |
| [SDXL (Stable Diffusion XL)](https://console.runpod.io/hub/runpod-workers/worker-sdxl) | [runpod-workers/worker-sdxl](runpod-workers/worker-sdxl/VETTED.md) | 2.1.1 (`dc33cd3`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-11 |
| [SDXL-turbo (Stable Diffusion XL turbo)](https://console.runpod.io/hub/runpod-workers/worker-sdxl-turbo) | [runpod-workers/worker-sdxl-turbo](runpod-workers/worker-sdxl-turbo/VETTED.md) | 1.1.1 (`8b93a56`) | fixed | COMPLETED 2/2 | COMPLETED 2/2 | 2026-12-11 |
| [SGLang](https://console.runpod.io/hub/runpod-workers/worker-sglang) | [runpod-workers/worker-sglang](runpod-workers/worker-sglang/VETTED.md) | 3.0.0 (`9dbb861`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-11 |
| [vLLM-Omni](https://console.runpod.io/hub/runpod-workers/worker-vllm-omni) | [runpod-workers/worker-vllm-omni](runpod-workers/worker-vllm-omni/VETTED.md) | 0.1.6 (`714c23f`) | local OK, RunPod pending: cap | COMPLETED 2/2 | pending: cap | 2026-12-12 |
| [vLLM](https://console.runpod.io/hub/runpod-workers/worker-vllm) | [runpod-workers/worker-vllm](runpod-workers/worker-vllm/VETTED.md) | v2.32.2 (`61e9ee7`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 2/2 | pending: it downloads its model at start | 2026-12-11 |
| [ComfyUI ACE-Step 1.5 XL — FreeCraftLog](https://console.runpod.io/hub/RyoheiTanaka/runpod-template-acestep15xl) | [ryoheitanaka/runpod-template-acestep15xl](ryoheitanaka/runpod-template-acestep15xl/VETTED.md) | v0.4.7 (`03f9ab3`) | local OK, RunPod pending: cap | COMPLETED 2/2 | pending: cap | 2026-12-12 |
| [Juno: A vLLM Handler](https://console.runpod.io/hub/sayhijuno/juno-handler) | [sayhijuno/juno-handler](sayhijuno/juno-handler/VETTED.md) | 1.0.0 (`b1b2eee`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-12 |
| [PaddleOCR-VL-1.6 Serverless](https://console.runpod.io/hub/sebudev/runpod-paddleocr) | [sebudev/runpod-paddleocr](sebudev/runpod-paddleocr/VETTED.md) | v2.0.4 (`8d53d6d`) | fixed | COMPLETED 1/1 | FAILED | 2026-12-12 |
| [LM-CC](https://console.runpod.io/hub/Sharkoon1/code-complexity-llm-performance) | [sharkoon1/code-complexity-llm-performance](sharkoon1/code-complexity-llm-performance/VETTED.md) | v0.1.20 (`e957f39`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-12 |
| [OmniParser](https://console.runpod.io/hub/stoefln/OmniParser) | [stoefln/omniparser](stoefln/omniparser/VETTED.md) | runpod-v0.1.3 (`90a72ed`) | local OK, RunPod pending: cap | COMPLETED 2/2 | pending: cap | 2026-12-12 |
| [llama.cpp inference](https://console.runpod.io/hub/sullivanmatt/inference-worker) | [sullivanmatt/inference-worker](sullivanmatt/inference-worker/VETTED.md) | server-cuda12-b8967 (`0fc5b3b`) | local OK, RunPod pending: it downloads its model at start | COMPLETED 1/1 | pending: it downloads its model at start | 2026-12-12 |
| [TTS Serverless — Qwen3-TTS 1.7B RU-stress + GigaAM-v3 CTC (Russian voiceover)](https://console.runpod.io/hub/Super-Kuper/Comfy_tts) | [super-kuper/comfy_tts](super-kuper/comfy_tts/VETTED.md) | v0.7.1 (`4c2a70b`) | works as-is | COMPLETED 2/2 | COMPLETED 2/2 | 2026-12-12 |
| [Runpod Worker Ollama](https://console.runpod.io/hub/SvenBrnn/runpod-worker-ollama) | [svenbrnn/runpod-worker-ollama](svenbrnn/runpod-worker-ollama/VETTED.md) | ollama@0.40.6 (`73d3016`) | local OK, RunPod pending: cap | COMPLETED 1/1 | pending: cap | 2026-12-12 |
| [ImageGen](https://console.runpod.io/hub/ujwaltheja/ImageGen) | [ujwaltheja/imagegen](ujwaltheja/imagegen/VETTED.md) | Level2 (`e4240af`) | local OK, RunPod pending: cap | COMPLETED 1/1 | pending: cap | 2026-12-12 |
| [LTX 2.5 ComfyUI Worker](https://console.runpod.io/hub/vavo/LTX2.5-serverless) | [vavo/ltx2.5-serverless](vavo/ltx2.5-serverless/VETTED.md) | v5.8.7 (`26a9e5b`) | not runnable locally: needs 1× 180 GB GPUs (BLACKWELL_180), more than the local GPUs have (built and pinned; RunPod pending: one pass at the end) | - | pending: too big for the local GPUs, one pass at the end | 2026-12-12 |
| [Flux Krea, Z-image](https://console.runpod.io/hub/wlsdml1114/Flux-krea_Runpod_hub) | [wlsdml1114/flux-krea_runpod_hub](wlsdml1114/flux-krea_runpod_hub/VETTED.md) | zimage_v0.3 (`5e0066c`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-12 |
| [Flux_kontext_Runpod_hub](https://console.runpod.io/hub/wlsdml1114/Flux-tontext_Runpod_hub) | [wlsdml1114/flux-tontext_runpod_hub](wlsdml1114/flux-tontext_runpod_hub/VETTED.md) | flux-kontext_v1.0.4 (`7003306`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-12 |
| [Wan2.2 with LoRA](https://console.runpod.io/hub/wlsdml1114/generate_video) | [wlsdml1114/generate_video](wlsdml1114/generate_video/VETTED.md) | generate_video_ksampler_v1.1 (`a924770`) | fixed | COMPLETED 1/1 | COMPLETED 1/1 | 2026-12-12 |
| [InfiniteTalk_Runpod_hub](https://console.runpod.io/hub/wlsdml1114/Infinitetalk_Runpod_hub) | [wlsdml1114/infinitetalk_runpod_hub](wlsdml1114/infinitetalk_runpod_hub/VETTED.md) | skyreelsV3_v0.7_blackwell (`a287fc1`) | local OK, RunPod pending: cap | COMPLETED 1/1 | pending: cap | 2026-12-12 |
| [Qwen_image_edit](https://console.runpod.io/hub/wlsdml1114/qwen_image_edit) | [wlsdml1114/qwen_image_edit](wlsdml1114/qwen_image_edit/VETTED.md) | qwen_image_edit_2511_v1.1 (`d1ae8b7`) | local OK, RunPod pending: cap | COMPLETED 1/1 | pending: cap | 2026-12-12 |
| [ComfyUI (Network Volume)](https://console.runpod.io/hub/xHaileab/comfuiStory) | [xhaileab/comfuistory](xhaileab/comfuistory/VETTED.md) | V10 (`64c9967`) | broken: the listed release doesn't build: Error: No release found for version '0.3.68'. | - | - | 2026-12-12 |
| [Runpod Worker Ollama](https://console.runpod.io/hub/yevhenii-lebediev-quarks-tech/runpod-worker-ollama) | [yevhenii-lebediev-quarks-tech/runpod-worker-ollama](yevhenii-lebediev-quarks-tech/runpod-worker-ollama/VETTED.md) | v1.0.0-alpha.7 (`fada75a`) | broken: the listed release doesn't build: ERROR: failed to build: failed to solve: process "/bin/sh -c apt-get update --yes --quiet && DEBIAN_FRONTEND=noninteractive apt-get install --yes --quiet --no-install-recommends     software-properties-common     gpg-agent     build-essenti | - | - | 2026-12-12 |
<!-- status:end -->
