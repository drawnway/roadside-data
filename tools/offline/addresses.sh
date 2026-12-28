#!/usr/bin/env bash
# Cuts the address register of a Brazilian state down to what a map needs: street, number, place.
#
#   addresses.sh <file of the state, as IBGE publishes it> <addresses.csv.gz>
#
# The register is the CNEFE of the 2022 census, by IBGE. It names nobody. What is left of it is one
# line for each number of a street, as in "RUA AUGUSTA;1500;-23.55601;-46.65953", the streets of a
# municipality together. Two streets of one name in a municipality are told apart by where they are,
# to about a kilometer. A place known only by its block or by less is left out.
set -euo pipefail

from="${1:?which file}"
to="${2:?which target}"
export LC_ALL=C

unzip -p "$from" | cut -d ';' -f 3,11-14,26-28 | awk -F ';' '
  NR == 1 {
    if ($0 != "COD_MUNICIPIO;NOM_TIPO_SEGLOGR;NOM_TITULO_SEGLOGR;NOM_SEGLOGR;NUM_ENDERECO;LATITUDE;LONGITUDE;NV_GEO_COORD") {
      print "the columns are not the ones expected: " $0 > "/dev/stderr"; exit 1
    }
    next
  }
  $5 ~ /^[1-9][0-9]*$/ && length($5) < 7 && $8 ~ /^[123]$/ && $4 != "" {
    printf "%s;%s %s %s;%06d;%s;%.5f;%.5f\n", $1, $2, $3, $4, $5, $8, $6, $7
  }' | sort | awk -F ';' '
  # Numbers as long as each other are in order as text. The first of one number is the best placed.
  { row = int($5 * 100); column = int($6 * 100); at = $1 ";" $2 ";" $3 }
  at != last { delete seen; last = at }
  !((row, column) in seen) { seen[row, column] = 1; name = $2; gsub(/  +/, " ", name); print name ";" $3 + 0 ";" $5 ";" $6 }' | gzip -9 --no-name > "$to.part"
mv "$to.part" "$to"
