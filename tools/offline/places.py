"""Writes the places of a region as a small SQLite file the app searches with no network.

    places.py <names.jsonl> <municipalities.jsonl> <places.db> [<addresses.csv.gz>]

The first two are what `osmium export -f geojsonseq` gives. The last, for a country whose address
register is open, is what `addresses.sh` gives. Only the standard library is used.
"""

import collections
import csv
import gzip
import itertools
import json
import math
import pathlib
import re
import sqlite3
import sys
import unicodedata

FORMAT = 1
# Coordinates are kept as whole numbers of 0.00001 degree, about a meter.
SCALE = 100_000
# Stretches of a street of one name this near each other are one street, in degrees.
JOIN = 0.01
# A neighborhood is named by its middle, so it is looked for around a place, in degrees.
AROUND = 0.03
# The grid that says which municipality a place is in, in degrees.
CELL = 0.05
# A long avenue is found by its middle, which can be this far from its ends, in degrees.
ALONG = 0.15
# A registered house is on a street that passes this near, in degrees, and no further.
REACH = 0.003
# How far apart the points are that stand for the line of a street, in degrees.
STEP = 0.0007
# Words one source writes in the name of a street and another leaves out.
LINKS = {"a", "as", "o", "os", "e", "da", "das", "de", "do", "dos"}

ROADS = {
    "motorway": 4, "trunk": 4, "primary": 4, "secondary": 4, "tertiary": 5,
    "unclassified": 6, "residential": 6, "living_street": 6, "pedestrian": 6, "road": 6, "service": 7,
}
TOWNS = {"city": 0, "town": 1, "village": 2, "suburb": 2, "neighbourhood": 3, "quarter": 3, "hamlet": 3}
KINDS = ("amenity", "shop", "tourism", "leisure", "railway", "aeroway", "office", "historic")
FIRST = {"aerodrome": 1, "terminal": 2, "station": 2, "hospital": 3, "university": 3, "mall": 3, "attraction": 3, "museum": 3, "park": 3}


def folded(text):
    """Small letters with no accents, and each Chinese or Japanese sign a word of its own."""
    plain = "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn").lower()
    plain = re.sub(r"([\u3040-\u30ff\u3400-\u9fff])", r" \1 ", plain)
    return " ".join(re.findall(r"\w+", plain))


def points(geometry):
    kind, at = geometry["type"], geometry["coordinates"]
    if kind == "Point":
        return [at]
    if kind == "LineString":
        return at
    if kind == "MultiPolygon":
        return max((polygon[0] for polygon in at), key=len)
    return at[0] if kind == "Polygon" else []


def middle(line, closed):
    if not closed:
        return line[len(line) // 2]
    return [sum(p[0] for p in line) / len(line), sum(p[1] for p in line) / len(line)]


def inside(rings, x, y):
    odd = False
    for ring in rings:
        for (ax, ay), (bx, by) in zip(ring, ring[1:]):
            if (ay > y) != (by > y) and x < ax + (bx - ax) * (y - ay) / (by - ay):
                odd = not odd
    return odd


class Municipalities:
    """Which municipality a point is in. Cells no boundary comes near are answered at once."""

    def __init__(self, path):
        self.shapes = []
        self.cells = collections.defaultdict(list)
        for line in open(path, encoding="utf-8"):
            feature = json.loads(line)
            name = feature["properties"].get("name")
            if feature["properties"].get("admin_level") != "8" or not name:
                continue
            geometry = feature["geometry"]
            polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
            rings = [ring for polygon in polygons for ring in polygon]
            number = len(self.shapes)
            self.shapes.append((name, rings))
            xs = [p[0] for ring in rings for p in ring]
            ys = [p[1] for ring in rings for p in ring]
            for column in range(math.floor(min(xs) / CELL), math.floor(max(xs) / CELL) + 1):
                for row in range(math.floor(min(ys) / CELL), math.floor(max(ys) / CELL) + 1):
                    self.cells[column, row].append(number)
        crossed = collections.defaultdict(set)
        for number, (_, rings) in enumerate(self.shapes):
            for ring in rings:
                for (ax, ay), (bx, by) in zip(ring, ring[1:]):
                    # Every cell the box of the edge touches: more than it crosses, and never fewer.
                    for column in range(math.floor(min(ax, bx) / CELL), math.floor(max(ax, bx) / CELL) + 1):
                        for row in range(math.floor(min(ay, by) / CELL), math.floor(max(ay, by) / CELL) + 1):
                            crossed[column, row].add(number)
        self.whole = {}
        for cell, numbers in self.cells.items():
            x, y = (cell[0] + 0.5) * CELL, (cell[1] + 0.5) * CELL
            # A shape whose boundary comes nowhere near a cell has all of it or none.
            around = [n for n in numbers if n not in crossed[cell] and inside(self.shapes[n][1], x, y)]
            if around and not crossed[cell]:
                self.whole[cell] = self.shapes[around[0]][0]
            self.cells[cell] = around + sorted(crossed[cell])

    def at(self, x, y):
        cell = math.floor(x / CELL), math.floor(y / CELL)
        if cell in self.whole:
            return self.whole[cell]
        numbers = self.cells.get(cell, [])
        return next((self.shapes[n][0] for n in numbers if inside(self.shapes[n][1], x, y)), "")


class Neighborhoods:
    def __init__(self):
        self.cells = collections.defaultdict(list)

    def add(self, name, x, y):
        self.cells[math.floor(x / AROUND), math.floor(y / AROUND)].append((name, x, y))

    def at(self, x, y):
        column, row = math.floor(x / AROUND), math.floor(y / AROUND)
        near = (
            (math.hypot(px - x, py - y), name)
            for c in range(column - 1, column + 2) for r in range(row - 1, row + 2)
            for name, px, py in self.cells.get((c, r), ())
        )
        away, name = min(near, default=(1, ""))
        return name if away < AROUND else ""


def clusters(stretches):
    """Groups the stretches of one name that are next to each other."""
    left = list(stretches)
    while left:
        group = [left.pop()]
        cells = {cell for cell in group[0][3]}
        grew = True
        while grew:
            grew = False
            for stretch in left[:]:
                if any((c + a, r + b) in cells for c, r in stretch[3] for a in (-1, 0, 1) for b in (-1, 0, 1)):
                    left.remove(stretch)
                    group.append(stretch)
                    cells |= stretch[3]
                    grew = True
        yield group


def key(street):
    """What tells one street from another, however the small words of its name are written."""
    words = folded(street).split()
    # The last one is kept: it is what tells "Rua A" from "Rua E".
    return " ".join([word for word in words[:-1] if word not in LINKS] + words[-1:])


def along(shape):
    """Points along a line, near enough to each other to stand for it."""
    for (ax, ay), (bx, by) in zip(shape, shape[1:]):
        steps = max(1, math.ceil(math.hypot(bx - ax, by - ay) / STEP))
        for step in range(steps):
            yield ax + (bx - ax) * step / steps, ay + (by - ay) * step / steps
    yield shape[-1]


class Lines:
    """The streets of one name, by where they pass."""

    def __init__(self):
        self.cells = collections.defaultdict(list)

    def add(self, street, spots):
        for x, y in spots:
            self.cells[math.floor(x / REACH), math.floor(y / REACH)].append((street, x, y))

    def nearest(self, x, y):
        """How far the nearest street is and which, or None when all are too far."""
        column, row = math.floor(x / REACH), math.floor(y / REACH)
        away, street = min(
            (
                (math.hypot(px - x, py - y), street)
                for c in range(column - 1, column + 2) for r in range(row - 1, row + 2)
                for street, px, py in self.cells.get((c, r), ())
            ),
            default=(REACH, None),
        )
        return (away, street) if away < REACH else None


def nearest(streets, x, y):
    """The street of `streets` whose middle is nearest to a house, or None when all are too far."""
    away, street = min(((math.hypot(sx - x, sy - y), i) for i, sx, sy in streets), default=(ALONG, None))
    return street if away < ALONG else None


def packed(houses):
    """Houses of one street, as (number, lat, lon), in the order of their numbers.

    Each is written as how much further it is than the one before: the number as it is, and lat and
    lon with their sign in the lowest bit. Each of the three takes 7 bits a byte, the lowest first,
    and the top bit says that more follow.
    """
    out = bytearray()
    before = (0, 0, 0)
    for house in sorted(houses):
        number, lat, lon = (now - was for now, was in zip(house, before))
        for value in (number, lat * 2 if lat >= 0 else -lat * 2 - 1, lon * 2 if lon >= 0 else -lon * 2 - 1):
            while value > 127:
                out.append(value & 127 | 128)
                value >>= 7
            out.append(value)
        before = house
    return bytes(out)


def registered(addresses, lines_of):
    """The houses of an address register, by the street of the map each is on."""
    streets = collections.defaultdict(dict)
    known = total = 0
    with gzip.open(addresses, "rt", encoding="utf-8", newline="") as file:
        for name, lines in itertools.groupby(csv.reader(file, delimiter=";", quoting=csv.QUOTE_NONE), lambda line: line[0]):
            alike = lines_of.get(key(name))
            for _, number, lat, lon in lines:
                total += 1
                if alike is None:
                    continue
                y, x = float(lat), float(lon)
                near = alike.nearest(x, y)
                if near is None:
                    continue
                known += 1
                away, street = near
                was = streets[street].get(int(number))
                if was is None or away < was[0]:
                    streets[street][int(number)] = (away, round(y * SCALE), round(x * SCALE))
    print(f"{known} of {total} registered numbers are on a street of the map")
    return streets


def main(names, municipalities, target, addresses=None):
    cities = Municipalities(municipalities)
    hoods = Neighborhoods()
    streets = collections.defaultdict(list)
    spots, houses = [], []
    for line in open(names, encoding="utf-8"):
        feature = json.loads(line)
        tags = feature["properties"]
        name = tags.get("name", "").strip()
        shape = points(feature["geometry"])
        if not shape or not (name or "addr:housenumber" in tags):
            continue
        # An area comes twice, as its outline and as its surface: the surface is the one kept.
        closed = feature["geometry"]["type"] in ("Polygon", "MultiPolygon")
        x, y = middle(shape, closed)
        if tags.get("addr:street") and tags.get("addr:housenumber"):
            houses.append((tags["addr:street"], tags["addr:housenumber"], x, y))
        if not name:
            continue
        if tags.get("highway") in ROADS and feature["geometry"]["type"] == "LineString":
            cells = {(math.floor(px / JOIN), math.floor(py / JOIN)) for px, py in shape}
            streets[name, cities.at(x, y)].append((ROADS[tags["highway"]], len(shape), (x, y), cells, list(along(shape)) if addresses else []))
        elif tags.get("place") in TOWNS and feature["geometry"]["type"] == "Point":
            if TOWNS[tags["place"]] >= 2:
                hoods.add(name, x, y)
            spots.append((name, TOWNS[tags["place"]], x, y))
        else:
            kinds = [tags[key] for key in KINDS if key in tags]
            if kinds and feature["geometry"]["type"] != "LineString":
                spots.append((name, min(FIRST.get(kind, 5) for kind in kinds), x, y))

    pathlib.Path(target).unlink(missing_ok=True)
    db = sqlite3.connect(target)
    db.executescript(
        """
        PRAGMA page_size = 4096;
        CREATE TABLE area (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
        CREATE TABLE place (id INTEGER PRIMARY KEY, name TEXT NOT NULL, area INTEGER NOT NULL,
            lat INTEGER NOT NULL, lon INTEGER NOT NULL, rank INTEGER NOT NULL);
        CREATE TABLE house (street INTEGER NOT NULL, number TEXT NOT NULL,
            lat INTEGER NOT NULL, lon INTEGER NOT NULL, PRIMARY KEY (street, number)) WITHOUT ROWID;
        CREATE TABLE register (street INTEGER PRIMARY KEY, houses BLOB NOT NULL);
        CREATE VIRTUAL TABLE words USING fts4(content="", name, area);
        """
    )
    areas, rows, by_name, seen = {}, [], collections.defaultdict(list), set()
    lines_of = collections.defaultdict(Lines)

    def add(name, rank, x, y, city):
        hood = hoods.at(x, y)
        text = ", ".join(part for part in dict.fromkeys((hood, city)) if part and part != name)
        at = (round(y * SCALE), round(x * SCALE))
        # One place drawn twice, as a point and as a building.
        if (name, at[0] // 100, at[1] // 100) in seen and rank >= 5:
            return None
        seen.add((name, at[0] // 100, at[1] // 100))
        area = areas.setdefault(text, len(areas) + 1)
        rows.append((len(rows) + 1, name, area, *at, rank, folded(name), folded(text)))
        return len(rows)

    for (name, city), stretches in sorted(streets.items()):
        for group in clusters(stretches):
            rank = min(stretch[0] for stretch in group)
            x, y = max(group, key=lambda stretch: stretch[1])[2]
            number = add(name, rank, x, y, city)
            if number:
                by_name[folded(name)].append((number, x, y))
                for stretch in group:
                    lines_of[key(name)].add(number, stretch[4])
    for name, rank, x, y in spots:
        add(name, rank, x, y, cities.at(x, y))

    db.executemany("INSERT INTO area VALUES (?, ?)", ((number, text) for text, number in areas.items()))
    db.executemany("INSERT INTO place VALUES (?, ?, ?, ?, ?, ?)", (row[:6] for row in rows))
    db.executemany("INSERT INTO words (docid, name, area) VALUES (?, ?, ?)", ((row[0], row[6], row[7]) for row in rows))
    kept = 0
    for street, number, x, y in houses:
        street_id = nearest(by_name.get(folded(street), ()), x, y)
        if street_id is not None:
            cursor = db.execute(
                "INSERT OR IGNORE INTO house VALUES (?, ?, ?, ?)",
                (street_id, folded(number).replace(" ", ""), round(y * SCALE), round(x * SCALE)),
            )
            kept += cursor.rowcount
    if addresses:
        db.executemany(
            "INSERT INTO register VALUES (?, ?)",
            ((street, packed((number, lat, lon) for number, (_, lat, lon) in houses.items())) for street, houses in registered(addresses, lines_of).items()),
        )
    db.execute("INSERT INTO words (words) VALUES ('optimize')")
    db.execute(f"PRAGMA user_version = {FORMAT}")
    db.commit()
    db.execute("VACUUM")
    db.close()
    print(f"{len(rows)} places, {len(areas)} areas, {kept} of {len(houses)} house numbers")


if __name__ == "__main__":
    main(*sys.argv[1:5])
