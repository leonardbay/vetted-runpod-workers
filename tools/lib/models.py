import ast
import os
import re
import sys

DOWNLOADS = {"snapshot_download", "hf_hub_download", "download_model", "hf_hub_url"}
SHELL_RE = re.compile(r"\b(huggingface-cli|hf)\s+download\b")


def name_of(func):
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def string_of(value):
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return value.value
    if (isinstance(value, ast.Call) and name_of(value.func) in ("getenv", "get") and len(value.args) >= 2
            and isinstance(value.args[1], ast.Constant) and isinstance(value.args[1].value, str)):
        return value.args[1].value
    return None


def assigned_strings(tree):
    values = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets = [node.target]
        else:
            continue
        for target in targets:
            if isinstance(target, ast.Name):
                values.setdefault(target.id, set()).add(string_of(node.value))
    return values


def remote(repo):
    return not repo.startswith(("/", "."))


def unpinned(call, local, values):
    name = name_of(call.func)
    keywords = {k.arg for k in call.keywords}
    branch = next((string_of(k.value) for k in call.keywords if k.arg == "revision"), None)
    if branch in ("main", "master") and (name in DOWNLOADS or name == "from_pretrained"):
        return "%s(revision=%r)" % (name, branch)
    if "revision" in keywords or None in keywords or name in local:
        return None
    if any(k.arg == "local_files_only" and isinstance(k.value, ast.Constant) and k.value.value is True
           for k in call.keywords):
        return None
    if name in DOWNLOADS:
        return "%s()" % name
    if name != "from_pretrained" or not call.args:
        return None
    arg = call.args[0]
    repo = string_of(arg) if isinstance(arg, ast.Constant) else None
    if repo is not None:
        return "from_pretrained()" if remote(repo) else None
    if isinstance(arg, ast.Name):
        seen = values.get(arg.id, set())
        if len(seen) == 1 and None not in seen:
            repo = next(iter(seen))
            return "from_pretrained(%s = %r)" % (arg.id, repo) if remote(repo) else None
    return "from_pretrained(%s): check by hand" % ast.unparse(arg)[:60]


root = sys.argv[1]
trees, shell = {}, {}
for base, dirs, files in os.walk(root):
    dirs[:] = [d for d in dirs if not d.startswith(".")]
    for f in sorted(files):
        path = os.path.join(base, f)
        rel = os.path.relpath(path, root)
        text = open(path, encoding="utf-8", errors="replace").read() if f.endswith((".py", ".sh")) or f.startswith("Dockerfile") else None
        if text is None:
            continue
        if f.endswith(".py"):
            try:
                trees[rel] = ast.parse(text)
            except SyntaxError:
                pass
        else:
            shell[rel] = text

local = {n.name for t in trees.values() for n in ast.walk(t) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
found = []
for rel, tree in sorted(trees.items()):
    values = assigned_strings(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            what = unpinned(node, local, values)
            if what:
                found.append("%s:%d %s" % (rel, node.lineno, what))
for rel, text in sorted(shell.items()):
    lines = text.splitlines()
    for n, line in enumerate(lines, 1):
        m = SHELL_RE.search(line)
        if not m:
            continue
        command, i = line, n
        while command.rstrip().endswith("\\") and i < len(lines):
            command, i = command + "\n" + lines[i], i + 1
        if "--revision" not in command:
            found.append("%s:%d %s" % (rel, n, m.group(0)))
print("\n".join(found))
