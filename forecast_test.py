"""
Does weather help predict tomorrow's AQI? An upper-bound test.

It compares a "tomorrow = today" baseline with Ridge and random-forest models
under three input sets, over five rolling test periods of 60 days each:
  A  AQI history only
  B  A plus today's weather
  C  B plus tomorrow's ACTUAL weather (a stand-in for a perfect forecast)

C is deliberately optimistic: a real forecast is never perfect. If even C does
not clearly beat the baseline, a weather-based model is not worth building.

Needs pune_daily_aqi.csv in the same folder (it has the daily aqi_city column)
and internet access. Weather: Open-Meteo.com historical weather API (CC BY 4.0).

Run:  python forecast_test.py
"""
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

HERE = Path(__file__).parent
LAT, LON = 18.5204, 73.8567
HOURLY = ["temperature_2m", "relative_humidity_2m", "precipitation", "wind_speed_10m",
          "wind_direction_10m", "surface_pressure", "cloud_cover"]


def fetch_weather(start, end):
    r = requests.get("https://archive-api.open-meteo.com/v1/archive", timeout=60, params={
        "latitude": LAT, "longitude": LON, "start_date": start, "end_date": end,
        "hourly": ",".join(HOURLY), "timezone": "Asia/Kolkata"})
    r.raise_for_status()
    h = pd.DataFrame(r.json()["hourly"])
    h["time"] = pd.to_datetime(h["time"])
    h = h.set_index("time")
    rad = np.deg2rad(h["wind_direction_10m"])
    h["wind_u"] = -h["wind_speed_10m"] * np.sin(rad)
    h["wind_v"] = -h["wind_speed_10m"] * np.cos(rad)
    g = h.resample("D")
    return pd.DataFrame({
        "temp_mean": g["temperature_2m"].mean(),
        "temp_range": g["temperature_2m"].max() - g["temperature_2m"].min(),
        "rh_mean": g["relative_humidity_2m"].mean(),
        "rain_sum": g["precipitation"].sum(),
        "wind_mean": g["wind_speed_10m"].mean(),
        "wind_u": g["wind_u"].mean(),
        "wind_v": g["wind_v"].mean(),
        "pressure_mean": g["surface_pressure"].mean(),
        "cloud_mean": g["cloud_cover"].mean(),
    })


aqi = (pd.read_csv(HERE / "pune_daily_aqi.csv", parse_dates=["date"])
         .set_index("date")["aqi_city"].asfreq("D"))
end = min(aqi.index.max().date(), date.today() - timedelta(days=6))  # recent days are not archived yet
print(f"AQI days: {aqi.notna().sum()} | weather requested {aqi.index.min().date()} to {end}")
wx = fetch_weather(aqi.index.min().date().isoformat(), end.isoformat())
d = pd.DataFrame({"aqi": aqi}).join(wx)
d = d[d.index <= pd.Timestamp(end)]

hist = pd.DataFrame({
    "aqi": d["aqi"],
    "aqi_lag1": d["aqi"].shift(1),
    "aqi_lag2": d["aqi"].shift(2),
    "aqi_roll3": d["aqi"].rolling(3, min_periods=3).mean(),
    "aqi_roll7": d["aqi"].rolling(7, min_periods=5).mean(),
})
wx_cols = list(wx.columns)
today_wx = d[wx_cols]
next_wx = d[wx_cols].shift(-1).add_suffix("_next")
data = pd.concat([hist, today_wx, next_wx, d["aqi"].shift(-1).rename("target")], axis=1).dropna()
print("Usable days after removing gaps:", len(data))

SETS = {
    "A": list(hist.columns),
    "B": list(hist.columns) + wx_cols,
    "C": list(hist.columns) + wx_cols + list(next_wx.columns),
}
MODELS = {
    "Ridge": lambda: make_pipeline(StandardScaler(), Ridge(alpha=10)),
    "RF": lambda: RandomForestRegressor(n_estimators=300, min_samples_leaf=3, random_state=0),
}
mae = lambda y, p: float(np.mean(np.abs(np.asarray(y) - np.asarray(p))))

test_days = min(60, len(data) // 8)
print(f"Each of the 5 test periods covers {test_days} days.")
rows = []
for fold, (tr, te) in enumerate(TimeSeriesSplit(n_splits=5, test_size=test_days).split(data), 1):
    train, test = data.iloc[tr], data.iloc[te]
    row = {"fold": fold, "test from": str(test.index.min().date()), "baseline": mae(test["target"], test["aqi"])}
    for mname, make in MODELS.items():
        for sname, cols in SETS.items():
            m = make().fit(train[cols], train["target"])
            row[f"{mname} {sname}"] = mae(test["target"], m.predict(test[cols]))
    rows.append(row)

res = pd.DataFrame(rows).set_index("fold")
print("\nMean absolute error per test period (AQI points, lower is better):")
print(res.round(1).to_string())

num = res.drop(columns="test from")
base = num["baseline"]
summary = pd.DataFrame({
    "mean MAE": num.mean(),
    "vs baseline %": (1 - num.mean() / base.mean()) * 100,
    "periods that beat baseline": (num.lt(base, axis=0)).sum(),
}).drop(index="baseline").round(1)
print("\nSummary over the 5 test periods (baseline mean MAE = %.1f):" % base.mean())
print(summary.to_string())
print("\nRead it like this: a positive 'vs baseline %' means the model made smaller errors.")
print("Inputs A and B are available when predicting; C uses tomorrow's actual weather and is an upper bound.")
