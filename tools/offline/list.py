"""Writes the list of regions the app reads.

    list.py <regions.json> <packs folder> <old list or -> <new list>

A pack is a folder named after its region with `made.txt`, `outline.json`, `roads.tar.gz`,
`map.mbtiles` and `places.db.gz`. Regions with no pack keep their entry of the old list.
Standard library only.
"""

import hashlib
import json
import pathlib
import sys

FORMAT = 1
FILES = (("roads", "roads.tar.gz"), ("map", "map.mbtiles"), ("places", "places.db.gz"))


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def unpacked(path):
    """The size a gzip file says it had, kept in its last four bytes. Enough under 4 GB."""
    if path.suffix != ".gz":
        return path.stat().st_size
    with path.open("rb") as file:
        file.seek(-4, 2)
        return int.from_bytes(file.read(4), "little")


def entry(region, pack):
    made = (pack / "made.txt").read_text(encoding="utf-8").strip()
    files = []
    for kind, name in FILES:
        path = pack / name
        files.append(
            {
                "kind": kind,
                "path": f"{region['id']}-{made}/{name}",
                "bytes": path.stat().st_size,
                "unpacked": unpacked(path),
                "sha256": digest(path),
            }
        )
    outline = json.loads((pack / "outline.json").read_text(encoding="utf-8"))
    return {**{key: region[key] for key in ("id", "country", "name")}, "made": made, "outline": outline, "files": files}


def main(regions, packs, old, new):
    known = {} if old == "-" else {one["id"]: one for one in json.loads(pathlib.Path(old).read_text(encoding="utf-8"))["regions"]}
    for region in json.loads(pathlib.Path(regions).read_text(encoding="utf-8")):
        pack = pathlib.Path(packs, region["id"])
        if pack.is_dir():
            known[region["id"]] = entry(region, pack)
    listed = {"format": FORMAT, "regions": [known[key] for key in sorted(known)]}
    pathlib.Path(new).write_text(json.dumps(listed, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    for one in listed["regions"]:
        print(one["id"], one["made"], sum(file["bytes"] for file in one["files"]) // 1_000_000, "MB")


if __name__ == "__main__":
    if len(sys.argv) != 5:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
