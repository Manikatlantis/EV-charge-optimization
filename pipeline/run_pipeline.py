from __future__ import annotations

from pathlib import Path
import datetime as dt
import shutil

import pandas as pd

from .data_fetch import main as fetch_main
from .training import build_predictions, df_from_co2_json, df_from_consumption_json
from .visualize import plot_state_fuel_emissions, plot_state_fuel_energy


def run():
    root = Path(__file__).resolve().parents[1]
    today = dt.datetime.now().strftime("%Y-%m-%d")
    run_dir = root / "runs" / f"retrain-{today}"
    raw_dir = run_dir / "data" / "raw"
    pred_dir = run_dir / "data" / "predicted"
    plots_dir = run_dir / "visuals"

    # Step 1: Fetch latest raw data into runs/... and mirror to json_data
    fetch_main(out_root="runs")

    # Step 2: Build predictions and normalized outputs
    co2_pred_path, en_pred_path, norm_paths = build_predictions(raw_dir, pred_dir)

    # Step 3: Visualizations for a few representative cases
    # Load historicals
    co2_hist = df_from_co2_json(raw_dir / "co2_emissions_aggregates.json")
    annual_hist = df_from_consumption_json(raw_dir / "annual_consumption.json")
    annual_hist = annual_hist[annual_hist["sectorid"] == "98"].copy()
    annual_hist["energy_production_KWh"] = annual_hist["consumption-for-eg-btu"] * 293.07107

    co2_fore = pd.read_csv(co2_pred_path)
    en_fore = pd.read_csv(en_pred_path)

    plots_dir.mkdir(parents=True, exist_ok=True)

    # Example plots
    plot_state_fuel_emissions(
        co2_hist,
        co2_fore,
        state="Georgia",
        fuel="Coal",
        out_path=plots_dir / "GA_Coal_CO2_Forecast.png",
    )

    plot_state_fuel_energy(
        annual_hist,
        en_fore,
        state_desc="New York",
        fuel_id="NG",
        out_path=plots_dir / "NY_NG_Energy_Forecast.png",
    )

    # Mirror the latest co2_per_kwh_YEAR.csv into predicted_data for the Flask backend
    if norm_paths:
        latest_norm = sorted(norm_paths)[-1]
        (root / "predicted_data").mkdir(exist_ok=True)
        shutil.copy2(latest_norm, root / "predicted_data" / latest_norm.name)

    # Write a run manifest
    with (run_dir / "RUN_MANIFEST.txt").open("w") as f:
        f.write("Raw data: \n")
        for p in sorted(raw_dir.glob("*.json")):
            f.write(f" - {p}\n")
        f.write("\nPredictions: \n")
        for p in sorted(pred_dir.glob("*.csv")):
            f.write(f" - {p}\n")
        f.write("\nVisuals: \n")
        for p in sorted(plots_dir.glob("*.png")):
            f.write(f" - {p}\n")

    # Write a human-readable report for this run
    report = run_dir / "REPORT.md"
    co2_pred_name = Path(co2_pred_path).name
    en_pred_name = Path(en_pred_path).name
    latest_norm_name = Path(sorted(norm_paths)[-1]).name if norm_paths else "(none)"
    report.write_text(
        f"""
Run date: {today}

Overview
- This run fetches fresh EIA datasets, retrains simple per-state/per-fuel linear models (Ridge), and produces forecasts and normalized CO2 per kWh files.
- Outputs are organized under this folder. Key artifacts mirror into `predicted_data/` for the Flask backend.

Data sources
- EIA v2 CO2 aggregates (sector EC): data/raw/co2_emissions_aggregates.json
- EIA v2 electric-power operational consumption (sector 98): data/raw/annual_consumption.json

Predictions
- Emissions forecast CSV: data/predicted/{co2_pred_name}
- Energy production forecast CSV: data/predicted/{en_pred_name}
- Normalized CO2 per kWh (latest year): data/predicted/{latest_norm_name}

Visuals
- Example emissions: visuals/GA_Coal_CO2_Forecast.png
- Example energy: visuals/NY_NG_Energy_Forecast.png

How to read results
- Forecasts are per (state, fuel) groups, linear trend vs year. Predictions are non-negative.
- Normalization divides per-state/fuel emissions by energy to estimate CO2 per kWh (units approximate; used as relative intensity for scheduling).
- The Flask backend reads `predicted_data/co2_per_kwh_<YEAR>.csv`. You can now serve a specific year by using the new `year` query param (see server changes in this repo).

Repro: rerun `python -m pipeline.run_pipeline` from `eco-charge/` with a Python 3.12 env and the `.env` file populated with EIA API key.
"""
    )


if __name__ == "__main__":
    run()
