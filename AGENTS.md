# Agent notes — prilojject/runpod-framepack

Headless Runpod Serverless wrapper around official FramePack `worker()`.

- Upstream: lllyasviel/FramePack @ `97fe5dbe06ac1f337ece08935b1076a35eefeeb9`. Do not use the `windows` tag.
- Default variant: FramePack-F1. `variant=original` is optional inverted I2V. There is no P1 / text-to-video in upstream — do not invent it.
- Do not start Gradio. Do not install Gradio. Do not copy third-party serverless forks.
- Dtypes follow official code: transformer **bfloat16**, VAE / text encoders / SigLIP **float16**. Keep `transformer.high_quality_fp32_output_for_inference = True`.
- Download only the documented subfolders. Never pull HunyuanVideo `transformer/` or flux_redux_bfl `image_embedder/`.
- Weights are ~39.9 GiB useful, not baked, cached at `/runpod-volume/framepack/models`. `containerDiskInGb=80`, `refresh_worker=false`.
- High-VRAM is official `free_mem_gb > 60`. 24 GB and 48 GB must stay on the low-VRAM offload path.
- Official stack: Python 3.10, torch cu126, diffusers==0.33.1, transformers==4.46.2 (root Dockerfile).
- Exception for Blackwell: torch 2.6.0+cu126 has no sm_100/sm_120 kernels (v1.0.0 Hub test: "no kernel image is available"). `.runpod/Dockerfile` therefore swaps in torch 2.7.1 / torchvision 0.22.1 / torchaudio 2.7.1 from the cu128 index on top of the pinned digest and asserts sm_120 plus the unchanged diffusers/transformers/accelerate pins. Keep `allowedCudaVersions` at 12.8+ while the image uses cu128 wheels. Do not add flash-attn / sageattention / xformers without rebuilding them for the same torch.
- Hub release of *this* repo must use `targetCommitish=main`, not a SHA.
- Licenses: MIT (worker), Apache-2.0 (upstream FramePack code), Tencent Hunyuan Community License (video weights; Territory excludes EU/UK/SK; 100M MAU). Do not call the weights Apache or public domain. Ship LICENSE, LICENSE.upstream, LICENSE.hunyuan, NOTICE.
- TeaCache is the GUI / smoke default and is not lossless.
- Secrets never belong in job input or in the repo. Redact logs.
- GPU smoke: F1, 1 s, 25 steps, TeaCache on, one public-domain still, RTX 4090, max workers 1, budget ≤ $5, then delete the endpoint / pod / template / volume / registry auth.
