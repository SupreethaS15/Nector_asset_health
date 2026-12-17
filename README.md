# Nector AssetPulse AI — Predictive Asset Health & Maintenance Platform

End-to-end predictive maintenance application for commercial building HVAC & plant equipment (**Chillers, Pumps, AHUs, Generators, and Elevators**). It ingests live or batch sensor readings, validates physical bounds, scores equipment health (`0–100`) and 7-day failure probability with trained per-asset-type ML models, explains each prediction via SHAP + baseline deviations, generates actionable maintenance advice via **Groq LLM** (with an automatic deterministic fallback), groups repeated alerts, and tracks work orders from assignment through closure back into asset maintenance history.

---

## Tech Stack & Design Rationale

| Layer | Choice | Why Chosen |
| :--- | :--- | :--- |
| **Backend API** | **FastAPI** + Pydantic + Uvicorn | High-throughput REST + native WebSockets (`/ws/live`), strict request validation, automatic Swagger/OpenAPI docs (`/docs`), and direct in-process Python ML scoring. |
| **ML & Explainability** | **scikit-learn** (`RandomForest` / `HistGradientBoosting`) + **SHAP** (`TreeExplainer`) | Per-asset-type pipelines handle distinct sensor schemas cleanly (`chiller`, `pump`, `ahu`), with fast tree inference and transparent feature-level explanations. |
| **Database** | **PostgreSQL 16** (Docker) / **SQLite** (local dev & `pytest`) via SQLAlchemy 2.0 | Strict relational integrity for assets, alerts, work orders, and history, plus flexible `JSONB`/`JSON` storage for type-specific sensor payloads. |
| **LLM Advice** | **Groq API** (`llama-3.1-8b-instant`) + deterministic playbook fallback | Fast free-tier LLM recommendations grounded in ML fault diagnosis & maintenance history, with zero-key offline fallback. |
| **Frontend** | **React 18 + TypeScript + Vite + Tailwind CSS + Recharts** | Responsive, strongly typed dashboard with live WebSocket telemetry updates, interactive charts, and critical alert popups. |
| **Containerization** | **Docker Compose** (`db`, `backend`, `frontend` Nginx) | Clean-machine startup in under 5 minutes with a single command. |

---

## Architecture Diagram

```mermaid
flowchart LR
    SIM["Simulator Script / API / CSV Upload"] -->|POST /api/readings| API["FastAPI Backend"]
    UI["React + TypeScript Dashboard"] <-->|REST + JWT| API
    UI <-->|WebSocket /ws/live| API
    API --> VAL["Edge-Case Validator\n(Bounds, Missing Impute, Cold Start)"]
    VAL -->|Valid / Imputed| ML["ML Inference + SHAP\n(chiller / pump / ahu bundles)"]
    VAL -->|Invalid Negative/OOB| DB[("PostgreSQL / SQLite")]
    ML --> LLM["Groq LLM / Fallback Playbooks"]
    ML --> AL["Grouped Alerts & Auto Work Orders"]
    LLM --> DB
    AL --> DB
```

---

## Database Schema (ER Diagram)

See [backend/schema.sql](backend/schema.sql) and [backend/app/models/entities.py](backend/app/models/entities.py).

```mermaid
erDiagram
    users ||--o{ work_orders : assigned_to
    assets ||--o{ sensor_readings : emits
    assets ||--o{ predictions : receives
    assets ||--o{ alerts : triggers
    assets ||--o{ work_orders : requires
    assets ||--o{ maintenance_history : logs
    sensor_readings ||--o| predictions : scored_as
    alerts ||--o{ work_orders : creates
    work_orders ||--o| maintenance_history : closes_into
```

---

## Quick Start (< 5 Minutes)

### Option 1: Docker Compose (Recommended)
1. Copy the example environment file (optional — works out of the box without paid keys):
   ```bash
   cp .env.example .env
   ```
2. Build and start PostgreSQL, FastAPI backend, and Nginx frontend:
   ```bash
   docker compose up --build
   ```
3. Open in browser:
   - **Frontend UI:** `http://localhost:5173`
   - **Swagger API Docs:** `http://localhost:8000/docs`
4. *(Optional)* Run external sensor simulator against Docker:
   ```bash
   python -m simulator.simulate --url http://localhost:8000 --mode synthetic --interval 2
   ```

### Option 2: Local Development (Python 3.12 + Node 20)
1. Install Python dependencies and train models (pre-trained bundles are already in `ml/artifacts/`):
   ```bash
   pip install -r backend/requirements.txt
   python -m ml.train
   ```
2. Start the FastAPI backend (auto-creates SQLite DB `nectar.db` and seeds demo users, 9 assets, history, and telemetry):
   ```bash
   uvicorn backend.app.main:app --reload --port 8000
   ```
3. In a second terminal, install & start the React frontend:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
4. Open `http://localhost:5173` (Vite proxies `/api` and `/ws` to `:8000`).

---

## Demo Login Accounts

| Role | Email | Password | Capabilities |
| :--- | :--- | :--- | :--- |
| **Admin** | `admin@nectar.io` | `Admin@123` | Full access, user directory, asset register, live simulation, ML model retraining |
| **Maintenance Manager** | `manager@nectar.io` | `Manager@123` | Live simulation, CSV/API ingestion, alert resolution, work order creation & assignment |
| **Technician** | `tech1@nectar.io` | `Tech@123` | View assigned work orders, start work, log `work_done`, and close work orders |
| **Technician 2** | `tech2@nectar.io` | `Tech@123` | Second technician account for assignment demos |

---

## Environment Variables (`.env.example`)

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `DATABASE_URL` | `sqlite:///./nectar.db` | Database connection URI (overridden with PostgreSQL in `docker-compose.yml`) |
| `JWT_SECRET` | `change-this-...` | Signing key for JWT bearer tokens |
| `JWT_EXPIRE_MINUTES` | `720` | Token lifetime in minutes |
| `GROQ_API_KEY` | *(blank)* | Optional free-tier Groq API key; runs deterministic fallback when blank |
| `GROQ_MODEL` | `llama-3.1-8b-instant` | Groq chat completion model |
| `LLM_BASE_URL` | `https://api.groq.com/openai/v1` | OpenAI-compatible Groq endpoint |
| `STALE_READING_HOURS` | `2` | Hours without valid readings before an asset is marked `delayed` |
| `CRITICAL_CONFIRMATION_COUNT` | `3` | Consecutive readings `< 40` required before concluding `Critical` |
| `CORS_ORIGINS` | `http://localhost:5173,...` | Allowed frontend origins |

---

## ML Pipeline & Accuracy (`ml/train.py`, `ml/explore.ipynb`)

- **Split Strategy:** Unseen **asset-holdout split** (`CH-01/02 -> train, CH-03 -> test`; `PU-01/02 -> train, PU-03 -> test`; `AH-01/02 -> train, AH-03 -> test`) after excluding `data_issue != 'none'`. This prevents temporal leakage and validates generalization across unseen asset makes/models.
- **Holdout Metrics (`ml/artifacts/metrics.json`):**

| Asset Type (Holdout) | 7-Day Failure ROC-AUC | Fault Diagnosis Accuracy | Health Score MAE | RUL MAE |
| :--- | :---: | :---: | :---: | :---: |
| **Chiller** (`CH-03`) | `0.9986` (`HistGB`) | `95.92%` (`HistGB`) | `3.05` (`RF`) | `29.61 hrs` (`RF`) |
| **Pump** (`PU-03`) | `0.9994` (`RF`) | `97.03%` (`HistGB`) | `2.76` (`HistGB`) | `25.59 hrs` (`HistGB`) |
| **AHU** (`AH-03`) | `0.9993` (`RF`) | `96.46%` (`HistGB`) | `2.85` (`HistGB`) | `28.02 hrs` (`HistGB`) |

---

## Server-Side Edge Cases Handled
1. **Obviously wrong / negative sensor values** (e.g., negative chiller supply temp `-12.5°C` or negative flow/power): Quarantined as `data_issue="invalid"` with detailed `validation_notes`; excluded from predictions and alerts.
2. **Missing & delayed readings**: Partial payloads are marked `data_issue="missing"` and imputed from the asset's last 24 valid readings (or healthy baseline median). Assets silent beyond `STALE_READING_HOURS` report `telemetry_status="delayed"`.
3. **New asset with no history (cold start)**: Newly registered assets start with `health_band="No Data"` and impute any missing fields on their first reading from asset-type healthy medians (`generator` and `elevator` use a rule-based fallback scorer).
4. **Grouped alerts (no duplicates)**: Repeated threshold breaches on the same `(asset_id, issue_key)` increment `occurrence_count` and update `last_seen_at` on the existing open/acknowledged alert instead of spawning duplicate alerts or work orders.

---

## API Endpoints Overview
Interactive documentation is available at `/docs` when running the backend.
- **Auth:** `POST /api/auth/signup`, `POST /api/auth/login`, `GET /api/auth/me`, `GET/POST /api/auth/users` (Admin), `GET /api/auth/technicians`
- **Assets:** `GET/POST /api/assets`, `GET/PATCH /api/assets/{asset_id}`
- **Ingestion:** `POST /api/readings`, `POST /api/readings/batch`, `POST /api/readings/upload` (CSV)
- **Alerts & Work Orders:** `GET /api/alerts`, `PATCH /api/alerts/{id}/acknowledge|resolve`, `GET/POST /api/work-orders`, `PATCH /api/work-orders/{id}/assign|status`
- **Dashboard, Simulator & ML:** `GET /api/dashboard/summary`, `POST /api/simulator/tick`, `POST /api/ml/retrain` (Admin), `WS /ws/live`

---

## Running Tests
Run the full automated test suite with one command:
```bash
pytest -v
```

---

## Assumptions & Known Limitations
- **Public Sign-Up Role:** Self-registration via `/api/auth/signup` assigns the `technician` role to prevent privilege escalation; `Admin` and `Maintenance Manager` accounts are seeded or created by an Admin.
- **Asset Types Without Training CSVs:** The provided dataset covers `chiller`, `pump`, and `ahu`. Newly registered `generator` or `elevator` assets use a server-side physics-bounds & vibration/temperature rule scorer until historical training data is added.
- **Retraining Feedback:** `POST /api/ml/retrain` logs closed predictive work orders and retrains from the dataset CSVs; incorporating live closed work orders as newly labeled time-series episodes is noted as a future enhancement.
