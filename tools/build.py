#!/usr/bin/env python3
"""Turns OpenStreetMap nodes into the small files the Drawnway app reads.

Reads the OPL text that `osmium tags-filter` writes, keeps speed cameras, traffic lights,
speed bumps and level crossings, and writes one CSV file for each map tile that has any,
plus a manifest.

    build.py POINTS.opl COUNTRIES.geojson OUT_DIR DATA_DATE

A row is `kind,lat,lon,limit,country`:
    kind     c for a speed camera, s for a traffic light, b for a speed bump,
             x for a level crossing of a railway or a tram line
    limit    the speed limit of a camera in km/h, empty when unknown or for another kind
    country  ISO 3166-1 alpha-2 of a camera, empty when unknown or for another kind
"""

import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote

ZOOM = 7
MPH_TO_KPH = 1.609344
MAX_LIMIT_KPH = 200
# What is raised across the road. A chicane, a choker or an island slows a driver and
# shakes nobody.
BUMPS = frozenset({"bump", "hump", "table", "cushion", "mini_bumps", "dip", "double_dip", "yes"})
CROSSINGS = frozenset({"level_crossing", "tram_level_crossing"})
# The order of the lines of a tile. An app that reads only so many lines of a file gets
# the cameras before the many bumps and lights.
ORDER = "cxbs"


def tile_of(lat: float, lon: float) -> tuple[int, int]:
    """The Web Mercator tile at ZOOM that holds a position."""
    n = 1 << ZOOM
    lat = max(-85.0511, min(85.0511, lat))
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n)
    return min(n - 1, max(0, x)), min(n - 1, max(0, y))


def limit_kph(text: str | None) -> str:
    """A `maxspeed` value in km/h, or empty when it is not a plain speed."""
    if not text:
        return ""
    parts = text.strip().split()
    try:
        value = float(parts[0])
    except (ValueError, IndexError):
        return ""
    if len(parts) > 1:
        if parts[1].lower() != "mph":
            return ""
        value *= MPH_TO_KPH
    kph = round(value)
    return str(kph) if 0 < kph <= MAX_LIMIT_KPH else ""


def parse_opl(line: str) -> tuple[str, float, float, dict[str, str]] | None:
    """One node of an OPL file: its kind, position and tags. None for anything else."""
    if not line.startswith("n"):
        return None
    tags: dict[str, str] = {}
    lon = lat = None
    for field in line.rstrip("\n").split(" "):
        if field.startswith("T") and len(field) > 1:
            for pair in field[1:].split(","):
                key, _, value = pair.partition("=")
                tags[unquote_opl(key)] = unquote_opl(value)
        elif field.startswith("x") and len(field) > 1:
            lon = float(field[1:])
        elif field.startswith("y") and len(field) > 1:
            lat = float(field[1:])
    if lon is None or lat is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    kind = kind_of(tags)
    return (kind, lat, lon, tags) if kind else None


def kind_of(tags: dict[str, str]) -> str | None:
    """The letter of what a node is. A camera or a light wins over what else it is tagged as."""
    kind = {"speed_camera": "c", "traffic_signals": "s"}.get(tags.get("highway", ""))
    if kind:
        return kind
    if tags.get("railway") in CROSSINGS:
        return "x"
    return "b" if tags.get("traffic_calming") in BUMPS else None


def unquote_opl(text: str) -> str:
    """OPL escapes a character as %hex% with any number of digits."""
    if "%" not in text:
        return text
    out, parts = [], text.split("%")
    for index, part in enumerate(parts):
        if index % 2 == 0:
            out.append(part)
        else:
            try:
                out.append(chr(int(part, 16)))
            except ValueError:
                out.append(unquote(part))
    return "".join(out)


class Countries:
    """Which country a position is in, from Natural Earth outlines."""

    def __init__(self, path: Path) -> None:
        self.shapes: list[tuple[tuple[float, float, float, float], str, list]] = []
        for feature in json.loads(path.read_text(encoding="utf-8"))["features"]:
            props = feature["properties"]
            code = next((props.get(k) for k in ("ISO_A2_EH", "ISO_A2") if len(str(props.get(k, ""))) == 2 and props.get(k) != "-9"), None)
            geometry = feature.get("geometry") or {}
            if not code or code == "-99":
                continue
            polygons = geometry["coordinates"] if geometry.get("type") == "MultiPolygon" else [geometry.get("coordinates", [])]
            for polygon in polygons:
                if not polygon:
                    continue
                xs = [p[0] for p in polygon[0]]
                ys = [p[1] for p in polygon[0]]
                self.shapes.append(((min(xs), min(ys), max(xs), max(ys)), code, polygon))

    def of(self, lat: float, lon: float) -> str:
        for (west, south, east, north), code, polygon in self.shapes:
            if west <= lon <= east and south <= lat <= north and inside(polygon, lon, lat):
                return code
        return ""


def inside(polygon: list, x: float, y: float) -> bool:
    """Whether a point is in a polygon given as an outer ring followed by holes."""
    return ring_holds(polygon[0], x, y) and not any(ring_holds(hole, x, y) for hole in polygon[1:])


def ring_holds(ring: list, x: float, y: float) -> bool:
    held = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            held = not held
    return held


def main() -> int:
    points_path, countries_path, out_dir, data_date = sys.argv[1:5]
    countries = Countries(Path(countries_path))
    tiles: dict[tuple[int, int], list[str]] = defaultdict(list)
    counts = dict.fromkeys(ORDER, 0)
    with open(points_path, encoding="utf-8") as points:
        for line in points:
            node = parse_opl(line)
            if node is None:
                continue
            kind, lat, lon, tags = node
            limit = limit_kph(tags.get("maxspeed")) if kind == "c" else ""
            country = countries.of(lat, lon) if kind == "c" else ""
            tiles[tile_of(lat, lon)].append(f"{kind},{lat:.5f},{lon:.5f},{limit},{country}")
            counts[kind] += 1
    out = Path(out_dir) / "v1"
    for (x, y), rows in tiles.items():
        folder = out / str(ZOOM) / str(x)
        folder.mkdir(parents=True, exist_ok=True)
        rows.sort(key=lambda row: (ORDER.index(row[0]), row))
        (folder / f"{y}.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    manifest = {
        "version": 1,
        "zoom": ZOOM,
        "data_date": data_date,
        "cameras": counts["c"],
        "signals": counts["s"],
        "bumps": counts["b"],
        "crossings": counts["x"],
        "tiles": sorted(f"{x}/{y}" for x, y in tiles),
        "attribution": "© OpenStreetMap contributors",
        "license": "ODbL-1.0",
    }
    (out / "manifest.json").write_text(json.dumps(manifest, separators=(",", ":")), encoding="utf-8")
    print(
        f"{counts['c']} cameras, {counts['s']} traffic lights, {counts['b']} speed bumps, "
        f"{counts['x']} level crossings, {len(tiles)} tiles"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
