# Pune Air Quality Dashboard

Live air quality for Pune, built from CPCB monitoring-station data. The AQI is computed with India's CPCB formula, the dashboard shows which pollutant drives the number, and it gives health guidance for four user profiles. Readings refresh every hour with no server to maintain.

**Live app:** YOUR_APP_LINK

![Dashboard screenshot](docs/screenshot.png)

## What it does

- Pulls the latest readings from the CPCB stations around Pune and Pimpri-Chinchwad that are currently reporting (14 at the time of writing), through the OpenAQ API.
- Computes the AQI from the CPCB breakpoints: every pollutant gets a sub-index and the highest one sets the AQI. The city value is the median across stations.
- Explains the number: a chart of each pollutant's sub-index shows exactly why the AQI is what it is.
- Gives guidance for four profiles: healthy adult, elderly, children, and asthma or respiratory conditions.
- Shows a 24-hour trend, a 30-day trend and a station-by-station table.
- Estimates tomorrow's daily average with a measured error (see "Forecast" below).

## How it works

```mermaid
flowchart LR
    A["CPCB stations<br/>(Pune and Pimpri-Chinchwad)"] --> B["OpenAQ API"]
    B --> C["GitHub Actions<br/>hourly job"]
    C --> D["data/live_readings.csv<br/>(rolling 7 days)"]
    D --> E["Streamlit dashboard"]
    E --> F["AQI, explanation,<br/>health guidance, trends"]
```

A scheduled GitHub Actions workflow runs `collect_hourly.py` every hour, appends the latest station readings to `data/live_readings.csv` and commits the file. Streamlit Community Cloud picks up the commit and the dashboard reads the file. GitHub runs scheduled jobs on a best-effort basis, so an occasional hour can be missing or delayed.

## Data choices and validation

**Why CPCB station data and not a weather-API estimate.** The first version used OpenWeatherMap's air pollution API with correction factors taken from two comparison days. A later comparison over 350 days against CPCB data showed that its bias changes with the season: for PM2.5 it reads about 2.4 times too high in January and about 5.8 times too low in September. No fixed correction can work across that range, so I switched to the station data itself.

**Cross-check.** The OpenAQ station data was compared with an independent 2025 CPCB dataset I had assembled earlier. Over 315 overlapping days, PM2.5 correlates at 0.90 and PM10 at 0.97, with a median ratio of 1.01 for both.

**What went wrong first.** The fixed correction factors, derived in the monsoon, inflated winter readings and produced AQI values above 1,600. Finding and fixing that is what led to the validation work above.

## Forecast

The dashboard shows tomorrow's daily average as the average of the past 24 hours, with a typical error of 16 AQI points. That figure was measured on September to December 2026, and the error is smaller in the monsoon months.

I tested whether a model could do better, in two experiments:

1. **Single hold-out period.** Ridge regression, SVR and a random forest were compared with a "tomorrow equals today" baseline over 98 days (September to mid-December 2026). None beat it: the baseline's mean absolute error was 16.2 AQI points, against 16.6 to 18.6 for the models.
2. **Does weather help?** Ridge and a random forest were compared with the baseline over five rolling 60-day test periods (628 usable days, February 2025 to December 2026) under three input sets: AQI history only, history plus today's weather, and history plus tomorrow's actual weather. The last one is an optimistic upper bound, because real forecasts are imperfect. None beat the baseline either: its mean absolute error was 11.9 AQI points, against 12.0 to 12.5 for the models.

So the dashboard reports the baseline with its measured error instead of presenting a model that adds no accuracy. This was tested with one grid point, daily averages and under two years of data, so it shows that weather did not help in this setup, not that it never could. The second experiment is in `forecast_test.py`.

## Limitations

- This is not an official AQI. It is computed from CPCB breakpoints on live station data that CPCB has not validated.
- Other sites can show different numbers. Two spot checks against aqi.in (set to the Indian scale) gave 84 against 66 and 180 against 244. Timing and station selection are likely reasons, but I have not confirmed them.
- CPCB uses 8-hour maxima for CO and ozone. This project uses hourly or daily means.
- Ammonia is not available, and SO2 comes from only 6 of the 14 stations.
- The newest station readings are often one to three hours old.
- History starts in February 2025. Earlier years have too few reporting stations to use.
- The explanation of the current reading is exact, because the AQI is a formula over pollutant sub-indices. There is no machine-learning model deployed, so there are no model explanations such as SHAP.

## Run it locally

Requires Python 3.12.

```
pip install -r requirements.txt
set OPENAQ_API_KEY=your_key        # free key from openaq.org (use export on Mac or Linux)
python collect_hourly.py           # fetch readings into data/live_readings.csv
streamlit run app_live.py
```

## Repository layout

| File | Purpose |
|---|---|
| `app_live.py` | Streamlit dashboard |
| `aqi_core.py` | CPCB AQI formula, OpenAQ fetching, CSV storage |
| `collect_hourly.py` | Fetches and stores the latest readings |
| `health_risk_engine.py` | Profile-based health guidance |
| `data/live_readings.csv` | Rolling 7-day readings, updated hourly by the workflow |
| `pune_daily_aqi.csv` | Daily AQI history used for the 30-day chart and the forecast experiments |
| `forecast_test.py` | Experiment: does weather help predict next-day AQI? |
| `.github/workflows/collect.yml` | Hourly data collection job |

## Data and credits

Station data: Central Pollution Control Board (CPCB), India, accessed through [OpenAQ](https://openaq.org). AQI breakpoints: CPCB National Air Quality Index.

Weather data for the forecast experiment: [Open-Meteo.com](https://open-meteo.com), licensed CC BY 4.0.
