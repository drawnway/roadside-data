#!/usr/bin/env python3
"""Writes `flood/geosampa.json`, the places of São Paulo that flood, from the city's open data.

Reads files saved from the WFS of GeoSampa as GeoJSON in EPSG:4326, run by hand when the city
publishes new ones:

    flood_sao_paulo.py OUT.json --stain STAIN.json... --records RECORDS.json...

    stain    `mancha_inundacao_5`, the ground a rain of once in 5 years covers, by depth
    records  `risco_ocorrencia_alagamento` and `risco_ocorrencia_inundacao`, floods reported

GeoSampa is under CC BY-SA 4.0, and so is what is written here. It is never mixed with
OpenStreetMap, which has another licence.
"""

import argparse
import json
import math
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

# Meters to a degree, about right for the whole city.
NORTH = 111_320.0
EAST = NORTH * math.cos(math.radians(23.55))
CELL_M = 50.0
# Shallower water stops no car.
LEAST_DEPTH_M = 0.3
# As much of a cell has to be covered: the banks of a stream under a bridge are less.
LEAST_SHARE = 0.4
# Where this much of a cell is this deep there is a river, not a street.
RIVER_DEPTH_M = 2.0
RIVER_SHARE = 0.3
# Reports this close, on different days, tell of one place that floods again.
AGAIN_WITHIN_M = 100.0
AROUND_M = 60.0
CORNERS = 12

Spot = tuple[float, float]


def rings_of(geometry: dict) -> list[list]:
    if geometry["type"] == "Polygon":
        return [geometry["coordinates"][0]]
    return [polygon[0] for polygon in geometry["coordinates"]]


def cells_of(features: list[dict]) -> set[tuple[int, int]]:
    """The cells of the grid that flood. The pieces of the stain are far smaller than a cell."""
    covered: Counter = Counter()
    river: Counter = Counter()
    for feature in features:
        depth = feature["properties"]["qt_profundidade_maxima"] or 0.0
        if depth < LEAST_DEPTH_M:
            continue
        for ring in rings_of(feature["geometry"]):
            spots = [(lon * EAST, lat * NORTH) for lon, lat, *_ in ring]
            size = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(spots, spots[1:]))) / 2
            corners = spots[:-1]
            middle = [sum(spot[axis] for spot in corners) / len(corners) for axis in (0, 1)]
            cell = (math.floor(middle[0] / CELL_M), math.floor(middle[1] / CELL_M))
            covered[cell] += size
            if depth >= RIVER_DEPTH_M:
                river[cell] += size
    whole = CELL_M * CELL_M
    return {
        cell
        for cell, size in covered.items()
        if size >= LEAST_SHARE * whole and river[cell] < RIVER_SHARE * whole
    }


def outlines(cells: set[tuple[int, int]]) -> list[list[Spot]]:
    """The outer boundary of each group of cells side by side, with its corners cut."""
    left = set(cells)
    rings = []
    while left:
        group, queue = set(), [min(left)]
        while queue:
            cell = queue.pop()
            if cell in left:
                left.remove(cell)
                group.add(cell)
                x, y = cell
                queue += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
        rings.append(boundary(group))
    return rings


def boundary(group: set[tuple[int, int]]) -> list[Spot]:
    # Walked with the group on the left. Where two cells touch at a corner the walk turns left,
    # so the ring never crosses itself.
    onwards: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
    for x, y in group:
        for beside, start, end in (
            ((x, y - 1), (x, y), (x + 1, y)),
            ((x + 1, y), (x + 1, y), (x + 1, y + 1)),
            ((x, y + 1), (x + 1, y + 1), (x, y + 1)),
            ((x - 1, y), (x, y + 1), (x, y)),
        ):
            if beside not in group:
                onwards[start].append(end)
    first = min(onwards)
    ring, at = [first], first
    came = (0, -1)
    while True:
        ways = onwards[at]
        turn = lambda to: came[0] * (to[1] - at[1]) - came[1] * (to[0] - at[0])  # noqa: E731
        to = max(ways, key=turn)
        ways.remove(to)
        came = (to[0] - at[0], to[1] - at[1])
        at = to
        if at == first:
            break
        ring.append(at)
    # The middle of each side: the stairs of the grid become slopes.
    middles = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(ring, ring[1:] + ring[:1])]
    kept = [
        spot
        for before, spot, after in zip(middles[-1:] + middles, middles, middles[1:] + middles[:1])
        if (spot[0] - before[0]) * (after[1] - spot[1]) != (spot[1] - before[1]) * (after[0] - spot[0])
    ]
    return [(x * CELL_M, y * CELL_M) for x, y in kept]


def again(features: list[dict]) -> list[Spot]:
    """The places reported on more than one day, each once."""
    reports = []
    for feature in features:
        lon, lat, *_ = feature["geometry"]["coordinates"]
        reports.append(((lon * EAST, lat * NORTH), feature["properties"]["dt_ocorrencia"][:10]))
    places: list[Spot] = []
    for spot, day in sorted(reports):
        near = [other for other in reports if math.dist(spot, other[0]) <= AGAIN_WITHIN_M]
        if len({day} | {other[1] for other in near}) > 1:
            middle = tuple(sum(other[0][axis] for other in near) / len(near) for axis in (0, 1))
            if all(math.dist(middle, place) > AGAIN_WITHIN_M for place in places):
                places.append(middle)
    return places


def around(spot: Spot) -> list[Spot]:
    turns = [2 * math.pi * corner / CORNERS for corner in range(CORNERS)]
    return [(spot[0] + AROUND_M * math.cos(turn), spot[1] + AROUND_M * math.sin(turn)) for turn in turns]


def features_of(paths: list[str]) -> list[dict]:
    return [f for path in paths for f in json.loads(Path(path).read_text(encoding="utf-8"))["features"]]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("out")
    parser.add_argument("--stain", nargs="+", required=True)
    parser.add_argument("--records", nargs="+", required=True)
    options = parser.parse_args()
    stain, records = features_of(options.stain), features_of(options.records)
    rings = outlines(cells_of(stain)) + [around(spot) for spot in again(records)]
    newest = max(
        [f["properties"]["dt_atualizacao"][:10] for f in stain]
        + [f["properties"]["dt_ocorrencia"][:10] for f in records]
    )
    date.fromisoformat(newest)
    areas = [[[round(y / NORTH, 5), round(x / EAST, 5)] for x, y in ring] for ring in rings]
    written = {
        "name": "GeoSampa, Prefeitura de São Paulo",
        "site": "https://geosampa.prefeitura.sp.gov.br",
        "licence": "CC BY-SA 4.0",
        "date": newest,
        "areas": sorted(areas),
    }
    text = json.dumps(written, ensure_ascii=False, separators=(",", ":"))
    # A line for each area, so that a change of the file can be read.
    Path(options.out).write_text(text.replace("]],[[", "]],\n[[") + "\n", encoding="utf-8")
    print(f"{len(areas)} places that flood, {len(text)} bytes, of {newest}")


if __name__ == "__main__":
    main()
