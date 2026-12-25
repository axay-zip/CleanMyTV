#!/usr/bin/env python3
"""Count how cleanyourtv's device lists treat each package, into src/tvmanager/data/evidence.json.

Run after moving vendor/cleanyourtv to another commit. --check fails if the saved file is out of date.
"""

import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "vendor" / "cleanyourtv"
OUTPUT = ROOT / "src" / "tvmanager" / "data" / "evidence.json"

sys.path.insert(0, str(VENDOR / "tools"))
import match  # noqa: E402  cleanyourtv's own list reader


def build() -> str:
    commit = subprocess.run(
        ["git", "-C", str(VENDOR), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    off, kept, brands = Counter(), Counter(), Counter()
    by_brand, notes = defaultdict(Counter), defaultdict(Counter)
    lists = sorted((VENDOR / "examples").glob("*/debloat*.txt"))
    for path in lists:
        info = path.with_name("tv.json")
        brand = str(json.loads(info.read_text("utf-8")).get("brand", "")).lower() if info.exists() else ""
        brands[brand] += 1
        disabled, commented = match.read_list(path.read_text("utf-8-sig", errors="replace"))
        for counter, entries in ((off, disabled), (kept, commented)):
            for package, note in entries.items():
                counter[package] += 1
                if note:
                    notes[package][note[:160]] += 1
        for package in disabled:
            by_brand[package][brand] += 1
    packages = {}
    for package in sorted(off.keys() | kept.keys()):
        top = sorted(notes[package].items(), key=lambda item: (-item[1], item[0]))
        packages[package] = {
            "off": off[package],
            "kept": kept[package],
            "note": top[0][0] if top else "",
            "by_brand": {b: n for b, n in sorted(by_brand[package].items()) if b},
        }
    head = {
        "source": f"cleanyourtv examples/ at {commit}, MIT licence, copyright (c) 2026 Gathin",
        "lists": len(lists),
        "brands": {b: n for b, n in sorted(brands.items()) if b},
    }
    rows = ",\n".join(f"{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in packages.items())
    return json.dumps(head, indent=1, ensure_ascii=False)[:-2] + ',\n "packages": {\n' + rows + "\n}}\n"


if __name__ == "__main__":
    text = build()
    json.loads(text)
    if "--check" in sys.argv:
        if OUTPUT.read_text("utf-8") != text:
            raise SystemExit("evidence.json is out of date: run scripts/build_evidence.py")
    else:
        OUTPUT.write_text(text, "utf-8", newline="\n")
        print(f"{OUTPUT.relative_to(ROOT)}: {len(text) // 1024} KB")
