"""NOAA GHCN-Daily (US Historical Climatology Network) into a bronze / silver / gold Iceberg lakehouse on RustFS.

  bronze  noaa_bronze.observations     every observation as NOAA published it: station, date, element, value, flags,
                                       plus where it came from (archive or by_year file, NOAA dataset version, load time)
  silver  noaa_silver.daily_weather    one row per station and day: quality-checked values only (NOAA's QFLAG empty),
                                       core elements as columns, metric and US units
  gold    noaa_gold.dim_station        the HCN stations: name, state, location, years of record
          noaa_gold.station_monthly    station-month climate: means, extremes, hot/frost days, precipitation, snow,
                                       1991-2020 normals and the anomaly against them
          noaa_gold.state_annual       state-year: mean temperature anomaly, precipitation against normal, hot days
          noaa_gold.daily_by_calendar_day  silver by station and calendar day, partitioned by month and day
          noaa_gold.station_monthly_cube   the "Weather by location" dashboard's cube: station_monthly with the station
                                       attributes and the dashboard's labels joined in, partitioned by state and sorted
                                       by station, so a station's charts read one small file instead of joining all of it
          noaa_gold.station_records    one row per station: years of record and its extremes with when they happened
          noaa_gold.zip_station        every US ZIP code (Census ZCTA centroid) with its nearest station still reporting
          noaa_gold.dim_lower48        the contiguous US as one WKT polygon (lower48.py), for "is this location in it?"
          noaa_gold.station_lookup     dim_station in one unpartitioned file, for the dashboards' per-query station lookups
          noaa_gold.central_park_daily New York Central Park, one row per day (Part 3's view, a table since 2026-12-30)

MODE=backfill    bronze from the full HCN archive (all years), then by_year for the current year, then silver + gold
MODE=incremental bronze: replace the current year from NOAA's by_year file; silver: replace the current decade; gold
                 Skips everything when the landed NOAA version is already in bronze.
MODE=gold        gold only, from the silver already there (after a change to the gold tables)
MODE=maintenance only the retention step below (every other run ends with it too)

Compaction and retention, at the end of every run: on each lake table, merge small data files (where a partition
has 5 or more), then expire snapshots older than OLDER_THAN_DAYS (3) but keep the
last RETAIN_LAST (3), and keep at most 10 old metadata files. The tables are overwritten daily (the today job every
4 hours), and without expiry every old version stays in RustFS: 13.7 GiB stored for 1.1 GiB of current data
(2026-12-30). MAINT_TABLES (comma-separated) limits it to some tables.
"""
import os

from pyspark.sql import SparkSession, Window, functions as F

RAW = "s3a://noaa-raw"
MODE = os.environ.get("MODE", "incremental")
CORE = ["TMAX", "TMIN", "PRCP", "SNOW", "SNWD", "AWND"]
NORMALS = (1991, 2020)

builder = SparkSession.builder.appName(f"noaa-pipeline-{MODE}")
if os.environ.get("DATAHUB_TOKEN"):
    builder = builder.config("spark.datahub.rest.token", os.environ["DATAHUB_TOKEN"])
spark = builder.getOrCreate()
spark.conf.set("spark.sql.sources.partitionOverwriteMode", "dynamic")

VERSION = spark.read.text(f"{RAW}/latest.txt").first()[0].strip()
REF = f"{RAW}/reference/version={VERSION}"
YEAR = int(VERSION.split("-")[-1][:4])           # 3.35-upd-2026121518 -> 2026


def ensure(table, columns, partitioning):
    # Only create what is missing: even a no-op CREATE ... IF NOT EXISTS shows up in DataHub as a job writing the table.
    # partitioning None: unpartitioned (a small lookup table read whole, best as one file).
    if spark.catalog.tableExists(f"lake.{table}"):
        return
    ns = table.rsplit(".", 1)[0]
    spark.sql(f"CREATE NAMESPACE IF NOT EXISTS lake.{ns}")
    parts = f"PARTITIONED BY ({partitioning})" if partitioning else ""
    spark.sql(f"""CREATE TABLE IF NOT EXISTS lake.{table} ({columns}) USING iceberg {parts}
                  TBLPROPERTIES ('write.distribution-mode' = 'hash', 'format-version' = '2')""")


def is_empty(table):
    # Iceberg exposes the current snapshot as a table property. Reading the table's .snapshots metadata table
    # instead would show up in DataHub as a separate input dataset.
    props = {r.key: r.value for r in spark.sql(f"SHOW TBLPROPERTIES lake.{table}").collect()}
    return props.get("current-snapshot-id", "none") in ("none", "", "-1")


def replace_all(df, table):
    """RustFS's catalog rejects CREATE OR REPLACE and an overwrite with no parent snapshot: append, then overwrite."""
    w = df.writeTo(f"lake.{table}")
    w.append() if is_empty(table) else w.overwrite(F.lit(True))


def replace_partitions(df, table):
    """Replace only the partitions present in df (an Iceberg overwrite snapshot on the current one)."""
    w = df.writeTo(f"lake.{table}")
    w.append() if is_empty(table) else w.overwritePartitions()


RETAIN_LAST = int(os.environ.get("RETAIN_LAST", "3"))
OLDER_THAN_DAYS = float(os.environ.get("OLDER_THAN_DAYS", "3"))
METADATA_PROPS = {"write.metadata.delete-after-commit.enabled": "true", "write.metadata.previous-versions-max": "10"}


def maintain():
    """Expire old snapshots (their data files are deleted once no kept snapshot references them) and cap the
    metadata log, on every lake table or on MAINT_TABLES."""
    import datetime as _dt
    if os.environ.get("MAINT_TABLES"):
        tables = [x.strip() for x in os.environ["MAINT_TABLES"].split(",") if x.strip()]
    else:
        tables = [f"{ns}.{r.tableName}" for ns in ("noaa_bronze", "noaa_silver", "noaa_gold")
                  for r in spark.sql(f"SHOW TABLES IN lake.{ns}").collect()]
    older = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=OLDER_THAN_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    for table in tables:
        props = {r.key: r.value for r in spark.sql(f"SHOW TBLPROPERTIES lake.{table}").collect()}
        if any(props.get(k) != v for k, v in METADATA_PROPS.items()):       # only when not set yet: each ALTER commits
            sets = ", ".join(f"'{k}' = '{v}'" for k, v in METADATA_PROPS.items())
            spark.sql(f"ALTER TABLE lake.{table} SET TBLPROPERTIES ({sets})")
        # Compaction: bin-pack small files into ~128 MiB ones, only where a partition has at least 5 files to merge,
        # so the tables already written as one file per partition are left alone (no new snapshot).
        c = spark.sql(f"CALL lake.system.rewrite_data_files(table => '{table}', options => map("
                      f"'min-input-files', '5', 'target-file-size-bytes', '134217728'))").collect()[0].asDict()
        print("compaction", table, {k: v for k, v in c.items() if v})
        r = spark.sql(f"CALL lake.system.expire_snapshots(table => '{table}', older_than => TIMESTAMP '{older}', "
                      f"retain_last => {RETAIN_LAST})").collect()[0].asDict()
        print("retention", table, {k: v for k, v in r.items() if v})


if MODE == "maintenance":
    maintain()
    spark.stop()
    raise SystemExit(0)


def field(start, length, col="value"):
    return F.nullif(F.trim(F.substring(col, start, length)), F.lit(""))


# ---------------------------------------------------------------- bronze
BRONZE = "noaa_bronze.observations"
ensure(BRONZE, """station_id STRING, obs_date DATE, element STRING, value INT, mflag STRING, qflag STRING,
                  sflag STRING, obs_time STRING, source STRING, noaa_version STRING, ingested_at TIMESTAMP""",
       "years(obs_date)")
if MODE == "gold":
    pass                                                           # gold only: bronze and silver stay as they are
elif MODE == "incremental" and not is_empty(BRONZE) and \
        spark.table(f"lake.{BRONZE}").where(F.col("noaa_version") == VERSION).limit(1).count():
    print(f"NOAA version {VERSION} is already in bronze; nothing to do")
    spark.stop()
    raise SystemExit(0)

stations_ref = spark.read.text(f"{REF}/ghcnd-stations.txt").select(
    field(1, 11).alias("station_id"), field(13, 8).cast("double").alias("latitude"),
    field(22, 9).cast("double").alias("longitude"), field(32, 6).cast("double").alias("elevation_m"),
    field(39, 2).alias("state"), field(42, 30).alias("name"), field(77, 3).alias("network"))
hcn_ids = stations_ref.where(F.col("network") == "HCN").select("station_id")

provenance = [F.lit(VERSION).alias("noaa_version"), F.current_timestamp().alias("ingested_at")]
# by_year: ID,DATE(yyyymmdd),ELEMENT,DATA_VALUE,M,Q,S,OBS_TIME without a header, every station worldwide
by_year = (spark.read.csv(f"{RAW}/by_year/version={VERSION}/{YEAR}.csv.gz",
                          schema="station_id STRING, d STRING, element STRING, value INT, mflag STRING, "
                                 "qflag STRING, sflag STRING, obs_time STRING")
           .join(F.broadcast(hcn_ids), "station_id")
           .select("station_id", F.to_date("d", "yyyyMMdd").alias("obs_date"), "element", "value",
                   "mflag", "qflag", "sflag", "obs_time", F.lit("by_year").alias("source"), *provenance))

if MODE == "gold":
    pass
elif MODE == "backfill":
    # the archive: ID 1-11, YEAR 12-15, MONTH 16-17, ELEMENT 18-21, then 31 x (VALUE 5, MFLAG, QFLAG, SFLAG)
    days = F.array(*[F.struct(
        F.substring("value", 22 + 8 * d, 5).cast("int").alias("v"),
        field(27 + 8 * d, 1).alias("m"), field(28 + 8 * d, 1).alias("q"), field(29 + 8 * d, 1).alias("s"))
        for d in range(31)])
    archive = (spark.read.text(f"{RAW}/ghcnd_hcn/version={VERSION}/")
               .select(F.substring("value", 1, 11).alias("station_id"),
                       F.substring("value", 12, 4).cast("int").alias("y"),
                       F.substring("value", 16, 2).cast("int").alias("m"),
                       F.substring("value", 18, 4).alias("element"),
                       F.posexplode(days).alias("pos", "o"))
               .where(F.col("o.v") != -9999)                       # no reading (and day 31 of short months)
               .where(F.col("y") < YEAR)                           # the current year comes from by_year
               .select("station_id", F.make_date("y", "m", F.col("pos") + 1).alias("obs_date"), "element",
                       F.col("o.v").alias("value"), F.col("o.m").alias("mflag"), F.col("o.q").alias("qflag"),
                       F.col("o.s").alias("sflag"), F.lit(None).cast("string").alias("obs_time"),
                       F.lit("hcn_archive").alias("source"), *provenance))
    replace_all(archive.unionByName(by_year), BRONZE)
else:
    replace_partitions(by_year, BRONZE)                            # only the current year's partition

# ---------------------------------------------------------------- silver
SILVER = "noaa_silver.daily_weather"
ensure(SILVER, """station_id STRING, obs_date DATE, year INT, month INT, day INT,
                  tmax_c DOUBLE, tmin_c DOUBLE, tavg_c DOUBLE, prcp_mm DOUBLE, snow_mm DOUBLE, snwd_mm DOUBLE,
                  awnd_ms DOUBLE, tmax_f DOUBLE, tmin_f DOUBLE, tavg_f DOUBLE, prcp_in DOUBLE, snow_in DOUBLE,
                  noaa_version STRING""",
       "truncate(10, year)")
bronze = spark.table(f"lake.{BRONZE}").where(F.col("qflag").isNull()).where(F.col("element").isin(CORE))
if MODE == "incremental":
    bronze = bronze.where(F.year("obs_date") >= YEAR // 10 * 10)  # rebuild the current decade only
wide = (bronze.groupBy("station_id", "obs_date").pivot("element", CORE)
        .agg(F.first("value")).join(bronze.groupBy("station_id", "obs_date")
                                    .agg(F.max("noaa_version").alias("noaa_version")), ["station_id", "obs_date"]))
c_to_f = lambda c: F.round(c * 1.8 + 32, 2)
silver = (wide.select(
    "station_id", "obs_date", F.year("obs_date").alias("year"), F.month("obs_date").alias("month"),
    F.dayofmonth("obs_date").alias("day"),
    (F.col("TMAX") / 10).alias("tmax_c"), (F.col("TMIN") / 10).alias("tmin_c"),
    ((F.col("TMAX") + F.col("TMIN")) / 20).alias("tavg_c"),
    (F.col("PRCP") / 10).alias("prcp_mm"), F.col("SNOW").cast("double").alias("snow_mm"),
    F.col("SNWD").cast("double").alias("snwd_mm"), (F.col("AWND") / 10).alias("awnd_ms"), "noaa_version")
    .withColumn("tmax_f", c_to_f(F.col("tmax_c"))).withColumn("tmin_f", c_to_f(F.col("tmin_c")))
    .withColumn("tavg_f", c_to_f(F.col("tavg_c")))
    .withColumn("prcp_in", F.round(F.col("prcp_mm") / 25.4, 3)).withColumn("snow_in", F.round(F.col("snow_mm") / 25.4, 2))
    .select("station_id", "obs_date", "year", "month", "day", "tmax_c", "tmin_c", "tavg_c", "prcp_mm", "snow_mm",
            "snwd_mm", "awnd_ms", "tmax_f", "tmin_f", "tavg_f", "prcp_in", "snow_in", "noaa_version"))
if MODE == "backfill":
    replace_all(silver, SILVER)
elif MODE != "gold":
    replace_partitions(silver, SILVER)

# ---------------------------------------------------------------- gold
daily = spark.table(f"lake.{SILVER}")
states = spark.read.text(f"{REF}/ghcnd-states.txt").select(field(1, 2).alias("state"), field(4, 47).alias("state_name"))
record = daily.groupBy("station_id").agg(F.min("year").alias("first_year"), F.max("year").alias("last_year"),
                                         F.count("*").alias("days_of_record"))
dim_station = (stations_ref.where(F.col("network") == "HCN").drop("network")
               .join(states, "state", "left").join(record, "station_id")
               .select("station_id", "name", "state", "state_name", "latitude", "longitude", "elevation_m",
                       "first_year", "last_year", "days_of_record"))
ensure("noaa_gold.dim_station", """station_id STRING, name STRING, state STRING, state_name STRING, latitude DOUBLE,
       longitude DOUBLE, elevation_m DOUBLE, first_year INT, last_year INT, days_of_record BIGINT""", "state")
replace_all(dim_station, "noaa_gold.dim_station")

monthly = daily.groupBy("station_id", "year", "month").agg(
    F.count("tavg_f").alias("temp_days"), F.count("prcp_in").alias("prcp_days"),
    F.round(F.avg("tmax_f"), 2).alias("tmax_avg_f"), F.round(F.avg("tmin_f"), 2).alias("tmin_avg_f"),
    F.round(F.avg("tavg_f"), 2).alias("tavg_f"), F.max("tmax_f").alias("tmax_max_f"), F.min("tmin_f").alias("tmin_min_f"),
    F.sum(F.when(F.col("tmax_f") >= 90, 1).otherwise(0)).alias("hot_days"),
    F.sum(F.when(F.col("tmin_f") <= 32, 1).otherwise(0)).alias("frost_days"),
    F.round(F.sum("prcp_in"), 2).alias("prcp_in"), F.round(F.sum("snow_in"), 1).alias("snow_in"))
# a month counts toward normals and anomalies only with at least 25 days of temperatures (precipitation alike)
full = monthly.where((F.col("year").between(*NORMALS)))
normals = full.groupBy("station_id", "month").agg(
    F.round(F.avg(F.when(F.col("temp_days") >= 25, F.col("tavg_f"))), 2).alias("tavg_normal_f"),
    F.round(F.avg(F.when(F.col("prcp_days") >= 25, F.col("prcp_in"))), 2).alias("prcp_normal_in"),
    F.count(F.when(F.col("temp_days") >= 25, 1)).alias("normal_years"))
station_monthly = (monthly.join(normals, ["station_id", "month"], "left")
                   .withColumn("tavg_normal_f", F.when(F.col("normal_years") >= 20, F.col("tavg_normal_f")))
                   .withColumn("tavg_anomaly_f", F.when(F.col("temp_days") >= 25,
                                                        F.round(F.col("tavg_f") - F.col("tavg_normal_f"), 2)))
                   .withColumn("prcp_pct_of_normal", F.when((F.col("prcp_days") >= 25) & (F.col("prcp_normal_in") > 0),
                                                            F.round(100 * F.col("prcp_in") / F.col("prcp_normal_in"), 1)))
                   .withColumn("month_start", F.make_date("year", "month", F.lit(1)))
                   .drop("normal_years"))
ensure("noaa_gold.station_monthly", """station_id STRING, month INT, year INT, temp_days BIGINT, prcp_days BIGINT,
       tmax_avg_f DOUBLE, tmin_avg_f DOUBLE, tavg_f DOUBLE, tmax_max_f DOUBLE, tmin_min_f DOUBLE, hot_days BIGINT,
       frost_days BIGINT, prcp_in DOUBLE, snow_in DOUBLE, tavg_normal_f DOUBLE, prcp_normal_in DOUBLE,
       tavg_anomaly_f DOUBLE, prcp_pct_of_normal DOUBLE, month_start DATE""", "truncate(10, year)")
replace_all(station_monthly.select(spark.table("lake.noaa_gold.station_monthly").columns), "noaa_gold.station_monthly")

sm = spark.table("lake.noaa_gold.station_monthly").join(spark.table("lake.noaa_gold.dim_station").select("station_id", "state", "state_name"), "station_id")
station_year = sm.groupBy("state", "state_name", "station_id", "year").agg(
    F.count("tavg_anomaly_f").alias("months"), F.avg("tavg_anomaly_f").alias("anomaly"),
    F.sum("prcp_in").alias("prcp_in"), F.sum("prcp_normal_in").alias("prcp_normal_in"), F.sum("hot_days").alias("hot_days"))
state_annual = (station_year.where(F.col("months") >= 10).groupBy("state", "state_name", "year").agg(
    F.count("*").alias("stations"), F.round(F.avg("anomaly"), 2).alias("tavg_anomaly_f"),
    F.round(F.avg("prcp_in"), 2).alias("prcp_in"),
    F.round(100 * F.sum("prcp_in") / F.sum("prcp_normal_in"), 1).alias("prcp_pct_of_normal"),
    F.round(F.avg("hot_days"), 1).alias("hot_days_per_station"))
    .withColumn("year_start", F.make_date("year", F.lit(1), F.lit(1))))
ensure("noaa_gold.state_annual", """state STRING, state_name STRING, year INT, stations BIGINT, tavg_anomaly_f DOUBLE,
       prcp_in DOUBLE, prcp_pct_of_normal DOUBLE, hot_days_per_station DOUBLE, year_start DATE""", "state")
replace_all(state_annual.select(spark.table("lake.noaa_gold.state_annual").columns), "noaa_gold.state_annual")

# Daily weather by calendar day: silver with the station's name and state, partitioned by month and day, so an
# "on this day" question (one date, every year) reads one partition instead of scanning all of silver.
by_day = (daily.join(spark.table("lake.noaa_gold.dim_station").select("station_id", "name", "state"), "station_id")
          .select("station_id", "name", "state", "obs_date", "year", "month", "day",
                  "tmax_f", "tmin_f", "tavg_f", "prcp_in", "snow_in"))
ensure("noaa_gold.daily_by_calendar_day", """station_id STRING, name STRING, state STRING, obs_date DATE, year INT, month INT,
       day INT, tmax_f DOUBLE, tmin_f DOUBLE, tavg_f DOUBLE, prcp_in DOUBLE, snow_in DOUBLE""", "month, day")
replace_all(by_day.select(spark.table("lake.noaa_gold.daily_by_calendar_day").columns), "noaa_gold.daily_by_calendar_day")

# The "Weather by location" cube. Every chart on that dashboard filters on one station (State and Station
# dropdowns): on station_monthly joined to dim_station that meant reading and joining all 1.6 million rows for each
# chart, a dozen at a time (about a minute per chart). Here the join and the dashboard's derived columns are done
# once, the table is partitioned by state and sorted by station within it, so Trino reads one state's file and the
# Parquet statistics skip to the station.
dim = spark.table("lake.noaa_gold.dim_station")
cube = (spark.table("lake.noaa_gold.station_monthly")
        .join(dim.select("station_id", F.col("name").alias("station_name"), "state", "state_name", "latitude",
                         "longitude", "elevation_m"), "station_id")
        .withColumn("station_label", F.concat_ws(" - ", "state", "station_name"))
        .withColumn("decade", (F.col("year") / 10).cast("int") * 10)
        .withColumn("month_label", F.format_string("%02d %s", F.col("month"), F.date_format("month_start", "MMM"))))
new_cube = not spark.catalog.tableExists("lake.noaa_gold.station_monthly_cube")
ensure("noaa_gold.station_monthly_cube", """station_id STRING, month INT, year INT, temp_days BIGINT, prcp_days BIGINT,
       tmax_avg_f DOUBLE, tmin_avg_f DOUBLE, tavg_f DOUBLE, tmax_max_f DOUBLE, tmin_min_f DOUBLE, hot_days BIGINT,
       frost_days BIGINT, prcp_in DOUBLE, snow_in DOUBLE, tavg_normal_f DOUBLE, prcp_normal_in DOUBLE,
       tavg_anomaly_f DOUBLE, prcp_pct_of_normal DOUBLE, month_start DATE, station_name STRING, state STRING,
       state_name STRING, latitude DOUBLE, longitude DOUBLE, elevation_m DOUBLE, station_label STRING, decade INT,
       month_label STRING""", "state")
if new_cube:   # Iceberg's own write shuffle (distribution-mode hash) keeps the table's sort order, not a DataFrame sort
    spark.sql("ALTER TABLE lake.noaa_gold.station_monthly_cube WRITE ORDERED BY station_label, year, month")
cube_cols = spark.table("lake.noaa_gold.station_monthly_cube").columns
replace_all(cube.select(cube_cols), "noaa_gold.station_monthly_cube")

# Each station's records, with when they happened (the dashboard's cards). The same measures as before: hottest day =
# the highest daily maximum, coldest night = the lowest daily minimum, wettest month = the most precipitation in one
# calendar month. A tie goes to the most recent date; ties counts how many other days (months) share the record.
def extreme(df, value, when, desc):
    w = Window.partitionBy("station_id").orderBy(F.col(value).desc() if desc else F.col(value).asc(), F.col(when).desc())
    best = F.max(value) if desc else F.min(value)
    return (df.where(F.col(value).isNotNull())
            .withColumn("rk", F.row_number().over(w))
            .withColumn("best", best.over(Window.partitionBy("station_id")))
            .groupBy("station_id").agg(F.first(F.when(F.col("rk") == 1, F.col(value)), True).alias(value),
                                       F.first(F.when(F.col("rk") == 1, F.col(when)), True).alias(when),
                                       (F.sum(F.when(F.col(value) == F.col("best"), 1).otherwise(0)) - 1).alias("ties")))
hot = extreme(daily.select("station_id", "obs_date", "tmax_f"), "tmax_f", "obs_date", True) \
    .select("station_id", F.col("tmax_f").alias("hottest_f"), F.col("obs_date").alias("hottest_date"),
            F.col("ties").alias("hottest_ties"))
cold = extreme(daily.select("station_id", "obs_date", "tmin_f"), "tmin_f", "obs_date", False) \
    .select("station_id", F.col("tmin_f").alias("coldest_f"), F.col("obs_date").alias("coldest_date"),
            F.col("ties").alias("coldest_ties"))
sm_all = spark.table("lake.noaa_gold.station_monthly")
wet = extreme(sm_all.select("station_id", "month_start", "prcp_in"), "prcp_in", "month_start", True) \
    .select("station_id", F.col("prcp_in").alias("wettest_in"), F.col("month_start").alias("wettest_month"),
            F.col("ties").alias("wettest_ties"))
years = sm_all.groupBy("station_id").agg(F.countDistinct("year").alias("years"))
records = (dim.select("station_id", F.col("name").alias("station_name"), "state",
                      F.concat_ws(" - ", "state", "name").alias("station_label"))
           .join(years, "station_id", "left").join(hot, "station_id", "left")
           .join(cold, "station_id", "left").join(wet, "station_id", "left"))
ensure("noaa_gold.station_records", """station_id STRING, station_name STRING, state STRING, station_label STRING,
       years BIGINT, hottest_f DOUBLE, hottest_date DATE, hottest_ties BIGINT, coldest_f DOUBLE, coldest_date DATE,
       coldest_ties BIGINT, wettest_in DOUBLE, wettest_month DATE, wettest_ties BIGINT""", None)
# One row per station, under 1 MiB: one file. Partitioned by state (until 2026-12-30) it was 48 tiny files.
replace_all(records.select(spark.table("lake.noaa_gold.station_records").columns).coalesce(1),
            "noaa_gold.station_records")

# ZIP code -> nearest station, for the dashboards' ZIP box: every ZCTA centroid in the Census Bureau's gazetteer
# (landed by ingest.sh) against the stations still reporting (last year of record this year or last), by great-circle
# distance. 33,000 ZIP codes x 1,218 stations is a small broadcast cross join.
ZCTA = f"{RAW}/reference/census/2024_Gaz_zcta_national.txt"
gaz = spark.read.option("header", True).option("sep", "\t").csv(ZCTA)
gaz = gaz.toDF(*[c.strip() for c in gaz.columns])
zips = gaz.select(F.col("GEOID").alias("zip"), F.trim("INTPTLAT").cast("double").alias("zip_lat"),
                  F.trim("INTPTLONG").cast("double").alias("zip_lon"))
active = dim.where(F.col("last_year") >= YEAR - 1).select(
    "station_id", F.col("name").alias("station_name"), "state", "latitude", "longitude")
r = F.radians
hav = (F.pow(F.sin((r("latitude") - r("zip_lat")) / 2), 2) +
       F.cos(r("zip_lat")) * F.cos(r("latitude")) * F.pow(F.sin((r("longitude") - r("zip_lon")) / 2), 2))
pairs = zips.crossJoin(F.broadcast(active)).withColumn("distance_km", F.round(2 * 6371.0 * F.asin(F.sqrt(hav)), 1))
nearest = (pairs.withColumn("rk", F.row_number().over(Window.partitionBy("zip").orderBy("distance_km", "station_id")))
           .where(F.col("rk") == 1)
           .withColumn("station_label", F.concat_ws(" - ", "state", "station_name")))
ensure("noaa_gold.zip_station", """zip STRING, zip_lat DOUBLE, zip_lon DOUBLE, station_id STRING, station_name STRING,
       state STRING, station_label STRING, distance_km DOUBLE""", "truncate(1, zip)")
replace_all(nearest.select(spark.table("lake.noaa_gold.zip_station").columns), "noaa_gold.zip_station")

# The ZIP-or-city search on dashboards.pradeepr.cloud/weather-by-location: one row per ZIP code and one per Census
# place (city, town, village, CDP), each with a label to show, a lower-case search key matched by prefix, its centre
# and a weight for the order of the suggestions. A ZIP code's city is the place that covers most of its land (the 2020
# ZCTA-to-place relationship file), else, where its land overlaps no place (rural ZIP codes), the nearest place centre
# within about a degree. Places are weighted by land area, incorporated ones (FUNCSTAT A) five times a CDP. (2026-12-30)
PLACES = f"{RAW}/reference/census/2024_Gaz_place_national.txt"
REL = f"{RAW}/reference/census/tab20_zcta520_place20_natl.txt"
SUFFIX = (r" (city and borough|consolidated government|metropolitan government|metro government|unified government|"
          r"urban county|municipality|city|town|township|village|borough|CDP|comunidad|zona urbana|plantation|"
          r"corporation)( \(balance\))?$")
gp = spark.read.option("header", True).option("sep", "\t").csv(PLACES)
gp = gp.toDF(*[c.strip() for c in gp.columns])
places = gp.select(F.col("GEOID").alias("place_id"), F.col("USPS").alias("st"),
                   F.trim(F.regexp_replace(F.regexp_replace("NAME", r" \(balance\)$", ""), SUFFIX, "")).alias("pname"),
                   F.trim("INTPTLAT").cast("double").alias("lat"), F.trim("INTPTLONG").cast("double").alias("lon"),
                   (F.col("ALAND").cast("double") * F.when(F.col("FUNCSTAT") == "A", 5.0).otherwise(1.0)).alias("weight"))
places = places.withColumn("place_label", F.concat_ws(", ", "pname", "st"))
rel = spark.read.option("header", True).option("sep", "|").csv(REL)
rel = rel.toDF(*[c.strip().lstrip("\ufeff") for c in rel.columns])
overlap = (rel.where(F.col("GEOID_ZCTA5_20").isNotNull() & (F.col("GEOID_ZCTA5_20") != ""))
           .select(F.col("GEOID_ZCTA5_20").alias("zip"), F.col("GEOID_PLACE_20").alias("place_id"),
                   F.col("AREALAND_PART").cast("double").alias("part"))
           .withColumn("rk", F.row_number().over(Window.partitionBy("zip").orderBy(F.desc("part"), "place_id")))
           .where("rk = 1").join(places.select("place_id", "place_label"), "place_id").select("zip", "place_label"))
cell = lambda la, lo: F.concat_ws(":", F.floor(la).cast("int"), F.floor(lo).cast("int"))
around = places.select("place_label", "lat", "lon", F.explode(F.array(*[
    cell(F.col("lat") + a, F.col("lon") + b) for a in (-1, 0, 1) for b in (-1, 0, 1)])).alias("cell"))
unmatched = zips.join(overlap, "zip", "left_anti").withColumn("cell", cell(F.col("zip_lat"), F.col("zip_lon")))
nearest_place = (unmatched.join(around, "cell")
                 .withColumn("d", F.pow(F.col("lat") - F.col("zip_lat"), 2) +
                             F.pow((F.col("lon") - F.col("zip_lon")) * F.cos(F.radians("zip_lat")), 2))
                 .withColumn("rk", F.row_number().over(Window.partitionBy("zip").orderBy("d", "place_label")))
                 .where("rk = 1").select("zip", "place_label"))
zip_city = overlap.unionByName(nearest_place)
norm = lambda c: F.trim(F.regexp_replace(F.lower(F.regexp_replace(c, "[^A-Za-z0-9]+", " ")), " +", " "))
zip_rows = (zips.join(zip_city, "zip", "left").select(
    F.lit("zip").alias("kind"), F.col("zip").alias("key"),
    F.concat_ws(" \u00b7 ", "zip", "place_label").alias("label"), "place_label",
    norm(F.concat_ws(" ", "zip", "place_label")).alias("search"),
    F.col("zip_lat").alias("lat"), F.col("zip_lon").alias("lon"), F.lit(0.0).alias("weight")))
place_rows = places.select(F.lit("place").alias("kind"), F.col("place_id").alias("key"),
                           F.col("place_label").alias("label"), "place_label",
                           norm("place_label").alias("search"), "lat", "lon", "weight")
ensure("noaa_gold.location_search", """kind STRING, key STRING, label STRING, place_label STRING, search STRING,
       lat DOUBLE, lon DOUBLE, weight DOUBLE""", None)
replace_all(zip_rows.unionByName(place_rows).select(spark.table("lake.noaa_gold.location_search").columns)
            .orderBy("search").coalesce(1), "noaa_gold.location_search")

# The contiguous US boundary (one row of WKT, from lower48.py), so a dashboard can tell a location in the lower 48
# from one in Canada, Mexico or overseas with Trino's ST_Contains.
lower48 = spark.read.text(f"{RAW}/reference/census/lower48.wkt", wholetext=True).select(
    F.lit("contiguous US").alias("name"), F.col("value").alias("wkt"))
ensure("noaa_gold.dim_lower48", "name STRING, wkt STRING", "name")
replace_all(lower48, "noaa_gold.dim_lower48")

# dim_station as one small file: the dashboards look a station up in every chart query (nearest to a location, the
# station card), and the state-partitioned dim_station is ~50 files to open each time.
ensure("noaa_gold.station_lookup", """station_id STRING, name STRING, state STRING, state_name STRING, latitude DOUBLE,
       longitude DOUBLE, elevation_m DOUBLE, first_year INT, last_year INT, days_of_record BIGINT""", None)
replace_all(spark.table("lake.noaa_gold.dim_station").coalesce(1), "noaa_gold.station_lookup")

# New York Central Park, one row per day: Part 3's question set and the Central Park dashboard. An Iceberg view on
# silver until 2026-12-30; a small table now (one file), so Trino needs no view lookups at all and can turn its REST
# view endpoints off (each lookup was one more round trip to RustFS's catalog on every query).
central_park = daily.where(F.col("station_id") == "USW00094728").select(
    "obs_date", "year", "month", "day", F.col("tmax_f").alias("tmax"), F.col("tmin_f").alias("tmin"),
    "prcp_in", "snow_in")
ensure("noaa_gold.central_park_daily", """obs_date DATE, year INT, month INT, day INT, tmax DOUBLE, tmin DOUBLE,
       prcp_in DOUBLE, snow_in DOUBLE""", None)
replace_all(central_park.coalesce(1), "noaa_gold.central_park_daily")

maintain()

for t in [BRONZE, SILVER, "noaa_gold.dim_station", "noaa_gold.station_monthly", "noaa_gold.state_annual",
          "noaa_gold.daily_by_calendar_day", "noaa_gold.station_monthly_cube", "noaa_gold.station_records", "noaa_gold.zip_station", "noaa_gold.central_park_daily",
          "noaa_gold.location_search"]:
    print(t, spark.table(f"lake.{t}").count())
spark.stop()
