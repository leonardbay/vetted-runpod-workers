import os
import sys

from huggingface_hub import snapshot_download
from huggingface_hub.constants import HF_HUB_CACHE

cache = HF_HUB_CACHE
args = iter(sys.argv[1:])
for arg in args:
    if arg == "--cache-dir":
        cache = os.path.expanduser(next(args))
        continue
    repo, sha = arg.split("@")
    snapshot_download(repo, revision=sha, cache_dir=cache)
    refs = os.path.join(cache, "models--" + repo.replace("/", "--"), "refs")
    os.makedirs(refs, exist_ok=True)
    with open(os.path.join(refs, "main"), "w") as f:
        f.write(sha)
