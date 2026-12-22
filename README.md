# Drawnway roadside data

Speed cameras and traffic lights, taken from [OpenStreetMap](https://www.openstreetmap.org)
once a week and published as small static files. The
[Drawnway](https://github.com/drawnway/drawnway) navigation app reads them to warn of a camera
ahead and to draw traffic lights on the map.

No server runs here. A scheduled workflow builds the files and GitHub Pages serves them.

## What is covered

Brazil, the United States, China and Spain, the countries of the languages the app speaks
first. The list is `tools/regions.txt`. Outside them the app asks a public map service.

## Help wanted: the rest of the world

A region is read whole once, from its [Geofabrik](https://download.geofabrik.de) extract, and
filtered as it arrives. After that the workflow downloads only the daily changes of the
region, a few megabytes, and lays them over the points it kept.

The first read is the cost. The four regions together are about 18 GB. The whole planet is
about 96 GB, and reading that on free infrastructure every time a region is added is more
than we want to ask of anyone's servers. We are looking for a lighter way to start a region
and to keep the world. If you know one, open an issue: a source that already publishes these
points with their OpenStreetMap ids, a smarter way to seed, a better place to keep the state.

## Files

Base address: `https://drawnway.github.io/roadside-data/v1/`

| File | What it holds |
|---|---|
| `manifest.json` | The date of the data, the counts, the zoom and the list of tiles that exist |
| `7/{x}/{y}.csv` | The points inside one Web Mercator tile at zoom 7 |
| `state/{region}.osm.pbf` | The points of one region as OpenStreetMap data, which the next run starts from |

A tile that is not in the manifest has no points. Each line of a tile is one point:

```
kind,lat,lon,limit,country
c,-23.55630,-46.71765,90,BR
x,-23.53120,-46.65480,,
b,-23.56150,-46.65600,,
s,-23.52819,-46.66192,,
```

- `kind`: `c` is a speed camera (`highway=speed_camera`), `s` a traffic light
  (`highway=traffic_signals`), `b` a speed bump (`traffic_calming` of a kind that is raised
  across the road), `x` a level crossing of a railway or a tram line (`railway=level_crossing`
  or `tram_level_crossing`). Cameras come first in a file, then crossings, bumps and lights.
  Skip a line of a kind you do not know: new kinds are added this way.
- `limit`: the speed limit of a camera in km/h, from `maxspeed`. Empty when unknown.
- `country`: ISO 3166-1 alpha-2 of a camera, from [Natural Earth](https://www.naturalearthdata.com)
  outlines. Some countries forbid warning drivers of cameras, and an app needs the country to
  follow that. Empty when unknown.

The `v1` format only gains kinds. A different format gets a new folder.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Ideas, regions and fixes to the tools are welcome.

## Something is wrong or missing

The data is OpenStreetMap's. Fix it there, at <https://www.openstreetmap.org/fixthemap>, and
the next weekly build picks it up for every app.

## Build it yourself

```sh
osmium tags-filter region.osm.pbf n/highway=speed_camera,traffic_signals n/traffic_calming \
  n/railway=level_crossing,tram_level_crossing -R -f opl -o points.opl
python3 tools/build.py points.opl countries.geojson site 2026-12-22
```

`countries.geojson` is `ne_10m_admin_0_countries.geojson` from Natural Earth.

## License

The data is © OpenStreetMap contributors and is made available under the
[Open Database License](https://opendatacommons.org/licenses/odbl/1-0/). Anything you build
from it must keep that credit and that license. Country outlines are from Natural Earth, in
the public domain. The code in this repository is under the Apache License 2.0.
