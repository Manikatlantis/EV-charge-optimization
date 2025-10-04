# Eco-Charge Data & Forecasting Pipeline

This repository contains the assets that power the Eco-Charge prototype:

* a lightweight Flask backend (`server.py`) that answers forecasting queries for the frontend dashboard,
* a retraining pipeline (`pipeline/`) that refreshes Energy Information Administration (EIA) data and produces new forecasts, and
* the latest run artifacts generated with the refreshed EIA API key.

The sections below explain how to configure the environment, rerun the pipeline, and understand exactly which files were created during the latest retrain.

---

## 1. Project structure

```
EV-charge-optimization/
├── pipeline/                     # New modular retraining workflow
│   ├── data_fetch.py             # Fetches raw EIA CO2 + consumption datasets
│   ├── training.py               # Fits Ridge models and writes forecast CSVs
│   ├── visualize.py              # Generates sample PNGs for QA
│   └── run_pipeline.py           # Orchestrates a full retraining run
├── runs/
│   └── retrain-2025-10-04/       # First run executed with the new API key
│       ├── data/
│       │   ├── raw/
│       │   │   ├── annual_consumption.json
│       │   │   └── co2_emissions_aggregates.json
│       │   └── predicted/
│       │       ├── co2_emissions_forecast_2025_2026.csv
│       │       ├── predicted_energy_production_2025_2026.csv
│       │       ├── co2_per_kwh_2025.csv
│       │       └── co2_per_kwh_2026.csv
│       ├── visuals/
│       │   ├── GA_Coal_CO2_Forecast.png
│       │   └── NY_NG_Energy_Forecast.png
│       ├── REPORT.md             # Human-readable run summary
│       └── RUN_MANIFEST.txt      # Machine list of artifacts
├── json_data/
│   ├── annual_MIX.json           # Mirrors the new annual consumption pull
│   ├── co2_data.json             # Mirrors the new CO2 aggregates pull
│   └── data.json                 # Legacy frontend payload (unchanged)
├── predicted_data/
│   ├── co2_per_kwh_2025.csv      # Latest normalized intensities mirrored for the API
│   └── co2_per_kwh_2026.csv
├── server.py                     # Flask API (now year-aware)
├── frontend-energyhack-2025/     # Next.js UI (configure `NEXT_PUBLIC_API_BASE`)
├── Pipfile / Pipfile.lock        # Python 3.12 environment
└── README.md                     # You are here
```

> ✅ The legacy forecast PNG/CSV files that lived in `predicted_data/` have been removed; only the current normalized intensity tables remain. Historical results are preserved under `runs/retrain-2025-10-04/data/predicted/` for reference.

---

## 2. Environment setup

1. **Python**: use Python 3.12 (the Pipfile pins compatible versions).
2. **Install deps**:
   ```bash
   pipenv install --dev
   ```
3. **Environment variables**: create `.env` in the repo root with the following keys:
   ```dotenv
   OPENEI_API_KEY_MIX=your_eia_key_here   # Used for both mix + CO2 pulls
   OPENEI_API_KEY_RATES=optional_rates_key
   GOOG_API=google_geocode_api_key        # Only required for reverse geocoding
   ```

---

## 3. Running the retraining pipeline

The new modular pipeline is designed to be re-runnable and to snapshot every execution under `runs/`.

```bash
pipenv run python -m pipeline.run_pipeline
```

What happens during a run:

1. **`pipeline/data_fetch.py`** downloads the annual CO2 and consumption endpoints from the EIA v2 API using the key in `.env`. The JSON payloads land in `runs/<date>/data/raw/` and are mirrored to `json_data/` for backwards compatibility with the existing frontend.
2. **`pipeline/training.py`** trains simple per-state/per-fuel Ridge models, forecasting the current and next year. It writes:
   * `co2_emissions_forecast_<Y0>_<Y1>.csv`
   * `predicted_energy_production_<Y0>_<Y1>.csv`
   * `co2_per_kwh_<YEAR>.csv` for each forecast year
3. **`pipeline/visualize.py`** creates quick diagnostic plots (Georgia coal CO₂, New York NG energy) that appear in `runs/<date>/visuals/`.
4. The orchestrator copies the most recent `co2_per_kwh_<YEAR>.csv` into `predicted_data/` so the Flask server can serve it immediately.
5. A `RUN_MANIFEST.txt` and `REPORT.md` summarize the run. Keep these for provenance.

To inspect older runs, just look at the timestamped folder under `runs/`. Running the pipeline again will create a new folder without touching prior ones.

---

## 4. Backend usage (`server.py`)

* Launch locally with:
  ```bash
  pipenv run flask --app server run --reload
  ```
* `GET /get_least_co2_emissions?lat=...&lon=...&car_name=...&year=2026` now accepts a `year` parameter and dynamically loads `predicted_data/co2_per_kwh_<YEAR>.csv`.
* The endpoint also fetches fresh hourly mix data via the same EIA key. Make sure the `.env` file is present before starting the server.

---

## 5. Frontend integration

The Next.js project in `frontend-energyhack-2025/` expects an environment variable pointing at the Flask API:

```bash
NEXT_PUBLIC_API_BASE=http://127.0.0.1:5000
```

After configuring, start the UI with `npm install && npm run dev` from that directory.

---

## 6. Data management checklist

* ✅ **New artifacts to keep**
  * `runs/retrain-2025-10-04/**` (raw pulls, forecasts, plots, manifest, report)
  * `json_data/annual_MIX.json`
  * `json_data/co2_data.json`
  * `predicted_data/co2_per_kwh_2025.csv`
  * `predicted_data/co2_per_kwh_2026.csv`
* ❌ **Old artifacts removed**
  * Legacy PNGs (`ArizonaSun.png`, `GeorgiaCoal.png`, `Indiana_NG.png`, `New_york_NG.png`)
  * Outdated CSVs (`co2_emissions_data.csv`, `co2_emissions_forecast_2023_2025.csv`, `predicted_energy_production_2023_2025.csv`)

If you need a clean slate before retraining, you can archive or delete individual folders under `runs/` after copying the report you care about.

---

## 7. Troubleshooting

| Issue | Fix |
|-------|-----|
| `KeyError: 'OPENEI_API_KEY_MIX'` | Confirm `.env` is in the repo root and the key is spelled correctly. |
| Empty `co2_per_kwh` values for a state/fuel | The Ridge model skips groups with insufficient history; verify the EIA dataset contains more than one data point. |
| Frontend CORS errors | Ensure the Flask app is running with CORS enabled (already configured via `flask_cors`). |

---

## 8. Next steps

* Automate retraining on a schedule by invoking `pipeline.run_pipeline` from GitHub Actions or a cron job.
* Extend `pipeline/visualize.py` with more QA plots before publishing new datasets.
* Version the contents of `runs/` in object storage if the CSVs become too large for Git.

Happy retraining! 🚗⚡️
