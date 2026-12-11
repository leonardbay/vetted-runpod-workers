"""TokenSpeed server lifecycle: launch, readiness, and crash detection."""

import collections
import logging
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

from src import config

logger = logging.getLogger("worker-tokenspeed")

READINESS_URL = f"{config.SERVER_URL}/readiness"

_process: subprocess.Popen | None = None
_log_tail: collections.deque[str] = collections.deque(maxlen=200)


def _pump_logs(pipe) -> None:
    """Echo server output to worker logs and keep a tail for error reports."""
    for raw in iter(pipe.readline, b""):
        line = raw.decode("utf-8", errors="replace").rstrip()
        _log_tail.append(line)
        print(line, flush=True)
    pipe.close()


def _watch_process(proc: subprocess.Popen) -> None:
    """If the server dies after startup, exit so Runpod replaces the worker."""
    proc.wait()
    logger.error(
        "tokenspeed server exited unexpectedly with code %s; terminating worker",
        proc.returncode,
    )
    os._exit(1)


def _tail(n: int = 50) -> str:
    return "\n".join(list(_log_tail)[-n:])


# TokenSpeed 0.1.0's published kernel wheels are compiled for sm_100a/sm_103a
# (B200/B300) only. Fail fast with a clear message instead of a cryptic
# "no kernel image is available" crash during model warmup.
_SUPPORTED_COMPUTE_CAPS = ("10.0", "10.3")


def _check_gpu() -> None:
    try:
        info = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,driver_version,compute_cap,memory.total",
                "--format=csv,noheader",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        gpu_info = info.stdout.strip() or info.stderr.strip()
        logger.info("GPU info: %s", gpu_info)
    except (OSError, subprocess.SubprocessError) as err:
        logger.warning("could not query GPU info: %s", err)
        return

    if os.getenv("ALLOW_UNSUPPORTED_GPU", "").lower() in ("1", "true", "yes"):
        return

    caps = [line.split(",")[2].strip() for line in info.stdout.strip().splitlines() if line.count(",") >= 3]
    unsupported = [c for c in caps if c not in _SUPPORTED_COMPUTE_CAPS]
    if unsupported:
        raise RuntimeError(
            f"Unsupported GPU (compute capability {', '.join(unsupported)}). "
            "TokenSpeed 0.1.0 ships kernels for NVIDIA B200/B300 "
            "(compute capability 10.0/10.3) only — deploy on the B200 pool. "
            "Set ALLOW_UNSUPPORTED_GPU=true to bypass this check."
        )


def start() -> None:
    """Launch `tokenspeed serve` and block until the gateway reports ready."""
    global _process

    _check_gpu()
    cmd = config.build_serve_command()
    logger.info("launching: %s", " ".join(cmd))

    _process = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=config.runtime_env(),
    )
    threading.Thread(target=_pump_logs, args=(_process.stdout,), daemon=True).start()

    deadline = time.monotonic() + config.SERVER_STARTUP_TIMEOUT
    while time.monotonic() < deadline:
        if _process.poll() is not None:
            raise RuntimeError(
                f"tokenspeed server exited with code {_process.returncode} "
                f"during startup.\nLast log lines:\n{_tail()}"
            )
        try:
            with urllib.request.urlopen(READINESS_URL, timeout=5) as resp:
                if resp.status == 200:
                    logger.info("tokenspeed server ready at %s", config.SERVER_URL)
                    threading.Thread(
                        target=_watch_process, args=(_process,), daemon=True
                    ).start()
                    return
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(2)

    _process.terminate()
    raise RuntimeError(
        f"tokenspeed server did not become ready within "
        f"{config.SERVER_STARTUP_TIMEOUT}s.\nLast log lines:\n{_tail()}"
    )
