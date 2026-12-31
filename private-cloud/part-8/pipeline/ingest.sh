#!/bin/sh
# Land NOAA GHCN-Daily files in s3://noaa-raw, unchanged, under the dataset version NOAA stamps on every update:
#   reference/version=<v>/   ghcnd-stations.txt, ghcnd-inventory.txt, ghcnd-states.txt, readme.txt
#   by_year/version=<v>/     <current year>.csv.gz   (every station worldwide; the job keeps the HCN ones)
#   ghcnd_hcn/version=<v>/   1,218 station .dly files (MODE=backfill only, 317 MB download)
#   latest.txt                  the version just landed, for the Spark job
#   reference/census/        Census Bureau files (public domain), each landed once: the 2024 ZCTA gazetteer (ZIP code
#                            centroids) for the dashboards' "nearest station to a ZIP code"; the 2024 places gazetteer
#                            (cities, towns, CDPs and their centres) and the 2020 ZCTA-to-place relationship file
#                            (which places each ZIP code's land overlaps) for the ZIP-or-city search (2026-12-30)
# Earlier versions stay put, so any load can be replayed. Needs rc, curl and the lakehouse key in the environment.
set -eu
MODE=${MODE:-incremental}
BASE=https://www.ncei.noaa.gov/pub/data/ghcn/daily
cd "${WORK:-/work}"
rc alias set lake http://rustfs-svc.rustfs.svc:9000 "$AWS_ACCESS_KEY_ID" "$AWS_SECRET_ACCESS_KEY" >/dev/null
GAZ=https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer
CENSUS=$(rc ls lake/noaa-raw/reference/census/ 2>/dev/null || true)
census() {   # census <file> <url> [zip]: land <file> unless it is there; from inside <url> when it is a zip archive
  echo "$CENSUS" | grep -q "$1" && return 0
  if [ "${3:-}" = zip ]; then curl -sSf -o census.zip "$2" && unzip -o -q census.zip "$1"; else curl -sSf -o "$1" "$2"; fi
  rc cp "$1" "lake/noaa-raw/reference/census/$1" && echo "landed $1"
}
census 2024_Gaz_zcta_national.txt $GAZ/2024_Gaz_zcta_national.zip zip
census 2024_Gaz_place_national.txt $GAZ/2024_Gaz_place_national.zip zip
census tab20_zcta520_place20_natl.txt https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/tab20_zcta520_place20_natl.txt
curl -sSfO $BASE/ghcnd-version.txt
V=$(grep -oE '[0-9]+\.[0-9]+-[a-z]+-[0-9]+' ghcnd-version.txt | head -1)
[ -n "$V" ] || { echo "no version in ghcnd-version.txt"; exit 1; }
LATEST=$(rc cat lake/noaa-raw/latest.txt 2>/dev/null || true)
if [ "$MODE" = incremental ] && [ "$LATEST" = "$V" ]; then echo "version $V already landed"; exit 0; fi
echo "landing NOAA GHCN-Daily $V ($MODE)"
mkdir -p ref
for f in ghcnd-stations.txt ghcnd-inventory.txt ghcnd-states.txt readme.txt; do curl -sSf -o ref/$f $BASE/$f; done
cp ghcnd-version.txt ref/
rc mirror --overwrite --no-progress ref lake/noaa-raw/reference/version=$V
Y=$(date -u +%Y)
curl -sSf -o $Y.csv.gz $BASE/by_year/$Y.csv.gz
rc cp $Y.csv.gz lake/noaa-raw/by_year/version=$V/$Y.csv.gz
if [ "$MODE" = backfill ]; then
  curl -sSfO $BASE/ghcnd_hcn.tar.gz && tar xzf ghcnd_hcn.tar.gz
  echo "station files: $(ls ghcnd_hcn | wc -l)"
  rc mirror --overwrite --no-progress ghcnd_hcn lake/noaa-raw/ghcnd_hcn/version=$V
fi
printf %s "$V" > ./latest.txt && rc cp ./latest.txt lake/noaa-raw/latest.txt
rc du lake/noaa-raw
