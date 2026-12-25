"""Writes the list of regions the app reads, and names the files as they are published.

    list.py <regions.json> <packs folder> <old list or -> <new list> <release> <files folder>

A pack is a folder named after its region with `made.txt`, `outline.json`, `coverage.json`,
`roads.tar.gz`, `map.mbtiles` and `places.db.gz`. Its files are moved to the files folder as the release is to
have them. Regions with no pack keep their entry of the old list. A list that would not be right
for a phone, or a release larger than this repository should hold, is refused.
Standard library only.
"""

import hashlib
import json
import pathlib
import re
import sys

FORMAT = 1
FILES = (("roads", "roads.tar.gz"), ("map", "map.mbtiles"), ("places", "places.db.gz"))

GB = 1_000_000_000
# GitHub refuses a file of 2 GiB in a release.
MOST_FILE = 2 * GB
# All of Brazil is near 3 GB. Far more than that is a mistake, and is not published.
MOST_RELEASE = 8 * GB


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


def entry(region, pack, release, ready):
    made = (pack / "made.txt").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", made):
        raise SystemExit(f"{region['id']} has no day: {made}")
    files = []
    for kind, name in FILES:
        path = pack / name
        size = path.stat().st_size
        if not 0 < size < MOST_FILE:
            raise SystemExit(f"{path} has {size} bytes")
        published = f"{region['id']}-{name}"
        files.append(
            {
                "kind": kind,
                "path": f"{release}/{published}",
                "bytes": size,
                "unpacked": unpacked(path),
                "sha256": digest(path),
            }
        )
        path.rename(ready / published)
    outline = json.loads((pack / "outline.json").read_text(encoding="utf-8"))
    if not outline:
        raise SystemExit(f"{region['id']} has no outline")
    coverage = json.loads((pack / "coverage.json").read_text(encoding="utf-8"))
    about = {key: region[key] for key in ("id", "country", "name")}
    return {**about, "made": made, "coverage": coverage, "outline": outline, "files": files}


def size_of(regions):
    return sum(file["bytes"] for region in regions for file in region["files"])


def main(regions, packs, old, new, release, ready):
    known = {} if old == "-" else {one["id"]: one for one in json.loads(pathlib.Path(old).read_text(encoding="utf-8"))["regions"]}
    ready = pathlib.Path(ready)
    ready.mkdir(parents=True, exist_ok=True)
    made = []
    for region in json.loads(pathlib.Path(regions).read_text(encoding="utf-8")):
        pack = pathlib.Path(packs, region["id"])
        if pack.is_dir():
            made.append(entry(region, pack, release, ready))
    if not made:
        raise SystemExit("no region was built")
    if size_of(made) > MOST_RELEASE:
        raise SystemExit(f"{size_of(made) // 1_000_000} MB is too much for one release")
    known |= {one["id"]: one for one in made}
    listed = {"format": FORMAT, "regions": [known[key] for key in sorted(known)]}
    pathlib.Path(new).write_text(json.dumps(listed, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    for one in listed["regions"]:
        print(one["id"], one["made"], size_of([one]) // 1_000_000, "MB")
    print("in this release", size_of(made) // 1_000_000, "MB")


if __name__ == "__main__":
    if len(sys.argv) != 7:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
