"""Compare every object of a bucket on two S3 endpoints: the SHA-256 of its bytes and its Content-Type, both fetched
anonymously, the way a visitor would. The key list comes from the first endpoint, with credentials.

usage: MINIO_ENDPOINT=... MINIO_ACCESS_KEY=... MINIO_SECRET_KEY=... RUSTFS_ENDPOINT=... python3 compare-objects.py <bucket>
needs: pip install boto3, and anonymous read (download) on the bucket in both stores. Exit code 1 on any difference.
"""
import hashlib, os, sys, urllib.parse as up, urllib.request as u
from concurrent.futures import ThreadPoolExecutor

import boto3
from botocore.config import Config

bucket = sys.argv[1]
src, dst = os.environ["MINIO_ENDPOINT"].rstrip("/"), os.environ["RUSTFS_ENDPOINT"].rstrip("/")
s3 = boto3.client("s3", endpoint_url=src, region_name="us-east-1", config=Config(s3={"addressing_style": "path"}),
                  aws_access_key_id=os.environ["MINIO_ACCESS_KEY"], aws_secret_access_key=os.environ["MINIO_SECRET_KEY"])
keys = [o["Key"] for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket) for o in page.get("Contents", [])]

def fetch(endpoint, key):
    r = u.urlopen(f"{endpoint}/{bucket}/{up.quote(key)}", timeout=60)
    return hashlib.sha256(r.read()).hexdigest(), r.headers.get("Content-Type")

def compare(key):
    try:
        a, b = fetch(src, key), fetch(dst, key)
        return key, a[0] == b[0], a[1] == b[1]
    except Exception as e:
        return key, False, False

with ThreadPoolExecutor(8) as ex:
    results = list(ex.map(compare, keys))
same_bytes = sum(r[1] for r in results); same_type = sum(r[2] for r in results)
print(f"{len(results)} objects: {same_bytes} identical bytes, {same_type} identical Content-Type")
for key, b, t in results:
    if not (b and t):
        print("DIFF", key)
sys.exit(0 if same_bytes == same_type == len(results) else 1)
