#!/usr/bin/env python3
"""Writes the places that flood in heavy rain as the small files the Drawnway app reads.

    flood.py ANSWER.json DATE OUT_DIR SOURCE.json...

    ANSWER  the answer of a map service to `tools/flood.overpassql`, for the whole world
    DATE    the day it was asked for
    SOURCE  files of `flood/`, each made from the open data of one city or country

One file is written for each source and map tile, `flood/{source}/{x}/{y}.json`, and the list of
them in `flood/tiles.txt`. Sources are never joined in a file: each has its own licence, and the
file carries it. A file has `name`, `site`, `licence` and `date`, and `lines`, `areas` or both, as
lists of `[lat, lon]`. Something that crosses into another tile is in both.
"""

import json
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import tile_of  # noqa: E402
from closed import ROADS  # noqa: E402

FLOODS = re.compile(r"flood")
# An answer with fewer is damaged: the world had twelve thousand in December 2026.
FEWEST = 5_000
MOST_CORNERS = 500
SOURCE_ID = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
CREDIT = ("name", "site", "licence", "date")
OSM = {
    "name": "© OpenStreetMap contributors",
    "site": "https://www.openstreetmap.org/copyright",
    "licence": "ODbL 1.0",
}


def line_of(way: dict) -> list[list[float]] | None:
    """The road, or None when no car drives there or no flood reaches it."""
    tags = way.get("tags") or {}
    line = [[round(p["lat"], 5), round(p["lon"], 5)] for p in way.get("geometry") or [] if p]
    if tags.get("highway") not in ROADS or len(line) < 2:
        return None
    # The tag of a bridge tells of the ground under it.
    if tags.get("bridge", "no") != "no":
        return None
    said = tags.get("flood_prone")
    if said == "no" or not (said == "yes" or FLOODS.search(tags.get("hazard", ""))):
        return None
    return line


def tiles_of(points: list[list[float]]) -> set[tuple[int, int]]:
    """Every tile the box around them touches."""
    lats, lons = [point[0] for point in points], [point[1] for point in points]
    # Over the 180th meridian the box would take a whole row: only the points count then.
    if max(lons) - min(lons) > 180:
        return {tile_of(lat, lon) for lat, lon in points}
    west, north = tile_of(max(lats), min(lons))
    east, south = tile_of(min(lats), max(lons))
    return {(x, y) for x in range(west, east + 1) for y in range(north, south + 1)}


def problems_of(source: dict) -> list[str]:
    """Why a file of `flood/` cannot be published. Empty when it can."""
    found = [f"no {name}" for name in CREDIT if not isinstance(source.get(name), str) or not source[name]]
    if not str(source.get("site", "")).startswith("https://"):
        found.append("the site is not https")
    try:
        date.fromisoformat(source.get("date", ""))
    except (TypeError, ValueError):
        found.append("the date is not one")
    if not source.get("areas") and not source.get("lines"):
        found.append("it holds no place")
    for kind, fewest in (("areas", 3), ("lines", 2)):
        for place in source.get(kind, []):
            fits = fewest <= len(place) <= MOST_CORNERS
            if not fits or not all(-85 <= lat <= 85 and -180 <= lon <= 180 for lat, lon in place):
                found.append(f"one of its {kind} is not a place")
                break
    return found


def write(out: Path, name: str, source: dict) -> list[str]:
    """Writes the tiles of a source and gives their names in the list."""
    tiles: dict[tuple[int, int], dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for kind in ("lines", "areas"):
        for place in source.get(kind, []):
            for tile in tiles_of(place):
                tiles[tile][kind].append(place)
    credit = {key: source[key] for key in CREDIT}
    for (x, y), places in tiles.items():
        folder = out / name / str(x)
        folder.mkdir(parents=True, exist_ok=True)
        text = json.dumps(credit | places, ensure_ascii=False, separators=(",", ":"))
        (folder / f"{y}.json").write_text(text, encoding="utf-8")
    return [f"{name}/{x}/{y}" for x, y in tiles]


def main() -> int:
    answer_path, asked_on, out_dir, *source_paths = sys.argv[1:]
    answer = json.loads(Path(answer_path).read_text(encoding="utf-8"))
    if "remark" in answer:
        print(f"The map service gave up part way: {answer['remark']}", file=sys.stderr)
        return 1
    ways = sorted(answer["elements"], key=lambda way: way["id"])
    lines = [line for line in map(line_of, ways) if line]
    if len(lines) < FEWEST:
        print(f"Only {len(lines)} roads that flood: the answer is not whole", file=sys.stderr)
        return 1
    sources = {"osm": OSM | {"date": asked_on, "lines": lines}}
    for path in map(Path, source_paths):
        source = json.loads(path.read_text(encoding="utf-8"))
        problems = problems_of(source)
        if not SOURCE_ID.match(path.stem) or path.stem in sources:
            problems.append("its name is taken or not one")
        if problems:
            print(f"{path}: {', '.join(problems)}", file=sys.stderr)
            return 1
        sources[path.stem] = source
    out = Path(out_dir) / "v1" / "flood"
    listed = sorted(tile for name, source in sources.items() for tile in write(out, name, source))
    (out / "tiles.txt").write_text("\n".join(listed) + "\n", encoding="utf-8")
    print(f"{len(lines)} roads that flood and {len(sources) - 1} other sources, {len(listed)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
