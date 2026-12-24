#!/usr/bin/env bash
# Builds what one region needs to be kept whole on a phone: roads, map and places.
#
#   region.sh <region id> <work folder>
#
# Needs osmium, jq, Java 25, Python 3.11 and Docker. The work folder keeps what was downloaded,
# so running it again only builds. Delete source.osm.pbf in it to start from newer data. São
# Paulo takes about ten minutes, 8 GB of disk and 4 GB of memory.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
id="${1:?which region}"
mkdir -p "${2:?which folder}/$id" "$2/shared" "$2/packs/$id"
root="$(cd "$2" && pwd)"
work="$root/$id"
shared="$root/shared"
pack="$root/packs/$id"

region="$(jq --exit-status --arg id "$id" '.[] | select(.id == $id)' "$here/regions.json")"
source_url="$(jq --raw-output .source <<< "$region")"
boundary="$(jq --raw-output .boundary <<< "$region")"

VALHALLA="ghcr.io/valhalla/valhalla:3.9.2"
PLANETILER_URL="https://github.com/onthegomap/planetiler/releases/download/v0.11.2/planetiler.jar"
SPEEDS_URL="https://raw.githubusercontent.com/OpenStreetMapSpeeds/schema/master/default_speeds.json"
AGENT="drawnway-roadside-data (https://github.com/drawnway/roadside-data)"

fetch() {
  if [[ -s "$2" ]]; then return; fi
  curl --fail --silent --show-error --location --retry 3 --user-agent "$AGENT" --output "$2.part" "$1"
  mv "$2.part" "$2"
}

engine() {
  docker run --rm --volume "$work:/work" --volume "$shared:/shared:ro" "$VALHALLA" "$@"
}

echo "== data"
fetch "$source_url" "$work/source.osm.pbf"
fetch "$PLANETILER_URL" "$shared/planetiler.jar"
fetch "$PLANETILER_URL.sha256" "$shared/planetiler.sha256"
printf '%s  %s\n' "$(cut -d ' ' -f 1 "$shared/planetiler.sha256")" "$shared/planetiler.jar" | shasum -a 256 --check
fetch "$SPEEDS_URL" "$shared/default_speeds.json"
cd "$work"
osmium tags-filter source.osm.pbf "r/ISO3166-2=$boundary" -o boundary.osm.pbf --overwrite
osmium export boundary.osm.pbf --geometry-types=polygon -o boundary.geojson --overwrite
python3 -I "$here/outline.py" boundary.geojson "$id" region.poly "$pack/outline.json"
osmium extract --polygon region.poly source.osm.pbf -o region.osm.pbf --overwrite
osmium fileinfo --extended --get data.timestamp.last region.osm.pbf | cut -c 1-10 > "$pack/made.txt"

echo "== roads"
mkdir -p tiles
engine valhalla_build_config --mjolnir-tile-dir /work/tiles --mjolnir-tile-extract /work/roads.tar \
  --mjolnir-admin /work/admins.sqlite --mjolnir-default-speeds-config /shared/default_speeds.json > config.json
engine valhalla_build_admins --config /work/config.json /work/region.osm.pbf
engine valhalla_build_tiles --config /work/config.json /work/region.osm.pbf > tiles.log 2>&1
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
python3 -I "$here/places.py" names.jsonl towns.jsonl places.db
gzip -9 --no-name --stdout places.db > "$pack/places.db.gz"

ls -l "$pack"
