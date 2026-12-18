import os, time, requests, pandas as pd
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE = "https://api.openaq.org/v3"
DATA_PATH = Path(__file__).parent / "data" / "live_readings.csv"
COLUMNS = ["station", "parameter", "value", "time_utc"]
BP = {
    'pm25': [(0,30,0,50),(30,60,51,100),(60,90,101,200),(90,120,201,300),(120,250,301,400),(250,380,401,500)],
    'pm10': [(0,50,0,50),(50,100,51,100),(100,250,101,200),(250,350,201,300),(350,430,301,400),(430,510,401,500)],
    'no2':  [(0,40,0,50),(40,80,51,100),(80,180,101,200),(180,280,201,300),(280,400,301,400),(400,500,401,500)],
    'o3':   [(0,50,0,50),(50,100,51,100),(100,168,101,200),(168,208,201,300),(208,748,301,400),(748,1000,401,500)],
    'co':   [(0,1,0,50),(1,2,51,100),(2,10,101,200),(10,17,201,300),(17,34,301,400),(34,50,401,500)],
    'so2':  [(0,40,0,50),(40,80,51,100),(80,380,101,200),(380,800,201,300),(800,1600,301,400),(1600,2000,401,500)],
}
LIMIT = {'pm25': 1000, 'pm10': 2000, 'no2': 2000, 'so2': 2000, 'o3': 1000, 'co': 50000}
CATS = [(50, "Good"), (100, "Satisfactory"), (200, "Moderate"), (300, "Poor"), (400, "Very Poor"), (10**9, "Severe")]


def _headers():
    key = os.environ.get("OPENAQ_API_KEY")
    if not key:
        raise SystemExit("OPENAQ_API_KEY is not set")
    return {"X-API-Key": key}


def sub(c, bp):
    for lo, hi, ilo, ihi in bp:
        if c <= hi:
            return ilo + (c - lo) * (ihi - ilo) / (hi - lo)
    return 500.0


def fetch_latest(max_age_hours=3):
    """Latest reading per station and pollutant (raw ug/m3, CO included)."""
    H = _headers()
    now = datetime.now(timezone.utc)
    r = requests.get(f"{BASE}/locations", headers=H, timeout=30,
                     params={"coordinates": "18.5204,73.8567", "radius": 25000, "limit": 100})
    r.raise_for_status()
    rows = []
    for loc in r.json()["results"]:
        last = (loc.get("datetimeLast") or {}).get("utc")
        if not last or datetime.fromisoformat(last.replace("Z", "+00:00")) < now - timedelta(hours=max_age_hours):
            continue
        sensor_param = {s["id"]: (s.get("parameter") or {}).get("name") for s in loc.get("sensors", [])}
        lr = requests.get(f"{BASE}/locations/{loc['id']}/latest", headers=H, timeout=30)
        if lr.status_code != 200:
            print("skipped", loc["name"], lr.status_code)
            continue
        for it in lr.json().get("results", []):
            p = sensor_param.get(it.get("sensorsId"))
            ts = (it.get("datetime") or {}).get("utc")
            v = it.get("value")
            if p in LIMIT and ts and v is not None:
                t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                if t >= now - timedelta(hours=max_age_hours) and 0 <= v <= LIMIT[p]:
                    rows.append({"station": loc["name"], "parameter": p, "value": v, "time_utc": t})
        time.sleep(1.2)
    return pd.DataFrame(rows)


def load_readings(path=DATA_PATH):
    """Stored readings as a DataFrame (empty if nothing has been saved yet)."""
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        return pd.DataFrame(columns=COLUMNS)
    df = pd.read_csv(path)
    df["time_utc"] = pd.to_datetime(df["time_utc"])
    return df


def store_readings(new, path=DATA_PATH, keep_days=7):
    """Add readings to the CSV file, skip duplicates, keep only the last keep_days days.
    Returns the number of new rows added."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    add = new[COLUMNS].copy()
    add["time_utc"] = pd.to_datetime(add["time_utc"], utc=True).dt.tz_localize(None)
    old = load_readings(path)
    merged = pd.concat([old, add], ignore_index=True)
    merged = merged.drop_duplicates(["station", "parameter", "time_utc"])
    added = len(merged) - len(old)
    merged = merged[merged["time_utc"] >= merged["time_utc"].max() - pd.Timedelta(days=keep_days)]
    merged = merged.sort_values(["time_utc", "station", "parameter"])
    merged.to_csv(path, index=False, date_format="%Y-%m-%d %H:%M:%S")
    return added


def aqi_from_concentrations(conc):
    """conc: {parameter: value in ug/m3}. Returns dict or None."""
    idx = {}
    for p, v in conc.items():
        if p in BP and v is not None and v >= 0:
            c = v / 1000.0 if p == "co" else v
            idx[p] = sub(c, BP[p])
    if len(idx) >= 3 and ("pm25" in idx or "pm10" in idx):
        aqi = min(max(idx.values()), 500)
        cat = next(name for top, name in CATS if aqi <= top)
        return {"aqi": round(aqi), "category": cat,
                "dominant": max(idx, key=idx.get), "sub_indices": idx}
    return None
