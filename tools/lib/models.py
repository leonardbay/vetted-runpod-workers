import ast
import os
import re
import sys

DOWNLOADS = {"snapshot_download", "hf_hub_download", "download_model", "hf_hub_url"}
SHELL_RE = re.compile(r"\b(huggingface-cli|hf)\s+download\b")


def name_of(func):
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def unpinned(call, local):
    name = name_of(call.func)
    keywords = {k.arg for k in call.keywords}
    if "revision" in keywords or None in keywords or name in local:
        return False
    if name in DOWNLOADS:
        return True
    if name == "from_pretrained" and call.args and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str):
        return not call.args[0].value.startswith(("/", "."))
    return False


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
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and unpinned(node, local):
            found.append("%s:%d %s()" % (rel, node.lineno, name_of(node.func)))
for rel, text in sorted(shell.items()):
    for n, line in enumerate(text.splitlines(), 1):
        m = SHELL_RE.search(line)
        if m and "--revision" not in line:
            found.append("%s:%d %s" % (rel, n, m.group(0)))
print("\n".join(found))
