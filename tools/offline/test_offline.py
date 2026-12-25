"""python3 -I tools/offline/test_offline.py"""

import gzip
import json
import math
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import importlib

import coverage
import outline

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


if __name__ == "__main__":
    unittest.main()
