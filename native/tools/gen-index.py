#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""Writes qml/index.json from the index's one source of truth, build397/entries.py, so the native window's
Index screen holds the same table as the web page's. Run it after editing that file:

  python3 native/tools/gen-index.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "build397"))
import entries as X                                      # noqa: E402

out = {"groups": [[g, t, d] for g, t, d in X.GROUPS],
       "entries": [[e[0], e[1], e[2], e[3], e[4], e[5], e[6]] for e in X.E]}
path = os.path.join(HERE, "..", "qml", "index.json")
with open(path, "w") as f:
    json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    f.write("\n")
print("%s: %d entries, %d groups" % (os.path.normpath(path), len(out["entries"]), len(out["groups"])))
