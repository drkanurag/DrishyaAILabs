# Architecture and Boundaries

Drishya AI Labs operates as a **modular monolith**: a Next.js 15 App Router frontend talking exclusively through same-origin `/api/*` rewrites to a single FastAPI backend backed by PostgreSQL 16 (production/Compose, with `FORCE ROW LEVEL SECURITY`) or SQLite (isolated local dev/test).

## System Architecture

```mermaid
flowchart TD
  U["Browser (6 primary sections)"] --> N["Next.js 15 Same-Origin Proxy"]
  N --> F["FastAPI Middleware (Auth, CSRF, Site Scope)"]
  F --> R["Redis 7 (rate limits, optional in dev)"]
  F --> H["Historical Analytics Services"]
  F --> I["Validated Workbook Import Jobs"]
  F --> A["Drishya AI Assistant"]
  H --> DB[("PostgreSQL 16 RLS / SQLite")]
  I --> DB
  A --> G["6-Layer Guardrails"]
  G --> T["12 Allowlisted Read-Only Tools"]
  T --> DB
  T --> KB["Minimized Project Knowledge Base & Reports"]
  G --> GM["Optional Google Gemini (google-genai, store=False)"]
```

## Drishya AI Assistant Architecture

1. **Layer 1 — Auth & Site Scope:** Route enforces authenticated user session, `ask:copilot` permission, CSRF token on `POST`/`DELETE`, and site membership.
2. **Layer 2 — Deterministic Scope Check:** Allows SAGD case-study, historical alarm, chattering, flood, category, evaporator, tag, ML evaluation, KPI, and data-quality questions; refuses unrelated topics (`OUT_OF_SCOPE`).
3. **Layer 3 — Evidence Retrieval:** Executes deterministic local KB retrieval (`backend/services/assistant_knowledge.py`) and bounded read-only analytical tools (`backend/services/assistant_tools.py`). `site_id` is always derived from the authenticated session, never model arguments.
4. **Layer 4 — Prompt Injection & Safety Gate:** Blocks secret extraction, instruction overrides, cross-site requests, SQL/shell requests, alarm suppression, and plant-control instructions (`SAFETY_RESTRICTED`) before calling any tool or external API.
5. **Layer 5 — Schema & Citation Validation:** Optional `google-genai` Interactions API call (`store=False`, configurable `GEMINI_MODEL`, default `gemini-helium`, manual tool execution loop up to 3 turns) returns strict JSON validated via `AssistantStructuredPayload`. Fabricated `citation_ids` are dropped, unsafe operational advice triggers fallback, and configured secrets are redacted.
6. **Layer 6 — Industrial Advisory Only:** Zero write tools, zero DCS/PLC integrations, zero autonomous actions.

When `DRISHYA_AI_ENABLED=false`, `DRISHYA_AI_EXTERNAL_EVIDENCE_ALLOWED=false`, or `GEMINI_API_KEY` is absent, the assistant operates cleanly in **Local Evidence Only** mode. All dashboards work independently of Gemini availability.

Conversation history is stored in `investigations` with forward Alembic migration `0017_assistant_privacy_and_structured_responses.py`, enforcing strict per-user visibility and deletion (`WHERE site_id=:p0 AND (user_id=:p1 OR (user_id IS NULL AND created_by=:p2))`).

## Layer Ownership

| Layer | Status | Notes |
|---|---|---|
| `frontend/` (Next.js 15, React 19) | **Primary UI** | 6 analytical sections + role-restricted Data Management & Settings. Global SSE subscription removed; `three`, `@react-three/*`, `@xyflow/react`, and `@lottiefiles/*` removed. |
| `backend/` (FastAPI, SQLAlchemy Core) | **Primary API** | Single HTTP API; preserves RLS, Alembic (`0001`–`0017`), CSRF, JWT/session, audit logs, and immutable dataset revisions. |
| `src/` & `reports/` | **Offline ML & Artifacts** | Reproducible research scripts and committed JSON metrics read by `/api/v1/historical/model-evaluation`. No training in web requests. |
| Legacy backend routes / tables (`assets`, `incidents`, `handover`, etc.) | **Archived / Preserved** | Retained only so existing migrations, RLS, and regression tests remain valid; removed from primary UI navigation. |
