import json
import re
import sys

PIP_RE = re.compile(r"\b(pip3?(\.\d+)?|python[0-9.]*\s+-m\s+pip|uv\s+pip|uv\s+sync)\s+(install|sync)\b|\buv\s+sync\b")
APT_RE = re.compile(r"\bapt(-get)?\s+(-\S+\s+)*(install|update|upgrade|dist-upgrade)\b")
OS_PKG_RE = re.compile(r"\b(apk\s+(-\S+\s+)*(add|upgrade)|(yum|dnf|microdnf|zypper)\s+(-\S+\s+)*(install|update|upgrade))\b")
HEREDOC_RE = re.compile(r"<<-?\s*[\"']?([A-Za-z_][A-Za-z0-9_]*)[\"']?")
VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::?-([^}]*))?\}|\$([A-Za-z_][A-Za-z0-9_]*)")
LOCK_MARK = "/vetted/requirements.lock"
SNAPSHOT_MARK = "snapshot.ubuntu.com"


def instructions(lines):
    out, i = [], 0
    while i < len(lines):
        text = lines[i].strip().lstrip("\ufeff")
        if not text or text.startswith("#"):
            i += 1
            continue
        start, body = i, lines[i].rstrip("\n")
        while body.rstrip().endswith("\\") and i + 1 < len(lines):
            i += 1
            if lines[i].strip().startswith("#"):
                continue
            body = body.rstrip()[:-1] + " " + lines[i].rstrip("\n")
        kw = body.lstrip("\ufeff").split(None, 1)[0].upper()
        for tag in HEREDOC_RE.findall(body) if kw in ("RUN", "COPY", "ADD") else []:
            while i + 1 < len(lines) and lines[i + 1].strip() != tag:
                i += 1
            i += 1
        out.append({"start": start, "end": i, "kw": kw, "body": body})
        i += 1
    return out


def substitute(value, args):
    unresolved = []

    def repl(m):
        name = m.group(1) or m.group(3)
        if args.get(name):
            return args[name]
        if m.group(2):
            return m.group(2)
        unresolved.append(name)
        return m.group(0)

    return VAR_RE.sub(repl, value), unresolved


def arg_defaults(body):
    found = {}
    for part in body.split()[1:]:
        if "=" in part:
            k, v = part.split("=", 1)
            found[k] = v.strip("\"'")
        else:
            found.setdefault(part, "")
    return found


def parse(lines):
    instrs = instructions(lines)
    global_args, arg_lines, stages = {}, {}, []
    for ins in instrs:
        if ins["kw"] == "ARG" and not stages:
            for k, v in arg_defaults(ins["body"]).items():
                global_args[k] = v
                arg_lines[k] = ins
        elif ins["kw"] == "FROM":
            words = [w for w in ins["body"].split()[1:] if not w.startswith("--")]
            raw = words[0]
            name = words[2] if len(words) >= 3 and words[1].upper() == "AS" else None
            ref, unresolved = substitute(raw, global_args)
            via = None
            m = re.fullmatch(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?", raw)
            if m and m.group(1) in arg_lines:
                via = m.group(1)
            internal = ref in [s["name"] for s in stages if s["name"]] or ref == "scratch"
            stages.append({"from": ins, "raw": raw, "ref": ref, "name": name, "via": via,
                           "unresolved": unresolved, "internal": internal, "instrs": []})
        elif stages:
            stages[-1]["instrs"].append(ins)
    return stages, arg_lines


def cmd_refs(path):
    lines = open(path, newline="").read().splitlines(True)
    stages, _ = parse(lines)
    out = []
    for i, s in enumerate(stages):
        out.append({"stage": i, "name": s["name"], "line": s["from"]["start"] + 1, "raw": s["raw"], "ref": s["ref"],
                    "via": s["via"], "unresolved": s["unresolved"], "internal": s["internal"],
                    "pinned": "@sha256:" in s["ref"],
                    "pip": any(ins["kw"] == "RUN" and PIP_RE.search(ins["body"]) for ins in s["instrs"]),
                    "apt": any(ins["kw"] == "RUN" and APT_RE.search(ins["body"]) for ins in s["instrs"]),
                    "os_pkgs": any(ins["kw"] == "RUN" and OS_PKG_RE.search(ins["body"]) for ins in s["instrs"])})
    print(json.dumps(out))


def cmd_pin(path):
    digests = json.load(sys.stdin)
    lines = open(path, newline="").read().splitlines(True)
    stages, arg_lines = parse(lines)
    done = []
    for s in stages:
        ref = s["ref"]
        if s["internal"] or "@sha256:" in ref or ref not in digests:
            continue
        pinned = ref + "@" + digests[ref]
        if s["via"]:
            ins = arg_lines[s["via"]]
            for n in range(ins["start"], ins["end"] + 1):
                new = re.sub(r"(\b%s=)([\"']?)%s\2" % (re.escape(s["via"]), re.escape(ref)), r"\g<1>\g<2>" + pinned.replace("\\", "\\\\") + r"\g<2>", lines[n])
                if new != lines[n]:
                    lines[n] = new
                    done.append({"arg": s["via"], "ref": pinned})
                    break
        else:
            n = s["from"]["start"]
            new = lines[n].replace(s["raw"], pinned, 1)
            if new != lines[n]:
                lines[n] = new
                done.append({"from": s["from"]["start"] + 1, "ref": pinned})
    open(path, "w", newline="").write("".join(lines))
    print(json.dumps(done))


def apt_snapshot_line(ts):
    return ("RUN { [ -s /etc/ssl/certs/ca-certificates.crt ] || ! command -v apt-get >/dev/null || "
            "{ apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*; }; } && "
            "for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do "
            "[ ! -f \"$f\" ] || sed -i -E "
            "'s#https?://(archive|security)\\.ubuntu\\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/%s/#; "
            "s#https?://(deb|security)\\.debian\\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/%s/#; "
            "s#https?://deb\\.debian\\.org/debian/?#http://snapshot.debian.org/archive/debian/%s/#' \"$f\"; done && "
            "{ [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until \"false\";' > /etc/apt/apt.conf.d/99vetted-snapshot; }\n"
            % (ts, ts, ts))


def is_snapshot_line(line):
    return line.startswith("RUN for f in /etc/apt/sources.list") and SNAPSHOT_MARK in line


def lock_lines(python, force):
    reinstall = " --force-reinstall" if force else ""
    return [
        "COPY requirements.lock %s\n" % LOCK_MARK,
        "RUN [ -x %s ] || { echo \"vetted: %s is not installed at this point; move the vetted lines below the step that installs it\" >&2; exit 1; } && \\\n" % (python, python),
        "    if %s -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 %s -m pip install --no-cache-dir --no-deps --require-hashes%s -r %s; \\\n" % (python, python, reinstall, LOCK_MARK),
        "    else uv pip install --python %s --break-system-packages --no-deps --require-hashes --no-config --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match%s -r %s; fi && \\\n" % (python, reinstall, LOCK_MARK),
        "    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\\\]+).*/\\1/p' %s > /vetted/constraints.txt\n" % LOCK_MARK,
        "ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt\n",
    ]


def cmd_snapshot(path, ts):
    lines = open(path, newline="").read().splitlines(True)
    if SNAPSHOT_MARK in "".join(lines):
        current = apt_snapshot_line(ts)
        updated = 0
        for n, line in enumerate(lines):
            if is_snapshot_line(line) and line != current:
                lines[n] = current
                updated += 1
        open(path, "w", newline="").write("".join(lines))
        print(json.dumps({"snapshot": ts, "updated": updated}))
        return
    stages, _ = parse(lines)
    inserts = []
    for s in stages:
        if s["internal"] or not any(ins["kw"] == "RUN" and APT_RE.search(ins["body"]) for ins in s["instrs"]):
            continue
        inserts.append(s["from"]["end"] + 1)
    for at in sorted(inserts, reverse=True):
        lines[at:at] = [apt_snapshot_line(ts)]
    open(path, "w", newline="").write("".join(lines))
    print(json.dumps({"snapshot": ts, "stages": len(inserts)}))


def cmd_lock(path, python):
    lines = open(path, newline="").read().splitlines(True)
    if LOCK_MARK in "".join(lines):
        print(json.dumps({"lock": "already"}))
        return
    stages, _ = parse(lines)
    inserts = []
    for s in stages:
        first = next((ins for ins in s["instrs"] if ins["kw"] == "RUN" and PIP_RE.search(ins["body"])), None)
        if not first:
            continue
        installs_python = APT_RE.search(first["body"]) and re.search(r"\bpython3?(\.\d+)?(-dev|-venv|-pip)?\b", first["body"].split("pip", 1)[0])
        creates_venv = re.search(r"-m\s+venv\b|\bvirtualenv\b|\buv\s+venv\b", first["body"])
        if installs_python or creates_venv:
            inserts.append((first["end"] + 1, True, first["start"] + 1))
        else:
            inserts.append((first["start"], False, first["start"] + 1))
    for at, force, _ in sorted(inserts, reverse=True):
        lines[at:at] = lock_lines(python, force)
    open(path, "w", newline="").write("".join(lines))
    print(json.dumps({"lock": [{"line": ln, "after": force} for _, force, ln in inserts]}))


def cmd_strip(path, out):
    lines = open(path, newline="").read().splitlines(True)
    marks = ("COPY requirements.lock " + LOCK_MARK, "move the vetted lines below the step that installs it",
             "pip install --no-cache-dir --no-deps --require-hashes", "else uv pip install --python", "/vetted/constraints.txt")
    open(out, "w", newline="").write("".join(l for l in lines if not any(m in l for m in marks)))


def cmd_cuda(path, floor, insert="no"):
    text = open(path, newline="").read()
    new, n = re.subn(r'"allowedCudaVersions"\s*:\s*\[[^\]]*\]', '"minCudaVersion": "%s"' % floor, text)
    new, m = re.subn(r'"minCudaVersion"\s*:\s*"[^"]*"', '"minCudaVersion": "%s"' % floor, new)
    if n == 0 and m == 0 and insert == "insert":
        new = re.sub(r'("config"\s*:\s*\{)(\s*)', r'\1\2"minCudaVersion": "%s",\2' % floor, new, count=1)
    json.loads(new)
    open(path, "w", newline="").write(new)
    print(json.dumps({"cuda": floor, "replaced": n + m}))


def cmd_dockerignore(path):
    try:
        text = open(path, newline="").read()
        wanted = ["UPSTREAM", "VETTED.md", "!requirements.lock"]
    except FileNotFoundError:
        text = ""
        wanted = ["UPSTREAM", "VETTED.md"]
    missing = [w for w in wanted if not re.search(r"^%s\s*$" % re.escape(w), text, re.M)]
    if missing:
        open(path, "a", newline="").write(("" if text.endswith("\n") or not text else "\n") + "".join(m + "\n" for m in missing))
    print(json.dumps({"dockerignore": missing}))


COMMENT = [
    (re.compile(r"(^|/)(Dockerfile[^/]*|[^/]*\.dockerfile|\.dockerignore|\.gitignore|Makefile|requirements[^/]*)$|"
                r"\.(py|sh|bash|txt|in|toml|ya?ml|cfg|ini|conf|env|r|rb|pl)$", re.I), "# %s"),
    (re.compile(r"\.(js|mjs|cjs|ts|tsx|jsx|go|c|cc|cpp|h|hpp|java|kt|rs|swift|cs|scala)$", re.I), "// %s"),
    (re.compile(r"\.(md|html?|xml)$", re.I), "<!-- %s -->"),
    (re.compile(r"\.(css|scss)$", re.I), "/* %s */"),
    (re.compile(r"\.(lua|sql)$", re.I), "-- %s"),
]
NOTICE = "Changed by vetted-runpod-workers: see VETTED.md in this folder for what and why."


def cmd_notice(path):
    style = next((s for pattern, s in COMMENT if pattern.search(path)), None)
    if not style:
        print(json.dumps({"notice": "listed in VETTED.md", "path": path}))
        return
    text = open(path, newline="").read()
    lines = text.splitlines(True)
    if any("vetted-runpod-workers" in l for l in lines[:6]):
        print(json.dumps({"notice": "already", "path": path}))
        return
    eol = "\r\n" if "\r\n" in text else "\n"
    at = 0
    if lines and lines[0].startswith("#!"):
        at = 1
    if at < len(lines) and re.match(r"#.*coding[:=]", lines[at]):
        at += 1
    if re.search(r"(^|/)(Dockerfile[^/]*|[^/]*\.dockerfile)$", path, re.I):
        while at < len(lines) and re.match(r"#\s*(syntax|escape|check)\s*=", lines[at], re.I):
            at += 1
    lines[at:at] = [(style % NOTICE) + eol]
    open(path, "w", newline="").write("".join(lines))
    print(json.dumps({"notice": "added", "path": path}))


if __name__ == "__main__":
    cmd, args = sys.argv[1], sys.argv[2:]
    {"refs": cmd_refs, "pin": cmd_pin, "snapshot": cmd_snapshot, "lock": cmd_lock, "strip": cmd_strip,
     "cuda": cmd_cuda, "dockerignore": cmd_dockerignore, "notice": cmd_notice}[cmd](*args)
