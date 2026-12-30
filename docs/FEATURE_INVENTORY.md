# Feature Removal, Consolidation & Preservation Inventory

This inventory documents the simplification of **Drishya AI Labs** to strictly align with the IIM Bangalore case (`IM007B`), the authorized historical workbook (`IM009B-XLS-ENG`), and the TAPMI ADS 5708 Term 2 CRP deliverables — plus the single new capability: the **Drishya AI Assistant**.

## Classification Table

| Module / Route | Classification | Disposition / Rationale |
|---|---|---|
| `/` (Overview) | **KEEP (Refactored)** | Historical-data-first summary: business problem (Osum SAGD, Alberta), Evaporators 1–4 default scope with Overall toggle, 3 primary business KPIs, Dec 11 2020 case reconciliation (`38` vs `39`), trend, categories, top tags, links to analytical modules & AI Assistant. |
| `/historical` (Historical Alarm Analysis) | **KEEP (Consolidated)** | Absorbs alarm frequency (year/month/day/hour/shift/type/severity/group), rolling 10-min alarm floods, Bad Actors (Pareto + repeat intervals), tag history drawer, event explorer, and bounded CSV export. |
| `/chattering` (Chattering Analysis) | **KEEP (New Dedicated Page)** | Primary rule: `>=3` same-tag records in a closed rolling 60-second window. Separates 60s proxy, retrospective CHB labels, unavailable lifecycle chattering, disabled future forecast, and supporting 30-min recurrence. |
| `/predictions` (Next Alarm Prediction) | **KEEP (Refactored)** | Exclusively 5 categories (`Level`, `Flow`, `Pressure`, `Temperature`, `Others`). Chronological full-plant vs Evaporators 1–4 vs published sheet reference; ties & gaps >120m excluded; compared against Persistence (`66.4%`) and Majority (`32.4%`) baselines; alerts disabled. |
| `/models` (Model Evaluation) | **KEEP (Refactored)** | 3 tabs: Chattering Classification (LR/DT/RF/GB/XGB grouped validation + DT confusion matrix + midterm/overlap notes), Flood Forecast Research (`PRESENTATION_REPORTED_NOT_REPRODUCED`: XGBoost `53.3%`), Next Alarm Category Prediction + 3 primary KPIs. |
| `/copilot` (Drishya AI Assistant) | **KEEP (Upgraded)** | Renamed from AI Copilot. Powered optionally by Google Gemini via `google-genai` Interactions API (`store=False`, `gemini-helium`), default local evidence-only mode, 12 allowlisted read-only tools, 6-layer guardrails, citation validation, per-user private history. |
| `/data-health` (Data Management) | **KEEP (Role-Restricted)** | Outside main 6-item nav (admin/engineer footer). Workbook validation, atomic revision imports, active vs latest quality separation, provenance, and safe error logs. Lottie/WASM indicator replaced with crisp inline status badge. |
| `/settings` (Settings) | **KEEP (Role-Restricted)** | Outside main 6-item nav (admin/engineer footer + profile link for password change). Auth, review policy, site/account management, adapter status, and immutable audit trail. |
| `/floods` | **MERGE → `/historical`** | Consolidated into Historical Alarm Analysis with rolling 10-min windows, filter-consistent scope labels, and fixed-bin vs rolling distinction. |
| `/bad-actors` | **MERGE → `/historical`** | Consolidated into Historical Alarm Analysis with Pareto concentration, share %, repeat intervals, and bounded tag-history drawer. |
| `/case-study` | **MERGE → `/`** | Consolidated into Overview as the 11 December 2020 benchmark reconciliation card (`772` total, `38` workbook tags vs `39` narrative, `368` Shift 1 / `15` tags). |
| `/alarms` | **REMOVE (Frontend)** | Live operational alarm feed removed from primary UX because no live DCS connection exists. |
| `/twin` | **REMOVE (Frontend)** | 3D Digital Twin route, `components/twin/`, `three`, `@react-three/fiber`, `@react-three/drei`, and `generate_twin_models.py` removed. |
| `/digital-twin` | **REMOVE (Frontend)** | Redirect alias removed. |
| `/asset-graph` | **REMOVE (Frontend)** | React Flow asset-graph route and `@xyflow/react` dependency removed. |
| `/incidents` | **REMOVE (Frontend)** | Enterprise incident-management workflow removed from UX. |
| `/replay` | **REMOVE (Frontend)** | Separate incident replay module removed from UX. |
| `/handover` | **REMOVE (Frontend)** | Shift handover workflow removed from UX. |
| `/reports` | **REMOVE (Frontend)** | Standalone shift report workflow removed from UX. |
| `/rationalization` | **REMOVE (Frontend)** | Alarm rationalization approval workflow removed from UX. |
| `/notifications` | **REMOVE (Frontend)** | Notification center route and header bell link removed from UX. |
| `components/animation/` + `public/animations/` + `public/vendor/dotlottie/` | **REMOVE (Frontend)** | `@lottiefiles/dotlottie-react`, WASM runtime copy scripts, and `pre*` hooks removed (68 npm packages pruned). |
| `DRISHYA_RAG_URL` / `DRISHYA_EMBED_URL` | **REMOVE (Config)** | Obsolete generic RAG/embedding env placeholders replaced by `GEMINI_API_KEY`, `GEMINI_MODEL`, `DRISHYA_AI_ENABLED`, `DRISHYA_AI_EXTERNAL_EVIDENCE_ALLOWED`. |
| Backend DB tables, Alembic migrations, PostgreSQL RLS, Auth, CSRF, Audit logs, Legacy backend API modules | **ARCHIVE / PRESERVE** | Retained intact so existing migration compatibility, RLS isolation, security regression tests, and historical database records are never broken or deleted. |
| Offline ML scripts & evaluation JSON reports (`src/`, `reports/sagd_retraining/`, `reports/sagd_alarm_intelligence_summary.json`) | **ARCHIVE / PRESERVE** | Preserved as reproducible scientific evidence; never trained inside user requests. |
