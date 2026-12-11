import glob
import json
import os
import platform
import re
import site
import sys
import sysconfig

try:
    import importlib.metadata as md
except ImportError:
    md = None

user_site = site.getusersitepackages()
search = ([user_site] if os.path.isdir(user_site) else []) + sys.path
dists, seen = [], set()
for d in (md.distributions(path=search) if md else []):
    name = d.metadata.get("Name")
    if not name:
        continue
    key = re.sub(r"[-_.]+", "-", name).lower()
    if key in seen:
        continue
    seen.add(key)
    direct = d.read_text("direct_url.json")
    dists.append({
        "name": name,
        "key": key,
        "version": d.version,
        "installer": (d.read_text("INSTALLER") or "").strip(),
        "direct_url": json.loads(direct) if direct else None,
        "path": str(getattr(d, "_path", "")),
    })

candidates = []
for pattern in ("/usr/bin/python3*", "/usr/local/bin/python3*", "/opt/*/bin/python3*", "/opt/*/envs/*/bin/python3*",
                "/opt/*/*/bin/python3*", "/root/*/bin/python3*", "/app/*/bin/python3*", "/workspace/*/bin/python3*"):
    candidates += glob.glob(pattern)
pythons = sorted({os.path.realpath(p) for p in candidates
                  if re.search(r"/python3\.\d+$", os.path.realpath(p)) and os.access(p, os.X_OK)})

print(json.dumps({
    "executable": sys.executable,
    "version": platform.python_version(),
    "glibc": "-".join(platform.libc_ver()),
    "externally_managed": os.path.exists(os.path.join(sysconfig.get_path("stdlib"), "EXTERNALLY-MANAGED")),
    "pythons": pythons,
    "dists": dists,
}))
