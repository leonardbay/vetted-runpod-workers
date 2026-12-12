import os
import sys

from huggingface_hub import snapshot_download
from huggingface_hub.constants import HF_HUB_CACHE

for pin in sys.argv[1:]:
    repo, sha = pin.split("@")
    snapshot_download(repo, revision=sha)
    refs = os.path.join(HF_HUB_CACHE, "models--" + repo.replace("/", "--"), "refs")
    os.makedirs(refs, exist_ok=True)
    with open(os.path.join(refs, "main"), "w") as f:
        f.write(sha)
