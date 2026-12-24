"""Reads the boundary of a region as osmium exports it and writes it in three shapes.

    outline.py <boundary.geojson> <region id> <tags.osm> <region.poly> <outline.json> <country.osm>

The first keeps every corner, to cut the map. The second is for the list the app reads: at
most 1500 corners, near enough to say which region a place is in. The third stands for the country:
its own boundary is never whole in the data of one region, and without it the router knows
neither its rules nor its usual speeds. A box around the region does, since no road is outside it.
Its tags are the real ones, from <tags.osm>, as the router goes by its name as well as its code.
Standard library only.
"""

import json
import pathlib
import sys
import xml.etree.ElementTree as ElementTree
from xml.sax.saxutils import quoteattr

# How far a corner left out may be from the line drawn without it, in degrees: about 200 m.
TOLERANCE = 0.002
# The list is read by every phone, so a long border is drawn with longer steps to stay under this.
MOST_CORNERS = 1500
# An island smaller than this across, in degrees, is left out of the list: about 2 km.
SMALLEST = 0.02
# How far the box of the country goes past the region, in degrees.
MARGIN = 0.5


def simplified(ring, tolerance=TOLERANCE):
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
        if at is not None and worst > tolerance:
            keep.add(at)
            stack += [(first, at), (at, last)]
    # A narrow island may keep too few corners to have an area. It stays as it was.
    kept = sorted(keep) if len(keep) > 3 else range(len(ring))
    return [[round(x, 5), round(y, 5)] for x, y in (ring[i] for i in kept)]


def listed(outers):
    """The areas worth listing, in no more corners than the list has room for."""
    large = [ring for ring in outers if across(ring) >= SMALLEST]
    tolerance = TOLERANCE
    while True:
        outline = [simplified(ring, tolerance) for ring in large]
        # A country of small islands has as many corners as islands, however long the step.
        if sum(map(len, outline)) <= MOST_CORNERS or tolerance > SMALLEST:
            return outline
        tolerance *= 1.5


def across(ring):
    lons, lats = zip(*ring, strict=True)
    return max(max(lons) - min(lons), max(lats) - min(lats))


def country_box(outers, tags):
    lons, lats = zip(*(corner for ring in outers for corner in ring), strict=True)
    west, east, south, north = min(lons) - MARGIN, max(lons) + MARGIN, min(lats) - MARGIN, max(lats) + MARGIN
    corners = [(west, south), (east, south), (east, north), (west, north)]
    return "\n".join(
        [
            '<osm version="0.6">',
            *(f'<node id="{i}" version="1" lat="{y:.6f}" lon="{x:.6f}"/>' for i, (x, y) in enumerate(corners, 1)),
            '<way id="1" version="1">' + "".join(f'<nd ref="{i}"/>' for i in (1, 2, 3, 4, 1)) + "</way>",
            '<relation id="1" version="1"><member type="way" ref="1" role="outer"/>',
            *(f"<tag k={quoteattr(key)} v={quoteattr(value)}/>" for key, value in tags.items()),
            "</relation></osm>",
            "",
        ]
    )


def country_tags(source):
    for relation in ElementTree.parse(source).getroot().iter("relation"):
        tags = {tag.get("k"): tag.get("v") for tag in relation.iter("tag")}
        if tags.get("boundary") == "administrative" and tags.get("admin_level") == "2":
            return tags
    raise SystemExit("the country is not in the data")


def main(source, name, tags, poly, short, country):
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
    outline = listed(outers)
    pathlib.Path(short).write_text(json.dumps(outline, separators=(",", ":")), encoding="utf-8")
    pathlib.Path(country).write_text(country_box(outers, country_tags(tags)), encoding="utf-8")
    print(f"{len(outers)} areas, {len(outline)} listed, {sum(map(len, outline))} corners")


if __name__ == "__main__":
    if len(sys.argv) != 7:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
