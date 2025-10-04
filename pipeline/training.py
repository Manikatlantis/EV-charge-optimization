from __future__ import annotations

from pathlib import Path
from typing import Iterable, Tuple, Optional
import datetime as dt

import json
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge


def df_from_co2_json(path: Path) -> pd.DataFrame:
    with path.open() as f:
        co2_raw = json.load(f)
    data = co2_raw.get("response", {}).get("data", [])
    df = pd.DataFrame(data)
    # Normalize types
    df["period"] = df["period"].astype(int)
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    return df.dropna(subset=["value"])  # drop missing


def df_from_consumption_json(path: Path) -> pd.DataFrame:
    with path.open() as f:
        cons_raw = json.load(f)
    data = cons_raw.get("response", {}).get("data", [])
    df = pd.DataFrame(data)
    df["period"] = df["period"].astype(int)
    df["consumption-for-eg-btu"] = pd.to_numeric(df["consumption-for-eg-btu"], errors="coerce")
    return df.dropna(subset=["consumption-for-eg-btu"])  # drop missing


def forecast_grouped_linear(
    df: pd.DataFrame,
    group_cols: Iterable[str],
    x_col: str,
    y_col: str,
    future_years: Iterable[int],
) -> pd.DataFrame:
    forecasts = []
    for group_vals, group in df.groupby(list(group_cols)):
        # group_vals can be scalar or tuple
        X = group[[x_col]].values
        y = group[y_col].values

        if len(np.unique(X)) < 2:
            # Not enough history to fit a line; skip
            continue

        model = Ridge(alpha=1.0).fit(X, y)
        for year in future_years:
            pred = model.predict(np.array([[year]])).item()
            forecasts.append({
                **({group_cols[i]: (group_vals if not isinstance(group_vals, tuple) else group_vals[i]) for i in range(len(group_cols))}),
                x_col: int(year),
                "predicted": max(pred, 0.0),
            })
    return pd.DataFrame(forecasts)


def to_kwh_from_mmbtu(mmbtu: pd.Series) -> pd.Series:
    # 1 MMBtu = 293.07107 kWh
    return mmbtu * 293.07107


def build_predictions(
    raw_dir: Path,
    out_dir: Path,
    years: Optional[Iterable[int]] = None,
) -> Tuple[Path, Path, list[Path]]:
    out_dir.mkdir(parents=True, exist_ok=True)

    if years is None:
        current = dt.datetime.now().year
        years = [current, current + 1]

    co2_df = df_from_co2_json(raw_dir / "co2_emissions_aggregates.json")
    # Emissions are already in million metric tons; we keep unit but use relative ratios
    em_pred = forecast_grouped_linear(
        df=co2_df,
        group_cols=["state-name", "fuel-name"],
        x_col="period",
        y_col="value",
        future_years=years,
    ).rename(columns={"predicted": "predicted_value"})

    # Save full predictions
    co2_pred_path = out_dir / f"co2_emissions_forecast_{years[0]}_{years[-1]}.csv"
    em_pred.to_csv(co2_pred_path, index=False)

    cons_df = df_from_consumption_json(raw_dir / "annual_consumption.json")
    cons_df = cons_df[cons_df["sectorid"] == "98"]
    cons_df["energy_production_KWh"] = to_kwh_from_mmbtu(cons_df["consumption-for-eg-btu"])

    en_pred = forecast_grouped_linear(
        df=cons_df,
        group_cols=["stateDescription", "fueltypeid"],
        x_col="period",
        y_col="energy_production_KWh",
        future_years=years,
    ).rename(columns={"predicted": "predicted_energy_production_KWh"})

    en_pred_path = out_dir / f"predicted_energy_production_{years[0]}_{years[-1]}.csv"
    en_pred.to_csv(en_pred_path, index=False)

    # Normalize to per kWh for each year
    fuel_map = {
        "Coal": "COL",
        "Natural Gas": "NG",
        "Petroleum": "PET",
        "Nuclear": "NUC",
        "All Fuels": "ALL",
    }

    outputs: list[Path] = []
    for year in years:
        em_y = em_pred[em_pred["period"] == year].copy()
        em_y["fueltypeid"] = em_y["fuel-name"].map(fuel_map)
        en_y = en_pred[en_pred["period"] == year]
        merged = em_y.merge(
            en_y,
            left_on=["state-name", "fueltypeid", "period"],
            right_on=["stateDescription", "fueltypeid", "period"],
            how="inner",
        )
        merged["co2_per_kwh"] = merged["predicted_value"] / merged["predicted_energy_production_KWh"]
        out = merged[["state-name", "fuel-name", "period", "co2_per_kwh"]]
        out_path = out_dir / f"co2_per_kwh_{year}.csv"
        out.to_csv(out_path, index=False)
        outputs.append(out_path)

    return co2_pred_path, en_pred_path, outputs


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    today = dt.datetime.now().strftime("%Y-%m-%d")
    run_dir = root / "runs" / f"retrain-{today}"
    raw_dir = run_dir / "data" / "raw"
    preds_dir = run_dir / "data" / "predicted"
    co2_pred, en_pred, norms = build_predictions(raw_dir, preds_dir)
    # Also mirror normalized current-year output to predicted_data for server consumption
    if norms:
        latest_norm = norms[-1]
        (root / "predicted_data").mkdir(exist_ok=True)
        # Copy/overwrite latest normalized into predicted_data
        import shutil
        shutil.copy2(latest_norm, root / "predicted_data" / latest_norm.name)
