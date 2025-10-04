import os
import json
import datetime as dt
from pathlib import Path
from typing import Dict, Any, Optional

import requests
from dotenv import load_dotenv


EIA_CO2_URL = "https://api.eia.gov/v2/co2-emissions/co2-emissions-aggregates/data/"
EIA_CONSUMPTION_URL = "https://api.eia.gov/v2/electricity/electric-power-operational-data/data/"


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def load_keys() -> Dict[str, str]:
    load_dotenv(dotenv_path=Path(__file__).resolve().parents[1] / ".env")
    return {
        "EIA": os.getenv("OPENEI_API_KEY_MIX", ""),
    }


def fetch_eia_co2_aggregates(api_key: str, start_year: int = 2000, end_year: Optional[int] = None) -> Dict[str, Any]:
    if end_year is None:
        end_year = dt.datetime.now().year
    params = {
        "frequency": "annual",
        "data[0]": "value",
        "facets[sectorId][]": "EC",
        "start": str(start_year),
        "end": str(end_year),
        "sort[0][column]": "period",
        "sort[0][direction]": "asc",
        "offset": 0,
        "length": 5000,
        "api_key": api_key,
    }
    r = requests.get(EIA_CO2_URL, params=params, timeout=60)
    r.raise_for_status()
    return r.json()


def fetch_eia_annual_consumption(api_key: str, start_year: int = 2010, end_year: Optional[int] = None) -> Dict[str, Any]:
    if end_year is None:
        end_year = dt.datetime.now().year
    params = {
        "frequency": "annual",
        "data[0]": "consumption-for-eg-btu",
        "facets[fueltypeid][]": ["COL", "NG", "NUC", "PET", "SUN", "WND"],
        "facets[location][]": [
            "AK", "AL", "AR", "AZ", "CA", "CO", "CT", "DE", "FL", "GA",
            "HI", "IA", "ID", "IL", "IN", "KS", "KY", "LA", "MA", "MD",
            "ME", "MI", "MN", "MO", "MS", "MT", "NC", "ND", "NE", "NH",
            "NJ", "NM", "NV", "NY", "OH", "OK", "OR", "PA", "RI", "SC",
            "SD", "TN", "TX", "UT", "VA", "VT", "WA", "WI", "WV", "WY"
        ],
        "facets[sectorid][]": ["98"],
        "start": str(start_year),
        "end": str(end_year),
        "sort[0][column]": "period",
        "sort[0][direction]": "asc",
        "offset": 0,
        "length": 5000,
        "api_key": api_key,
    }
    r = requests.get(EIA_CONSUMPTION_URL, params=params, timeout=60)
    r.raise_for_status()
    return r.json()


def save_json(obj: Dict[str, Any], path: Path) -> None:
    ensure_dir(path.parent)
    with path.open("w") as f:
        json.dump(obj, f, indent=2)


def main(out_root: str = "runs") -> None:
    keys = load_keys()
    today = dt.datetime.now().strftime("%Y-%m-%d")
    run_dir = Path(__file__).resolve().parents[1] / out_root / f"retrain-{today}"
    raw_dir = run_dir / "data" / "raw"
    ensure_dir(raw_dir)

    co2 = fetch_eia_co2_aggregates(keys["EIA"]) 
    save_json(co2, raw_dir / "co2_emissions_aggregates.json")

    cons = fetch_eia_annual_consumption(keys["EIA"]) 
    save_json(cons, raw_dir / "annual_consumption.json")

    # Also mirror to repo json_data for continuity
    save_json({"data": cons.get("response", {}).get("data", [])},
              Path(__file__).resolve().parents[1] / "json_data" / "annual_MIX.json")
    save_json(co2, Path(__file__).resolve().parents[1] / "json_data" / "co2_data.json")


if __name__ == "__main__":
    main()
