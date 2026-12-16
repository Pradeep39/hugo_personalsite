"""Curate the NOAA GHCN-Daily HCN dataset into Apache Iceberg tables on RustFS.

The 2018 series did this three times: a Hive RegexSerDe table, a Scala regExSplitter with 128-field case
classes, then MAP + LATERAL VIEW EXPLODE. Here the fixed-width layout from NOAA's readme.txt is read with
substring(), the 31 day columns become rows with one posexplode(), and every table is Iceberg:

  lake.noaa_weather.ghcn_stations        station master            (stations.txt, typed)
  lake.noaa_weather.ghcn_daily           one row per station, day, element; NOAA's -9999 "missing" dropped
  lake.noaa_weather.ghcn_daily_weather   one row per station and day: TMAX, TMIN, PRCP, SNOW, SNWD, AWND,
                                         in NOAA units and in °F / inches, joined with the station master
"""
import os

from pyspark.sql import SparkSession, functions as F

RAW = "s3a://noaa-raw"
NS = "lake.noaa_weather"
CORE = ["TMAX", "TMIN", "PRCP", "SNOW", "SNWD", "AWND"]

builder = SparkSession.builder.appName("noaa-curate")
if os.environ.get("DATAHUB_TOKEN"):
    # DataHub's Spark listener (spark.extraListeners) reads its token from the conf; the token itself lives in a Secret.
    builder = builder.config("spark.datahub.rest.token", os.environ["DATAHUB_TOKEN"])
spark = builder.getOrCreate()


def refresh(df, table, columns, partitioning=None):
    """Create the table once, then replace its rows on every run.

    RustFS's catalog rejects CREATE OR REPLACE on an existing table (a replace commit carries no parent snapshot),
    so the first load appends and a rerun overwrites the rows: an ordinary overwrite snapshot on the current one.
    """
    spec = f"PARTITIONED BY ({partitioning})" if partitioning else ""
    spark.sql(f"""CREATE TABLE IF NOT EXISTS {NS}.{table} ({columns}) USING iceberg {spec}
                  TBLPROPERTIES ('write.distribution-mode' = 'hash')""")
    writer = df.writeTo(f"{NS}.{table}")
    if spark.table(f"{NS}.{table}.snapshots").isEmpty():
        writer.append()                   # first load: RustFS also rejects an overwrite with no parent snapshot
    else:
        writer.overwrite(F.lit(True))


def field(start, length):
    """A fixed-width field, 1-based positions as in NOAA's readme.txt, blanks as NULL."""
    return F.nullif(F.trim(F.substring("value", start, length)), F.lit(""))


# Station master: ID 1-11, LATITUDE 13-20, LONGITUDE 22-30, ELEVATION 32-37, STATE 39-40, NAME 42-71,
# GSN FLAG 73-75, HCN/CRN FLAG 77-79, WMO ID 81-85
stations = spark.read.text(f"{RAW}/ghcnd_stations/").select(
    field(1, 11).alias("station_id"),
    field(13, 8).cast("double").alias("latitude"),
    field(22, 9).cast("double").alias("longitude"),
    field(32, 6).cast("double").alias("elevation_m"),
    field(39, 2).alias("state"),
    field(42, 30).alias("name"),
    field(73, 3).alias("gsn_flag"),
    field(77, 3).alias("hcn_crn_flag"),
    field(81, 5).alias("wmo_id"),
)
refresh(stations, "ghcn_stations", "station_id STRING, latitude DOUBLE, longitude DOUBLE, elevation_m DOUBLE, state STRING, "
        "name STRING, gsn_flag STRING, hcn_crn_flag STRING, wmo_id STRING")

# Daily file: ID 1-11, YEAR 12-15, MONTH 16-17, ELEMENT 18-21, then 31 x (VALUE 5, MFLAG 1, QFLAG 1, SFLAG 1)
days = F.array(*[
    F.struct(
        F.substring("value", 22 + 8 * d, 5).cast("int").alias("value"),
        F.substring("value", 27 + 8 * d, 1).alias("mflag"),
        F.substring("value", 28 + 8 * d, 1).alias("qflag"),
        F.substring("value", 29 + 8 * d, 1).alias("sflag"),
    )
    for d in range(31)
])
flag = lambda c: F.nullif(F.trim(c), F.lit(""))
daily = (
    spark.read.text(f"{RAW}/ghcnd_hcn/")
    .select(
        F.substring("value", 1, 11).alias("station_id"),
        F.substring("value", 12, 4).cast("int").alias("year"),
        F.substring("value", 16, 2).cast("int").alias("month"),
        F.substring("value", 18, 4).alias("element"),
        F.posexplode(days).alias("pos", "d"),
    )
    .where(F.col("d.value") != -9999)   # no reading (also every day 29-31 a month doesn't have)
    .select(
        "station_id",
        F.make_date("year", "month", F.col("pos") + 1).alias("obs_date"),
        "element",
        F.col("d.value").alias("value"),
        flag(F.col("d.mflag")).alias("mflag"),
        flag(F.col("d.qflag")).alias("qflag"),
        flag(F.col("d.sflag")).alias("sflag"),
    )
)
refresh(daily, "ghcn_daily",
        "station_id STRING, obs_date DATE, element STRING, value INT, mflag STRING, qflag STRING, sflag STRING",
        "bucket(16, station_id)")

# One row per station and day for the six core elements (Part 3's view, now a table).
wide = (
    spark.table(f"{NS}.ghcn_daily")
    .where(F.col("element").isin(CORE))
    .groupBy("station_id", "obs_date")
    .pivot("element", CORE)
    .agg(F.first("value"))
)
weather = (
    wide.join(stations, "station_id")
    .select(
        "station_id", "name", "state", "latitude", "longitude", "elevation_m", "obs_date",
        F.year("obs_date").alias("year"), F.month("obs_date").alias("month"), F.dayofmonth("obs_date").alias("day"),
        (F.col("TMAX") / 10).alias("tmax_c"), (F.col("TMIN") / 10).alias("tmin_c"),
        F.round(F.col("TMAX") / 10 * 1.8 + 32, 2).alias("tmax_f"),
        F.round(F.col("TMIN") / 10 * 1.8 + 32, 2).alias("tmin_f"),
        (F.col("PRCP") / 10).alias("prcp_mm"), F.round(F.col("PRCP") * 0.003937, 3).alias("prcp_in"),
        F.col("SNOW").alias("snow_mm"), F.col("SNWD").alias("snwd_mm"),
        (F.col("AWND") / 10).alias("awnd_ms"),
    )
)
refresh(weather, "ghcn_daily_weather",
        "station_id STRING, name STRING, state STRING, latitude DOUBLE, longitude DOUBLE, elevation_m DOUBLE, obs_date DATE, year INT, month INT, day INT, tmax_c DOUBLE, tmin_c DOUBLE, tmax_f DOUBLE, tmin_f DOUBLE, prcp_mm DOUBLE, prcp_in DOUBLE, snow_mm INT, snwd_mm INT, awnd_ms DOUBLE",
        "bucket(16, station_id)")

for t in ["ghcn_stations", "ghcn_daily", "ghcn_daily_weather"]:
    print(t, spark.table(f"{NS}.{t}").count())
spark.stop()
