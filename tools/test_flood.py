"""Tests of flood.py and flood_sao_paulo.py. Run with: python3 -I tools/test_flood.py"""

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))
import flood  # noqa: E402
import flood_sao_paulo as city  # noqa: E402

LINE = ((0.1, 0.1), (0.1, 0.2))
SOURCE = {
    "name": "City",
    "site": "https://city.example",
    "licence": "CC BY 4.0",
    "date": "2026-12-01",
    "areas": [[[0.1, -0.1], [0.1, 0.1], [0.2, 0.0]]],
}


def way(tags: dict, line=LINE, number: int = 1) -> dict:
    points = [{"lat": lat, "lon": lon} for lat, lon in line]
    return {"type": "way", "id": number, "tags": {"highway": "primary"} | tags, "geometry": points}


class LineTest(unittest.TestCase):
    def test_keeps_a_road_that_floods(self):
        for tags in ({"flood_prone": "yes"}, {"hazard": "flooding"}, {"hazard": "slippery;flooding"}):
            self.assertEqual(flood.line_of(way(tags)), [[0.1, 0.1], [0.1, 0.2]], tags)

    def test_leaves_out_what_no_car_or_no_flood_reaches(self):
        floods = {"flood_prone": "yes"}
        for tags in (
            {},
            {"hazard": "ice"},
            {"flood_prone": "no", "hazard": "flooding"},
            floods | {"highway": "footway"},
            floods | {"bridge": "yes"},
        ):
            self.assertIsNone(flood.line_of(way(tags)), tags)
        self.assertIsNone(flood.line_of(way(floods, line=LINE[:1])))


class SourceTest(unittest.TestCase):
    def test_a_source_says_who_made_it_and_under_what_licence(self):
        self.assertEqual(flood.problems_of(SOURCE), [])
        for name in flood.CREDIT:
            self.assertTrue(flood.problems_of({k: v for k, v in SOURCE.items() if k != name}), name)
        self.assertTrue(flood.problems_of(SOURCE | {"areas": []}))
        self.assertTrue(flood.problems_of(SOURCE | {"areas": [[[0.1, 0.1], [0.1, 0.2]]]}))
        self.assertTrue(flood.problems_of(SOURCE | {"site": "http://city.example"}))

    def test_the_published_sources_can_be_read(self):
        for path in (HERE.parent / "flood").glob("*.json"):
            self.assertEqual(flood.problems_of(json.loads(path.read_text(encoding="utf-8"))), [], path)


class ToolTest(unittest.TestCase):
    def run_tool(self, answer: dict, out: str, source: dict = SOURCE) -> subprocess.CompletedProcess:
        folder = pathlib.Path(out)
        (folder / "answer.json").write_text(json.dumps(answer), encoding="utf-8")
        (folder / "city.json").write_text(json.dumps(source), encoding="utf-8")
        command = [sys.executable, "-I", str(HERE / "flood.py"), f"{out}/answer.json", "2026-12-30", out, f"{out}/city.json"]
        return subprocess.run(command, capture_output=True, text=True, check=False)

    def test_each_source_has_files_of_its_own(self):
        ways = [way({"flood_prone": "yes"}, number=n) for n in range(flood.FEWEST)]
        with tempfile.TemporaryDirectory() as out:
            done = self.run_tool({"elements": ways}, out)
            self.assertEqual(done.returncode, 0, done.stderr)
            root = pathlib.Path(out) / "v1" / "flood"
            listed = (root / "tiles.txt").read_text(encoding="utf-8").split()
            # The area of the city crosses the meridian of Greenwich, so it is in two tiles.
            self.assertEqual(listed, ["city/63/63", "city/64/63", "osm/64/63"])
            for name in listed:
                self.assertTrue((root / f"{name}.json").is_file(), name)
            osm = json.loads((root / "osm/64/63.json").read_text(encoding="utf-8"))
            self.assertEqual((osm["licence"], osm["date"], "areas" in osm), ("ODbL 1.0", "2026-12-30", False))
            other = json.loads((root / "city/64/63.json").read_text(encoding="utf-8"))
            self.assertEqual((other["licence"], "lines" in other), ("CC BY 4.0", False))

    def test_a_damaged_answer_or_source_publishes_nothing(self):
        ways = [way({"flood_prone": "yes"}, number=n) for n in range(flood.FEWEST)]
        for answer, source in (
            ({"elements": ways[1:]}, SOURCE),
            ({"elements": ways, "remark": "timed out"}, SOURCE),
            ({"elements": ways}, SOURCE | {"licence": ""}),
        ):
            with tempfile.TemporaryDirectory() as out:
                self.assertEqual(self.run_tool(answer, out, source).returncode, 1)
                self.assertFalse((pathlib.Path(out) / "v1").exists())


def stain(cell: tuple[int, int], depth: float = 0.5, share: float = 1.0) -> dict:
    """Flooded ground in the middle of a cell of the grid."""
    half = city.CELL_M * share**0.5 / 2
    x, y = [(side + 0.5) * city.CELL_M for side in cell]
    ring = [(x - half, y - half), (x + half, y - half), (x + half, y + half), (x - half, y + half)]
    corners = [[a / city.EAST, b / city.NORTH] for a, b in [*ring, ring[0]]]
    return {"properties": {"qt_profundidade_maxima": depth}, "geometry": {"type": "Polygon", "coordinates": [corners]}}


def report(x: float, day: str) -> dict:
    return {"properties": {"dt_ocorrencia": f"{day}Z"}, "geometry": {"coordinates": [x / city.EAST, 0.0]}}


class CityTest(unittest.TestCase):
    def test_a_cell_counts_when_enough_of_it_floods_and_it_is_no_river(self):
        self.assertEqual(city.cells_of([stain((0, 0))]), {(0, 0)})
        self.assertEqual(city.cells_of([stain((0, 0), depth=0.29)]), set())
        self.assertEqual(city.cells_of([stain((0, 0), share=0.39)]), set())
        self.assertEqual(city.cells_of([stain((0, 0)), stain((0, 0), depth=2.0, share=0.31)]), set())

    def test_cells_side_by_side_are_one_place_and_those_at_a_corner_two(self):
        self.assertEqual(len(city.outlines({(0, 0), (1, 0), (1, 1)})), 1)
        self.assertEqual(len(city.outlines({(0, 0), (1, 1)})), 2)
        # Around a cell that stays dry the ring is one, and closes.
        ring = {(x, y) for x in range(3) for y in range(3)} - {(1, 1)}
        self.assertEqual(len(city.outlines(ring)), 1)

    def test_only_a_place_that_flooded_on_two_days_counts(self):
        self.assertEqual(city.again([report(0, "2026-01-01")]), [])
        self.assertEqual(city.again([report(0, "2026-01-01"), report(50, "2026-01-01")]), [])
        self.assertEqual(city.again([report(0, "2026-01-01"), report(101, "2026-02-01")]), [])
        self.assertEqual(len(city.again([report(0, "2026-01-01"), report(50, "2026-02-01")])), 1)


if __name__ == "__main__":
    unittest.main()
