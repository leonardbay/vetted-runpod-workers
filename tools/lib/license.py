import os
import re
import sys

NAMES = re.compile(r"^(licen[cs]e|copying|notice|unlicense)([-._].*)?$", re.I)
KINDS = [
    ("AGPL-3.0", [r"GNU AFFERO GENERAL PUBLIC LICENSE"]),
    ("LGPL-3.0", [r"GNU LESSER GENERAL PUBLIC LICENSE", r"Version 3"]),
    ("LGPL-2.1", [r"GNU LESSER GENERAL PUBLIC LICENSE", r"Version 2\.1"]),
    ("GPL-3.0", [r"GNU GENERAL PUBLIC LICENSE", r"Version 3"]),
    ("GPL-2.0", [r"GNU GENERAL PUBLIC LICENSE", r"Version 2"]),
    ("Apache-2.0", [r"Apache License", r"Version 2\.0"]),
    ("MPL-2.0", [r"Mozilla Public License,? Version 2\.0"]),
    ("MIT", [r"Permission is hereby granted, free of charge"]),
    ("BSD-3-Clause", [r"Redistribution and use in source and binary forms", r"Neither the name"]),
    ("BSD-2-Clause", [r"Redistribution and use in source and binary forms"]),
    ("ISC", [r"Permission to use, copy, modify, and/or distribute this software for any"]),
    ("Unlicense", [r"This is free and unencumbered software released into the public domain"]),
    ("CC0-1.0", [r"CC0 1\.0 Universal"]),
]

folder = sys.argv[1]
files = sorted(f for f in os.listdir(folder) if NAMES.match(f) and os.path.isfile(os.path.join(folder, f)))
found = None
for f in files:
    if f.lower().startswith("notice"):
        continue
    text = open(os.path.join(folder, f), encoding="utf-8", errors="replace").read()
    for spdx, patterns in KINDS:
        if all(re.search(p, text, re.I) for p in patterns):
            found = spdx
            break
    if found:
        break
print("%s\t%s" % (found or ("NOASSERTION" if [f for f in files if not f.lower().startswith("notice")] else "none"), " ".join(files)))
