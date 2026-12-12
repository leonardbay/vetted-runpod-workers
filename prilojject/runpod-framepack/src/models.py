"""Pinned snapshot_download specs and lazy loading of FramePack weights.

Weights are never baked into the image. The official unused folders
(HunyuanVideo/transformer and flux_redux_bfl/image_embedder) are excluded
via allow_patterns / ignore_patterns. Default repos are public (gated: false);
HF_TOKEN is optional and only used when provided.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from .paths import (
    F1_TRANSFORMER_ID,
    F1_TRANSFORMER_REVISION,
    FRAMEPACK_DIR,
    HUNYUAN_ALLOW_PATTERNS,
    HUNYUAN_ID,
    HUNYUAN_IGNORE_PATTERNS,
    HUNYUAN_REVISION,
    ORIGINAL_TRANSFORMER_ID,
    ORIGINAL_TRANSFORMER_REVISION,
    SIGLIP_ALLOW_PATTERNS,
    SIGLIP_ID,
    SIGLIP_IGNORE_PATTERNS,
    SIGLIP_REVISION,
    USEFUL_WEIGHTS_GIB,
    VARIANT_F1,
    model_cache_dir,
)
from .secret_utils import redact

log = logging.getLogger(__name__)

Progress = Callable[[dict], None]

# Folders that must never be requested for the default public stack.
FORBIDDEN_WEIGHT_PATHS = (
    "transformer/",          # unused HunyuanVideo transformer (~24 GiB)
    "image_embedder/",       # FLUX.1-Redux embedder, not used by official code
)


@dataclass(frozen=True)
class SnapshotSpec:
    name: str
    repo_id: str
    revision: str
    allow_patterns: tuple[str, ...] | None = None
    ignore_patterns: tuple[str, ...] | None = None
    dtype: str = "float16"

    def local_dir(self, cache_root: str) -> str:
        safe = self.repo_id.replace("/", "__")
        return os.path.join(cache_root, f"{safe}__{self.revision[:12]}")

    def snapshot_kwargs(self, dest: str, token: str | None = None) -> dict[str, Any]:
        kw: dict[str, Any] = {
            "repo_id": self.repo_id,
            "revision": self.revision,
            "local_dir": dest,
            "token": token,
        }
        if self.allow_patterns:
            kw["allow_patterns"] = list(self.allow_patterns)
        if self.ignore_patterns:
            kw["ignore_patterns"] = list(self.ignore_patterns)
        return kw


class ModelError(RuntimeError):
    pass


def transformer_spec(variant: str, revision: str | None = None) -> SnapshotSpec:
    if variant == VARIANT_F1:
        return SnapshotSpec(
            name="transformer",
            repo_id=F1_TRANSFORMER_ID,
            revision=revision or F1_TRANSFORMER_REVISION,
            dtype="bfloat16",
        )
    return SnapshotSpec(
        name="transformer",
        repo_id=ORIGINAL_TRANSFORMER_ID,
        revision=revision or ORIGINAL_TRANSFORMER_REVISION,
        dtype="bfloat16",
    )


def hunyuan_spec() -> SnapshotSpec:
    return SnapshotSpec(
        name="hunyuan_components",
        repo_id=HUNYUAN_ID,
        revision=HUNYUAN_REVISION,
        allow_patterns=HUNYUAN_ALLOW_PATTERNS,
        ignore_patterns=HUNYUAN_IGNORE_PATTERNS,
        dtype="float16",
    )


def siglip_spec() -> SnapshotSpec:
    return SnapshotSpec(
        name="siglip",
        repo_id=SIGLIP_ID,
        revision=SIGLIP_REVISION,
        allow_patterns=SIGLIP_ALLOW_PATTERNS,
        ignore_patterns=SIGLIP_IGNORE_PATTERNS,
        dtype="float16",
    )


def download_specs(variant: str, transformer_revision: str | None = None) -> list[SnapshotSpec]:
    """Return the exact snapshot_download plans for a variant.

    Used by the worker and by unit tests that assert unused folders are skipped.
    """
    return [
        transformer_spec(variant, transformer_revision),
        hunyuan_spec(),
        siglip_spec(),
    ]


def _first_folder(pattern: str) -> str:
    return pattern.replace("\\", "/").lstrip("/").split("/")[0]


def assert_specs_skip_unused(specs: list[SnapshotSpec]) -> None:
    """Raise if a spec would pull the unused Hunyuan transformer or Flux embedder."""
    for spec in specs:
        allowed = list(spec.allow_patterns or ())
        ignored = list(spec.ignore_patterns or ())
        repo = spec.repo_id.lower()
        if "hunyuanvideo" in repo:
            if any(_first_folder(p) == "transformer" for p in allowed):
                raise ModelError(f"{spec.repo_id} allow_patterns includes transformer/")
            if not allowed and "transformer/" not in ignored:
                raise ModelError(f"{spec.repo_id} must ignore transformer/ or allow-list other subfolders only")
        if "flux_redux" in repo or "redux" in repo:
            if any(_first_folder(p) == "image_embedder" for p in allowed):
                raise ModelError(f"{spec.repo_id} allow_patterns includes image_embedder/")
            if not allowed and "image_embedder/" not in ignored:
                raise ModelError(f"{spec.repo_id} must not download image_embedder/")


def snapshot_kwargs_for_tests(variant: str = VARIANT_F1) -> list[dict[str, Any]]:
    specs = download_specs(variant)
    assert_specs_skip_unused(specs)
    out = []
    for spec in specs:
        kw = spec.snapshot_kwargs(dest=spec.local_dir("/tmp/unused"))
        kw.pop("token", None)
        out.append(kw)
    return out


def _looks_complete(spec: SnapshotSpec, dest: str) -> bool:
    if not os.path.isdir(dest):
        return False
    if spec.name == "hunyuan_components":
        required = ("text_encoder", "text_encoder_2", "tokenizer", "tokenizer_2", "vae")
        if any(not os.path.isdir(os.path.join(dest, name)) for name in required):
            return False
        # Guard against a previous bad download of the unused transformer.
        if os.path.isdir(os.path.join(dest, "transformer")):
            log.warning("cached Hunyuan snapshot still has unused transformer/; it will not be loaded")
        return True
    if spec.name == "siglip":
        if os.path.isdir(os.path.join(dest, "image_embedder")):
            log.warning("cached flux_redux_bfl snapshot still has image_embedder/; it will not be loaded")
        return os.path.isdir(os.path.join(dest, "feature_extractor")) and os.path.isdir(
            os.path.join(dest, "image_encoder")
        )
    # Transformer repo: need a config and at least one weight file.
    has_cfg = os.path.isfile(os.path.join(dest, "config.json"))
    has_weight = any(
        name.endswith(".safetensors") or name.endswith(".bin")
        for root, _dirs, files in os.walk(dest)
        for name in files
    )
    return has_cfg and has_weight


def ensure_snapshots(cfg, token: str | None, progress: Progress | None = None) -> dict[str, str]:
    """Download (or reuse) the pinned snapshots. Returns local directories by name."""
    assert_specs_skip_unused(download_specs(cfg.variant, cfg.transformer_revision()))
    cache = model_cache_dir()
    os.makedirs(cache, exist_ok=True)
    paths: dict[str, str] = {}
    for spec in download_specs(cfg.variant, cfg.transformer_revision()):
        dest = spec.local_dir(cache)
        os.makedirs(dest, exist_ok=True)
        if _looks_complete(spec, dest):
            log.info("using cached %s at %s", spec.name, dest)
            paths[spec.name] = dest
            continue
        if progress:
            progress({
                "stage": "downloading_weights",
                "repo_id": spec.repo_id,
                "revision": spec.revision,
                "name": spec.name,
                "useful_weights_gib": USEFUL_WEIGHTS_GIB,
            })
        log.info("downloading %s @ %s into %s", spec.repo_id, spec.revision, dest)
        try:
            from huggingface_hub import snapshot_download

            snapshot_download(**spec.snapshot_kwargs(dest, token=token))
        except Exception as exc:
            raise ModelError(
                f"failed to download {spec.repo_id}@{spec.revision}: "
                f"{redact(str(exc)).splitlines()[0][:400]}"
            ) from exc
        if not _looks_complete(spec, dest):
            raise ModelError(f"weight download incomplete for {spec.repo_id}@{spec.revision} at {dest}")
        paths[spec.name] = dest
    return paths


def check_access(cfg, token: str | None) -> dict[str, Any]:
    """Metadata-only reachability check (no 40 GiB download)."""
    from huggingface_hub import HfApi

    api = HfApi(token=token)
    info: dict[str, Any] = {"ok": True, "repos": [], "useful_weights_gib": USEFUL_WEIGHTS_GIB}
    try:
        for spec in download_specs(cfg.variant, cfg.transformer_revision()):
            model = api.model_info(spec.repo_id, revision=spec.revision)
            siblings = [getattr(s, "rfilename", "") for s in (model.siblings or [])]
            forbidden = [p for p in siblings if any(p.startswith(bad) for bad in FORBIDDEN_WEIGHT_PATHS)]
            row = {
                "name": spec.name,
                "repo_id": spec.repo_id,
                "revision": spec.revision,
                "gated": bool(getattr(model, "gated", False)),
                "files": len(siblings),
                "unused_files_present_on_hub": len(forbidden),
            }
            info["repos"].append(row)
            if row["gated"] and spec.name in {"transformer", "hunyuan_components", "siglip"}:
                # Default stack is documented as gated: false. Warn rather than fail:
                # a token may still unlock it, but we do not require one.
                info.setdefault("warnings", []).append(f"{spec.repo_id} reports gated=true")
    except Exception as exc:
        info["ok"] = False
        info["error"] = redact(str(exc)).splitlines()[0][:400]
    return info


@dataclass
class LoadedModels:
    text_encoder: Any = None
    text_encoder_2: Any = None
    tokenizer: Any = None
    tokenizer_2: Any = None
    vae: Any = None
    feature_extractor: Any = None
    image_encoder: Any = None
    transformer: Any = None
    high_vram: bool = False
    free_mem_gb: float = 0.0
    paths: dict[str, str] = field(default_factory=dict)


_CACHE: dict[str, LoadedModels] = {}


def _ensure_framepack_on_path() -> str:
    root = FRAMEPACK_DIR
    if root not in os.sys.path:
        import sys

        sys.path.insert(0, root)
    return root


def _fit_free_memory_to_pool() -> None:
    pool_mib = os.environ.get("LANGPU_VRAM_MIB")
    if not pool_mib:
        return
    import torch
    import diffusers_helper.memory as memory

    card_free_gb = memory.get_cuda_free_memory_gb
    if getattr(card_free_gb, "pool_mib", None) == pool_mib:
        return
    pool_gb = int(pool_mib) / 1024

    def pool_free_gb(device=None):
        active_gb = torch.cuda.memory_stats(device)["active_bytes.all.current"] / 1024**3
        return min(card_free_gb(device), max(0.0, pool_gb - active_gb))

    pool_free_gb.pool_mib = pool_mib
    memory.get_cuda_free_memory_gb = pool_free_gb


def load_models(cfg, token: str | None, progress: Progress | None = None) -> LoadedModels:
    """Load models the same way official demo_gradio_f1.py / demo_gradio.py do.

    Transformer is bfloat16; VAE, text encoders and SigLIP are float16.
    high_vram is official: free_mem_gb > 60. 24 GB and 48 GB stay on the
    low-VRAM offload path (DynamicSwapInstaller + VAE slicing/tiling).
    """
    key = f"{cfg.variant}:{cfg.transformer_revision()}"
    if key in _CACHE:
        return _CACHE[key]

    _maybe_hf_login(token)
    _ensure_framepack_on_path()
    _fit_free_memory_to_pool()
    if progress:
        progress({"stage": "loading_models", "variant": cfg.variant})

    import torch
    from diffusers import AutoencoderKLHunyuanVideo
    from transformers import CLIPTextModel, CLIPTokenizer, LlamaModel, LlamaTokenizerFast
    from transformers import SiglipImageProcessor, SiglipVisionModel

    from diffusers_helper.memory import DynamicSwapInstaller, get_cuda_free_memory_gb, gpu
    from diffusers_helper.models.hunyuan_video_packed import HunyuanVideoTransformer3DModelPacked

    paths = ensure_snapshots(cfg, token, progress)
    hunyuan = paths["hunyuan_components"]
    siglip = paths["siglip"]
    transformer_dir = paths["transformer"]

    text_encoder = LlamaModel.from_pretrained(
        hunyuan, subfolder="text_encoder", torch_dtype=torch.float16, local_files_only=True
    ).cpu()
    text_encoder_2 = CLIPTextModel.from_pretrained(
        hunyuan, subfolder="text_encoder_2", torch_dtype=torch.float16, local_files_only=True
    ).cpu()
    tokenizer = LlamaTokenizerFast.from_pretrained(hunyuan, subfolder="tokenizer", local_files_only=True)
    tokenizer_2 = CLIPTokenizer.from_pretrained(hunyuan, subfolder="tokenizer_2", local_files_only=True)
    vae = AutoencoderKLHunyuanVideo.from_pretrained(
        hunyuan, subfolder="vae", torch_dtype=torch.float16, local_files_only=True
    ).cpu()
    feature_extractor = SiglipImageProcessor.from_pretrained(
        siglip, subfolder="feature_extractor", local_files_only=True
    )
    image_encoder = SiglipVisionModel.from_pretrained(
        siglip, subfolder="image_encoder", torch_dtype=torch.float16, local_files_only=True
    ).cpu()
    transformer = HunyuanVideoTransformer3DModelPacked.from_pretrained(
        transformer_dir, torch_dtype=torch.bfloat16, local_files_only=True
    ).cpu()

    vae.eval(); text_encoder.eval(); text_encoder_2.eval(); image_encoder.eval(); transformer.eval()

    free_mem_gb = get_cuda_free_memory_gb(gpu)
    high_vram = free_mem_gb > 60
    log.info("Free VRAM %.2f GB; High-VRAM Mode: %s", free_mem_gb, high_vram)

    if not high_vram:
        vae.enable_slicing()
        vae.enable_tiling()

    transformer.high_quality_fp32_output_for_inference = True
    transformer.to(dtype=torch.bfloat16)
    vae.to(dtype=torch.float16)
    image_encoder.to(dtype=torch.float16)
    text_encoder.to(dtype=torch.float16)
    text_encoder_2.to(dtype=torch.float16)

    vae.requires_grad_(False)
    text_encoder.requires_grad_(False)
    text_encoder_2.requires_grad_(False)
    image_encoder.requires_grad_(False)
    transformer.requires_grad_(False)

    if not high_vram:
        DynamicSwapInstaller.install_model(transformer, device=gpu)
        DynamicSwapInstaller.install_model(text_encoder, device=gpu)
    else:
        text_encoder.to(gpu)
        text_encoder_2.to(gpu)
        image_encoder.to(gpu)
        vae.to(gpu)
        transformer.to(gpu)

    loaded = LoadedModels(
        text_encoder=text_encoder,
        text_encoder_2=text_encoder_2,
        tokenizer=tokenizer,
        tokenizer_2=tokenizer_2,
        vae=vae,
        feature_extractor=feature_extractor,
        image_encoder=image_encoder,
        transformer=transformer,
        high_vram=high_vram,
        free_mem_gb=float(free_mem_gb),
        paths=paths,
    )
    _CACHE[key] = loaded
    return loaded


def _maybe_hf_login(token: str | None) -> None:
    """Official hf_login.py only logs in when HF_TOKEN is set. Do not require it."""
    if not token:
        return
    try:
        from huggingface_hub import login

        login(token=token, add_to_git_credential=False)
        log.info("HF login ok (token was provided)")
    except Exception as exc:
        log.warning("HF login failed: %s", redact(str(exc)).splitlines()[0][:200])
