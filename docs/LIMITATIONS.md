# Data, Model, KPI, and Operational Limitations

This document records verified gaps and negative results transparently so neither operators nor evaluators mistake historical or experimental outputs for production-ready forecasts.

## 1. Historical Workbook Limitations (`IM009B-XLS-ENG`)

1. **Two unlinked analytical grains:** `Training Data 20000` / `Test Data for LR and DT` contain supervised `CHB` labels with no exact timestamps or event IDs; `Data for Visualization` (`85,397` rows, 2018–2020) contains timestamps with no `CHB` labels. They must never be joined row-by-row using `TagName` alone.
2. **Duplicate & overlapping records:** `4,049` exact repeated training patterns, `3,526` conflicting labels removed during cleaning, `1,485` designated test rows sharing predictors with training, and `~99%` of designated test rows using tags already seen in training.
3. **Timestamp & timezone issues:** Original visualization sheet ordering is non-chronological (`viz_is_chronological = false`); timestamps repeat at the same minute and lack timezone metadata.
4. **Missing lifecycle states:** No `ACTIVE`, `ACKNOWLEDGED`, or `CLEARED` transitions exist. The 60-second chattering rule is an **observed repetition proxy**, not confirmed lifecycle chattering.
5. **Unverified fields & denominators:**
   - `ATD` (Active Time Duration) unit is unverified and is known only after alarm clearing (post-event leakage for advance prediction).
   - `Severity` codes `1–4` lack a verified mapping to plant urgency/criticality (rendered with neutral styling).
   - No console IDs or verified monitored uptime logs exist, so `% of monitored time in flood` is **Unavailable — verified monitoring coverage required**. The `1,218 / 30,922` (`3.94%`) fixed-bin figure is nonempty-bin share, not % of monitored time.
6. **Narrative vs workbook count (11 Dec 2020):** Case narrative cites `39` distinct alarms; workbook records `38` unique `TagName` strings (`772` total, `368` Shift 1 / `15` tags). Both figures are reported rather than overwritten.

## 2. Machine Learning & KPI Limitations

1. **KPI 1 — Chattering Detection (`NOT_ACHIEVED`):** No tested model satisfied both `>=90%` recall and `>=70%` specificity (`NO_ACCEPTABLE_THRESHOLD`). Decision Tree (`thr=0.50`, grouped validation by `SO`) achieved `63.0%` recall, `10.7%` precision, `77.8%` specificity, `70.4%` balanced accuracy (`TP=87`, `FN=51`, `FP=723`, `TN=2,528`). Earlier midterm recall (`87.1%`) used a different preparation protocol; designated test-sheet recall (`95.5%`) reflects heavy training overlap and is NOT independent validation.
2. **KPI 2 — Alarm Flood Reduction (`NOT_YET_MEASURABLE`):** Requires verified monitoring uptime logs and a matched 8-week baseline vs pilot period.
3. **KPI 3 — Next Alarm Category Accuracy (`NOT_ACHIEVED`):** End-term presentation Markov Chain (`66.4%`) tied the persistence baseline (`66.4%`), below the `75%` target. Only 5 categories (`Level`, `Flow`, `Pressure`, `Temperature`, `Others`) are studied; operational prediction alerts remain disabled.
4. **Flood Forecast Research (`PRESENTATION_REPORTED_NOT_REPRODUCED`):** XGBoost `53.3%` recall (`153 of 287` recorded flood targets) was reported in the final presentation; its exact benchmark script is not committed here, so it is displayed strictly as archived presentation-reported research.

## 3. Drishya AI Assistant & External Provider Limitations

- **Default off & consent-gated:** `DRISHYA_AI_ENABLED=false` and `DRISHYA_AI_EXTERNAL_EVIDENCE_ALLOWED=false` by default. Even if `GEMINI_API_KEY` is supplied privately on the backend, no project excerpts are sent to Google until external processing is explicitly approved.
- **No licensed uploads:** The copyrighted `IM009B-XLS-ENG.xlsx` workbook and `IM007B` case PDF must never be committed to Git or uploaded to Gemini.
- **Advisory & read-only:** The assistant cannot control equipment, modify DCS setpoints, suppress alarms, or confirm root causes without verified evidence.
- **Live Gemini testing:** Automated tests use mocked `google.genai` Interactions API responses (`store=False`); live API latency and quota behavior require a valid backend secret in a staging environment.

## 4. Infrastructure & Validation Limitations

- Local verification ran against isolated SQLite databases and production Next.js builds. Docker Desktop was unavailable locally, so PostgreSQL 16 + RLS live-container tests remain gated by GitHub Actions CI.
- Real-world plant pilot readiness requires: confirmed UTC-offset timestamps, explicit alarm lifecycle transitions, console & asset IDs, monitored uptime logs, linked timestamps for adjudicated chattering labels, verified ATD units & severity mapping, and an approved matched 8-week pilot protocol.
