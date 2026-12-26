"""Tests of closed.py. Run with: python3 -I tools/test_closed.py"""

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))
import closed  # noqa: E402


def way(tags: dict, line=((0.1, 0.1), (0.1, 0.2)), number: int = 1) -> dict:
    points = [{"lat": lat, "lon": lon} for lat, lon in line]
    return {"type": "way", "id": number, "tags": {"highway": "primary"} | tags, "geometry": points}


SUNDAYS = {"motor_vehicle:conditional": "no @ (Su 07:00-17:00)"}


class RowTest(unittest.TestCase):
    def test_keeps_the_hours_and_what_they_depend_on(self):
        row = closed.row_of(way(SUNDAYS | {"name": "Main Street", "surface": "asphalt", "oneway": "yes"}))
        self.assertEqual(row["tags"], SUNDAYS | {"name": "Main Street", "oneway": "yes"})

    def test_leaves_out_what_no_car_drives_or_never_closes(self):
        self.assertIsNone(closed.row_of(way(SUNDAYS | {"highway": "footway"})))
        self.assertIsNone(closed.row_of(way({"motor_vehicle:conditional": "destination @ (Su)"})))
        self.assertIsNone(closed.row_of(way({"maxspeed:conditional": "no @ (Su)"})))
        self.assertIsNone(closed.row_of(way(SUNDAYS, line=((0.1, 0.1),))))

    def test_a_road_of_one_side_only_is_kept(self):
        self.assertIsNotNone(closed.row_of(way({"access:backward:conditional": "no @ (Mo-Fr)"})))


class TilesTest(unittest.TestCase):
    def test_a_road_over_an_edge_is_in_every_tile_it_touches(self):
        row = closed.row_of(way(SUNDAYS, line=((0.1, -0.1), (-0.1, 0.1))))
        self.assertEqual(closed.tiles_of(row), {(63, 63), (64, 63), (63, 64), (64, 64)})

    def test_a_road_over_the_180th_meridian_does_not_take_a_whole_row(self):
        row = closed.row_of(way(SUNDAYS, line=((0.1, 179.9), (0.1, -179.9))))
        self.assertEqual(closed.tiles_of(row), {(127, 63), (0, 63)})


class MainTest(unittest.TestCase):
    def run_on(self, answer: dict) -> tuple[int, pathlib.Path]:
        folder = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "answer.json").write_text(json.dumps(answer), encoding="utf-8")
        command = [sys.executable, "-I", HERE / "closed.py", folder / "answer.json", folder / "site"]
        return subprocess.run(command, capture_output=True, check=False).returncode, folder / "site/v1/closed"

    def test_writes_each_tile_and_the_list_of_them(self):
        status, out = self.run_on({"elements": [way(SUNDAYS, number=i) for i in range(closed.FEWEST)]})
        self.assertEqual(status, 0)
        self.assertEqual((out / "tiles.txt").read_text(), "64/63\n")
        self.assertEqual(len(json.loads((out / "64/63.json").read_text())["elements"]), closed.FEWEST)

    def test_refuses_an_answer_that_is_not_whole(self):
        many = [way(SUNDAYS, number=i) for i in range(closed.FEWEST)]
        self.assertEqual(self.run_on({"elements": many, "remark": "timed out"})[0], 1)
        self.assertEqual(self.run_on({"elements": many[1:]})[0], 1)


if __name__ == "__main__":
    unittest.main()
