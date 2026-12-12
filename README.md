# DRISHYA AI LABS — DRISHYA PLANT INTELLIGENCE

An intelligent industrial operations and predictive alarm-management platform designed to reduce operator alarm fatigue, detect ISA-18.2 alarm floods, identify chattering and bad-actor tags, map equipment relationships, and support evidence-backed incident investigations.

> **Simulation Notice:** By default (`DRISHYA_ENV=SIMULATION`), the platform operates on synthetic/replay demonstration data (`sagd-demo-01`). It is **not** connected to a live DCS/PLC/OPC UA network, and AI/ML outputs are strictly advisory.

---

## Architecture Overview

```mermaid
flowchart LR
  subgraph Ingestion["Ingestion & Adapters"]
    SIM["Simulation / Replay Adapter"]
    REST["REST / CSV Ingestion"]
    OT["OPC UA / MQTT Interfaces (Read-Only Stubs)"]
  end

  subgraph Backend["FastAPI Backend (backend/)"]
    VAL["Canonical Schema Validation & Quarantine"]
    ING["Idempotent Event Store & SSE Stream"]
    ANA["ISA-18.2 Flood, Bad-Actor & What-If Analytics"]
    ML["Point-in-Time ML & Markov v2 Service"]
    COP["Evidence-Backed AI Copilot (RAG)"]
  end

  subgraph Data["Data & Model Registry"]
    DB["PostgreSQL / SQLite (database/migrations)"]
    REG["Model Registry (models/registry)"]
  end

  subgraph Frontend["Next.js 15 + React Flow + Motion (frontend/)"]
    UI["12-Module Dark Industrial Command Center"]
  end

  SIM --> VAL
  REST --> VAL
  OT -.-> VAL
  VAL --> ING --> DB
  DB --> ANA
  DB --> ML
  REG --> ML
  DB --> COP
  ANA --> UI
  ML --> UI
  COP --> UI
  ING -- "SSE Live Stream" --> UI
```

---

## Key Capabilities

### 1. Leakage-Free Machine Learning & Sequence Modeling (`src/`)
- **Point-in-Time Chattering Features** (`src/features/`): Trailing 1m/5m/10m/30m/60m repeat counts, time since previous occurrence, recurrence interval mean/std, consecutive repeat count, active duration, asset/console flood intensity, and historical chattering rate. Strictly `occurred_at < cutoff` with zero future leakage.
- **Leakage-Free Evaluation** (`src/evaluation/`): Deduplication prior to splitting, chronological train/val/test split, validation-only threshold selection, GroupKFold by tag/equipment, unseen-tag evaluation, Brier score/ECE calibration, and low-confidence abstention.
- **Hierarchical Markov Sequence Engine** (`src/sequence/`): Strict chronological sorting, no wrap-around transitions, training-only transition matrices, per-asset models with plant-level fallback, and explicit comparison against the persistence baseline.
- **Deterministic Tag Registry** (`src/models/tag_registry.py`): Uses ISA-style prefix rules when deterministic instead of unnecessary ML.

### 2. FastAPI Backend & Database (`backend/`, `database/`)
- **Canonical Event Schema** (`AlarmEventInput` with `extra="forbid"`, UTC timezone enforcement, idempotent `UNIQUE(site_id, source_event_id)` ingestion, and `quarantined_events` for invalid payloads).
- **Operational Endpoints** (`/api/v1/events`, `/api/v1/events/stream` SSE, `/api/v1/alarms`, `/api/v1/metrics/overview`, `/api/v1/metrics/floods`, `/api/v1/metrics/bad-actors`, `/api/v1/predictions/*`, `/api/v1/assets/graph`, `/api/v1/incidents`, `/api/v1/investigations`, `/api/v1/reports/shift`, `/api/v1/rationalization`, `/api/v1/feedback`, `/health/live`, `/health/ready`).
- **Security & Governance**: PBKDF2 password hashing, HMAC-SHA256 bearer tokens, RBAC (`operator`, `engineer`, `admin`), immutable `audit_logs`, request size limits, and sliding-window rate limiting.

### 3. Next.js 15 Dark Industrial Frontend (`frontend/`)
12 operational modules with Motion for React animations (`prefers-reduced-motion` compliant), Recharts analytics, and React Flow:
1. **Overview Command Center** (`/`)
2. **Live Alarm Feed** (`/alarms`) with SSE stream & slide-over details drawer
3. **Alarm Floods** (`/floods`) per-console ISA-18.2 analysis
4. **Bad Actors** (`/bad-actors`) Pareto ranking
5. **Predictive Intelligence** (`/predictions`) with evidence & operator feedback
6. **Plant Memory Graph** (`/asset-graph`) interactive React Flow topology
7. **Incident Replay & What-If Lab** (`/replay`)
8. **Drishya AI Copilot** (`/copilot`) with SOP & incident citations
9. **Shift Reports** (`/reports`) with CSV & Print/PDF export
10. **Alarm Rationalization** (`/rationalization`) with approval workflow
11. **Model Performance** (`/models`) registry & drift monitoring
12. **Settings & Audit Trail** (`/settings`)

---

## Running Locally

### Backend (FastAPI)
```bash
pip install -r requirements.txt
uvicorn backend.app.main:app --reload --port 8000
```

### Frontend (Next.js)
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:3000`.

### Legacy Streamlit Analytics (Preserved)
```bash
streamlit run app/sagd_dashboard.py
```

---

## Running with Docker Compose
```bash
docker compose up --build
```
Starts PostgreSQL 16 (with `database/migrations/001_initial_schema.sql`), FastAPI backend (`:8000`), and Next.js frontend (`:3000`).

---

## Training & Testing

### Train & Evaluate V2 Models
```bash
python -m src.models.train_v2
```
Outputs versioned artifacts to `models/registry/` and evaluation reports to `reports/model_evaluation/`.

### Run Automated Tests
```bash
# Python unit, ML, integration & E2E tests
pytest tests/test_temporal_features.py tests/unit tests/integration -v

# Frontend tests & production build
cd frontend && npm test && npm run build
```

---

## Current Limitations & Roadmap
- **Industrial Connectivity**: `OPCUAAdapter` and `MQTTAdapter` are read-only interface stubs (`DISCONNECTED`). Live plant integration requires explicit OT DMZ authorization.
- **External Workbook**: `tests/test_sagd_pipeline.py` requires the proprietary `IM009B-XLS-ENG` Excel workbook, which is excluded from version control.
- **Severity Labels**: `Level_1`–`Level_4` in the external severity model lack an authoritative ordinal definition in the source dataset; the model operates in `ADVISORY_ONLY` mode with abstention below `0.55` confidence.
