import json
import re
import sys

ref = json.load(open(sys.argv[1]))
base = json.load(open(sys.argv[2])) if len(sys.argv) > 2 and sys.argv[2] != "-" else {"dists": []}
source = sys.argv[3] if len(sys.argv) > 3 else ""

in_base = {(d["key"], d["version"]) for d in base.get("dists", [])}
glibc = re.match(r"glibc-(\d+)\.(\d+)", ref.get("glibc", ""))
platform = "x86_64-manylinux_2_%d" % max(17, min(40, int(glibc.group(2)))) if glibc else "x86_64-manylinux_2_28"
python = re.match(r"\d+\.\d+(\.\d+)?", ref["version"]).group(0)

pins, skipped, indexes = [], [], set()
for d in sorted(ref["dists"], key=lambda d: d["key"]):
    if d["installer"] not in ("pip", "uv"):
        continue
    if (d["key"], d["version"]) in in_base:
        continue
    url = d.get("direct_url")
    if url:
        vcs = url.get("vcs_info")
        m = re.match(r"(?:git\+)?https://github\.com/([^/]+)/([^/@]+?)(?:\.git)?$", url.get("url", ""))
        if vcs and vcs.get("vcs") == "git" and m and re.fullmatch(r"[0-9a-f]{40}", vcs.get("commit_id", "")):
            pins.append("%s @ https://github.com/%s/%s/archive/%s.tar.gz" % (d["name"], m.group(1), m.group(2), vcs["commit_id"]))
        elif url.get("url", "").startswith("https://") and not url.get("dir_info"):
            pins.append("%s @ %s" % (d["name"], url["url"]))
        else:
            skipped.append("%s %s (%s)" % (d["name"], d["version"], url.get("url", "")))
        continue
    local = re.search(r"\+(cu\d+|cpu|rocm[\d.]+)$", d["version"])
    if local:
        indexes.add("https://download.pytorch.org/whl/" + local.group(1))
    pins.append("%s==%s" % (d["name"], d["version"]))

out = ["# python %s %s %s" % (python, platform, ref["executable"])]
if source:
    out.append("# from %s" % source)
for s in skipped:
    out.append("# not locked, installed from source by the Dockerfile: %s" % s)
for d in sorted(ref["dists"], key=lambda d: d["key"]):
    if re.fullmatch(r"torch|torchvision|torchaudio|nvidia-.*|cuda-.*", d["key"]):
        out.append("# release build: %s==%s" % (d["key"], d["version"]))
for url in sorted(indexes):
    out.append("--extra-index-url %s" % url)
out += pins
print("\n".join(out))
