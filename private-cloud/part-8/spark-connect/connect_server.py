"""Spark Connect for the notebooks: a Spark session with the Connect plugin, which serves gRPC on port 15002 from this
driver, kept open until the pod stops. (spark-submit refuses SparkConnectServer as a main class in cluster mode on
Kubernetes, "supported only for YARN"; the plugin is the same server inside an ordinary application.)"""
import signal
import threading

from pyspark.sql import SparkSession

spark = SparkSession.builder.appName("spark-connect").getOrCreate()
print("Spark Connect serving on port", spark.conf.get("spark.connect.grpc.binding.port", "15002"), flush=True)
stop = threading.Event()
signal.signal(signal.SIGTERM, lambda *_: stop.set())
stop.wait()
spark.stop()
