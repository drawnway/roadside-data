#!/usr/bin/env python3
"""Writes the roads that close at some hours as the small files the Drawnway app reads.

Reads the answer of a map service to `tools/closed.overpassql`, for the whole world, and writes
one file for each map tile with such a road, plus the list of those tiles.

    closed.py ANSWER.json OUT_DIR

A file is `{"elements":[...]}`, in the form the map service answers in: the ways of the tile with
their id, their geometry and the tags that say what they are called and when they close. A way
that crosses into another tile is in both. A tile that is not in `tiles.txt` has none.
"""

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import tile_of  # noqa: E402

# Where a car may drive. On a footway or a track the hours say something else.
ROADS = frozenset(
    kind + link
    for kind in ("motorway", "trunk", "primary", "secondary", "tertiary")
    for link in ("", "_link")
) | {"unclassified", "residential", "living_street", "service", "road", "busway"}
WHOSE = "access|vehicle|motor_vehicle|motorcar|motorcycle|moped|hgv"
CONDITIONAL = re.compile(rf"^({WHOSE})(:forward|:backward)?:conditional$")
CLOSED = re.compile(r"\bno\b")
# What tells the app which of the hours count.
KEPT = frozenset({"name", "oneway", *WHOSE.split("|")})
# An answer with fewer is damaged: the world has several times as many.
FEWEST = 10_000


def row_of(way: dict) -> dict | None:
    """What is kept of a way, or None when no road of it closes."""
    tags = way.get("tags") or {}
    line = [(p["lat"], p["lon"]) for p in way.get("geometry") or [] if p]
    if tags.get("highway") not in ROADS or len(line) < 2:
        return None
    hours = {key: value for key, value in tags.items() if CONDITIONAL.match(key)}
    if not any(CLOSED.search(value) for value in hours.values()):
        return None
    kept = {key: value for key, value in tags.items() if key in KEPT}
    return {
        "type": "way",
        "id": way["id"],
        "tags": kept | hours,
        "geometry": [{"lat": round(lat, 5), "lon": round(lon, 5)} for lat, lon in line],
    }


def tiles_of(way: dict) -> set[tuple[int, int]]:
    """Every tile the box around a way touches."""
    lats = [point["lat"] for point in way["geometry"]]
    lons = [point["lon"] for point in way["geometry"]]
    # A way over the 180th meridian would take a whole row: only its points count then.
    if max(lons) - min(lons) > 180:
        return {tile_of(point["lat"], point["lon"]) for point in way["geometry"]}
    west, north = tile_of(max(lats), min(lons))
    east, south = tile_of(min(lats), max(lons))
    return {(x, y) for x in range(west, east + 1) for y in range(north, south + 1)}


def main() -> int:
    answer = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    if "remark" in answer:
        print(f"The map service gave up part way: {answer['remark']}", file=sys.stderr)
        return 1
    rows = [row for row in map(row_of, answer["elements"]) if row]
    if len(rows) < FEWEST:
        print(f"Only {len(rows)} roads that close: the answer is not whole", file=sys.stderr)
        return 1
    tiles: dict[tuple[int, int], list[dict]] = defaultdict(list)
    for row in sorted(rows, key=lambda row: row["id"]):
        for tile in tiles_of(row):
            tiles[tile].append(row)
    out = Path(sys.argv[2]) / "v1" / "closed"
    for (x, y), ways in tiles.items():
        folder = out / str(x)
        folder.mkdir(parents=True, exist_ok=True)
        text = json.dumps({"elements": ways}, ensure_ascii=False, separators=(",", ":"))
        (folder / f"{y}.json").write_text(text, encoding="utf-8")
    listed = "\n".join(sorted(f"{x}/{y}" for x, y in tiles))
    (out / "tiles.txt").write_text(listed + "\n", encoding="utf-8")
    print(f"{len(rows)} roads that close at some hours, {len(tiles)} tiles")
    return 0


if __name__ == "__main__":
    sys.exit(main())
