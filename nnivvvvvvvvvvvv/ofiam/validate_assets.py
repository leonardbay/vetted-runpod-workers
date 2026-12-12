from __future__ import annotations

import json
import os
from pathlib import Path


ROOTS = (Path("/runpod-volume/models"), Path("/comfyui/models"))
MANIFEST = Path("/opt/ofmia/asset_manifest.json")


def exists(relative_path: str) -> bool:
    return any((root / relative_path).is_file() for root in ROOTS)


def main() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    missing = [item for item in manifest["required"] if not exists(item)]
    loras = manifest["private_loras"]
    available_loras = sum(exists(f"loras/{name}") for name in loras)

    if missing:
        print("OFMIA asset check: missing required files:")
        for item in missing:
            print(f"  - models/{item}")
    else:
        print("OFMIA asset check: base Krea2 assets found")

    print(f"OFMIA asset check: {available_loras}/{len(loras)} private LoRAs found")
    strict = os.environ.get("OFMIA_STRICT_ASSETS", "false").lower() in {"1", "true", "yes"}
    if strict and (missing or available_loras == 0):
        raise SystemExit("OFMIA_STRICT_ASSETS is enabled and required assets are missing")


if __name__ == "__main__":
    main()

