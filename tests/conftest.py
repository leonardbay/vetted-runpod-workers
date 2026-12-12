import os
import sys

# Prefer a local checkout of the pinned GPT-SoVITS tree so config writers can be unit-tested.
if os.path.isdir("/tmp/gpt-sovits-src"):
    os.environ.setdefault("GPT_SOVITS_DIR", "/tmp/gpt-sovits-src")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
