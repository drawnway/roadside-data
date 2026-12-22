#!/usr/bin/env python3
"""Refuses to publish a build that looks broken, so a bad run never replaces good files.

    check.py OUT_DIR
"""

import json
import sys
from pathlib import Path

# OpenStreetMap had about 80 000 cameras and 2 000 000 traffic lights in December 2026.
MIN_CAMERAS = 40_000
MIN_SIGNALS = 1_000_000


def main() -> int:
    out = Path(sys.argv[1]) / "v1"
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    problems = []
    if manifest["cameras"] < MIN_CAMERAS:
        problems.append(f"only {manifest['cameras']} cameras")
    if manifest["signals"] < MIN_SIGNALS:
        problems.append(f"only {manifest['signals']} traffic lights")
    for tile in manifest["tiles"]:
        if not (out / str(manifest["zoom"]) / f"{tile}.csv").is_file():
            problems.append(f"tile {tile} is in the manifest and not on disk")
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
