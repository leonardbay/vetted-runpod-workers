import sys

path, status, row, section_path, notes_path = sys.argv[1:6]
lines = open(path).read().split("\n")
section = open(section_path).read().rstrip("\n").split("\n")
notes = [n for n in open(notes_path).read().split("\n") if n]
out, i = [], 0
while i < len(lines):
    line = lines[i]
    if line.startswith("Status: "):
        out.append("Status: " + status)
    elif line.startswith("## RunPod run "):
        out += [line, ""] + section + [""]
        i += 1
        while i < len(lines) and not lines[i].startswith("## "):
            i += 1
        continue
    elif line == "## Open points" and notes:
        i += 1
        kept = []
        while i < len(lines) and not lines[i].startswith("<!-- vet-row: "):
            if lines[i] and lines[i] != "None.":
                kept.append(lines[i])
            i += 1
        out += [line, ""] + kept + ["- " + n for n in notes] + [""]
        continue
    elif line.startswith("<!-- vet-row: "):
        out.append("<!-- vet-row: %s -->" % row)
    else:
        out.append(line)
    i += 1
open(path, "w").write("\n".join(out))
