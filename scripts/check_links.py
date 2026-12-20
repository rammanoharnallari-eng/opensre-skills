#!/usr/bin/env python3
"""Fail if a relative Markdown link points to a file that does not exist."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")


def main() -> int:
    bad = []
    for md in ROOT.rglob("*.md"):
        if any(p in md.parts for p in (".git", "node_modules", "results", "templates")):
            continue
        text = md.read_text(encoding="utf-8")
        # ignore fenced code blocks
        text = re.sub(r"```.*?```", "", text, flags=re.S)
        for target in LINK.findall(text):
            if re.match(r"^(https?:|mailto:|#)", target):
                continue
            path = target.split("#", 1)[0]
            if not path:
                continue
            if not (md.parent / path).exists():
                bad.append(f"{md.relative_to(ROOT).as_posix()}: broken link -> {target}")
    for b in bad:
        print(b)
    print("links OK" if not bad else f"{len(bad)} broken link(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
