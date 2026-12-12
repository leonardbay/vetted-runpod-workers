"""Headless wrapper around official FramePack worker() sampling loops.

Faithful to demo_gradio_f1.py (default) and demo_gradio.py (variant=original)
at SHA 97fe5dbe06ac1f337ece08935b1076a35eefeeb9. Gradio is never imported or
launched. The sampler, bucket resize, dtypes and offload path are unchanged.
"""

from __future__ import annotations

import logging
import os
import traceback
from typing import Any, Callable

import numpy as np
from PIL import Image

from .config import latent_sections
from .models import LoadedModels, _ensure_framepack_on_path
from .paths import DEFAULT_RESOLUTION, FPS, FRAMEPACK_DIR, VARIANT_F1
from .secret_utils import redact

log = logging.getLogger(__name__)

Progress = Callable[[dict], None]


class GenerateError(RuntimeError):
    pass


def gpu_info() -> dict[str, Any]:
    info: dict[str, Any] = {"gpu": False}
    try:
        import torch

        if not torch.cuda.is_available():
            return info
        props = torch.cuda.get_device_properties(0)
        info.update({
            "gpu": True,
            "name": torch.cuda.get_device_name(0),
            "total_memory_gb": round(props.total_memory / 2**30, 2),
            "cuda": torch.version.cuda,
        })
    except Exception as exc:
        info["error"] = redact(str(exc)).splitlines()[0][:200]
    return info


def generate_video(
    cfg,
    input_image: np.ndarray,
    output_path: str,
    models: LoadedModels,
    progress: Progress | None = None,
) -> str:
    """Run official worker() logic and write a 30 fps MP4 to output_path."""
    _ensure_framepack_on_path()
    if input_image is None or not isinstance(input_image, np.ndarray):
        raise GenerateError("No input image")
    os.makedirs(os.path.dirname(os.path.abspath(output_path)) or ".", exist_ok=True)

    if cfg.variant == VARIANT_F1:
        path = _worker_f1(cfg, input_image, output_path, models, progress)
    else:
        path = _worker_original(cfg, input_image, output_path, models, progress)
    if not path or not os.path.isfile(path) or os.path.getsize(path) <= 0:
        raise GenerateError("worker() finished without writing a non-empty MP4")
    if os.path.realpath(path) != os.path.realpath(output_path):
        import shutil

        shutil.copy2(path, output_path)
        return output_path
    return path


def _progress(progress: Progress | None, payload: dict) -> None:
    if progress:
        try:
            progress(payload)
        except Exception as exc:
            log.debug("progress callback failed: %s", exc)


def _worker_f1(cfg, input_image, output_path, models: LoadedModels, progress: Progress | None) -> str:
    """Official demo_gradio_f1.py worker(), minus Gradio stream / preview HTML."""
    import einops
    import torch
    from diffusers_helper.bucket_tools import find_nearest_bucket
    from diffusers_helper.clip_vision import hf_clip_vision_encode
    from diffusers_helper.hunyuan import encode_prompt_conds, vae_decode, vae_encode, vae_decode_fake
    from diffusers_helper.memory import (
        gpu,
        load_model_as_complete,
        move_model_to_device_with_memory_preservation,
        offload_model_from_device_for_memory_preservation,
        fake_diffusers_current_device,
        unload_complete_models,
    )
    from diffusers_helper.pipelines.k_diffusion_hunyuan import sample_hunyuan
    from diffusers_helper.utils import crop_or_pad_yield_mask, resize_and_center_crop, save_bcthw_as_mp4, soft_append_bcthw

    text_encoder = models.text_encoder
    text_encoder_2 = models.text_encoder_2
    tokenizer = models.tokenizer
    tokenizer_2 = models.tokenizer_2
    vae = models.vae
    feature_extractor = models.feature_extractor
    image_encoder = models.image_encoder
    transformer = models.transformer
    high_vram = models.high_vram
    prompt = cfg.prompt
    n_prompt = cfg.n_prompt or ""
    seed = int(cfg.seed)
    total_second_length = float(cfg.total_second_length)
    latent_window_size = int(cfg.latent_window_size)
    steps = int(cfg.steps)
    cfg_scale = float(cfg.cfg)
    gs = float(cfg.gs)
    rs = float(cfg.rs)
    gpu_memory_preservation = float(cfg.gpu_memory_preservation)
    use_teacache = bool(cfg.use_teacache)
    mp4_crf = int(cfg.mp4_crf)

    total_latent_sections = latent_sections(total_second_length, latent_window_size)
    last_file = None

    try:
        if not high_vram:
            unload_complete_models(text_encoder, text_encoder_2, image_encoder, vae, transformer)

        _progress(progress, {"stage": "text_encoding"})
        if not high_vram:
            fake_diffusers_current_device(text_encoder, gpu)
            load_model_as_complete(text_encoder_2, target_device=gpu)

        llama_vec, clip_l_pooler = encode_prompt_conds(prompt, text_encoder, text_encoder_2, tokenizer, tokenizer_2)
        if cfg_scale == 1:
            llama_vec_n, clip_l_pooler_n = torch.zeros_like(llama_vec), torch.zeros_like(clip_l_pooler)
        else:
            llama_vec_n, clip_l_pooler_n = encode_prompt_conds(n_prompt, text_encoder, text_encoder_2, tokenizer, tokenizer_2)

        llama_vec, llama_attention_mask = crop_or_pad_yield_mask(llama_vec, length=512)
        llama_vec_n, llama_attention_mask_n = crop_or_pad_yield_mask(llama_vec_n, length=512)

        _progress(progress, {"stage": "image_processing"})
        H, W, C = input_image.shape
        height, width = find_nearest_bucket(H, W, resolution=DEFAULT_RESOLUTION)
        input_image_np = resize_and_center_crop(input_image, target_width=width, target_height=height)
        preview_png = os.path.splitext(output_path)[0] + "_input.png"
        Image.fromarray(input_image_np).save(preview_png)

        input_image_pt = torch.from_numpy(input_image_np).float() / 127.5 - 1
        input_image_pt = input_image_pt.permute(2, 0, 1)[None, :, None]

        _progress(progress, {"stage": "vae_encoding"})
        if not high_vram:
            load_model_as_complete(vae, target_device=gpu)
        start_latent = vae_encode(input_image_pt, vae)

        _progress(progress, {"stage": "clip_vision"})
        if not high_vram:
            load_model_as_complete(image_encoder, target_device=gpu)
        image_encoder_output = hf_clip_vision_encode(input_image_np, feature_extractor, image_encoder)
        image_encoder_last_hidden_state = image_encoder_output.last_hidden_state

        llama_vec = llama_vec.to(transformer.dtype)
        llama_vec_n = llama_vec_n.to(transformer.dtype)
        clip_l_pooler = clip_l_pooler.to(transformer.dtype)
        clip_l_pooler_n = clip_l_pooler_n.to(transformer.dtype)
        image_encoder_last_hidden_state = image_encoder_last_hidden_state.to(transformer.dtype)

        _progress(progress, {"stage": "sampling", "sections": total_latent_sections})
        rnd = torch.Generator("cpu").manual_seed(seed)
        history_latents = torch.zeros(size=(1, 16, 16 + 2 + 1, height // 8, width // 8), dtype=torch.float32).cpu()
        history_pixels = None
        history_latents = torch.cat([history_latents, start_latent.to(history_latents)], dim=2)
        total_generated_latent_frames = 1

        for section_index in range(total_latent_sections):
            log.info("section_index = %s, total_latent_sections = %s", section_index, total_latent_sections)
            if not high_vram:
                unload_complete_models()
                move_model_to_device_with_memory_preservation(
                    transformer, target_device=gpu, preserved_memory_gb=gpu_memory_preservation
                )
            if use_teacache:
                transformer.initialize_teacache(enable_teacache=True, num_steps=steps)
            else:
                transformer.initialize_teacache(enable_teacache=False)

            def callback(d, _steps=steps, _section=section_index):
                current_step = d["i"] + 1
                _progress(progress, {
                    "stage": "sampling",
                    "section": _section + 1,
                    "sections": total_latent_sections,
                    "step": current_step,
                    "steps": _steps,
                })
                # Keep the official fake-decode in the callback so the
                # sampling path matches demo_gradio_f1.py even though we
                # do not display a Gradio preview.
                _ = vae_decode_fake(d["denoised"])
                _ = einops  # imported for official-callback parity
                return

            indices = torch.arange(0, sum([1, 16, 2, 1, latent_window_size])).unsqueeze(0)
            clean_latent_indices_start, clean_latent_4x_indices, clean_latent_2x_indices, clean_latent_1x_indices, latent_indices = indices.split(
                [1, 16, 2, 1, latent_window_size], dim=1
            )
            clean_latent_indices = torch.cat([clean_latent_indices_start, clean_latent_1x_indices], dim=1)
            clean_latents_4x, clean_latents_2x, clean_latents_1x = history_latents[:, :, -sum([16, 2, 1]):, :, :].split([16, 2, 1], dim=2)
            clean_latents = torch.cat([start_latent.to(history_latents), clean_latents_1x], dim=2)

            generated_latents = sample_hunyuan(
                transformer=transformer,
                sampler="unipc",
                width=width,
                height=height,
                frames=latent_window_size * 4 - 3,
                real_guidance_scale=cfg_scale,
                distilled_guidance_scale=gs,
                guidance_rescale=rs,
                num_inference_steps=steps,
                generator=rnd,
                prompt_embeds=llama_vec,
                prompt_embeds_mask=llama_attention_mask,
                prompt_poolers=clip_l_pooler,
                negative_prompt_embeds=llama_vec_n,
                negative_prompt_embeds_mask=llama_attention_mask_n,
                negative_prompt_poolers=clip_l_pooler_n,
                device=gpu,
                dtype=torch.bfloat16,
                image_embeddings=image_encoder_last_hidden_state,
                latent_indices=latent_indices,
                clean_latents=clean_latents,
                clean_latent_indices=clean_latent_indices,
                clean_latents_2x=clean_latents_2x,
                clean_latent_2x_indices=clean_latent_2x_indices,
                clean_latents_4x=clean_latents_4x,
                clean_latent_4x_indices=clean_latent_4x_indices,
                callback=callback,
            )

            total_generated_latent_frames += int(generated_latents.shape[2])
            history_latents = torch.cat([history_latents, generated_latents.to(history_latents)], dim=2)

            if not high_vram:
                offload_model_from_device_for_memory_preservation(transformer, target_device=gpu, preserved_memory_gb=8)
                load_model_as_complete(vae, target_device=gpu)

            real_history_latents = history_latents[:, :, -total_generated_latent_frames:, :, :]
            if history_pixels is None:
                history_pixels = vae_decode(real_history_latents, vae).cpu()
            else:
                section_latent_frames = latent_window_size * 2
                overlapped_frames = latent_window_size * 4 - 3
                current_pixels = vae_decode(real_history_latents[:, :, -section_latent_frames:], vae).cpu()
                history_pixels = soft_append_bcthw(history_pixels, current_pixels, overlapped_frames)

            if not high_vram:
                unload_complete_models()

            save_bcthw_as_mp4(history_pixels, output_path, fps=FPS, crf=mp4_crf)
            last_file = output_path
            log.info(
                "Decoded. Current latent shape %s; pixel shape %s",
                tuple(real_history_latents.shape),
                tuple(history_pixels.shape),
            )
        return last_file
    except Exception as exc:
        log.error("F1 worker failed: %s", redact(traceback.format_exc()))
        if not high_vram:
            try:
                unload_complete_models(text_encoder, text_encoder_2, image_encoder, vae, transformer)
            except Exception:
                pass
        raise GenerateError(redact(str(exc)).splitlines()[0][:500]) from exc


def _worker_original(cfg, input_image, output_path, models: LoadedModels, progress: Progress | None) -> str:
    """Official demo_gradio.py worker() (inverted I2V), minus Gradio."""
    import einops
    import torch
    from diffusers_helper.bucket_tools import find_nearest_bucket
    from diffusers_helper.clip_vision import hf_clip_vision_encode
    from diffusers_helper.hunyuan import encode_prompt_conds, vae_decode, vae_encode, vae_decode_fake
    from diffusers_helper.memory import (
        gpu,
        load_model_as_complete,
        move_model_to_device_with_memory_preservation,
        offload_model_from_device_for_memory_preservation,
        fake_diffusers_current_device,
        unload_complete_models,
    )
    from diffusers_helper.pipelines.k_diffusion_hunyuan import sample_hunyuan
    from diffusers_helper.utils import crop_or_pad_yield_mask, resize_and_center_crop, save_bcthw_as_mp4, soft_append_bcthw

    text_encoder = models.text_encoder
    text_encoder_2 = models.text_encoder_2
    tokenizer = models.tokenizer
    tokenizer_2 = models.tokenizer_2
    vae = models.vae
    feature_extractor = models.feature_extractor
    image_encoder = models.image_encoder
    transformer = models.transformer
    high_vram = models.high_vram
    prompt = cfg.prompt
    n_prompt = cfg.n_prompt or ""
    seed = int(cfg.seed)
    total_second_length = float(cfg.total_second_length)
    latent_window_size = int(cfg.latent_window_size)
    steps = int(cfg.steps)
    cfg_scale = float(cfg.cfg)
    gs = float(cfg.gs)
    rs = float(cfg.rs)
    gpu_memory_preservation = float(cfg.gpu_memory_preservation)
    use_teacache = bool(cfg.use_teacache)
    mp4_crf = int(cfg.mp4_crf)

    total_latent_sections = latent_sections(total_second_length, latent_window_size)
    last_file = None

    try:
        if not high_vram:
            unload_complete_models(text_encoder, text_encoder_2, image_encoder, vae, transformer)

        _progress(progress, {"stage": "text_encoding"})
        if not high_vram:
            fake_diffusers_current_device(text_encoder, gpu)
            load_model_as_complete(text_encoder_2, target_device=gpu)

        llama_vec, clip_l_pooler = encode_prompt_conds(prompt, text_encoder, text_encoder_2, tokenizer, tokenizer_2)
        if cfg_scale == 1:
            llama_vec_n, clip_l_pooler_n = torch.zeros_like(llama_vec), torch.zeros_like(clip_l_pooler)
        else:
            llama_vec_n, clip_l_pooler_n = encode_prompt_conds(n_prompt, text_encoder, text_encoder_2, tokenizer, tokenizer_2)

        llama_vec, llama_attention_mask = crop_or_pad_yield_mask(llama_vec, length=512)
        llama_vec_n, llama_attention_mask_n = crop_or_pad_yield_mask(llama_vec_n, length=512)

        _progress(progress, {"stage": "image_processing"})
        H, W, C = input_image.shape
        height, width = find_nearest_bucket(H, W, resolution=DEFAULT_RESOLUTION)
        input_image_np = resize_and_center_crop(input_image, target_width=width, target_height=height)
        preview_png = os.path.splitext(output_path)[0] + "_input.png"
        Image.fromarray(input_image_np).save(preview_png)

        input_image_pt = torch.from_numpy(input_image_np).float() / 127.5 - 1
        input_image_pt = input_image_pt.permute(2, 0, 1)[None, :, None]

        _progress(progress, {"stage": "vae_encoding"})
        if not high_vram:
            load_model_as_complete(vae, target_device=gpu)
        start_latent = vae_encode(input_image_pt, vae)

        _progress(progress, {"stage": "clip_vision"})
        if not high_vram:
            load_model_as_complete(image_encoder, target_device=gpu)
        image_encoder_output = hf_clip_vision_encode(input_image_np, feature_extractor, image_encoder)
        image_encoder_last_hidden_state = image_encoder_output.last_hidden_state

        llama_vec = llama_vec.to(transformer.dtype)
        llama_vec_n = llama_vec_n.to(transformer.dtype)
        clip_l_pooler = clip_l_pooler.to(transformer.dtype)
        clip_l_pooler_n = clip_l_pooler_n.to(transformer.dtype)
        image_encoder_last_hidden_state = image_encoder_last_hidden_state.to(transformer.dtype)

        _progress(progress, {"stage": "sampling", "sections": total_latent_sections})
        rnd = torch.Generator("cpu").manual_seed(seed)
        num_frames = latent_window_size * 4 - 3
        history_latents = torch.zeros(size=(1, 16, 1 + 2 + 16, height // 8, width // 8), dtype=torch.float32).cpu()
        history_pixels = None
        total_generated_latent_frames = 0

        latent_paddings = list(reversed(range(total_latent_sections)))
        if total_latent_sections > 4:
            # Official trick from demo_gradio.py when total_latent_sections > 4.
            latent_paddings = [3] + [2] * (total_latent_sections - 3) + [1, 0]

        for latent_padding in latent_paddings:
            is_last_section = latent_padding == 0
            latent_padding_size = latent_padding * latent_window_size
            log.info("latent_padding_size = %s, is_last_section = %s", latent_padding_size, is_last_section)

            indices = torch.arange(0, sum([1, latent_padding_size, latent_window_size, 1, 2, 16])).unsqueeze(0)
            (
                clean_latent_indices_pre,
                blank_indices,
                latent_indices,
                clean_latent_indices_post,
                clean_latent_2x_indices,
                clean_latent_4x_indices,
            ) = indices.split([1, latent_padding_size, latent_window_size, 1, 2, 16], dim=1)
            clean_latent_indices = torch.cat([clean_latent_indices_pre, clean_latent_indices_post], dim=1)

            clean_latents_pre = start_latent.to(history_latents)
            clean_latents_post, clean_latents_2x, clean_latents_4x = history_latents[:, :, :1 + 2 + 16, :, :].split([1, 2, 16], dim=2)
            clean_latents = torch.cat([clean_latents_pre, clean_latents_post], dim=2)

            if not high_vram:
                unload_complete_models()
                move_model_to_device_with_memory_preservation(
                    transformer, target_device=gpu, preserved_memory_gb=gpu_memory_preservation
                )
            if use_teacache:
                transformer.initialize_teacache(enable_teacache=True, num_steps=steps)
            else:
                transformer.initialize_teacache(enable_teacache=False)

            def callback(d, _steps=steps):
                current_step = d["i"] + 1
                _progress(progress, {"stage": "sampling", "step": current_step, "steps": _steps})
                _ = vae_decode_fake(d["denoised"])
                _ = einops
                return

            generated_latents = sample_hunyuan(
                transformer=transformer,
                sampler="unipc",
                width=width,
                height=height,
                frames=num_frames,
                real_guidance_scale=cfg_scale,
                distilled_guidance_scale=gs,
                guidance_rescale=rs,
                num_inference_steps=steps,
                generator=rnd,
                prompt_embeds=llama_vec,
                prompt_embeds_mask=llama_attention_mask,
                prompt_poolers=clip_l_pooler,
                negative_prompt_embeds=llama_vec_n,
                negative_prompt_embeds_mask=llama_attention_mask_n,
                negative_prompt_poolers=clip_l_pooler_n,
                device=gpu,
                dtype=torch.bfloat16,
                image_embeddings=image_encoder_last_hidden_state,
                latent_indices=latent_indices,
                clean_latents=clean_latents,
                clean_latent_indices=clean_latent_indices,
                clean_latents_2x=clean_latents_2x,
                clean_latent_2x_indices=clean_latent_2x_indices,
                clean_latents_4x=clean_latents_4x,
                clean_latent_4x_indices=clean_latent_4x_indices,
                callback=callback,
            )

            if is_last_section:
                generated_latents = torch.cat([start_latent.to(generated_latents), generated_latents], dim=2)

            total_generated_latent_frames += int(generated_latents.shape[2])
            history_latents = torch.cat([generated_latents.to(history_latents), history_latents], dim=2)

            if not high_vram:
                offload_model_from_device_for_memory_preservation(transformer, target_device=gpu, preserved_memory_gb=8)
                load_model_as_complete(vae, target_device=gpu)

            real_history_latents = history_latents[:, :, :total_generated_latent_frames, :, :]
            if history_pixels is None:
                history_pixels = vae_decode(real_history_latents, vae).cpu()
            else:
                section_latent_frames = (latent_window_size * 2 + 1) if is_last_section else (latent_window_size * 2)
                overlapped_frames = latent_window_size * 4 - 3
                current_pixels = vae_decode(real_history_latents[:, :, :section_latent_frames], vae).cpu()
                history_pixels = soft_append_bcthw(current_pixels, history_pixels, overlapped_frames)

            if not high_vram:
                unload_complete_models()

            save_bcthw_as_mp4(history_pixels, output_path, fps=FPS, crf=mp4_crf)
            last_file = output_path
            log.info(
                "Decoded. Current latent shape %s; pixel shape %s",
                tuple(real_history_latents.shape),
                tuple(history_pixels.shape),
            )
            if is_last_section:
                break
        return last_file
    except Exception as exc:
        log.error("original worker failed: %s", redact(traceback.format_exc()))
        if not high_vram:
            try:
                unload_complete_models(text_encoder, text_encoder_2, image_encoder, vae, transformer)
            except Exception:
                pass
        raise GenerateError(redact(str(exc)).splitlines()[0][:500]) from exc


# Silence unused import linters that do not see FRAMEPACK_DIR usage above.
_ = FRAMEPACK_DIR
