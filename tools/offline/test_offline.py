"""python3 -I tools/offline/test_offline.py"""

import gzip
import json
import math
import pathlib
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import importlib

import coverage
import outline
import places

regions = importlib.import_module("list")

REGIONS = [{"id": "aa-one", "country": "AA", "name": "One"}, {"id": "aa-two", "country": "AA", "name": "Two"}]


class ListTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.at = pathlib.Path(folder.name)
        (self.at / "regions.json").write_text(json.dumps(REGIONS))

    def pack(self, name, made="2026-12-24"):
        pack = self.at / "packs" / name
        pack.mkdir(parents=True)
        (pack / "made.txt").write_text(made + "\n")
        (pack / "outline.json").write_text("[[[0,0],[1,0],[1,1],[0,0]]]")
        (pack / "coverage.json").write_text('{"km":10,"limits":54}')
        (pack / "map.mbtiles").write_bytes(b"map")
        for file in ("roads.tar.gz", "places.db.gz"):
            (pack / file).write_bytes(gzip.compress(b"0123456789"))

    def run_list(self, old="-", release="r1"):
        regions.main(self.at / "regions.json", self.at / "packs", old, self.at / "new.json", release, self.at / "files")
        return {one["id"]: one for one in json.loads((self.at / "new.json").read_text())["regions"]}

    def test_a_file_is_listed_where_it_is_published(self):
        self.pack("aa-one")
        roads = self.run_list()["aa-one"]["files"][0]
        self.assertEqual("r1/aa-one-roads.tar.gz", roads["path"])
        self.assertEqual(10, roads["unpacked"])
        self.assertEqual(roads["bytes"], (self.at / "files" / "aa-one-roads.tar.gz").stat().st_size)

    def test_what_the_map_knows_goes_with_the_region(self):
        self.pack("aa-one")
        self.assertEqual({"km": 10, "limits": 54}, self.run_list()["aa-one"]["coverage"])

    def test_a_region_not_built_keeps_its_entry(self):
        self.pack("aa-one")
        before = self.run_list()
        (self.at / "old.json").write_text((self.at / "new.json").read_text())
        (self.at / "packs" / "aa-one").rename(self.at / "gone")
        self.pack("aa-two")
        after = self.run_list(self.at / "old.json", "r2")
        self.assertEqual(before["aa-one"], after["aa-one"])
        self.assertEqual("r2/aa-two-map.mbtiles", after["aa-two"]["files"][1]["path"])

    def test_what_would_not_do_is_refused(self):
        with self.assertRaises(SystemExit):
            self.run_list()
        self.pack("aa-one", made="")
        with self.assertRaises(SystemExit):
            self.run_list()

    def test_too_much_is_not_published(self):
        self.pack("aa-one")
        self.addCleanup(setattr, regions, "MOST_RELEASE", regions.MOST_RELEASE)
        regions.MOST_RELEASE = 10
        with self.assertRaises(SystemExit):
            self.run_list()


class CoverageTest(unittest.TestCase):
    def road(self, east, **tags):
        shape = {"type": "LineString", "coordinates": [[0, 0], [east, 0]]}
        return {"properties": {"highway": "primary", **tags}, "geometry": shape}

    def point(self, **tags):
        return {"properties": tags, "geometry": {"type": "Point", "coordinates": [0, 0]}}

    def test_a_share_is_of_the_length_of_the_main_roads(self):
        small = self.road(9, highway="residential", maxspeed="30")
        found = coverage.counted([self.road(1, maxspeed="60"), self.road(2, lit="no"), small])
        self.assertEqual((334, 33, 66, 0), (found["km"], found["limits"], found["lit"], found["lanes"]))

    def test_cameras_lights_and_tolls_are_counted(self):
        points = [self.point(highway="speed_camera"), self.point(highway="traffic_signals"), self.point(barrier="toll_booth")]
        found = coverage.counted([self.road(1), *points, points[0]])
        self.assertEqual((2, 1, 1), (found["cameras"], found["signals"], found["tolls"]))

    def test_a_region_with_no_road_is_a_mistake(self):
        with self.assertRaises(SystemExit):
            coverage.counted([])


class OutlineTest(unittest.TestCase):
    def test_a_long_border_is_held_to_the_room_there_is(self):
        # Ten degrees across, with a wave of half a kilometer on it.
        turn = [i / 20_000 * 2 * math.pi for i in range(20_000)]
        ring = [((5 + 0.005 * math.sin(900 * a)) * math.cos(a), (5 + 0.005 * math.sin(900 * a)) * math.sin(a)) for a in turn]
        short = outline.listed([[*ring, ring[0]]])
        self.assertLessEqual(sum(map(len, short)), outline.MOST_CORNERS)
        self.assertGreater(len(short[0]), 50)

    def test_an_islet_is_left_out(self):
        square = [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]
        islet = [(x / 1_000 + 3, y / 1_000) for x, y in square]
        self.assertEqual(1, len(outline.listed([square, islet])))


REGISTER = "COD_UNICO_ENDERECO;COD_UF;COD_MUNICIPIO;D;S;C;Q;F;CEP;L;NOM_TIPO_SEGLOGR;NOM_TITULO_SEGLOGR;NOM_SEGLOGR;NUM_ENDERECO;M" + (
    ";" * 10
) + ";LATITUDE;LONGITUDE;NV_GEO_COORD;K"


def address(number, lat, lon, level=1, street="RUA;;DO SOL"):
    return f"1;99;9900001;1;1;1;1;1;1;X;{street};{number};" + ";" * 10 + f";{lat};{lon};{level};1"


def unpacked(blob):
    values, value, shift = [], 0, 0
    for byte in blob:
        value |= (byte & 127) << shift
        shift += 7
        if byte < 128:
            values.append(value)
            value = shift = 0
    house, houses = (0, 0, 0), []
    for number, lat, lon in zip(*[iter(values)] * 3, strict=True):
        step = (number, *(v >> 1 if v % 2 == 0 else -(v + 1 >> 1) for v in (lat, lon)))
        house = tuple(a + b for a, b in zip(house, step, strict=True))
        houses.append(house)
    return houses


class AddressTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.at = pathlib.Path(folder.name)

    def cut(self, *lines, head=REGISTER):
        with zipfile.ZipFile(self.at / "99_AA.zip", "w") as file:
            file.writestr("99_AA.csv", "\n".join((head, *lines)) + "\n")
        script = pathlib.Path(__file__).parent / "addresses.sh"
        done = subprocess.run([script, self.at / "99_AA.zip", self.at / "aa.csv.gz"], capture_output=True, text=True, check=False)
        return done.returncode, gzip.open(self.at / "aa.csv.gz", "rt").read().splitlines() if done.returncode == 0 else done.stderr

    def test_a_number_is_written_once_where_it_is_best_known(self):
        lines = (address(20, -1.121, -2.5, 2), address(20, -1.123456, -2.5, 1), address(3, -1.1, -2.1))
        self.assertEqual((0, ["RUA DO SOL;3;-1.10000;-2.10000", "RUA DO SOL;20;-1.12346;-2.50000"]), self.cut(*lines))

    def test_a_house_with_no_number_or_no_place_of_its_own_is_left_out(self):
        self.assertEqual((0, []), self.cut(address(0, -1.1, -2.1), address("", -1.1, -2.1), address(7, -1.1, -2.1, 4)))

    def test_a_register_laid_out_another_way_is_refused(self):
        status, said = self.cut(address(3, -1.1, -2.1), head=REGISTER.replace("LATITUDE", "LAT"))
        self.assertNotEqual(0, status)
        self.assertIn("columns", said)

    def test_what_is_packed_comes_out_the_same(self):
        houses = [(1, -2355601, -4665953), (150, -2355700, -4665800), (151, 40, 9), (99999, 0, 0)]
        self.assertEqual(houses, unpacked(places.packed(reversed(houses))))

    def test_two_streets_of_one_name_in_a_town_both_keep_their_numbers(self):
        status, lines = self.cut(address(5, -1.1, -2.1), address(5, -1.4, -2.1))
        self.assertEqual((0, 2), (status, len(lines)))

    def test_small_words_do_not_matter_and_a_letter_for_a_name_does(self):
        self.assertEqual(places.key("RUA SENHOR DO BONFIM"), places.key("Rua Senhor Bonfim"))
        self.assertEqual(3, len({places.key(name) for name in ("Rua A", "RUA E", "Rua O")}))

    def test_a_registered_house_goes_to_the_street_of_its_name_it_is_beside(self):
        def street(name, x):
            line = {"type": "LineString", "coordinates": [[x, -1.0], [x + 0.001, -1.0], [x + 0.002, -1.0]]}
            return json.dumps({"type": "Feature", "properties": {"name": name, "highway": "residential"}, "geometry": line})

        (self.at / "names").write_text("\n".join((street("Rua do Sol", 2.0), street("Rua do Sol", 2.03))))
        (self.at / "towns").write_text("")
        self.cut(
            # One of each street, and the first is also written twice: the one beside the street is kept.
            address(5, -1.0001, 2.001), address(5, -1.0001, 2.031), address(5, -1.0001, 1.9985),
            # Of a street of that name the map lacks, 5 km away, and of one of another name.
            address(9, -1.05, 2.001), address(1, -1.0, 2.001, street="RUA;;DA LUA"),
        )
        places.main(self.at / "names", self.at / "towns", self.at / "db", self.at / "aa.csv.gz")
        db = sqlite3.connect(self.at / "db")
        self.addCleanup(db.close)
        found = db.execute("SELECT p.lon, r.houses FROM register r JOIN place p ON p.id = r.street ORDER BY p.lon").fetchall()
        self.assertEqual([(200100, [(5, -100010, 200100)]), (203100, [(5, -100010, 203100)])], [(x, unpacked(b)) for x, b in found])


if __name__ == "__main__":
    unittest.main()
