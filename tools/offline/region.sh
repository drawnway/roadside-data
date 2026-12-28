#!/usr/bin/env bash
# Builds what one region needs to be kept whole on a phone: roads, map and places.
#
#   region.sh <region id> <work folder>
#
# Needs osmium, jq, Java 25, Python 3.11 and Docker. The extract the region is cut from has to be
# in <work folder>/source: `gh release download` brings it from the newest sources release of
# this repository, and the addresses of a region that has a register from the release it names. São Paulo takes about ten minutes, 5 GB of disk and 4 GB of memory.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
id="${1:?which region}"
mkdir -p "${2:?which folder}/$id/pack" "$2/shared" "$2/packs"
root="$(cd "$2" && pwd)"
work="$root/$id"
shared="$root/shared"
# Made apart and put in place whole: a build that fails leaves the last good pack as it was.
pack="$work/pack"

region="$(jq --exit-status --arg id "$id" '.[] | select(.id == $id)' "$here/regions.json")"
source="$root/source/$(jq --raw-output .source <<< "$region").osm.pbf"
border="$(jq --raw-output --arg folder "$root/source" '.border // empty | "\($folder)/\(.).osm.pbf"' <<< "$region")"
boundary="$(jq --raw-output .boundary <<< "$region")"
country="$(jq --raw-output .country <<< "$region")"
addresses="$(jq --raw-output --arg folder "$root/source" 'select(.addresses) | "\($folder)/\(.id)-addresses.csv.gz"' <<< "$region")"

# What the build runs or reads is pinned to its content. To move to a newer one, change the
# address and the hash together.
VALHALLA="ghcr.io/valhalla/valhalla:3.9.2@sha256:1c68a8c0f870a018b3b04dddee4b21ef2f41d24bbda68fa7b48e2bee053d5eef"
PLANETILER_URL="https://github.com/onthegomap/planetiler/releases/download/v0.11.2/planetiler.jar"
PLANETILER_SHA256="ef972d7ce4688c182fe05399dbebc877cb23ea38467f91454f61c9d95fb32248"
SPEEDS_URL="https://raw.githubusercontent.com/OpenStreetMapSpeeds/schema/c9c6872d5ec656f5d290944b44eb1a103ed539fa/default_speeds.json"
SPEEDS_SHA256="9953f78c2407b8d2e3701fce6cc93c6a91b207a365a5d2f5564a6d1c231e5ba7"
ZONES="timezones-with-oceans-1970"
ZONES_URL="https://github.com/evansiroky/timezone-boundary-builder/releases/download/2026f/$ZONES.shapefile.zip"
ZONES_SHA256="1e9829c867229c1cbc9ebd20a3d77211e63e54e20376583b056f642802dcc3d3"
AGENT="drawnway-roadside-data (https://github.com/drawnway/roadside-data)"

fetch() {
  if [[ -s "$2" ]]; then return; fi
  curl --fail --silent --show-error --location --retry 3 --user-agent "$AGENT" --output "$2.part" "$1"
  mv "$2.part" "$2"
}

# Checked on every run, as a file kept from an earlier one is used again.
pinned() {
  printf '%s  %s\n' "$1" "$2" | shasum -a 256 --check
}

engine() {
  # As who runs this, or the files it writes could not be written again.
  docker run --rm --network none --user "$(id -u):$(id -g)" --workdir /work --volume "$work:/work" --volume "$shared:/shared:ro" "$VALHALLA" "$@"
}

echo "== data"
for extract in "$source" ${border:+"$border"} ${addresses:+"$addresses"}; do
  if [[ ! -s "$extract" ]]; then
    echo "$extract is missing" >&2
    exit 1
  fi
done
fetch "$PLANETILER_URL" "$shared/planetiler.jar"
pinned "$PLANETILER_SHA256" "$shared/planetiler.jar"
fetch "$SPEEDS_URL" "$shared/default_speeds.json"
pinned "$SPEEDS_SHA256" "$shared/default_speeds.json"
fetch "$ZONES_URL" "$shared/$ZONES.zip"
pinned "$ZONES_SHA256" "$shared/$ZONES.zip"
cd "$work"
osmium tags-filter "$source" "r/ISO3166-2=$boundary" -o boundary.osm.pbf --overwrite
# An extract may lack a piece of the line it ends at. The one on the other side has it.
if [[ -n "$border" ]]; then
  osmium tags-filter "$border" "r/ISO3166-2=$boundary" -o beyond.osm.pbf --overwrite
  mv boundary.osm.pbf within.osm.pbf
  osmium merge within.osm.pbf beyond.osm.pbf -o boundary.osm.pbf --overwrite
fi
osmium export boundary.osm.pbf --geometry-types=polygon -o boundary.geojson --overwrite
osmium tags-filter --omit-referenced "$source" "r/ISO3166-1=$country" -o country-tags.osm --overwrite
python3 -I "$here/outline.py" boundary.geojson "$id" country-tags.osm region.poly "$pack/outline.json" country.osm
# The country and the region, both whole: cut with the roads, neither would keep its shape.
osmium merge country.osm boundary.osm.pbf -o admins.osm.pbf --overwrite
osmium extract --polygon region.poly "$source" -o region.osm.pbf --overwrite
osmium fileinfo --extended --get data.timestamp.last region.osm.pbf | cut -c 1-10 > "$pack/made.txt"

echo "== time zones"
# Without them the router does not know what time it is at a road, and takes one closed at that hour.
# The same as valhalla_build_timezones, which downloads its own file and so cannot be pinned.
rm -rf zones zones.sqlite
unzip -q "$shared/$ZONES.zip" -d zones
shape="$(find zones -name '*.shp')"
engine spatialite_tool -i -shp "${shape%.shp}" -d zones.sqlite -t tz_world -s 4326 -g geom -c UTF-8 > zones.log 2>&1
engine spatialite zones.sqlite "SELECT CreateSpatialIndex('tz_world', 'geom');" >> zones.log 2>&1

echo "== roads"
mkdir -p tiles
engine valhalla_build_config --mjolnir-tile-dir /work/tiles --mjolnir-tile-extract /work/roads.tar \
  --mjolnir-admin /work/admins.sqlite --mjolnir-timezone /work/zones.sqlite --mjolnir-default-speeds-config /shared/default_speeds.json > config.json
engine valhalla_build_admins --config /work/config.json /work/admins.osm.pbf > admins.log 2>&1
known="$(python3 -I -c 'import sqlite3, sys; print(*(row[0] for row in sqlite3.connect(sys.argv[1]).execute("SELECT iso_code FROM admins ORDER BY admin_level")), sep="-")' admins.sqlite)"
if [[ "$known" != "$boundary" ]]; then
  echo "The router was told the region is in '$known', not in $boundary" >&2
  exit 1
fi
engine valhalla_build_tiles --config /work/config.json /work/region.osm.pbf > tiles.log 2>&1
if grep --quiet "Time zone db" tiles.log; then
  echo "The roads were built with no time zones" >&2
  exit 1
fi
engine valhalla_build_extract --config /work/config.json --overwrite
gzip -9 --no-name --stdout roads.tar > "$pack/roads.tar.gz"

echo "== map"
java -Xmx4g -jar "$shared/planetiler.jar" --download --osm-path=region.osm.pbf --polygon=region.poly \
  --output="$pack/map.mbtiles" --languages= --fetch-wikidata=false --force \
  --only-layers=landuse,landcover,water,waterway,aeroway,building,transportation,boundary,water_name,poi,transportation_name,place \
  > map.log 2>&1

echo "== places"
osmium tags-filter region.osm.pbf \
  w/highway=motorway,trunk,primary,secondary,tertiary,unclassified,residential,living_street,pedestrian,service,road \
  n/place nwr/amenity nwr/shop nwr/tourism nwr/leisure=park,stadium,sports_centre nwr/railway=station \
  nwr/aeroway=aerodrome,terminal nwr/office=government nwr/addr:housenumber nwr/historic \
  -o names.osm.pbf --overwrite
osmium export names.osm.pbf -f geojsonseq -x print_record_separator=false --add-unique-id=type_id -o names.jsonl --overwrite
osmium tags-filter region.osm.pbf r/admin_level=8 -o towns.osm.pbf --overwrite
osmium tags-filter towns.osm.pbf r/boundary=administrative -o towns8.osm.pbf --overwrite
osmium export towns8.osm.pbf --geometry-types=polygon -f geojsonseq -x print_record_separator=false -o towns.jsonl --overwrite
python3 -I "$here/places.py" names.jsonl towns.jsonl places.db ${addresses:+"$addresses"}
gzip -9 --no-name --stdout places.db > "$pack/places.db.gz"

echo "== what the map knows"
osmium tags-filter region.osm.pbf \
  w/highway=motorway,motorway_link,trunk,trunk_link,primary,primary_link,secondary,secondary_link,tertiary,tertiary_link \
  n/highway=speed_camera,traffic_signals n/barrier=toll_booth -o known.osm.pbf --overwrite
osmium export known.osm.pbf --geometry-types=point,linestring -f geojsonseq -x print_record_separator=false -o known.jsonl --overwrite
python3 -I "$here/coverage.py" known.jsonl "$pack/coverage.json"

rm -rf "$root/packs/$id"
mv "$pack" "$root/packs/$id"
ls -l "$root/packs/$id"
