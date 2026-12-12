"""Headless wrapper around official GPT-SoVITS prep and train scripts (same path as webui.py)."""

from __future__ import annotations

import glob
import json
import logging
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from typing import Any

import yaml

from .config import LORA_SOVITS_VERSIONS, ResolvedConfig
from .models import (
    BERT_DIR,
    HUBERT_DIR,
    SV_PATH,
    gpt_pretrained_rel,
    sovits_pretrained_rel,
)
from .paths import GSV_DIR, model_cache_dir
from .secret_utils import redact

log = logging.getLogger(__name__)

# Official config.py on the pinned SHA.
SOVITS_WEIGHT_ROOT = {
    "v1": "SoVITS_weights",
    "v2": "SoVITS_weights_v2",
    "v3": "SoVITS_weights_v3",
    "v4": "SoVITS_weights_v4",
    "v5dev": "SoVITS_weights_v5dev",
    "v5turbo": "SoVITS_weights_v5turbo",
    "v2Pro": "SoVITS_weights_v2Pro",
    "v2ProPlus": "SoVITS_weights_v2ProPlus",
}
GPT_WEIGHT_ROOT = {
    "v1": "GPT_weights",
    "v2": "GPT_weights_v2",
    "v3": "GPT_weights_v3",
    "v4": "GPT_weights_v4",
    "v5dev": "GPT_weights_v5dev",
    "v5turbo": "GPT_weights_v5turbo",
    "v2Pro": "GPT_weights_v2Pro",
    "v2ProPlus": "GPT_weights_v2ProPlus",
}

LOSS_RE = re.compile(r"(?:train/)?loss\s*[=:]\s*([0-9]+(?:\.[0-9]+)?(?:[eE][+-]?\d+)?)", re.I)
EPOCH_RE = re.compile(r"\bEpoch:?\s*(\d+)\b", re.I)

INFER_LANG = {
    "en": "英文",
    "zh": "中文",
    "ja": "日文",
    "ko": "多语种混合",
    "yue": "多语种混合",
}

DEFAULT_SAMPLE_TEXT = {
    "en": "Hello, this is a short test of the cloned voice.",
    "zh": "你好，这是一段克隆声音的简短测试。",
    "ja": "こんにちは、これは音声クローンの短いテストです。",
    "ko": "안녕하세요, 이것은 복제된 목소리의 짧은 테스트입니다.",
    "yue": "你好，呢段系克隆声音嘅简短测试。",
}


class TrainingError(RuntimeError):
    pass


def gpu_info() -> dict[str, Any]:
    try:
        import torch
        if torch.cuda.is_available():
            p = torch.cuda.get_device_properties(0)
            major, minor = torch.cuda.get_device_capability(0)
            archs = torch.cuda.get_arch_list()
            sm = f"sm_{major}{minor}"
            supported = sm in archs or any(
                a.startswith(f"sm_{major}") and a[3:].isdigit() and int(a[3:]) <= major * 10 + minor
                for a in archs
            )
            count = torch.cuda.device_count()
            return {"gpu": p.name, "vram_gb": round(p.total_memory / 2**30, 1),
                    "compute_capability": f"{major}.{minor}", "supported": bool(supported),
                    "gpu_count": count}
    except Exception:  # pragma: no cover
        pass
    return {"gpu": None, "vram_gb": 0.0, "gpu_count": 0}


def official_batch_size(version: str, vram_gb: float, n_clips: int, explicit: int) -> int:
    """Match webui.set_default, then cap by the number of clips so a tiny set still trains."""
    if explicit and explicit > 0:
        return max(1, min(int(explicit), max(1, n_clips)))
    mem = max(float(vram_gb or 0), 1.0)
    if version in LORA_SOVITS_VERSIONS:
        default = int(mem // 8)
    else:
        default = int(mem // 2)
    default = max(1, default)
    return max(1, min(default, max(1, n_clips)))


def s2_config_rel(version: str) -> str:
    if version in {"v2Pro", "v2ProPlus"}:
        return f"GPT_SoVITS/configs/s2{version}.json"
    return "GPT_SoVITS/configs/s2.json"


def s1_config_rel(version: str) -> str:
    return "GPT_SoVITS/configs/s1longer.yaml" if version == "v1" else "GPT_SoVITS/configs/s1longer-v2.yaml"


def write_s2_config(
    cfg: ResolvedConfig,
    *,
    exp_name: str,
    exp_dir: str,
    tmp_path: str,
    batch_size: int,
    pretrained_s2g: str,
    pretrained_s2d: str,
    is_half: bool,
) -> str:
    src = os.path.join(GSV_DIR, s2_config_rel(cfg.version))
    with open(src, encoding="utf-8") as fh:
        data = json.load(fh)
    if not is_half:
        data["train"]["fp16_run"] = False
        batch_size = max(1, batch_size // 2)
    else:
        data["train"]["fp16_run"] = True
    save_every = max(1, min(cfg.sovits_epochs, 4 if cfg.version not in LORA_SOVITS_VERSIONS else 1))
    data["train"]["batch_size"] = batch_size
    data["train"]["epochs"] = cfg.sovits_epochs
    data["train"]["text_low_lr_rate"] = 0.4
    data["train"]["pretrained_s2G"] = pretrained_s2g
    data["train"]["pretrained_s2D"] = pretrained_s2d
    data["train"]["if_save_latest"] = True
    data["train"]["if_save_every_weights"] = True
    data["train"]["save_every_epoch"] = save_every
    data["train"]["gpu_numbers"] = "0"
    data["train"]["grad_ckpt"] = False
    data["train"]["lora_rank"] = cfg.lora_rank
    data["train"]["seed"] = cfg.seed
    data["model"]["version"] = cfg.version
    data["data"]["exp_dir"] = data["s2_ckpt_dir"] = exp_dir
    data["save_weight_dir"] = os.path.join(GSV_DIR, SOVITS_WEIGHT_ROOT[cfg.version])
    data["name"] = exp_name
    data["version"] = cfg.version
    os.makedirs(os.path.dirname(tmp_path), exist_ok=True)
    os.makedirs(data["save_weight_dir"], exist_ok=True)
    os.makedirs(os.path.join(exp_dir, f"logs_s2_{cfg.version}"), exist_ok=True)
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    return tmp_path


def write_s1_config(
    cfg: ResolvedConfig,
    *,
    exp_name: str,
    exp_dir: str,
    tmp_path: str,
    batch_size: int,
    pretrained_s1: str,
    is_half: bool,
) -> str:
    src = os.path.join(GSV_DIR, s1_config_rel(cfg.version))
    with open(src, encoding="utf-8") as fh:
        data = yaml.load(fh, Loader=yaml.FullLoader)
    if not is_half:
        data["train"]["precision"] = "32"
        batch_size = max(1, batch_size // 2)
    else:
        data["train"]["precision"] = "16-mixed"
    save_every = max(1, min(cfg.gpt_epochs, 5))
    data["train"]["batch_size"] = batch_size
    data["train"]["epochs"] = cfg.gpt_epochs
    data["pretrained_s1"] = pretrained_s1
    data["train"]["save_every_n_epoch"] = save_every
    data["train"]["if_save_every_weights"] = True
    data["train"]["if_save_latest"] = True
    data["train"]["if_dpo"] = False
    data["train"]["half_weights_save_dir"] = os.path.join(GSV_DIR, GPT_WEIGHT_ROOT[cfg.version])
    data["train"]["exp_name"] = exp_name
    data["train"]["seed"] = cfg.seed
    data["train_semantic_path"] = os.path.join(exp_dir, "6-name2semantic.tsv")
    data["train_phoneme_path"] = os.path.join(exp_dir, "2-name2text.txt")
    data["output_dir"] = os.path.join(exp_dir, f"logs_s1_{cfg.version}")
    os.makedirs(os.path.dirname(tmp_path), exist_ok=True)
    os.makedirs(data["train"]["half_weights_save_dir"], exist_ok=True)
    os.makedirs(data["output_dir"], exist_ok=True)
    with open(tmp_path, "w", encoding="utf-8") as fh:
        fh.write(yaml.dump(data, default_flow_style=False))
    return tmp_path


def s2_train_command(config_path: str, version: str) -> list[str]:
    script = "GPT_SoVITS/s2_train_v3_lora.py" if version in LORA_SOVITS_VERSIONS else "GPT_SoVITS/s2_train.py"
    return [sys.executable, "-s", script, "--config", config_path]


def s1_train_command(config_path: str) -> list[str]:
    return [sys.executable, "-s", "GPT_SoVITS/s1_train.py", "--config_file", config_path]


def prep_command(script: str) -> list[str]:
    return [sys.executable, "-s", script]


def prep_env(
    *,
    version: str,
    inp_text: str,
    inp_wav_dir: str,
    exp_name: str,
    opt_dir: str,
    is_half: bool,
    bert_dir: str | None = None,
    hubert_dir: str | None = None,
    sv_path: str | None = None,
    pretrained_s2g: str | None = None,
    s2config_path: str | None = None,
) -> dict[str, str]:
    env = {
        "inp_text": inp_text,
        "inp_wav_dir": inp_wav_dir,
        "exp_name": exp_name,
        "opt_dir": opt_dir,
        "i_part": "0",
        "all_parts": "1",
        "_CUDA_VISIBLE_DEVICES": "0",
        "is_half": str(bool(is_half)),
        "version": version,
        "hz": "25hz",
    }
    if bert_dir:
        env["bert_pretrained_dir"] = bert_dir
    if hubert_dir:
        env["cnhubert_base_dir"] = hubert_dir
    if sv_path:
        env["sv_path"] = sv_path
    if pretrained_s2g:
        env["pretrained_s2G"] = pretrained_s2g
    if s2config_path:
        env["s2config_path"] = s2config_path
    return env


def merge_name2text(opt_dir: str) -> str:
    """Same merge as webui.open1a: part files -> 2-name2text.txt."""
    parts = sorted(glob.glob(os.path.join(opt_dir, "2-name2text-*.txt")))
    opt: list[str] = []
    for p in parts:
        with open(p, encoding="utf-8") as fh:
            opt += [ln for ln in fh.read().strip("\n").split("\n") if ln.strip()]
        os.remove(p)
    dest = os.path.join(opt_dir, "2-name2text.txt")
    with open(dest, "w", encoding="utf-8") as fh:
        fh.write("\n".join(opt) + "\n")
    if not "".join(opt).strip():
        raise TrainingError("1-get-text.py produced an empty 2-name2text.txt")
    return dest


def merge_semantic(opt_dir: str) -> str:
    """Same merge as webui.open1c: part files -> 6-name2semantic.tsv."""
    opt = ["item_name\tsemantic_audio"]
    parts = sorted(glob.glob(os.path.join(opt_dir, "6-name2semantic-*.tsv")))
    for p in parts:
        with open(p, encoding="utf-8") as fh:
            body = fh.read().strip("\n")
            if body:
                opt += [ln for ln in body.split("\n") if ln.strip() and not ln.startswith("item_name")]
        os.remove(p)
    dest = os.path.join(opt_dir, "6-name2semantic.tsv")
    with open(dest, "w", encoding="utf-8") as fh:
        fh.write("\n".join(opt) + "\n")
    if len(opt) <= 1:
        raise TrainingError("3-get-semantic.py produced an empty 6-name2semantic.tsv")
    return dest




def assert_sv_features(exp_dir: str) -> str:
    """Official 2-get-sv.py writes embeddings to 7-sv_cn/ (data_utils.path7).

    The Hub spec mentioned 5.1-sv/, but that path is not used on the pinned SHA.
    """
    sv_dir = os.path.join(exp_dir, "7-sv_cn")
    files = []
    if os.path.isdir(sv_dir):
        files = [n for n in os.listdir(sv_dir) if n.endswith(".pt")]
    if not files:
        found = sorted(os.listdir(exp_dir)) if os.path.isdir(exp_dir) else []
        raise TrainingError(
            "2-get-sv.py finished but 7-sv_cn/ has no .pt embeddings "
            f"(required for v2Pro*). exp_dir entries: {found}"
        )
    return sv_dir


def official_pythonpath(existing: str = "") -> str:
    """PYTHONPATH as the official WebUI sets via site-packages users.pth."""
    needed = [GSV_DIR, os.path.join(GSV_DIR, "GPT_SoVITS"), os.path.join(GSV_DIR, "tools")]
    parts = [p for p in (existing or "").split(":") if p]
    for p in needed:
        if p not in parts:
            parts.insert(0, p)
    return ":".join(parts)


def run_command(cmd: list[str], log_path: str, progress, stage: str, total_steps: int | None = None,
                timeout_s: int | None = None, cwd: str | None = None,
                extra_env: dict[str, str] | None = None) -> dict[str, Any]:
    """Run an official script, stream its log, parse epochs/loss."""
    log.info("launching: %s", redact(" ".join(shlex.quote(c) for c in cmd)))
    env = dict(os.environ)
    env.setdefault("PYTHONUNBUFFERED", "1")
    # Official scripts import `text`, `feature_extractor`, `tools` (see webui.py users.pth).
    env["PYTHONPATH"] = official_pythonpath(env.get("PYTHONPATH", ""))
    if extra_env:
        env.update({k: str(v) for k, v in extra_env.items()})
        if "PYTHONPATH" in extra_env:
            env["PYTHONPATH"] = official_pythonpath(env.get("PYTHONPATH", ""))
    t0 = time.time()
    state = {"step": 0, "loss": None, "last_report": 0.0, "first_step_t": None, "tail": []}
    os.makedirs(os.path.dirname(log_path) or ".", exist_ok=True)

    with open(log_path, "a", encoding="utf-8") as logf:
        logf.write(f"\n# --- {stage} ---\n# cmd: {redact(' '.join(shlex.quote(c) for c in cmd))}\n")
        proc = subprocess.Popen(
            cmd, cwd=cwd or GSV_DIR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            env=env, text=True, bufsize=1, errors="replace",
        )

        def watchdog():
            if timeout_s:
                try:
                    proc.wait(timeout=timeout_s)
                except subprocess.TimeoutExpired:
                    log.error("%s exceeded %ss, terminating", stage, timeout_s)
                    proc.terminate()
                    try:
                        proc.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        proc.kill()

        threading.Thread(target=watchdog, daemon=True).start()
        stop_hb = threading.Event()

        def heartbeat():
            while not stop_hb.wait(60):
                if proc.poll() is not None:
                    return
                now = time.time()
                if now - state["last_report"] < 55:
                    continue
                state["last_report"] = now
                payload = {"stage": stage, "heartbeat_s": round(now - t0),
                           "last_log": (state["tail"] or [""])[-1][:300]}
                if state["step"]:
                    payload["epoch"] = state["step"]
                if state["loss"] is not None:
                    payload["loss"] = state["loss"]
                try:
                    progress(payload)
                except Exception:
                    log.debug("heartbeat progress failed", exc_info=True)

        threading.Thread(target=heartbeat, daemon=True).start()
        buf = ""
        try:
            while True:
                ch = proc.stdout.read(1)
                if ch == "" and proc.poll() is not None:
                    break
                if ch not in ("\n", "\r"):
                    buf += ch
                    continue
                line, buf = redact(buf), ""
                if not line.strip():
                    continue
                logf.write(line + "\n")
                logf.flush()
                state["tail"] = (state["tail"] + [line])[-80:]
                now = time.time()
                lm = LOSS_RE.search(line)
                if lm:
                    try:
                        state["loss"] = float(lm.group(1))
                    except ValueError:
                        pass
                em = EPOCH_RE.search(line)
                if em:
                    state["step"] = int(em.group(1))
                    if state["first_step_t"] is None:
                        state["first_step_t"] = time.time()
                    if now - state["last_report"] > 15:
                        state["last_report"] = now
                        payload = {"stage": stage, "epoch": state["step"]}
                        if total_steps:
                            payload["total_epochs"] = total_steps
                        if state["loss"] is not None:
                            payload["loss"] = state["loss"]
                        progress(payload)
                else:
                    log.info("gsv[%s]: %s", stage, line[:500])
                if now - state["last_report"] > 60:
                    state["last_report"] = now
                    payload = {"stage": stage, "heartbeat_s": round(now - t0),
                               "last_log": (state["tail"] or [""])[-1][:300]}
                    if state["step"]:
                        payload["epoch"] = state["step"]
                    if state["loss"] is not None:
                        payload["loss"] = state["loss"]
                    progress(payload)
        finally:
            stop_hb.set()
        rc = proc.wait()
    elapsed = time.time() - t0
    if rc != 0:
        tail = "\n".join(state["tail"][-25:])
        raise TrainingError(f"{stage} exited with code {rc}. Last log lines:\n{tail[-3000:]}")
    train_s = (time.time() - state["first_step_t"]) if state["first_step_t"] else None
    return {"epochs_seen": state["step"], "final_loss": state["loss"],
            "total_seconds": round(elapsed, 1),
            "train_loop_seconds": round(train_s, 1) if train_s else None}


def find_sovits_weight(version: str, exp_name: str) -> str | None:
    root = os.path.join(GSV_DIR, SOVITS_WEIGHT_ROOT[version])
    # Official savee() writes {exp_name}_e{epoch}_s{step}.pth
    matches = sorted(glob.glob(os.path.join(root, f"{exp_name}_e*.pth")), key=os.path.getmtime)
    if matches:
        return matches[-1]
    matches = sorted(glob.glob(os.path.join(root, "*.pth")), key=os.path.getmtime)
    return matches[-1] if matches else None


def find_gpt_weight(version: str, exp_name: str) -> str | None:
    root = os.path.join(GSV_DIR, GPT_WEIGHT_ROOT[version])
    # Official s1 callback writes {exp_name}-e{epoch}.ckpt
    matches = sorted(glob.glob(os.path.join(root, f"{exp_name}-e*.ckpt")), key=os.path.getmtime)
    if matches:
        return matches[-1]
    matches = sorted(glob.glob(os.path.join(root, "*.ckpt")), key=os.path.getmtime)
    return matches[-1] if matches else None


def prepare_features(cfg: ResolvedConfig, *, inp_text: str, inp_wav_dir: str,
                     exp_name: str, exp_dir: str, is_half: bool,
                     log_path: str, progress, timeout_s: int | None) -> dict[str, Any]:
    cache = model_cache_dir()
    bert = os.path.join(cache, BERT_DIR)
    hubert = os.path.join(cache, HUBERT_DIR)
    s2g = os.path.join(cache, sovits_pretrained_rel(cfg.version))
    sv = os.path.join(cache, SV_PATH)
    s2cfg = os.path.join(GSV_DIR, s2_config_rel(cfg.version))
    os.makedirs(exp_dir, exist_ok=True)
    timing: dict[str, Any] = {}

    progress({"stage": "prepare_text"})
    env = prep_env(version=cfg.version, inp_text=inp_text, inp_wav_dir=inp_wav_dir,
                   exp_name=exp_name, opt_dir=exp_dir, is_half=is_half, bert_dir=bert)
    timing["get_text"] = run_command(
        prep_command("GPT_SoVITS/prepare_datasets/1-get-text.py"),
        log_path, progress, "prepare_text", timeout_s=timeout_s, extra_env=env,
    )
    merge_name2text(exp_dir)

    progress({"stage": "prepare_hubert"})
    env = prep_env(version=cfg.version, inp_text=inp_text, inp_wav_dir=inp_wav_dir,
                   exp_name=exp_name, opt_dir=exp_dir, is_half=is_half,
                   hubert_dir=hubert, sv_path=sv)
    timing["get_hubert"] = run_command(
        prep_command("GPT_SoVITS/prepare_datasets/2-get-hubert-wav32k.py"),
        log_path, progress, "prepare_hubert", timeout_s=timeout_s, extra_env=env,
    )
    if cfg.needs_sv:
        progress({"stage": "prepare_sv"})
        timing["get_sv"] = run_command(
            prep_command("GPT_SoVITS/prepare_datasets/2-get-sv.py"),
            log_path, progress, "prepare_sv", timeout_s=timeout_s, extra_env=env,
        )
        assert_sv_features(exp_dir)

    progress({"stage": "prepare_semantic"})
    env = prep_env(version=cfg.version, inp_text=inp_text, inp_wav_dir=inp_wav_dir,
                   exp_name=exp_name, opt_dir=exp_dir, is_half=is_half,
                   pretrained_s2g=s2g, s2config_path=s2cfg)
    timing["get_semantic"] = run_command(
        prep_command("GPT_SoVITS/prepare_datasets/3-get-semantic.py"),
        log_path, progress, "prepare_semantic", timeout_s=timeout_s, extra_env=env,
    )
    merge_semantic(exp_dir)
    return timing


def maybe_infer_sample(cfg: ResolvedConfig, *, gpt_path: str, sovits_path: str,
                       ref_wav: str, ref_text: str, out_dir: str,
                       log_path: str, progress, timeout_s: int | None) -> str | None:
    if cfg.num_samples <= 0:
        return None
    os.makedirs(out_dir, exist_ok=True)
    ref_txt = os.path.join(out_dir, "ref.txt")
    tgt_txt = os.path.join(out_dir, "target.txt")
    with open(ref_txt, "w", encoding="utf-8") as fh:
        fh.write(ref_text.strip() + "\n")
    sample_text = cfg.sample_text.strip() or DEFAULT_SAMPLE_TEXT.get(cfg.language, DEFAULT_SAMPLE_TEXT["en"])
    with open(tgt_txt, "w", encoding="utf-8") as fh:
        fh.write(sample_text + "\n")
    lang = INFER_LANG.get(cfg.language, "英文")
    # inference_cli ref_language only accepts 中文/英文/日文
    ref_lang = lang if lang in {"中文", "英文", "日文"} else "英文"
    tgt_lang = lang if lang in {"中文", "英文", "日文", "中英混合", "日英混合", "多语种混合"} else "英文"
    cmd = [
        sys.executable, "-s", "GPT_SoVITS/inference_cli.py",
        "--gpt_model", gpt_path,
        "--sovits_model", sovits_path,
        "--ref_audio", ref_wav,
        "--ref_text", ref_txt,
        "--ref_language", ref_lang,
        "--target_text", tgt_txt,
        "--target_language", tgt_lang,
        "--output_path", out_dir,
    ]
    progress({"stage": "sampling"})
    run_command(cmd, log_path, progress, "sampling", timeout_s=timeout_s or 300)
    wav = os.path.join(out_dir, "output.wav")
    return wav if os.path.isfile(wav) else None


def copy_weights(sovits_src: str | None, gpt_src: str | None, run_dir: str, output_name: str) -> dict[str, str]:
    os.makedirs(run_dir, exist_ok=True)
    out: dict[str, str] = {}
    if sovits_src:
        dest = os.path.join(run_dir, f"{output_name}.pth")
        shutil.copy2(sovits_src, dest)
        out["sovits"] = dest
    if gpt_src:
        dest = os.path.join(run_dir, f"{output_name}.ckpt")
        shutil.copy2(gpt_src, dest)
        out["gpt"] = dest
    return out
