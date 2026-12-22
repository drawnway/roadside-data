# Drawnway roadside data

Speed cameras and traffic lights of the whole world, taken from
[OpenStreetMap](https://www.openstreetmap.org) once a week and published as small static
files. The [Drawnway](https://github.com/drawnway/drawnway) navigation app reads them to warn
of a camera ahead and to draw traffic lights on the map.

No server runs here. A scheduled workflow applies the daily changes of OpenStreetMap to the
points kept from the last run, and GitHub Pages serves the result. The planet file is read
once, to start.

## Files

Base address: `https://drawnway.github.io/roadside-data/v1/`

| File | What it holds |
|---|---|
| `manifest.json` | The date of the data, the counts, the zoom and the list of tiles that exist |
| `7/{x}/{y}.csv` | The points inside one Web Mercator tile at zoom 7 |
| `state.osm.pbf` | The same points as OpenStreetMap data, which the next run starts from |

A tile that is not in the manifest has no points. Each line of a tile is one point:

```
kind,lat,lon,limit,country
c,-23.55630,-46.71765,90,BR
s,-23.52819,-46.66192,,
```

- `kind`: `c` is a speed camera (`highway=speed_camera`), `s` a traffic light
  (`highway=traffic_signals`).
- `limit`: the speed limit of a camera in km/h, from `maxspeed`. Empty when unknown.
- `country`: ISO 3166-1 alpha-2 of a camera, from [Natural Earth](https://www.naturalearthdata.com)
  outlines. Some countries forbid warning drivers of cameras, and an app needs the country to
  follow that. Empty when unknown.

The `v1` format does not change. A different format gets a new folder.

## Something is wrong or missing

The data is OpenStreetMap's. Fix it there, at <https://www.openstreetmap.org/fixthemap>, and
the next weekly build picks it up for every app.

## Build it yourself

```sh
osmium tags-filter region.osm.pbf n/highway=speed_camera,traffic_signals -R -f opl -o points.opl
python3 tools/build.py points.opl countries.geojson site 2026-12-22
```

`countries.geojson` is `ne_10m_admin_0_countries.geojson` from Natural Earth.

## License

The data is © OpenStreetMap contributors and is made available under the
[Open Database License](https://opendatacommons.org/licenses/odbl/1-0/). Anything you build
from it must keep that credit and that license. Country outlines are from Natural Earth, in
the public domain. The code in this repository is under the Apache License 2.0.
