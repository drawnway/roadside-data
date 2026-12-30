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
| `closed/tiles.txt` | The tiles that have a road that closes at some hours, one `x/y` a line |
| `closed/{x}/{y}.json` | Those roads, inside one Web Mercator tile at zoom 7 |
| `flood/tiles.txt` | The files with places that flood, one `source/x/y` a line |
| `flood/{source}/{x}/{y}.json` | Those places, from one source, inside one Web Mercator tile at zoom 7 |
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

## Roads that close at some hours

Avenues closed to cars on Sundays, streets closed for school or for a market. For the whole
world, from the `access`, `vehicle`, `motor_vehicle` and `motorcar` tags of OpenStreetMap that
say `no` at some hours, such as `motor_vehicle:conditional=no @ (Su 07:00-17:00)`.

A file is `{"elements":[...]}` in the form the Overpass API answers in: each way with its `id`,
its `geometry` and the tags that say its name, its direction and when it closes. A way that
crosses into another tile is in both. A tile that is not in `tiles.txt` has none.

They are asked for once a week, in one request. When the service gives no whole answer the last
one that was whole is published again. A closure that is not in OpenStreetMap is not here: the
place to add it is OpenStreetMap, and it arrives the week after.

## Places that flood

Roads and ground that heavy rain puts under water. They say where it floods, never that it is
flooded now: an app shows them together with a forecast or an official warning.

| Source | Where | What | Licence |
|---|---|---|---|
| `osm` | The world | Roads tagged `flood_prone=yes` or with a `hazard` of flooding, but no bridges | ODbL 1.0 |
| `geosampa` | São Paulo | Ground a rain of once in 5 years covers with 30 cm or more, and places reported flooded on more than one day | CC BY-SA 4.0 |

A file is `{"name", "site", "licence", "date", "lines", "areas"}`: who made the data, where they
publish it, its licence and its day, then roads and outlines as lists of `[lat, lon]`. A file
holds one source only, because their licences do not mix. Show `name` wherever you show a place.
Skip a source you do not want, and expect new ones.

`osm` is asked for once a week, in one request. The others are files in `flood/`, written by hand
with a tool when the source changes: `tools/flood_sao_paulo.py` says how. To add your city, open an
issue with a link to the data and its licence. It needs a licence that lets anyone share it.

## Regions for use with no network

`regions.json`, under the same address, lists regions a phone can keep whole: the roads to
calculate routes, the map to draw and the places to search. The files are assets of the
[releases](https://github.com/drawnway/roadside-data/releases) of this repository.

```json
{"format": 1, "regions": [{
  "id": "br-sp", "country": "BR", "name": "São Paulo", "made": "2026-12-23",
  "outline": [[[-46.1, -23.2], [-46.0, -23.3]]],
  "files": [{"kind": "roads", "path": "regions-1-1/br-sp-roads.tar.gz",
             "bytes": 215436340, "unpacked": 562780160, "sha256": "..."}]
}]}
```

- `outline`: the region as rings of longitude and latitude, simplified to about 200 m, or more
  where a border is long.
- `coverage`: what OpenStreetMap knows there: the length of the main roads, from motorways to
  tertiary ones, in `km`; the share of it, in percent, with a speed limit (`limits`), a number of
  `lanes`, street lighting (`lit`), a `surface` and a `width`; and how many speed `cameras`,
  traffic `signals` and `tolls` are mapped. Regions built before 2026-12-26 have none.
- `path`: under `https://github.com/drawnway/roadside-data/releases/download/`.
- `roads`: tiles of [Valhalla](https://github.com/valhalla/valhalla) 3.9, as one tar.
- `map`: vector tiles of the [OpenMapTiles](https://openmaptiles.org) schema, as MBTiles.
- `places`: names of streets and places with their positions and house numbers, as SQLite.
  `tools/offline/places.py` says how it is laid out. In Brazil it also has the house numbers of
  the 2022 census, packed by street in the table `register`.

The 27 states of Brazil are there. Once a month the `Regions` workflow brings the extracts up to
date, builds each region again and publishes them. The extracts themselves are kept in a
`sources` release, so Geofabrik is asked only for the changes, with the tool it offers for it. The
set in use and the one before it are kept, and older ones are deleted.

The `Addresses` workflow, run by hand once for each census, cuts the address register of each state
and publishes it as the release `addresses-br-2022`. A region names that release in `addresses`.

## Driving restrictions by plate

`restrictions.json`, under the same address, says where and when a vehicle may not be driven
because of the last digit of its plate. São Paulo is there. It is `restrictions/rules.json` of this
repository, edited by hand and checked by `tools/check_restrictions.py`.

**It is not legal advice.** A rule can change before this file does. The signs on the road and the
official source decide.

| Field of a zone | What it holds |
|---|---|
| `id` | Never changes and is never used again for another |
| `name`, `country`, `source` | What the driver calls the rule, ISO 3166-1 alpha-2, and the official text |
| `valid_from`, `valid_until` | The days the rule is vouched for. After them it is not known, which does not mean free |
| `utc_offset_min` | Local time as minutes from UTC. A place with daylight saving needs an edit at each change |
| `precision` | `coarse` when the outline is a rough drawing. Optional |
| `vehicles` | Any of `car`, `motorcycle`, `scooter`, `truck`. Without it the rule holds for all |
| `polygon` | 3 to 500 points `[lat, lon]`, not closed, not across the 180th meridian |
| `windows` | `{"weekday": "mon", "start_min": 420, "end_min": 600}`, in minutes of the local day. One across midnight belongs to the day it starts on |
| `digits` | The restricted last digits of each weekday |
| `suspended`, `holidays` | Periods, both ends included, and days the rule does not hold |

To propose a change, edit the file, set `updated`, run the check and link the official source in the
pull request. Draw an outline from OpenStreetMap, never from a map with other terms.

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
python3 tools/closed.py answer-to-closed.overpassql.json site
python3 tools/flood.py answer-to-flood.overpassql.json 2026-12-22 site flood/*.json
```

A region for use with no network, and then the list with it:

```sh
gh release download <newest sources release> --repo drawnway/roadside-data --dir work/source
tools/offline/region.sh br-sp work
python3 tools/offline/list.py tools/offline/regions.json work/packs - regions.json my-release files
```

`countries.geojson` is `ne_10m_admin_0_countries.geojson` from Natural Earth.

## License

The data is © OpenStreetMap contributors and is made available under the
[Open Database License](https://opendatacommons.org/licenses/odbl/1-0/). Anything you build
from it must keep that credit and that license. The map of a region also follows the
[OpenMapTiles](https://openmaptiles.org) schema, whose design is under CC-BY: a map drawn from
it credits "© OpenMapTiles © OpenStreetMap contributors". Default speeds come from
[OpenStreetMapSpeeds](https://github.com/OpenStreetMapSpeeds/schema), under the MIT license.
Time zones come from [Timezone Boundary Builder](https://github.com/evansiroky/timezone-boundary-builder),
under the Open Database License too, so a road closed at some hours is known to be closed.
House numbers of Brazil come from the
[CNEFE](https://www.ibge.gov.br/estatisticas/sociais/populacao/38734-cadastro-nacional-de-enderecos-para-fins-estatisticos.html),
the national address register of the 2022 census, by IBGE. Only street, number and place are kept, and IBGE
is to be credited as the source.
The places that flood in São Paulo, `flood/geosampa.json` and the files made from it, come from
[GeoSampa](https://geosampa.prefeitura.sp.gov.br), by the Prefeitura de São Paulo, changed as
`tools/flood_sao_paulo.py` says, and are under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
Country outlines are from Natural Earth, in the public domain. The code in this repository is under the Apache License 2.0.
