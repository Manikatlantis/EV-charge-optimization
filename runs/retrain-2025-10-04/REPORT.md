
Run date: 2025-10-04

Overview
- This run fetches fresh EIA datasets, retrains simple per-state/per-fuel linear models (Ridge), and produces forecasts and normalized CO2 per kWh files.
- Outputs are organized under this folder. Key artifacts mirror into `predicted_data/` for the Flask backend.

Data sources
- EIA v2 CO2 aggregates (sector EC): data/raw/co2_emissions_aggregates.json
- EIA v2 electric-power operational consumption (sector 98): data/raw/annual_consumption.json

Predictions
- Emissions forecast CSV: data/predicted/co2_emissions_forecast_2025_2026.csv
- Energy production forecast CSV: data/predicted/predicted_energy_production_2025_2026.csv
- Normalized CO2 per kWh (latest year): data/predicted/co2_per_kwh_2026.csv

Visuals
- Example emissions: visuals/GA_Coal_CO2_Forecast.png
- Example energy: visuals/NY_NG_Energy_Forecast.png

How to read results
- Forecasts are per (state, fuel) groups, linear trend vs year. Predictions are non-negative.
- Normalization divides per-state/fuel emissions by energy to estimate CO2 per kWh (units approximate; used as relative intensity for scheduling).
- The Flask backend reads `predicted_data/co2_per_kwh_<YEAR>.csv`. You can now serve a specific year by using the new `year` query param (see server changes in this repo).

Repro: rerun `python -m pipeline.run_pipeline` from `eco-charge/` with a Python 3.12 env and the `.env` file populated with EIA API key.
