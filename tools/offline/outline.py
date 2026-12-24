"""Reads the boundary of a region as osmium exports it and writes it in two shapes.

    outline.py <boundary.geojson> <region id> <region.poly> <outline.json>

The first keeps every corner, to cut the map. The second is for the list the app reads: a few
hundred corners, near enough to say which region a place is in. Standard library only.
"""

import json
import pathlib
import sys

# How far a corner left out may be from the line drawn without it, in degrees: about 200 m.
TOLERANCE = 0.002
# An island smaller than this across, in degrees, is left out of the list: about 2 km.
SMALLEST = 0.02


def simplified(ring):
    """Douglas and Peucker's way, with a stack: a boundary is longer than Python may recurse."""
    keep = {0, len(ring) - 1}
    # A ring starts where it ends, so it is cut in two at the corner farthest from the start.
    far = max(range(len(ring)), key=lambda i: abs(ring[i][0] - ring[0][0]) + abs(ring[i][1] - ring[0][1]))
    keep.add(far)
    stack = [(0, far), (far, len(ring) - 1)]
    while stack:
        first, last = stack.pop()
        (ax, ay), (bx, by) = ring[first], ring[last]
        dx, dy = bx - ax, by - ay
        length = (dx * dx + dy * dy) ** 0.5 or 1.0
        worst, at = 0.0, None
        for i in range(first + 1, last):
            x, y = ring[i]
            away = abs(dy * (x - ax) - dx * (y - ay)) / length
            if away > worst:
                worst, at = away, i
        if at is not None and worst > TOLERANCE:
            keep.add(at)
            stack += [(first, at), (at, last)]
    return [[round(x, 5), round(y, 5)] for x, y in (ring[i] for i in sorted(keep))]


def across(ring):
    lons, lats = zip(*ring, strict=True)
    return max(max(lons) - min(lons), max(lats) - min(lats))


def main(source, name, poly, short):
    outers = []
    for feature in json.loads(pathlib.Path(source).read_text(encoding="utf-8"))["features"]:
        geometry = feature["geometry"]
        parts = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
        outers += [[(x, y) for x, y, *_ in part[0]] for part in parts]
    if not outers:
        raise SystemExit("the boundary has no area")
    lines = [name]
    for number, ring in enumerate(outers, 1):
        lines += [str(number), *(f"  {x:.6f} {y:.6f}" for x, y in ring), "END"]
    pathlib.Path(poly).write_text("\n".join([*lines, "END", ""]), encoding="utf-8")
    outline = [simplified(ring) for ring in outers if across(ring) >= SMALLEST]
    pathlib.Path(short).write_text(json.dumps(outline, separators=(",", ":")), encoding="utf-8")
    print(f"{len(outers)} areas, {len(outline)} listed, {sum(map(len, outline))} corners")


if __name__ == "__main__":
    if len(sys.argv) != 5:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
