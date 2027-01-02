# Drishya AI Labs — SAGD Alarm Intelligence

**Case Study:** *Drishya AI Labs: Enhancing Alarm Intelligence Through Machine Learning* (`IM007B`, IIM Bangalore) — Osum Oil Sands Corporation's SAGD plant, Alberta, Canada.

A simplified, historical-data-first analytical web application and project-specific **Drishya AI Assistant** aligned strictly to the three TAPMI ADS 5708 Term 2 CRP objectives:

1. **Descriptive Alarm Analytics** — Historical alarm volume, rolling 10-minute floods (`>10`), Pareto bad actors, shifts, categories, severity codes, and bounded tag history.
2. **Chattering Analysis & Classification** — Primary closed 60-second same-tag repetition proxy (`>=3` records), separate retrospective `CHB` labels, supporting 30-min recurrence, and offline ML evaluations (Decision Tree experimental recommendation; `NO_ACCEPTABLE_THRESHOLD`).
3. **Next Alarm Category Prediction** — 5 categories only (`Level`, `Flow`, `Pressure`, `Temperature`, `Others`). Chronological Markov transition probabilities excluding equal-timestamp ties, wrap-around, and gaps `>120m`, compared against Persistence (`66.4%`) and Majority (`32.4%`) baselines.

> **Safety & Governance Boundary:** This is a read-only historical analytical and advisory application. **There is no live DCS connection, no autonomous plant control, and no alarm suppression.** All operational ML forecasts remain **disabled** until validated against documented gates (KPI 1: `>=90%` recall & `>=70%` specificity; KPI 2: `25%` flood reduction over matched 8-week baseline vs pilot; KPI 3: `>=75%` next-category accuracy beating persistence & majority).

---

## Navigation (6 Primary Sections)

| Section | Route | Purpose |
|---|---|---|
| **Overview** | `/` | Business problem, Evaporators 1–4 default scope (with Overall toggle), 3 primary KPIs, Dec 11 2020 reconciliation (`38` workbook tags vs `39` narrative), trend, categories, and top tags. |
| **Historical Alarm Analysis** | `/historical` | Alarm frequency, rolling 10-min floods, merged Bad Actors (Pareto + tag history drawer), event explorer, and bounded CSV export. |
| **Chattering Analysis** | `/chattering` | Primary 60-second proxy, 4-way distinction cards, separate 30-min supporting recurrence, and retrospective CHB profile. |
| **Next Alarm Prediction** | `/predictions` | 5-category Markov probabilities & heatmap (Chronological Full Plant, Evaporators 1–4, Published reference) vs baselines. |
| **Model Evaluation** | `/models` | 3 tabs: Chattering Classification (LR/DT/RF/GB/XGB + DT confusion matrix), Flood Forecast Research (`PRESENTATION_REPORTED_NOT_REPRODUCED`), Next Alarm Category + 3 KPIs. |
| **Drishya AI Assistant** | `/copilot` | Optional Google Gemini (`google-genai` Interactions API, `store=False`) or local evidence-only mode, 12 allowlisted read-only tools, 6-layer guardrails, verified citations, private per-user history. |

Role-restricted footer links outside main navigation: **Data Management** (`/data-health`) and **Settings** (`/settings`).

See [`docs/FEATURE_INVENTORY.md`](docs/FEATURE_INVENTORY.md) for the full KEEP/MERGE/ARCHIVE/REMOVE breakdown, [`docs/CRP_TRACEABILITY.md`](docs/CRP_TRACEABILITY.md) for deliverable mapping, and [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) for verified data/model/KPI limitations.

---

## Key Verified Metrics (`IM009B-XLS-ENG`, not committed)

- **Historical visualization sheet:** `85,397` rows, `701` tags (2018–2020), `27,329` Evaporator rows (`112` tags), `58,068` Miscellaneous rows (`589` tags).
- **11 December 2020:** `772` total alarms (`38` workbook tags vs `39` narrative), Shift 1: `368` alarms / `15` tags.
- **Floods:** `1,218 / 30,922` nonempty fixed 10-min bins (`3.94%`, **not** `%` of monitored time). Fixed peak `176`; rolling minute-grid peak `177`.
- **KPI 1 (Chattering Detection):** **NOT ACHIEVED** — DT grouped validation (`thr=0.50`): `63.0%` recall, `10.7%` precision, `77.8%` specificity, `70.4%` balanced accuracy (`TP=87`, `FN=51`, `FP=723`, `TN=2,528`).
- **KPI 2 (Alarm Flood Reduction):** **NOT YET MEASURABLE** — monitoring coverage and matched 8-week pilot unavailable.
- **KPI 3 (Next Alarm Category Accuracy):** **NOT ACHIEVED** — end-term presentation Markov `66.4%` ties Persistence `66.4%` (Majority `32.4%`).

> Licensed files (`*.xlsx`, `*.pdf`) and secrets (`.env`, `GEMINI_API_KEY`, `AUTH_SECRET`) are excluded by `.gitignore` and must never be committed or uploaded to external AI providers.

---

## Architecture

```mermaid
flowchart TD
  XLSX["Authorized Historical Workbook"] --> IMP["Validated Import & Immutable Revision"]
  IMP --> PG[("PostgreSQL 16 (FORCE RLS) / SQLite dev")]
  PG --> AN["Historical Analytics & Read-Only Tools"]
  AN --> API["FastAPI Backend (Auth, CSRF, Site Isolation)"]
  API --> UI["Next.js 15 / React 19 Dashboard (6 sections)"]
  UI --> AI["Drishya AI Assistant"]
  AI --> GUARD["Scope + Injection + Safety Guardrails"]
  GUARD --> TOOLS["12 Allowlisted Read-Only Tools"]
  TOOLS --> GEM["Optional Google Gemini (store=False)"]
  GEM --> VAL["Pydantic Schema + Citation Verification"]
  VAL --> UI
```

---

## Quick Start (Local Development)

```bash
# Backend (from repo root, Python 3.12+)
pip install -r requirements-runtime.txt pytest
export DRISHYA_ENV=DEVELOPMENT
export AUTH_SECRET=$(python -c "import secrets; print(secrets.token_urlsafe(32))")
export DATABASE_URL=sqlite:///./drishya_dev.db
export DRISHYA_CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
uvicorn backend.app.main:app --port 8000

# Frontend (second terminal, Node.js 24+)
cd frontend
npm ci
INTERNAL_API_URL=http://127.0.0.1:8000 npm run dev
```

For Docker Compose deployment, secrets, and optional private Gemini configuration (`GEMINI_API_KEY`, `GEMINI_MODEL`, `DRISHYA_AI_ENABLED`, `DRISHYA_AI_EXTERNAL_EVIDENCE_ALLOWED`), see [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

---

## Testing & Verification

```bash
# Backend lint, typing, and tests
python -m ruff check backend database alembic src tests --select F,E9
python -m mypy --explicit-package-bases --ignore-missing-imports backend/core backend/services
python -m pytest tests/unit tests/integration -q

# Frontend security audit, types, lint, tests, and build
cd frontend
npm audit --audit-level=high
npm run lint
npm run typecheck
npm test
npm run build
```

---

## Documentation Index

- [`docs/FEATURE_INVENTORY.md`](docs/FEATURE_INVENTORY.md) — Keep / Merge / Archive / Remove audit table
- [`docs/CRP_TRACEABILITY.md`](docs/CRP_TRACEABILITY.md) — TAPMI CRP deliverable traceability matrix
- [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) — Data, ML, KPI, AI, and infrastructure limitations
- [`docs/DATA_DICTIONARY.md`](docs/DATA_DICTIONARY.md) — Canonical historical workbook & API dictionary
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — System & Drishya AI Assistant architecture
- [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) — Local, Docker Compose, and Gemini environment configuration
- [`docs/SECURITY.md`](docs/SECURITY.md) — Auth, CSRF, RLS, and AI guardrail controls
- [`docs/ML_MODEL_CARD.md`](docs/ML_MODEL_CARD.md) — Model cards, baselines, and negative results
