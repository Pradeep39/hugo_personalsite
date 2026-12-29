"""The contiguous US as one WKT polygon, for the dashboards' "is this location in the lower 48?" (Trino ST_Contains).
From the Census Bureau's 2024 cartographic boundary file of the nation (1:5,000,000, public domain): the parts inside
the lower-48 bounding box, simplified to 0.005 degrees (about 500 m). Run once, in a pod with internet access:
  pip install pyshp shapely && python lower48.py > lower48.wkt
then land it as s3://noaa-raw/reference/census/lower48.wkt (noaa_pipeline.py builds noaa_gold.dim_lower48 from it).
"""
import io, sys, urllib.request, zipfile
import shapefile
from shapely.geometry import box, shape

URL = "https://www2.census.gov/geo/tiger/GENZ2024/shp/cb_2024_us_nation_5m.zip"
z = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(URL, timeout=120).read()))
base = [n[:-4] for n in z.namelist() if n.endswith(".shp")][0]
r = shapefile.Reader(shp=io.BytesIO(z.read(base + ".shp")), shx=io.BytesIO(z.read(base + ".shx")),
                     dbf=io.BytesIO(z.read(base + ".dbf")))
nation = shape(r.shape(0).__geo_interface__)
lower48 = nation.intersection(box(-125.0, 24.3, -66.9, 49.5)).simplify(0.005, preserve_topology=True)
print(f"{lower48.geom_type}, {len(lower48.wkt)} bytes, area {lower48.area:.1f} sq deg", file=sys.stderr)
sys.stdout.write(lower48.wkt)
