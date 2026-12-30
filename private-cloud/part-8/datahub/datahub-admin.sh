#!/bin/sh
# datahub-admin.sh <token | admin LOGIN | govern>: the DataHub API calls install.sh makes. It runs them in a pod in
# namespace datahub (alpine), next to the metadata service, with the API token in $T.
#
#   token         sign in as the root user "datahub" (its password from the chart's Secret datahub-user-secret, mounted
#                 at /u) and print a new one-year API token on the last line
#   admin LOGIN   give the GitHub login LOGIN DataHub's Admin role (sign-in goes through Dex, so users are GitHub logins)
#   govern        the domain Reference Data > Climate and Weather, the layer tags raw/bronze/silver/gold, the data
#                 product NOAA GHCN-Daily (US HCN); idempotent ("already exists" answers are fine)
set -eu
apk add -q curl jq >/dev/null
GMS=http://datahub-datahub-gms.datahub.svc:8080
FRONTEND=http://datahub-datahub-frontend.datahub.svc:9002

GQ() { curl -s -H "Authorization: Bearer $T" -H 'content-type: application/json' -d "$1" $GMS/api/graphql; }
G() { GQ "$(jq -nc --arg q "$1" '{query:$q}')"; }
said() { jq -c --arg what "$1" '{($what): (if .errors then .errors[0].message else (.data | to_entries[0].value) end)}'; }
ds() { echo "urn:li:dataset:(urn:li:dataPlatform:$1,$2,PROD)"; }
refs() { jq -Rn '[inputs | select(length>0) | {resourceUrn: .}]'; }
SEARCH='query($q: String!, $t: [EntityType!]) { searchAcrossEntities(input: {query: $q, types: $t, start: 0, count: 200}) { searchResults { entity { urn } } } }'
search() { GQ "$(jq -nc --arg q "$SEARCH" --arg s "$1" --argjson t "$2" '{query:$q, variables:{q:$s, t:$t}}')" |
  jq -r '.data.searchAcrossEntities.searchResults[].entity.urn'; }
set_domain() { R=$(refs); GQ "$(jq -nc --argjson r "$R" '{query:"mutation($r:[ResourceRefInput!]!){ batchSetDomain(input:{domainUrn:\"urn:li:domain:climate-and-weather\", resources:$r}) }", variables:{r:$r}}')" | said "$1"; }
add_tag() { t=$1; shift; R=$(printf '%s\n' "$@" | refs)
  GQ "$(jq -nc --arg t "urn:li:tag:$t" --argjson r "$R" '{query:"mutation($t:String!,$r:[ResourceRefInput!]!){ batchAddTags(input:{tagUrns:[$t], resources:$r}) }", variables:{t:$t, r:$r}}')" | said "tag $t"; }

token() {
  PW=$(sed -n 's/^datahub://p' /u/user.props)
  curl -s -c /tmp/c -H 'content-type: application/json' -d "$(jq -nc --arg p "$PW" '{username:"datahub",password:$p}')" \
    $FRONTEND/logIn -o /dev/null
  unset PW
  Q='mutation { createAccessToken(input: {type: PERSONAL, actorUrn: "urn:li:corpuser:datahub", duration: ONE_YEAR, name: "ingestion-and-spark-lineage"}) { accessToken } }'
  curl -s -b /tmp/c -H 'content-type: application/json' -d "$(jq -nc --arg q "$Q" '{query:$q}')" $FRONTEND/api/v2/graphql |
    jq -r '.data.createAccessToken.accessToken // ("ERR " + (.errors[0].message // "no token"))'
}

admin() {
  G "mutation { batchAssignRole(input: {roleUrn: \"urn:li:dataHubRole:Admin\", actors: [\"urn:li:corpuser:$1\"]}) }" | said "Admin $1"
}

govern() {
  echo "-- domain"
  G 'mutation { createDomain(input: {id: "reference-data", name: "Reference Data", description: "Public and third-party datasets curated in the lakehouse for analytics and machine learning: kept as published (raw and bronze), cleaned (silver) and shaped for questions (gold)."}) }' | said "Reference Data"
  G 'mutation { createDomain(input: {id: "climate-and-weather", name: "Climate and Weather", parentDomain: "urn:li:domain:reference-data", description: "NOAA GHCN-Daily weather history for the US Historical Climatology Network (1,218 stations, since the 1800s): raw files in s3://noaa-raw, bronze/silver/gold Iceberg tables in the lakehouse catalog, Trino tables and views, Superset dashboards, and the Spark jobs that build them."}) }' | said "Climate and Weather"
  # everything about the weather data: its datasets (Iceberg, Trino, the raw S3 files), the Spark jobs, Superset's charts
  { search "*" '["DATASET"]'; search "*" '["DATA_FLOW","DATA_JOB"]'; search "*" '["CHART","DASHBOARD"]'; } | sort -u |
    grep -iE 'noaa|ghcn|central_park|superset,[0-9]' > /tmp/weather || true
  echo "$(grep -c . /tmp/weather) assets"
  [ -s /tmp/weather ] && set_domain "domain" < /tmp/weather

  echo "-- tags: the medallion layers"
  G 'mutation { createTag(input: {id: "raw", name: "raw", description: "Medallion layer: files exactly as the publisher released them, kept per release version."}) }' | said "raw"
  G 'mutation { createTag(input: {id: "bronze", name: "bronze", description: "Medallion layer: every record as published, typed and with provenance (source file, release version, load time); nothing filtered."}) }' | said "bronze"
  G 'mutation { createTag(input: {id: "silver", name: "silver", description: "Medallion layer: cleaned and conformed; failed quality checks removed, one row per entity and day, standard units."}) }' | said "silver"
  G 'mutation { createTag(input: {id: "gold", name: "gold", description: "Medallion layer: shaped for questions: dimensions, aggregates, normals and anomalies, ready for BI and notebooks."}) }' | said "gold"
  RAW=$(grep 'dataPlatform:s3,noaa-raw' /tmp/weather || true)
  [ -n "$RAW" ] && add_tag raw $RAW
  add_tag bronze "$(ds iceberg noaa_bronze.observations)" "$(ds trino lake.noaa_bronze.observations)"
  add_tag silver "$(ds iceberg noaa_silver.daily_weather)" "$(ds trino lake.noaa_silver.daily_weather)"
  GOLD=""
  for t in noaa_gold.dim_station noaa_gold.station_monthly noaa_gold.state_annual noaa_gold.central_park_daily; do
    GOLD="$GOLD $(ds iceberg $t) $(ds trino lake.$t)"
  done
  add_tag gold $GOLD

  # Iceberg views: the Iceberg source ingests tables only, so a view's Iceberg entity is a stub created by the Trino
  # source's lineage to connectors: no container, no subtype, and a plain-text browse path that shows up as a second
  # folder of the same namespace in DataHub's Navigate panel. Put each view in its namespace's container.
  echo "-- Iceberg views: into their namespace's container"
  ingest() { curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $T" -H 'content-type: application/json' \
    -X POST "$GMS/aspects?action=ingestProposal" -d "$1"; }
  VIEWS=""   # none since 2026-12-30 (noaa_gold.central_park_daily became a gold table); add any new Iceberg view here
  for view in $VIEWS; do
    ns=${view%%.*}
    c=$(search "$ns" '["CONTAINER"]' | while read -r u; do
          GQ "$(jq -nc --arg u "$u" '{query:"query($u:String!){ container(urn:$u){ urn platform{name} properties{name} } }", variables:{u:$u}}')" |
            jq -r --arg ns "$ns" '.data.container | select(.platform.name == "iceberg" and .properties.name == $ns) | .urn'
        done | head -1)
    [ -n "$c" ] || { echo "no iceberg container for $ns"; continue; }
    u="urn:li:dataset:(urn:li:dataPlatform:iceberg,$view,PROD)"
    mcp() { jq -nc --arg u "$u" --arg a "$1" --arg v "$2" \
      '{proposal:{entityType:"dataset", entityUrn:$u, changeType:"UPSERT", aspectName:$a, aspect:{contentType:"application/json", value:$v}}}'; }
    printf '%s container %s, ' "$view" "$(ingest "$(mcp container "$(jq -nc --arg c "$c" '{container:$c}')")")"
    printf 'subType %s, ' "$(ingest "$(mcp subTypes '{"typeNames":["View"]}')")"
    printf 'browse path %s\n' "$(ingest "$(mcp browsePathsV2 "$(jq -nc --arg c "$c" '{path:[{id:$c, urn:$c}]}')")")"
  done

  echo "-- data product: the gold tables"
  G 'mutation { createDataProduct(input: {domainUrn: "urn:li:domain:climate-and-weather", id: "noaa-ghcn-daily-us-hcn", properties: {name: "NOAA GHCN-Daily (US HCN)", description: "Daily weather history for the 1,218 stations of the US Historical Climatology Network, ready for analysis: the station dimension, monthly climate per station with 1991-2020 normals and anomalies, yearly anomalies by state, and the New York Central Park daily view. Refreshed daily from NOAA (bronze and silver behind it). Query it in Trino as lake.noaa_gold.*, or from a notebook through the Iceberg REST catalog."}}) { urn } }' | said "data product"
  R=$(printf '%s\n' $GOLD | jq -Rn '[inputs | select(length>0)]')
  GQ "$(jq -nc --argjson r "$R" '{query:"mutation($r:[String!]!){ batchSetDataProduct(input:{dataProductUrn:\"urn:li:dataProduct:noaa-ghcn-daily-us-hcn\", resourceUrns:$r}) }", variables:{r:$r}}')" | said "gold tables in it"
}

case ${1:-} in
  token) token;;
  admin) admin "$2";;
  govern) govern;;
  *) echo "usage: datahub-admin.sh token | admin LOGIN | govern" >&2; exit 2;;
esac
