"""
Pune live air quality dashboard.

Data: readings from CPCB monitoring stations in Pune and Pimpri-Chinchwad,
collected by collect_hourly.py into data/live_readings.csv (the hourly GitHub
Actions job keeps that file up to date). AQI is computed with the CPCB formula
(worst pollutant wins) from the median across stations.

Run:  streamlit run app_live.py
Needs in the same folder: aqi_core.py, health_risk_engine.py, data/live_readings.csv
(optional: pune_daily_aqi.csv for the 30-day chart)

If the OPENAQ_API_KEY environment variable is set (local use), the page also fetches
fresh readings itself when opened. Without it (deployed), it only reads the file.
"""
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import streamlit as st

from aqi_core import aqi_from_concentrations, load_readings, store_readings
from health_risk_engine import get_personalized_risk

HERE = Path(__file__).parent
CAN_FETCH = bool(os.environ.get("OPENAQ_API_KEY"))
DAILY_CSV = HERE / "pune_daily_aqi.csv"
IST = timedelta(hours=5, minutes=30)
TYPICAL_ERROR = 16  # mean absolute error of next-day estimates, Sep-Dec 2026 test

NAMES = {"pm25": "PM2.5", "pm10": "PM10", "no2": "NO2", "o3": "O3", "co": "CO", "so2": "SO2"}
COLORS = {  # category: (background, text)
    "Good": ("#2E9E5B", "#FFFFFF"),
    "Satisfactory": ("#8BC34A", "#1B2A0F"),
    "Moderate": ("#F9B72A", "#2B2100"),
    "Poor": ("#F57C00", "#FFFFFF"),
    "Very Poor": ("#D32F2F", "#FFFFFF"),
    "Severe": ("#7B1FA2", "#FFFFFF"),
}
PROFILES = {
    "healthy_adult": "Healthy adult",
    "elderly": "Elderly",
    "children": "Children",
    "asthma": "Asthma or respiratory condition",
}


def category_of(aqi):
    for top, name in [(50, "Good"), (100, "Satisfactory"), (200, "Moderate"),
                      (300, "Poor"), (400, "Very Poor")]:
        if aqi <= top:
            return name
    return "Severe"


# ---------------------------------------------------------------- data
def load_live():
    try:
        return load_readings()
    except Exception:
        return pd.DataFrame()


def refresh_data():
    """Fetch the latest station readings and store them (same as collect_hourly.py)."""
    from aqi_core import fetch_latest
    df = fetch_latest()
    if df.empty:
        return 0
    return store_readings(df)


@st.cache_data(ttl=900, show_spinner="Getting the latest readings from the monitoring stations (about 20 seconds)...")
def auto_refresh():
    """Runs when the page is opened, at most once every 15 minutes."""
    try:
        return refresh_data(), None
    except (Exception, SystemExit) as e:
        return 0, str(e)


def city_concentrations(frame):
    """Mean per station and pollutant, then the median across stations."""
    per_station = frame.groupby(["station", "parameter"])["value"].mean().reset_index()
    return per_station.groupby("parameter")["value"].median().to_dict()


def hourly_trend(frame):
    rows = []
    for hour, g in frame.assign(hour=frame["time_utc"].dt.floor("h")).groupby("hour"):
        if g["station"].nunique() < 5:
            continue
        res = aqi_from_concentrations(city_concentrations(g))
        if res:
            rows.append({"Time (IST)": hour + IST, "AQI": res["aqi"]})
    return pd.DataFrame(rows).set_index("Time (IST)") if rows else pd.DataFrame()


def station_table(latest):
    rows = []
    for station, g in latest.groupby("station"):
        conc = g.set_index("parameter")["value"].to_dict()
        res = aqi_from_concentrations(conc)
        rows.append({
            "Station": station,
            "AQI": res["aqi"] if res else None,
            "Main pollutant": NAMES[res["dominant"]] if res else "-",
            "PM2.5": round(conc["pm25"], 1) if "pm25" in conc else None,
            "PM10": round(conc["pm10"], 1) if "pm10" in conc else None,
            "NO2": round(conc["no2"], 1) if "no2" in conc else None,
            "O3": round(conc["o3"], 1) if "o3" in conc else None,
            "CO (mg/m3)": round(conc["co"] / 1000, 2) if "co" in conc else None,
            "SO2": round(conc["so2"], 1) if "so2" in conc else None,
        })
    return pd.DataFrame(rows).sort_values("AQI", ascending=False, na_position="last")


# ---------------------------------------------------------------- page
st.set_page_config(page_title="Pune air quality", layout="wide")

st.sidebar.header("Who is this for?")
profile = st.sidebar.selectbox("Health profile", list(PROFILES), format_func=lambda k: PROFILES[k])
st.sidebar.markdown("---")
if CAN_FETCH:
    if st.sidebar.button("Fetch latest readings now"):
        with st.spinner("Contacting the monitoring stations (about 20 seconds)..."):
            try:
                n = refresh_data()
                st.sidebar.success(f"Saved {n} new readings." if n else "No new readings were available.")
            except (Exception, SystemExit) as e:
                st.sidebar.error(f"Could not fetch data: {e}")
    st.sidebar.caption("The dashboard fetches fresh readings when you open it. "
                       "The button above forces a new fetch.")
else:
    st.sidebar.caption("Readings from the monitoring stations are updated automatically every hour.")

st.title("Pune air quality")

if CAN_FETCH:
    _, fetch_error = auto_refresh()
    if fetch_error:
        st.sidebar.warning(f"Automatic update failed: {fetch_error}")

df = load_live()
if df.empty:
    st.info("No readings stored yet. Run collect_hourly.py once to create the first data file.")
    st.stop()

newest = df["time_utc"].max()
recent = df[df["time_utc"] >= newest - timedelta(hours=3)]
latest = recent.sort_values("time_utc").groupby(["station", "parameter"]).tail(1)
live = aqi_from_concentrations(latest.groupby("parameter")["value"].median().to_dict())
if live is None:
    st.error("The latest readings do not include enough pollutants to compute an AQI.")
    st.stop()

window = df[df["time_utc"] >= newest - timedelta(hours=24)]
span_h = (window["time_utc"].max() - window["time_utc"].min()).total_seconds() / 3600
res24 = aqi_from_concentrations(city_concentrations(window)) or live
full_day = span_h >= 23
n_stations = latest["station"].nunique()

st.caption("Updated " + (newest + IST).strftime("%d %b %Y, %I:%M %p") + " IST")
age_h = (datetime.now(timezone.utc).replace(tzinfo=None) - newest).total_seconds() / 3600
if age_h > 3:
    st.warning(f"The newest reading is {age_h:.0f} hours old, so the hourly update may be delayed."
               + (" Use the sidebar button to fetch fresh readings." if CAN_FETCH else ""))

# ---- hero + health alert
bg, fg = COLORS[live["category"]]
marker = min(live["aqi"], 500) / 5
ticks = [(0, "0"), (10, "50"), (20, "100"), (40, "200"), (60, "300"), (80, "400"), (100, "500")]
tick_html = "".join(
    f'<span style="position:absolute;left:{p}%;transform:translateX(-{p}%);font-size:.75rem;opacity:.8">{t}</span>'
    for p, t in ticks)
hero = (
    f'<div style="background:{bg};color:{fg};padding:26px 30px;border-radius:14px;">'
    f'<div style="font-size:1rem;opacity:.85">Right now in Pune</div>'
    f'<div style="display:flex;align-items:baseline;gap:18px;flex-wrap:wrap;">'
    f'<span style="font-size:5.5rem;font-weight:800;line-height:1.05">{live["aqi"]}</span>'
    f'<span style="font-size:1.9rem;font-weight:700">{live["category"]}</span></div>'
    f'<div style="margin-top:4px;opacity:.9">Driven by {NAMES[live["dominant"]]}. '
    f'Median of {n_stations} CPCB stations.</div>'
    f'<div style="margin-top:26px;padding:4px;border-radius:9px;background:rgba(255,255,255,.85);">'
    f'<div style="position:relative;height:10px;border-radius:6px;'
    f'background:linear-gradient(to right,#2E9E5B 0 10%,#8BC34A 10% 20%,#F9B72A 20% 40%,'
    f'#F57C00 40% 60%,#D32F2F 60% 80%,#7B1FA2 80% 100%);">'
    f'<div style="position:absolute;left:{marker}%;top:-7px;width:5px;height:24px;background:#fff;'
    f'border:2px solid #222;border-radius:3px;transform:translateX(-50%)"></div></div></div>'
    f'<div style="position:relative;height:20px;margin-top:10px">{tick_html}</div></div>'
)

risk = get_personalized_risk(live["aqi"], profile)
risk_bg = COLORS.get(risk["personalized_risk_level"], ("#888888", "#FFFFFF"))[0]
note = f'<div style="margin-top:8px;font-style:italic">{risk["profile_note"]}</div>' if risk.get("profile_note") else ""
alert = (
    f'<div style="border:1px solid rgba(128,128,128,.35);border-left:8px solid {risk_bg};'
    f'border-radius:10px;padding:20px 22px;height:100%;">'
    f'<div style="font-size:1.15rem;font-weight:700">{PROFILES[profile]}: {risk["personalized_risk_level"]}</div>'
    f'<div style="margin-top:8px">{risk["recommendation"]}</div>{note}</div>'
)

left, right = st.columns([3, 2], gap="large")
left.markdown(hero, unsafe_allow_html=True)
right.markdown(alert, unsafe_allow_html=True)

# ---- key numbers
st.write("")
c1, c2, c3 = st.columns(3)
c1.metric("Past 24 hours", res24["aqi"],
          help="Median across stations of each station's 24-hour average concentration.")
if span_h < 23:
    c1.caption("Less than an hour of data stored so far." if span_h < 1
               else f"Only {span_h:.0f} hours of data stored so far.")
TOMORROW_HELP = (
    "The best simple guess for tomorrow's daily average is the average of the past 24 hours. "
    f"In tests on Sep-Dec 2026 this was off by {TYPICAL_ERROR} AQI points on average, and the "
    "machine-learning models we tried did not do better. It cannot anticipate sudden changes "
    "such as rain or a dust event.")
if full_day:
    c2.metric("Tomorrow's daily average (estimate)", f"{res24['aqi']} \u00b1 {TYPICAL_ERROR}",
              help=TOMORROW_HELP)
    c2.caption(category_of(res24["aqi"]) + " expected")
else:
    c2.metric("Tomorrow's daily average (estimate)", "Not yet", help=TOMORROW_HELP)
    c2.caption("Needs 24 hours of stored readings.")
c3.metric("Stations reporting", n_stations)

# ---- why
st.subheader(f"Why the AQI is {live['aqi']}")
sub_idx = pd.DataFrame(
    {"Sub-index": {NAMES[p]: round(v) for p, v in live["sub_indices"].items()}}
).sort_values("Sub-index", ascending=False)
st.bar_chart(sub_idx)
st.caption(f"Every pollutant gets its own sub-index on the CPCB scale and the highest one sets the AQI. "
           f"Here {NAMES[live['dominant']]} is highest, so it decides the result.")

# ---- trends
st.subheader("Trend")
tab_day, tab_month = st.tabs(["Last 24 hours", "Last 30 days"])
with tab_day:
    hourly = hourly_trend(window)
    if len(hourly) >= 3:
        st.line_chart(hourly)
    else:
        st.info("The hourly chart fills in as readings are collected each hour.")
with tab_month:
    if DAILY_CSV.exists():
        daily = pd.read_csv(DAILY_CSV, parse_dates=["date"]).set_index("date")[["aqi_city"]]
        st.line_chart(daily.tail(30).rename(columns={"aqi_city": "AQI"}))
        st.caption("Daily AQI from the same stations, up to " + daily.index.max().strftime("%d %b %Y") + ".")
    else:
        st.info("Add pune_daily_aqi.csv to this folder to see the 30-day chart.")

# ---- stations
st.subheader("Station by station")
st.dataframe(station_table(latest), hide_index=True)
st.caption("Concentrations in ug/m3, except CO in mg/m3. Stations can disagree, especially on dust (PM10).")

# ---- extras
with st.expander("Risk level for every profile"):
    st.table(pd.DataFrame([
        {"Profile": PROFILES[p],
         "Risk level": get_personalized_risk(live["aqi"], p)["personalized_risk_level"]}
        for p in PROFILES]))

with st.expander("What the AQI categories mean"):
    st.table(pd.DataFrame([
        {"AQI": "0-50", "Category": "Good", "Meaning": "Minimal impact."},
        {"AQI": "51-100", "Category": "Satisfactory", "Meaning": "Minor discomfort to very sensitive people."},
        {"AQI": "101-200", "Category": "Moderate", "Meaning": "Breathing discomfort for people with lung or heart disease, children and older adults."},
        {"AQI": "201-300", "Category": "Poor", "Meaning": "Breathing discomfort to most people on prolonged exposure."},
        {"AQI": "301-400", "Category": "Very Poor", "Meaning": "Respiratory illness on prolonged exposure."},
        {"AQI": "401-500", "Category": "Severe", "Meaning": "Affects healthy people and seriously affects those with existing disease."},
    ]))

with st.expander("Data and limitations"):
    st.markdown(
        "- **Source:** hourly readings from CPCB monitoring stations in Pune and Pimpri-Chinchwad, "
        "obtained through OpenAQ. Live readings are not validated by CPCB.\n"
        "- **AQI:** computed with the CPCB breakpoints from the median across stations, so it can "
        "differ from other websites by 20 points or more depending on which stations they use. "
        "CO and ozone use hourly or daily means instead of CPCB's 8-hour maximum.\n"
        "- **Tomorrow's estimate:** the average of the past 24 hours, not a trained model. In our "
        "tests no machine-learning model beat this simple baseline.\n"
        "- **Explanation:** the chart above is exact, because the AQI is a formula over pollutant "
        "sub-indices."
    )
