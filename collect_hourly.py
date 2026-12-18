"""Fetch the latest CPCB station readings for Pune and add them to data/live_readings.csv.

Needs the OPENAQ_API_KEY environment variable. Run it by hand with
    python collect_hourly.py
or let the hourly GitHub Actions job run it.
"""
from datetime import timedelta

from aqi_core import (fetch_latest, store_readings, load_readings,
                      aqi_from_concentrations, DATA_PATH)

df = fetch_latest()
if df.empty:
    raise SystemExit("No fresh readings found")

added = store_readings(df)
print(f"Fetched {len(df)} readings | new rows saved: {added} | file: {DATA_PATH}")

# latest-hour AQI: median across stations
latest_conc = df.groupby("parameter")["value"].median().to_dict()
res = aqi_from_concentrations(latest_conc)
if res:
    print(f"Latest-hour AQI: {res['aqi']} {res['category']} | dominant: {res['dominant']}")

# 24-hour AQI: each station's average, then the median across stations
stored = load_readings()
window = stored[stored["time_utc"] >= stored["time_utc"].max() - timedelta(hours=24)]
per_station = window.groupby(["station", "parameter"])["value"].mean().reset_index()
res24 = aqi_from_concentrations(per_station.groupby("parameter")["value"].median().to_dict())
if res24:
    print(f"24-hour AQI: {res24['aqi']} {res24['category']} | "
          f"readings span {window['time_utc'].min()} to {window['time_utc'].max()}")
