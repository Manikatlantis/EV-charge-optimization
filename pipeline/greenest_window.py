"""Greenest charging window calculator.

This module fetches hourly generation mix data from the EIA API, combines it
with the repository's per-state, per-fuel CO₂ intensity tables, and identifies
the lowest-emissions charging window for a given EV.

Example:
    pipenv run python -m pipeline.greenest_window --lat 33.74 --lon -84.38 \
        --car TeslaModel3 --year 2025
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import matplotlib

matplotlib.use("Agg")  # Enables headless plotting
import matplotlib.pyplot as plt
import pandas as pd
import requests
from dotenv import load_dotenv

MMT_TO_KG = 1_000_000 * 1_000
DEFAULT_WINDOW_HOURS = 10
FUEL_CODES = [
    "COL",
    "NG",
    "PET",
    "OIL",
    "NUC",
    "WND",
    "SUN",
    "WAT",
    "OTH",
]
FUEL_CODE_TO_NAME = {
    "COL": "Coal",
    "NG": "Natural Gas",
    "PET": "Petroleum",
    "OIL": "Petroleum",
    "NUC": "Nuclear",
}
LOW_INTENSITY_FUELS = {"WND", "SUN", "WAT", "OTH"}
CAR_BATTERY_KWH = {
    "TeslaModelY": 75,
    "TeslaModel3": 60,
    "HyundaiIoniq5": 77,
    "HondaPrologue": 80,
    "FordF-150Lightning": 98,
}
STATE_ABBR = {
    "Alabama": "AL",
    "Alaska": "AK",
    "Arizona": "AZ",
    "Arkansas": "AR",
    "California": "CA",
    "Colorado": "CO",
    "Connecticut": "CT",
    "Delaware": "DE",
    "District of Columbia": "DC",
    "Florida": "FL",
    "Georgia": "GA",
    "Hawaii": "HI",
    "Idaho": "ID",
    "Illinois": "IL",
    "Indiana": "IN",
    "Iowa": "IA",
    "Kansas": "KS",
    "Kentucky": "KY",
    "Louisiana": "LA",
    "Maine": "ME",
    "Maryland": "MD",
    "Massachusetts": "MA",
    "Michigan": "MI",
    "Minnesota": "MN",
    "Mississippi": "MS",
    "Missouri": "MO",
    "Montana": "MT",
    "Nebraska": "NE",
    "Nevada": "NV",
    "New Hampshire": "NH",
    "New Jersey": "NJ",
    "New Mexico": "NM",
    "New York": "NY",
    "North Carolina": "NC",
    "North Dakota": "ND",
    "Ohio": "OH",
    "Oklahoma": "OK",
    "Oregon": "OR",
    "Pennsylvania": "PA",
    "Rhode Island": "RI",
    "South Carolina": "SC",
    "South Dakota": "SD",
    "Tennessee": "TN",
    "Texas": "TX",
    "Utah": "UT",
    "Vermont": "VT",
    "Virginia": "VA",
    "Washington": "WA",
    "West Virginia": "WV",
    "Wisconsin": "WI",
    "Wyoming": "WY",
}
STATE_TO_RESPONDENT = {
    "AL": "SOCO",
    "GA": "SOCO",
    "MS": "SOCO",
    "FL": "FPC",
    "SC": "SCEG",
    "NC": "DUK",
    "TN": "TVA",
    "VA": "PJM",
    "MD": "PJM",
    "DE": "PJM",
    "NJ": "PJM",
    "PA": "PJM",
    "OH": "PJM",
    "WV": "PJM",
    "IL": "MISO",
    "IN": "MISO",
    "MI": "MISO",
    "WI": "MISO",
    "MN": "MISO",
    "IA": "MISO",
    "MO": "MISO",
    "ND": "MISO",
    "SD": "MISO",
    "TX": "ERCO",
    "CA": "CISO",
    "NY": "NYIS",
    "CT": "ISNE",
    "MA": "ISNE",
    "VT": "ISNE",
    "NH": "ISNE",
    "ME": "ISNE",
    "RI": "ISNE",
    "CO": "PSCO",
    "NM": "PNM",
    "AZ": "AZPS",
    "NV": "NEVP",
    "UT": "PACW",
    "KS": "SPP",
    "NE": "SPP",
    "OK": "SPP",
    "AR": "SPP",
    "WY": "WACM",
    "MT": "BPAT",
    "OR": "BPAT",
    "WA": "BPAT",
    "ID": "BPAT",
}
DEFAULT_RESPONDENT = "US48"


@dataclass
class ChargingWindow:
    start: pd.Timestamp
    end: pd.Timestamp
    total_emissions_kg: float
    details: pd.DataFrame


class GreenestWindowError(RuntimeError):
    """Domain specific error raised when the analysis cannot proceed."""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Find the greenest EV charging window.")
    parser.add_argument("--lat", type=float, required=True, help="Latitude for the charging location.")
    parser.add_argument("--lon", type=float, required=True, help="Longitude for the charging location.")
    parser.add_argument("--car", type=str, default="TeslaModel3", choices=sorted(CAR_BATTERY_KWH.keys()))
    parser.add_argument("--year", type=int, default=2025, help="Forecast year to use for CO₂ intensity tables.")
    parser.add_argument("--window-hours", type=int, default=DEFAULT_WINDOW_HOURS, help="Charging window size in hours.")
    parser.add_argument("--state", type=str, help="Override the resolved state name (e.g. 'Georgia').")
    parser.add_argument("--respondent", type=str, help="Override the EIA respondent code (e.g. 'SOCO').")
    parser.add_argument("--output-dir", type=Path, help="Optional custom output directory.")
    parser.add_argument("--start-offset-days", type=int, default=6, help="Days to step back from now for API end date.")
    parser.add_argument("--duration-hours", type=int, default=36, help="Number of hours to fetch for analysis.")
    parser.add_argument("--days", type=int, help="Shortcut for setting duration to N days of hourly data.")
    parser.add_argument(
        "--mix-file",
        type=Path,
        help="Use a pre-downloaded hourly mix CSV (columns: period,fueltype,value). Skips the API call.",
    )
    return parser.parse_args()


def load_intensity_table(year: int, root: Path) -> pd.DataFrame:
    path = root / "predicted_data" / f"co2_per_kwh_{year}.csv"
    if not path.exists():
        raise GreenestWindowError(f"Intensity table not found at {path}. Run the pipeline for year {year}.")
    df = pd.read_csv(path)
    df["co2_per_kwh"] = pd.to_numeric(df["co2_per_kwh"], errors="coerce")
    return df.dropna(subset=["co2_per_kwh"])


def build_intensity_lookup(df: pd.DataFrame) -> Dict[Tuple[str, str], float]:
    return {
        (row["state-name"], row["fuel-name"]): row["co2_per_kwh"]
        for row in df.to_dict("records")
    }


def resolve_state(lat: float, lon: float, override: Optional[str], api_key: Optional[str]) -> str:
    if override:
        name = override.strip()
        if name not in STATE_ABBR:
            raise GreenestWindowError(f"Unknown state override '{override}'.")
        return name

    if not api_key:
        raise GreenestWindowError("GOOG_API key not found and no state override provided.")

    url = "https://maps.googleapis.com/maps/api/geocode/json"
    params = {"latlng": f"{lat},{lon}", "key": api_key}
    response = requests.get(url, params=params, timeout=30)
    response.raise_for_status()
    payload = response.json()
    if payload.get("status") != "OK":
        raise GreenestWindowError(f"Geocoding failed: {payload.get('status')}")
    components: List[dict] = payload["results"][0]["address_components"]
    for component in components:
        if "administrative_area_level_1" in component.get("types", []):
            state_name = component.get("long_name")
            if state_name in STATE_ABBR:
                return state_name
            break
    raise GreenestWindowError("Unable to resolve state from coordinates.")


def select_respondent(state_name: str, override: Optional[str]) -> str:
    if override:
        return override.strip().upper()
    abbr = STATE_ABBR.get(state_name)
    if not abbr:
        return DEFAULT_RESPONDENT
    return STATE_TO_RESPONDENT.get(abbr, DEFAULT_RESPONDENT)


def compute_query_window(offset_days: int, duration_hours: int) -> Tuple[str, str]:
    end = dt.datetime.utcnow() - dt.timedelta(days=offset_days)
    start = end - dt.timedelta(hours=duration_hours)
    return start.strftime("%Y-%m-%dT%H"), end.strftime("%Y-%m-%dT%H")


def fetch_hourly_mix(
    respondent: str,
    api_key: str,
    start: str,
    end: str,
    fuel_codes: Iterable[str],
) -> pd.DataFrame:
    url = "https://api.eia.gov/v2/electricity/rto/fuel-type-data/data/"
    params = {
        "frequency": "hourly",
        "data[0]": "value",
        "facets[respondent][]": respondent,
        "start": start,
        "end": end,
        "sort[0][column]": "period",
        "sort[0][direction]": "asc",
        "length": 5000,
        "api_key": api_key,
    }
    for idx, code in enumerate(fuel_codes):
        params[f"facets[fueltype][{idx}]"] = code

    rows: List[dict] = []
    offset = 0
    while True:
        params["offset"] = offset
        response = requests.get(url, params=params, timeout=30)
        response.raise_for_status()
        payload = response.json()
        data = payload.get("response", {}).get("data", [])
        rows.extend(data)
        if len(data) < params["length"]:
            break
        offset += params["length"]
    if not rows:
        raise GreenestWindowError("No hourly mix data returned from EIA.")
    df = pd.DataFrame(rows)
    df["period"] = pd.to_datetime(df["period"], errors="coerce")
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df = df.dropna(subset=["period", "value"])
    return df


def weighted_hourly_intensity(
    mix_df: pd.DataFrame,
    state_name: str,
    intensity_lookup: Dict[Tuple[str, str], float],
) -> pd.DataFrame:
    if mix_df.empty:
        raise GreenestWindowError("Hourly mix dataframe is empty.")

    grouped = mix_df.groupby(["period", "fueltype"], as_index=False)["value"].sum()
    grouped = grouped[grouped["value"] > 0]
    totals = grouped.groupby("period")["value"].sum().rename("total_mwh")
    grouped = grouped.merge(totals, on="period")
    grouped["share"] = grouped["value"] / grouped["total_mwh"]

    rows: List[dict] = []
    for period, slice_df in grouped.groupby("period"):
        intensity_sum = 0.0
        for _, row in slice_df.iterrows():
            code = row["fueltype"]
            share = row["share"]
            if code in LOW_INTENSITY_FUELS:
                continue
            fuel_name = FUEL_CODE_TO_NAME.get(code)
            if not fuel_name:
                continue
            intensity = intensity_lookup.get((state_name, fuel_name))
            if intensity is None:
                intensity = intensity_lookup.get((state_name, "All Fuels"))
            if intensity is None:
                continue
            intensity_sum += share * intensity
        rows.append({
            "period": period,
            "co2_intensity_mmt_per_kwh": intensity_sum,
        })
    if not rows:
        raise GreenestWindowError("Unable to compute intensity values; check state coverage.")
    df = pd.DataFrame(rows).sort_values("period").reset_index(drop=True)
    df["co2_intensity_kg_per_kwh"] = df["co2_intensity_mmt_per_kwh"] * MMT_TO_KG
    return df


def compute_charging_profile(
    intensity_df: pd.DataFrame,
    window_hours: int,
    battery_kwh: float,
) -> Tuple[pd.DataFrame, ChargingWindow]:
    if len(intensity_df) < window_hours:
        raise GreenestWindowError("Not enough hourly data to cover the requested window.")

    energy_per_hour = battery_kwh / window_hours
    result = intensity_df.copy()
    result["expected_kwh_per_hour"] = energy_per_hour
    result["hourly_emissions_kg"] = result["co2_intensity_kg_per_kwh"] * energy_per_hour
    result["rolling_emissions_kg"] = result["hourly_emissions_kg"].rolling(window_hours).sum()

    best_idx = result["rolling_emissions_kg"].idxmin()
    if pd.isna(result.loc[best_idx, "rolling_emissions_kg"]):
        raise GreenestWindowError("Rolling window computation returned NaN. Check data coverage.")
    start_idx = best_idx - window_hours + 1
    window_slice = result.iloc[start_idx: best_idx + 1].copy().reset_index(drop=True)
    window_slice = window_slice[[
        "period",
        "co2_intensity_kg_per_kwh",
        "hourly_emissions_kg",
    ]]
    window_slice.rename(
        columns={
            "co2_intensity_kg_per_kwh": "intensity_kg_per_kwh",
            "hourly_emissions_kg": "emissions_kg",
        },
        inplace=True,
    )
    charging_window = ChargingWindow(
        start=window_slice.iloc[0]["period"],
        end=window_slice.iloc[-1]["period"],
        total_emissions_kg=window_slice["emissions_kg"].sum(),
        details=window_slice,
    )
    return result, charging_window


def compute_daily_best_windows(
    intensity_df: pd.DataFrame,
    window_hours: int,
    battery_kwh: float,
) -> pd.DataFrame:
    normalized = intensity_df.copy().sort_values("period").reset_index(drop=True)
    normalized["date"] = normalized["period"].dt.floor("D")
    daily_rows: List[dict] = []

    for date, group in normalized.groupby("date"):
        if len(group) < window_hours:
            continue
        subset = group[["period", "co2_intensity_kg_per_kwh"]].reset_index(drop=True)
        _, window = compute_charging_profile(subset, window_hours, battery_kwh)
        daily_rows.append(
            {
                "date": date,
                "start": window.start,
                "end": window.end,
                "total_emissions_kg": window.total_emissions_kg,
                "avg_intensity_kg_per_kwh": window.details["intensity_kg_per_kwh"].mean(),
                "min_intensity_kg_per_kwh": window.details["intensity_kg_per_kwh"].min(),
                "max_intensity_kg_per_kwh": window.details["intensity_kg_per_kwh"].max(),
            }
        )
    return pd.DataFrame(daily_rows)


def create_output_dir(root: Path, custom: Optional[Path]) -> Path:
    if custom:
        custom.mkdir(parents=True, exist_ok=True)
        return custom
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    out_dir = root / "runs" / f"green-window-{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def plot_intensity_profile(df: pd.DataFrame, window: ChargingWindow, out_path: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(df["period"], df["co2_intensity_kg_per_kwh"], label="CO₂ intensity (kg/kWh)")
    end_highlight = window.end + dt.timedelta(hours=1)
    ax.axvspan(window.start, end_highlight, color="lightgreen", alpha=0.3, label="Recommended window")
    ax.set_xlabel("Hour")
    ax.set_ylabel("CO₂ intensity (kg/kWh)")
    ax.set_title("Hourly CO₂ intensity and greenest charging window")
    ax.legend()
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(out_path, dpi=200)
    plt.close(fig)


def plot_emission_profile(df: pd.DataFrame, window: ChargingWindow, out_path: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(df["period"], df["hourly_emissions_kg"], label="Hourly emissions (kg)")
    end_highlight = window.end + dt.timedelta(hours=1)
    ax.axvspan(window.start, end_highlight, color="lightgreen", alpha=0.3, label="Recommended window")
    ax.set_xlabel("Hour")
    ax.set_ylabel("CO₂ emitted (kg)")
    ax.set_title("Expected hourly charging emissions")
    ax.legend()
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(out_path, dpi=200)
    plt.close(fig)


def plot_daily_totals(daily_df: pd.DataFrame, out_path: Path) -> None:
    if daily_df.empty:
        return
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.bar(daily_df["date"], daily_df["total_emissions_kg"], color="#2a9d8f")
    ax.set_xlabel("Date")
    ax.set_ylabel("Total emissions (kg CO₂)")
    ax.set_title("Daily lowest-emission charging window totals")
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(out_path, dpi=200)
    plt.close(fig)


def write_report(
    out_dir: Path,
    state_name: str,
    respondent: str,
    car: str,
    battery_kwh: float,
    window_hours: int,
    window: ChargingWindow,
    daily_summary: pd.DataFrame,
) -> None:
    report_path = out_dir / "REPORT.md"
    hours = [ts.strftime("%Y-%m-%d %H:%M") for ts in window.details["period"]]
    daily_lines = "\n".join(
        f"- {row['date']:%Y-%m-%d}: {row['start']:%H:%M}-{row['end']:%H:%M} | "
        f"{row['total_emissions_kg']:.2f} kg"
        for _, row in daily_summary.iterrows()
    ) if not daily_summary.empty else "(insufficient data)"
    report_path.write_text(
        """
# Greenest Charging Window

## Inputs
- State: {state_name}
- Respondent: {respondent}
- Car: {car} ({battery_kwh:.1f} kWh)
- Window size: {window_hours} hours

## Recommendation
- Start: {window.start:%Y-%m-%d %H:%M}
- End: {window.end:%Y-%m-%d %H:%M}
- Total emissions: {window.total_emissions_kg:.2f} kg CO₂

## Daily windows
{daily_lines}

## Hourly breakdown
{table}
""".format(
            state_name=state_name,
            respondent=respondent,
            car=car,
            battery_kwh=battery_kwh,
            window_hours=window_hours,
            window=window,
            daily_lines=daily_lines,
            table="\n".join(
                f"- {ts}: {emission:.2f} kg @ {intensity:.3f} kg/kWh"
                for ts, emission, intensity in zip(
                    hours,
                    window.details["emissions_kg"],
                    window.details["intensity_kg_per_kwh"],
                )
            ),
        )
    )


def main() -> None:
    args = parse_args()
    root = Path(__file__).resolve().parents[1]
    load_dotenv(dotenv_path=root / ".env")

    if args.days:
        args.duration_hours = args.days * 24

    mix_api_key = os.getenv("OPENEI_API_KEY_MIX")
    goog_api_key = os.getenv("GOOG_API")
    if not mix_api_key and not args.mix_file:
        raise GreenestWindowError("Missing OPENEI_API_KEY_MIX in environment.")

    intensity_df = load_intensity_table(args.year, root)
    intensity_lookup = build_intensity_lookup(intensity_df)

    state_name = resolve_state(args.lat, args.lon, args.state, goog_api_key)
    respondent = select_respondent(state_name, args.respondent)

    if args.mix_file:
        mix_df = pd.read_csv(args.mix_file)
        mix_df["period"] = pd.to_datetime(mix_df["period"], errors="coerce")
        mix_df["value"] = pd.to_numeric(mix_df.get("value"), errors="coerce")
        if mix_df["period"].isna().any() or mix_df["value"].isna().all():
            raise GreenestWindowError("Provided mix file is missing valid period/value columns.")
    else:
        start, end = compute_query_window(args.start_offset_days, args.duration_hours)
        mix_df = fetch_hourly_mix(respondent, mix_api_key, start, end, FUEL_CODES)

    intensity_profile = weighted_hourly_intensity(mix_df, state_name, intensity_lookup)

    battery_kwh = CAR_BATTERY_KWH[args.car]
    profile_df, window = compute_charging_profile(intensity_profile, args.window_hours, battery_kwh)
    daily_summary = compute_daily_best_windows(intensity_profile, args.window_hours, battery_kwh)

    out_dir = create_output_dir(root, args.output_dir)
    profile_csv = out_dir / "hourly_profile.csv"
    profile_df.to_csv(profile_csv, index=False)

    best_window_csv = out_dir / "best_window.csv"
    window.details.to_csv(best_window_csv, index=False)
    daily_csv = out_dir / "daily_windows.csv"
    daily_summary.to_csv(daily_csv, index=False)

    plot_intensity_profile(profile_df, window, out_dir / "intensity.png")
    plot_emission_profile(profile_df, window, out_dir / "emissions.png")
    plot_daily_totals(daily_summary, out_dir / "daily_totals.png")

    write_report(
        out_dir,
        state_name=state_name,
        respondent=respondent,
        car=args.car,
        battery_kwh=battery_kwh,
        window_hours=args.window_hours,
        window=window,
        daily_summary=daily_summary,
    )

    print("Greenest charging window written to", out_dir)


if __name__ == "__main__":
    try:
        main()
    except GreenestWindowError as exc:
        raise SystemExit(f"Error: {exc}")
