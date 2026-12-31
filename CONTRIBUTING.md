# Contributing

Thank you for helping. This repository is small: a workflow, two Python tools and a list of
regions. The data itself is OpenStreetMap's.

## A camera or a traffic light is wrong or missing

Fix it in OpenStreetMap, at <https://www.openstreetmap.org/fixthemap>. The next weekly build
picks it up, for this app and for every other one. Nothing is corrected by hand here.

## Ideas for a lighter pipeline

This is the help we want most. See "Help wanted" in the [README](README.md) and open an issue
with the idea form. Say where the data would come from, how large the downloads are, and what
the terms of that source allow.

## Adding a region

Open an issue first. A region costs one whole read of its extract, so regions are added one
at a time. The change itself is one line in `tools/regions.txt`.

A region to keep whole on a phone is a line in `tools/offline/regions.json`: its code in ISO
3166-2 and the extract it is cut from. A new extract is added by hand to the sources release.
Where the extract lacks a piece of the border, `border` names the one next to it, which has it.

## Changing the tools or the workflow

1. Open an issue before a large change.
2. Keep the tools on the Python standard library. No dependency is installed to build.
3. Try it on a small extract:

   ```sh
   osmium tags-filter region.osm.pbf n/highway=speed_camera,traffic_signals -R -f opl -o points.opl
   python3 tools/build.py points.opl countries.geojson site 2026-12-22
   ```

4. In the workflow, pin every action by commit, give every job a timeout and the least
   permissions, and run `actionlint` and `zizmor` on it.
5. The `v1` format does not change. A different format is a new folder.
6. Use a [Conventional Commits](https://www.conventionalcommits.org) title and sign your
   commits.

## Licences

Code you contribute is under the Apache License 2.0. The published data stays under the Open
Database License of OpenStreetMap. Do not add data from a source with other terms to it.
The one exception is `flood/`, where each source is a file of its own that carries its licence.
