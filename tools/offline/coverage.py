"""Counts what the map knows of a region, so a driver can see what to rely on there.

    coverage.py <roads.jsonl> <coverage.json>

Reads what `osmium export -f geojsonseq` writes of the main roads, from motorways to tertiary
ones, and of cameras, traffic lights and toll booths. The shares are of the length of those
roads, in whole percent and rounded down: a share is never told larger than it is.
Standard library only.
"""

import json
import math
import pathlib
import sys

EARTH_M = 6_371_008.8
MAIN = {kind + end for kind in ("motorway", "trunk", "primary", "secondary", "tertiary") for end in ("", "_link")}
# What a share is told of, and the tags that answer it.
SHARES = {
    "limits": ("maxspeed", "maxspeed:forward", "maxspeed:backward"),
    "lanes": ("lanes",),
    "lit": ("lit",),
    "surface": ("surface",),
    "width": ("width", "est_width"),
}


def meters(line):
    total = 0.0
    for (west, south), (east, north) in zip(line, line[1:]):
        middle = math.radians((south + north) / 2)
        total += math.hypot(math.radians(east - west) * math.cos(middle), math.radians(north - south))
    return total * EARTH_M


def counted(features):
    length = 0.0
    known = dict.fromkeys(SHARES, 0.0)
    points = {"cameras": 0, "signals": 0, "tolls": 0}
    for feature in features:
        tags, shape = feature["properties"], feature["geometry"]
        kind = tags.get("highway")
        if shape["type"] == "Point":
            points["cameras"] += kind == "speed_camera"
            points["signals"] += kind == "traffic_signals"
            points["tolls"] += tags.get("barrier") == "toll_booth"
        elif shape["type"] == "LineString" and kind in MAIN:
            here = meters(shape["coordinates"])
            length += here
            for name, keys in SHARES.items():
                if any(key in tags for key in keys):
                    known[name] += here
    if length == 0:
        raise SystemExit("no main road was found")
    return {"km": round(length / 1000), **{name: int(100 * part / length) for name, part in known.items()}, **points}


def main(roads, out):
    with pathlib.Path(roads).open(encoding="utf-8") as lines:
        found = counted(json.loads(line) for line in lines)
    pathlib.Path(out).write_text(json.dumps(found) + "\n", encoding="utf-8")
    print(found)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
