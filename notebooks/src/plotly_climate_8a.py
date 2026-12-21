#!/usr/bin/env python3
"""Build "Private Cloud 8a. Animated Climate Charts with Plotly.ipynb": the 2020 COVID-19 visualizations (a racing
bar chart, an animated bubble chart, an animated map, a five-dimension 3D bubble chart; LinkedIn, "Visualize/Analyze
progression of COVID-19", parts 1 and 2) remade with Plotly on the NOAA lakehouse, read through Spark Connect.

  python3 plotly_climate_8a.py      # writes ../Private Cloud 8a. Animated Climate Charts with Plotly.ipynb (no outputs)

Execute it with SPARK_REMOTE pointing at a Spark Connect server (JupyterHub sets it to the user's own server).
"""
import os

import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Private Cloud 8a. Animated Climate Charts with Plotly.ipynb")

cells = [
    new_markdown_cell("""# Private Cloud 8a. Animated Climate Charts with Plotly
A companion to Part 8 of *Build a Private Cloud with System on Chips*. In 2020 I followed the progression of COVID-19
with animated charts in JupyterLab: a racing bar chart, an animated bubble chart, an animated map and a five-dimension
bubble chart (here it has six). This notebook builds the same four on 130 years of US weather, from the lakehouse's gold tables
(NOAA GHCN-Daily, US Historical Climatology Network), queried with Spark through your own Spark Connect server:
JupyterHub starts one for you with your notebook server and sets `SPARK_REMOTE` to it, so the notebook needs only a
Python client, and the executors it asks for run in the cluster at interactive priority, taking CPU from batch
pipelines by partial preemption if they must.

Every chart plays: press ▶ under it, or drag the slider. The racing bars and the map measure warming against the early 1900s (1901-1930)."""),
    new_markdown_cell("## Setup\nPlotly for the charts and the Spark Connect client (pure Python, no Java). `q()` runs Spark SQL on the lakehouse and returns a pandas DataFrame."),
    new_code_cell("""%pip install -q "plotly>=6" "pyspark-client>=4.1,<4.2" pandas pyarrow"""),
    new_code_cell("""import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio
from pyspark.sql import SparkSession

pio.renderers.default = "notebook_connected"      # small outputs: plotly.js comes from its CDN
pio.templates.default = "plotly_white"


# your own Spark Connect server: JupyterHub sets SPARK_REMOTE to it (its default catalog is the Iceberg catalog "lake")
import os
if not os.environ.get("SPARK_REMOTE"):
    raise RuntimeError("SPARK_REMOTE is not set: start this notebook from JupyterHub, which starts your Spark Connect server")
spark = SparkSession.builder.getOrCreate()
spark.sql("USE noaa_gold")


def q(sql):
    \"\"\"Run Spark SQL on the lakehouse (schema noaa_gold) and return a pandas DataFrame.\"\"\"
    return spark.sql(sql).toPandas()


def frame_badge(fig, size=46):
    \"\"\"The frame's year or decade in big type at the top right, in its own row between the title and the plot (a taller
    top margin), so it never covers the data, the legend or the colour bar; every frame updates it, slider included.\"\"\"
    def badge(text):
        return dict(text=f"<b>{text}</b>", x=1, y=1, xref="paper", yref="paper", xanchor="right", yanchor="bottom",
                    yshift=6, showarrow=False, font={"size": size, "color": "rgba(70, 70, 70, 0.6)"})
    fig.update_layout(annotations=[badge(fig.frames[0].name)], margin={"t": 70 + size + 20},
                      title={"y": 0.985, "yanchor": "top"})
    for frame in fig.frames:
        frame.layout.annotations = [badge(frame.name)]
    return fig


def bubble_sizes(fig, sizeref, sizemin):
    \"\"\"Diameter-mode bubble sizing on the figure and on every animation frame (Plotly Express writes its own marker
    sizing into each frame, which would replace a figure-level setting as soon as the animation moves).\"\"\"
    marker = {"sizemode": "diameter", "sizeref": sizeref, "sizemin": sizemin}
    fig.update_traces(marker=marker)
    for frame in fig.frames:
        for trace in frame.data:
            trace.marker.update(marker)
    return fig


REGION = {  # US Census regions, for the bubbles' colours
    **dict.fromkeys("CT ME MA NH RI VT NJ NY PA".split(), "Northeast"),
    **dict.fromkeys("IL IN MI OH WI IA KS MN MO NE ND SD".split(), "Midwest"),
    **dict.fromkeys("DE FL GA MD NC SC VA DC WV AL KY MS TN AR LA OK TX".split(), "South"),
    **dict.fromkeys("AZ CO ID MT NV NM UT WY AK CA HI OR WA".split(), "West"),
}"""),

    new_markdown_cell("""## 1. Racing bar chart: the states that warmed most
The ten states furthest above their own early 1900s, year by year from 1904: each state's 10-year average temperature
against its 1901-1930 average (the same baseline as the map below), so the race follows the trend rather than single
hot or cold years (`noaa_gold.state_annual`, contiguous US). Each bar keeps its state's colour as it climbs or falls."""),
    new_code_cell("""race = q(\"\"\"
    WITH base AS (    -- each state's 1901-1930 average (its anomalies share one 1991-2020 normal, so this is a shift)
      SELECT state, avg(tavg_anomaly_f) AS base_f FROM state_annual WHERE year BETWEEN 1901 AND 1930 GROUP BY state)
    SELECT a.state, a.state_name, a.year,
           avg(a.tavg_anomaly_f - b.base_f) OVER (PARTITION BY a.state ORDER BY a.year
                                                  ROWS BETWEEN 9 PRECEDING AND CURRENT ROW) AS anom10
    FROM state_annual a JOIN base b ON b.state = a.state
    WHERE a.state NOT IN ('AK', 'HI') AND a.year BETWEEN 1895 AND 2025\"\"\")
race = race[race.year >= 1904].dropna()
race["rank"] = race.groupby("year")["anom10"].rank(ascending=False, method="first")
top = race[race["rank"] <= 10].sort_values(["year", "rank"])
colors = px.colors.qualitative.Dark24 + px.colors.qualitative.Light24
color_of = {s: colors[i % len(colors)] for i, s in enumerate(sorted(top.state.unique()))}


def bars(df):
    return go.Bar(x=df.anom10, y=df["rank"], orientation="h", text=df.state_name.str.title(),
                  texttemplate="%{text}  %{x:+.2f} °F", textposition="outside", cliponaxis=False,
                  textfont={"size": 13}, marker_color=[color_of[s] for s in df.state],
                  hovertemplate="%{text}: %{x:+.2f} °F<extra></extra>")


years = sorted(top.year.unique())
fig = go.Figure(data=[bars(top[top.year == years[0]])],
                frames=[go.Frame(data=[bars(top[top.year == y])], name=str(y)) for y in years])
lo, hi = top.anom10.min(), top.anom10.max()
fig.update_layout(
    title="The 10 states furthest above their 1901-1930 average (10-year average)", height=600, margin={"b": 150, "r": 40},
    xaxis=dict(title="°F above or below the state's 1901-1930 average", range=[min(lo, 0) - 1.6, hi + 1.6]),
    yaxis=dict(autorange="reversed", showticklabels=False, title=""),
    updatemenus=[dict(type="buttons", direction="left", x=0, y=-0.38, xanchor="left", yanchor="top", buttons=[
        dict(label="▶ Play", method="animate", args=[None, {"frame": {"duration": 220, "redraw": True},
                                                            "transition": {"duration": 180}, "fromcurrent": True}]),
        dict(label="❚❚ Pause", method="animate", args=[[None], {"frame": {"duration": 0}, "mode": "immediate"}])])],
    sliders=[dict(active=0, y=-0.12, yanchor="top", currentvalue={"prefix": "Year "}, steps=[
        dict(label=str(y), method="animate", args=[[str(y)], {"frame": {"duration": 0, "redraw": True}, "mode": "immediate"}])
        for y in years])])
frame_badge(fig)
fig.show()"""),

    new_markdown_cell("""## 2. Animated bubble chart: every state, decade by decade
Each bubble is a state, in its own colour: its average daily high across, its average yearly precipitation up (rain
and melted snow together), and its size **how much warmer the state is than in its first decade on record** (the
1900s for almost every state). The bubble's diameter grows in a straight line with that warming, about 2 pixels for
every 0.1 °F at any size, and a decade cooler than the state's first one is visibly smaller; each bubble carries its
state's code, and the hover has the value to a hundredth of a degree. Station-years count only with all twelve months reported
(`noaa_gold.station_monthly`). Click a state in the legend to hide it, double-click to see it alone."""),
    new_code_cell("""state_decade = q(\"\"\"
    WITH station_year AS (
      SELECT m.station_id, s.state, s.state_name, m.year, avg(m.tmax_avg_f) AS high_f, avg(m.tavg_f) AS tavg_f,
             sum(m.prcp_in) AS prcp_in, sum(coalesce(m.snow_in, 0)) AS snow_in, count(*) AS months
      FROM station_monthly m JOIN dim_station s ON s.station_id = m.station_id
      WHERE m.year BETWEEN 1900 AND 2019 AND m.temp_days >= 25 AND m.prcp_days >= 25
      GROUP BY m.station_id, s.state, s.state_name, m.year)
    SELECT state, state_name, (year DIV 10) * 10 AS decade, avg(high_f) AS high_f, avg(tavg_f) AS tavg_f,
           avg(prcp_in) AS prcp_in, avg(snow_in) AS snow_in, count(DISTINCT station_id) AS stations
    FROM station_year WHERE months = 12
    GROUP BY state, state_name, (year DIV 10) * 10\"\"\")
state_decade = state_decade.dropna().sort_values(["state", "decade"])
# warming: the decade's average temperature against the state's first decade on record
first = state_decade.groupby("state")["tavg_f"].transform("first")
state_decade["warming_f"] = state_decade.tavg_f - first
# bubble DIAMETER grows linearly with warming, from the coolest state-decade in the data: every 0.1 °F adds the same
# width at any size, and a decade cooler than the state's first one is visibly smaller rather than clipped
state_decade["size"] = state_decade.warming_f - state_decade.warming_f.min() + 0.2
state_decade["state_title"] = state_decade.state_name.str.title()
state_decade["decade_label"] = state_decade.decade.astype(int).astype(str) + "s"
state_decade = state_decade.sort_values(["decade", "state"])
STATE_COLORS = px.colors.qualitative.Dark24 + px.colors.qualitative.Light24      # 48 distinct colours, one per state
states = sorted(state_decade.state_title.unique())
color_map = {st: STATE_COLORS[i % len(STATE_COLORS)] for i, st in enumerate(states)}
fig = px.scatter(state_decade, x="high_f", y="prcp_in", size="size", color="state_title", hover_name="state_title",
                 text="state",
                 animation_frame="decade_label", animation_group="state", size_max=42, color_discrete_map=color_map,
                 category_orders={"state_title": states},
                 range_x=[state_decade.high_f.min() - 2, state_decade.high_f.max() + 2],
                 range_y=[0, state_decade.prcp_in.max() * 1.1],
                 labels={"high_f": "average daily high (°F)", "prcp_in": "precipitation per year (in, rain and melted snow)",
                         "decade_label": "decade", "state_title": "state", "warming_f": "warmer than its first decade (°F)"},
                 hover_data={"warming_f": ":+.2f", "high_f": ":.1f", "prcp_in": ":.1f", "stations": True, "size": False,
                             "decade_label": False, "state_title": False, "state": False},
                 title="Every state, decade by decade (bubble size: how much warmer than its first decade)", height=680)
# up to ~90 px across: every 0.1 °F adds ~2 px of width (0.01 °F would be a fifth of a pixel: the hover has the value)
bubble_sizes(fig, state_decade["size"].max() / 90, 6)
fig.update_traces(marker={"line": {"width": 0.5, "color": "white"}}, textposition="middle center",
                  textfont={"size": 9, "color": "white"})
fig.update_layout(legend={"font": {"size": 10}, "itemsizing": "constant"})
frame_badge(fig)
fig.show()"""),

    new_markdown_cell("""## 3. Animated map: 945 stations against their own early 1900s
Every station with at least ten years of complete months in 1901-1930 (945 of the network's 1,218; the period was also
the first official climate normal), coloured by how much warmer or cooler each decade is than the station's own
1901-1930 average: blue cooler, red warmer. Month by month (each month against the same calendar month in 1901-1930,
then averaged over the decade), so a missing month doesn't tilt a decade. The 1900s to 1920s sit near zero by design.
OpenStreetMap tiles, no access token (the 2020 version used Mapbox)."""),
    new_code_cell("""station_decade = q(\"\"\"
    WITH m AS (
      SELECT station_id, year, month, tavg_f FROM station_monthly WHERE temp_days >= 25 AND tavg_f IS NOT NULL),
    base AS (                                   -- each station's 1901-1930 average for each calendar month
      SELECT station_id, month, avg(tavg_f) AS base_f, count(*) AS n FROM m WHERE year BETWEEN 1901 AND 1930
      GROUP BY station_id, month),
    ok AS (                                     -- stations with all twelve months and 10+ years of them in 1901-1930
      SELECT station_id FROM base GROUP BY station_id HAVING count(*) = 12 AND sum(n) >= 120)
    SELECT s.station_id, s.name, s.state, s.latitude, s.longitude, (m.year DIV 10) * 10 AS decade,
           avg(m.tavg_f - b.base_f) AS warming_f, count(*) AS months
    FROM m JOIN base b ON b.station_id = m.station_id AND b.month = m.month
           JOIN ok ON ok.station_id = m.station_id
           JOIN dim_station s ON s.station_id = m.station_id
    WHERE m.year BETWEEN 1900 AND 2025
    GROUP BY s.station_id, s.name, s.state, s.latitude, s.longitude, (m.year DIV 10) * 10
    HAVING count(*) >= 60\"\"\")
station_decade = station_decade.sort_values(["decade", "station_id"])
station_decade["decade_label"] = station_decade.decade.astype(int).astype(str) + "s"
station_decade["label"] = station_decade.state + " - " + station_decade.name
print(station_decade.station_id.nunique(), "stations; median warming by decade (°F):",
      station_decade.groupby("decade_label").warming_f.median().round(2).to_dict(),
      "| share of 2020s stations above +4 °F:", round((station_decade[station_decade.decade == 2020].warming_f > 4).mean(), 3))
fig = px.scatter_map(station_decade, lat="latitude", lon="longitude", color="warming_f", hover_name="label",
                     hover_data={"warming_f": ":+.2f", "latitude": False, "longitude": False, "decade_label": False},
                     animation_frame="decade_label", color_continuous_scale="RdBu_r", range_color=[-4, 4],
                     zoom=2.9, center={"lat": 39, "lon": -97}, map_style="white-bg", height=640,
                     labels={"warming_f": "°F vs its 1901-1930", "decade_label": "decade"},
                     title="Every station's decade against its own 1901-1930 average")
fig.update_traces(marker={"size": 10, "opacity": 0.85})   # the hover has each station's warming to a hundredth
# OpenStreetMap's tiles as an explicit layer on today's address (the built-in "open-street-map" style got a 403)
fig.update_layout(map_layers=[{"below": "traces", "sourcetype": "raster", "sourceattribution": "© OpenStreetMap contributors",
                               "source": ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"]}])
frame_badge(fig)
fig.show()"""),

    new_markdown_cell("""## 4. Six dimensions at once
The 2020 article's last chart put five dimensions in one animation; this one has six. A state's average daily high,
its precipitation (rain and melted snow) and its snowfall (the depth of snow that fell, a different measure from the
water in it) on the three axes; how much warmer it is than its first decade as the bubble, on the same straight-line
scale as the bubble chart; its own colour and code; and the decade as the animation. Drag to turn the cube; the hover
has the warming to a hundredth of a degree."""),
    new_code_cell("""fig = px.scatter_3d(state_decade, x="high_f", y="prcp_in", z="snow_in", size="size", color="state_title",
                    hover_name="state_title", text="state", animation_frame="decade_label", animation_group="state",
                    color_discrete_map=color_map, category_orders={"state_title": states},
                    range_x=[state_decade.high_f.min() - 2, state_decade.high_f.max() + 2],
                    range_y=[0, state_decade.prcp_in.max() * 1.1], range_z=[0, state_decade.snow_in.max() * 1.1],
                    labels={"high_f": "high (°F)", "prcp_in": "precipitation (in)", "snow_in": "snowfall (in)",
                            "decade_label": "decade", "state_title": "state", "warming_f": "warmer than first decade (°F)"},
                    hover_data={"warming_f": ":+.2f", "high_f": ":.1f", "prcp_in": ":.1f", "snow_in": ":.0f",
                                "size": False, "decade_label": False, "state_title": False, "state": False},
                    title="Six dimensions: warmth, precipitation, snowfall, warming (size), state, decade", height=720)
# the same scale as the bubble chart, smaller overall because perspective already shrinks the far bubbles:
# up to ~50 px, about 1 px per 0.1 °F; the hover has the value to a hundredth of a degree
bubble_sizes(fig, state_decade["size"].max() / 50, 5)
fig.update_traces(textposition="middle center", textfont={"size": 9})
fig.update_layout(legend={"font": {"size": 10}, "itemsizing": "constant"})
frame_badge(fig)
fig.show()"""),
    new_markdown_cell("""---
Data: NOAA GHCN-Daily, US Historical Climatology Network, refined into bronze, silver and gold Iceberg tables on RustFS
(Part 7) and queried with Spark Connect (Part 8). Map tiles © OpenStreetMap contributors."""),
]

nb = new_notebook(cells=cells)
nb.metadata = {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
               "language_info": {"name": "python"}}
nbformat.write(nb, os.path.abspath(OUT))
print(os.path.abspath(OUT))
