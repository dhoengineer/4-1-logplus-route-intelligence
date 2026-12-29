# 4-1 LOGPLUS Route Intelligence

**A route-planning portfolio demo backed by the Phase 14G/14H OR-Tools multi-shift VRPTW engine.**

> **Simulation Data · Bekasi Pilot.** The bundled dataset, locations, OD matrices, vehicle costs, availability, and delivery windows are synthetic simulation inputs. This application is an advisory portfolio demo, not a live dispatch system.

## What it does

- Runs the existing `src/phase14g_optimizer.py` engine through its `run_phase14g()` Python interface. It does not use a mock optimizer or hard-coded KPI results.
- Selects the six Bekasi Pilot sessions (`SHD-BKS-001` through `SHD-BKS-006`) from `phase14g_inputs`.
- Edits stop load, service duration, location, time window, and stop membership in a browser-side working copy.
- Enables/disables candidate vehicles using the Phase 14H.3 zero-capacity proxy while preserving the four-candidate/two-shift input structure expected by the engine.
- Applies travel-time multipliers to both estimated OD matrices, capacity factors to the selected session's availability rows, and deadline tightening to `time_window` rows. `date_only` windows remain full-day.
- Uploads a stop CSV, displays an interactive Leaflet map, vehicle capacity utilization and stop schedule, and exports the actual solver route plan as CSV.
- Runs FastAPI and the static HTML/CSS/Vanilla JS frontend on one Python server. No Node.js, npm, React, Vite, or Streamlit is used by the new dashboard.

## Architecture

```text
Browser
  ├── app/static/index.html
  ├── app/static/css/app.css
  └── app/static/js/app.js
          │ HTTP JSON / CSV
          ▼
FastAPI — app/web_api.py
          │
          ▼
Optimizer adapter — app/services/optimizer_adapter.py
  ├── copies phase14g_inputs into an isolated temporary workspace
  ├── applies editor changes and Phase 14H stress transforms
  └── calls run_phase14g(...)
          │
          ▼
Existing OR-Tools engine — src/phase14g_optimizer.py
```

The original Phase 14G/14H source modules and `phase14g_inputs` are read-only from the dashboard's perspective. Each optimization request receives a temporary input copy. Result artifacts are written under `reports/dashboard_runs/<run_id>/` and the output directory is Git-ignored.

## Run locally (Windows PowerShell)

Run these commands from the repository root. The project `.venv` can be reused:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dashboard.txt
python -m uvicorn app.web_api:app --host 127.0.0.1 --port 8000 --reload
```

Open `http://127.0.0.1:8000`.

API documentation is available at `http://127.0.0.1:8000/docs`; health is at `/api/health`.

To add the generated-run ignore rule without replacing the existing `.gitignore`:

```powershell
.\scripts\apply_dashboard_gitignore.ps1
```

## API

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health` | Backend, dataset and OR-Tools availability |
| `GET` | `/api/sessions` | Six Bekasi Pilot sessions |
| `GET` | `/api/sessions/{session_id}` | Session stops, fleet and locations |
| `GET` | `/api/sessions/{session_id}/stops/template.csv` | Download editable stop CSV template |
| `POST` | `/api/sessions/{session_id}/stops/upload` | Validate and parse a stop CSV |
| `POST` | `/api/optimize` | Transform isolated inputs and invoke OR-Tools |
| `GET` | `/api/runs/{run_id}` | Retrieve a stored run result |
| `GET` | `/api/runs/{run_id}/route.csv` | Export the run's route plan |

`POST /api/optimize` accepts a session ID, the full edited stop list, enabled vehicle IDs, a travel-time multiplier, capacity percentage, deadline reduction in minutes, solver time limit, fixed-cost scenario, and waiting-cost parameter. Invalid time windows return a structured HTTP 422 response; a solver search with no solution is reported separately from a Python/server error.

## Stop CSV format

Use **CSV template** in the editor for the exact current-session rows. Required columns:

```text
stop_id,location_id,weight_kg,volume_m3,service_duration_min,deadline_type,service_date,earliest_service_start_datetime,latest_service_finish_datetime
```

- `location_id` must already exist in the bundled `locations.csv`; the dashboard does not invent new coordinates or OD pairs.
- `deadline_type` is `time_window` or `date_only`.
- `time_window` requires both datetime boundaries. The backend derives latest service start by subtracting service duration from latest service finish, matching the Phase 14G input contract.
- `date_only` uses `service_date` and is normalized to the full calendar day (`00:00:00` through `23:59:59`).
- CSV upload replaces the current browser editor list; it does not write into the source dataset until an optimization request builds an isolated temporary copy.

## Modeling and display notes

- The Phase 14G solver models each vehicle-shift row as a separate OR-Tools resource, enforces weight and volume hard capacities, service-start windows, and return to the configured depot.
- Vehicle disabling follows the tested Phase 14H.3 proxy: the selected session's disabled vehicle rows retain their IDs but receive zero weight/volume capacity. This is a simulation constraint, not a literal fleet-status field.
- Deadline tightening applies to `time_window` rows and shifts both `latest_service_finish_datetime` and `latest_arrival_before_service_datetime`. A resulting infeasible window is reported with the responsible stop ID. `date_only` rows are left unchanged.
- The optimizer's OD matrix contains distance/time values, not road geometry. Leaflet polylines therefore connect depot and ordered stops as **schematic route connectors**, not turn-by-turn roads or navigation paths.
- Slack is computed against each stop's latest service-finish deadline using Asia/Jakarta timezone interpretation.
- The dashboard currently permits one optimizer run at a time per server process to protect a small free-tier instance. Run outputs are local artifacts; this is a demo, not a multi-user production service.

## Tests

```powershell
python -m pytest -q tests/test_dashboard_adapter.py tests/test_web_api.py
```

The 11 automated tests cover data loading, stop-edit isolation, addition of a stop at a known location, capacity/availability/time transforms, date-only preservation, deadline slack formatting, the Phase 14G validator warning contract, CSV upload validation, and API static/session endpoints. A live end-to-end solver test must be run in an environment where `ortools` is installed; this build environment did not have OR-Tools available, so the live optimization call remains to be verified in the project `.venv`.

## Deployment

### Render (free web service)

The included `render.yaml` configures a Docker web service with `/api/health` as its health check. Connect the repository to Render and create the Blueprint/Web Service from the repository root.

Render currently offers free web services, but they spin down after 15 minutes without inbound traffic and can take roughly a minute to wake. The free filesystem is ephemeral: generated run artifacts do not persist across restart, spin-down or redeploy. Free instances have a monthly shared instance-hour allowance. These limits are suitable for a portfolio demo, not production. See [Render free-instance documentation](https://render.com/docs/free) and [Docker deployment guide](https://render.com/docs/docker).

### Hugging Face Spaces

The Docker metadata at the top of this README and the root `Dockerfile` are compatible with a Docker Space on port 8000. **A Docker Space is not a free option for a standard free personal account under current Hugging Face rules:** Docker/Gradio Spaces run on compute and require a PRO subscription for personal accounts (or Team/Enterprise for organizations), even when selecting CPU Basic. Static HTML Spaces are free but cannot run this FastAPI/OR-Tools backend. See [Hugging Face Spaces overview](https://huggingface.co/docs/hub/spaces-overview) and [Docker Spaces setup](https://huggingface.co/docs/hub/spaces-sdks-docker).

### Hugging Face Spaces (Docker)

The application can run as a Docker Space on port 8000. Current Hugging Face rules require a PRO subscription for Docker/Gradio compute on personal accounts; Team or Enterprise is required for organizations. Static Spaces are free, but cannot host this FastAPI + OR-Tools backend. See [Hugging Face Spaces overview](https://huggingface.co/docs/hub/spaces-overview).

When creating a separate Docker Space repository, put this metadata block at the top of that Space repository's `README.md`:

```yaml
---
title: 4-1 LOGPLUS Route Intelligence
colorFrom: slate
colorTo: gray
sdk: docker
app_port: 8000
---
```

Then copy the project files (including the root `Dockerfile`) into the Space repository. Keep this project's GitHub README free of platform-specific frontmatter.

## Known boundaries

- The dataset and every result are marked `SIMULATION ONLY`.
- OD distances and durations are estimated synthetic values; they are not verified road routes or live traffic.
- Cost parameters, shift availability and fleet assumptions are simulation inputs.
- No customer or company operational data is bundled.
- The solver is advisory. It does not dispatch vehicles or send instructions to drivers.
- The validator currently emits a known warning where text still includes `BLOCKED` although `optimizer_ready=true` and unresolved rows are zero. The dashboard does not silently rewrite that source validator report.

## License and attribution

The application code can be published as part of the project repository under the license selected by the project owner. Basemap tiles use CARTO Positron with attribution to OpenStreetMap contributors and CARTO; Leaflet is loaded from its public CDN. Keep the visible map attribution in place.
