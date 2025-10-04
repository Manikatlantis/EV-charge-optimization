from __future__ import annotations

from pathlib import Path
from typing import Optional
import pandas as pd
import matplotlib.pyplot as plt


def plot_forecast_series(
    historical: pd.DataFrame,
    forecast: pd.DataFrame,
    title: str,
    y_label: str,
    out_path: Path,
    x_col: str = "period",
    y_hist: str = "value",
    y_fore: str = "predicted",
) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    plt.figure(figsize=(10, 6))
    plt.plot(historical[x_col], historical[y_hist], marker="o", label="Historical")
    plt.plot(forecast[x_col], forecast[y_fore], marker="x", linestyle="--", color="red", label="Forecast")
    plt.title(title)
    plt.xlabel("Year")
    plt.ylabel(y_label)
    plt.grid(True)
    plt.legend()
    plt.tight_layout()
    plt.savefig(out_path)
    plt.close()


def plot_state_fuel_emissions(
    co2_hist: pd.DataFrame,
    co2_fore: pd.DataFrame,
    state: str,
    fuel: str,
    out_path: Path,
) -> None:
    h = co2_hist[(co2_hist["state-name"] == state) & (co2_hist["fuel-name"] == fuel)]
    f = co2_fore[(co2_fore["state-name"] == state) & (co2_fore["fuel-name"] == fuel)]
    if h.empty or f.empty:
        return
    plot_forecast_series(
        historical=h,
        forecast=f.rename(columns={"predicted_value": "predicted"}),
        title=f"{state} - {fuel} CO2 Emissions Forecast",
        y_label="CO2 Emissions (million metric tons)",
        out_path=out_path,
        y_hist="value",
        y_fore="predicted",
    )


def plot_state_fuel_energy(
    cons_hist: pd.DataFrame,
    cons_fore: pd.DataFrame,
    state_desc: str,
    fuel_id: str,
    out_path: Path,
) -> None:
    h = cons_hist[(cons_hist["stateDescription"] == state_desc) & (cons_hist["fueltypeid"] == fuel_id)]
    f = cons_fore[(cons_fore["stateDescription"] == state_desc) & (cons_fore["fueltypeid"] == fuel_id)]
    if h.empty or f.empty:
        return
    plot_forecast_series(
        historical=h,
        forecast=f.rename(columns={"predicted_energy_production_KWh": "predicted"}),
        title=f"{state_desc} - {fuel_id} Energy Production Forecast",
        y_label="Energy production (kWh)",
        out_path=out_path,
        y_hist="energy_production_KWh",
        y_fore="predicted",
    )

