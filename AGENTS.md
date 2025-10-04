# Repository Guidelines

## Project Structure & Module Organization
- The repository pairs a React frontend (`frontend-energyhack-2025/`) with a Flask + data pipeline backend. Frontend source lives under `src/app` (routing/layout) and `src/lib` (shared utilities); assets stay in `public/`.
- Analytical tasks sit in `pipeline/` (`data_fetch.py`, `training.py`, `visualize.py`, `run_pipeline.py`). Generated artefacts land in `runs/retrain-YYYY-MM-DD/` and the current CSVs and plots are mirrored into `predicted_data/` for the server.
- Python entrypoints such as `server.py`, `predict_emissions.py`, and helper scripts share the repo root; supporting datasets (EIA extracts, shapefiles) live in `json_data/`, `predicted_data/`, and `RTO_Regions.shp`.

## Build, Test, and Development Commands
- Bootstrap the frontend once with `cd frontend-energyhack-2025 && npm install`; run `npm run dev` for local Next.js dev, `npm run build` for production bundles, and `npm run lint` before committing.
- Backend dependencies are managed with Pipenv: `pipenv install` (first run), `pipenv run flask --app server run --reload` to serve APIs, and `pipenv run python -m pipeline.run_pipeline` to refresh predictions (requires valid API keys).
- Use `pipenv run python predict_emissions.py` or `predict_annual_production.py` for ad-hoc analyses; results write into `predicted_data/` or `runs/`.

## Coding Style & Naming Conventions
- Follow Next.js defaults: TypeScript modules use PascalCase file names for components under `src/app/components`, camelCase hooks/utilities under `src/lib`, and Tailwind classes in JSX. Maintain consistent 2-space indentation and let `npm run lint`/ESLint + `tsconfig.json` enforce rules.
- Python modules target PEP8 with snake_case functions, descriptive docstrings, and type hints (see `pipeline/run_pipeline.py`). Persist derived files as `co2_per_kwh_<YEAR>.csv` and keep notebooks/experiments out of version control.

## Testing Guidelines
- There are no formal unit tests yet. Before opening a PR, run `npm run lint`, exercise key dashboard flows against the Flask server, and re-run the pipeline when dataset schemas change. Capture anomalies in `runs/.../REPORT.md` and validate CSV headers before publishing.

## Commit & Pull Request Guidelines
- Mirror the existing history: short, imperative subject lines (e.g., “Add hourly emissions chart”). Keep commits scoped to one concern and include generated artefacts only when they are required by the change.
- Pull requests should describe the motivation, list manual/automated checks (lint, pipeline run, screenshots of UI deltas), and link any tracking issues. Note configuration changes (env vars, CSV refresh) so deployers know what to update.

## Environment & Secrets
- Populate `.env` with `OPENEI_API_KEY_MIX`, `OPENEI_API_KEY_RATES`, and `GOOG_API`; never commit secrets. Frontend reads the API base from `NEXT_PUBLIC_API_BASE`. When rotating keys, refresh the Pipenv shell and document the change in the PR summary.
