# Canonical Historical Data & Metric Dictionary

## 1. Authorized Historical Workbook (`IM009B-XLS-ENG`, 4 Sheets)

| Sheet | Verified Grain & Size | Analytical Use | Key Integrity Notes |
|---|---|---|---|
| `Training Data 20000` | `20,000` rows, `4,566` `CHB=1` (`22.83%`) | Retrospective supervised chattering classification | No exact timestamps or event IDs. `4,049` exact duplicates; `3,526` conflicting labels removed during cleaning (`13,548` cleaned rows). |
| `Test Data for LR and DT` | `2,000` rows (`24.25%` `CHB=1`) | Secondary overlap comparison | `1,485` rows share predictors with training; `~99%` of rows use seen tags. NOT independent validation. |
| `Data for Visualization` | `85,397` rows, `701` unique tags (2018–2020) | Descriptive analytics, 60s proxy, rolling 10-min floods, Markov transitions | `27,329` Evaporator rows (`112` tags); `58,068` Miscellaneous rows (`589` tags). Original order non-chronological; timezone unverified; no lifecycle states. |
| `Markov Matrix for next alarm` | Published 5×5 matrix | Reference comparison only | Includes sheet-order wrap-around; NOT independent holdout test evidence. |

> Never join the labelled `CHB` sheets to `Data for Visualization` at the individual row level using `TagName` alone.

## 2. Canonical Workbook Fields

| Field | Description |
|---|---|
| `TagName` | Historical alarm tag identifier (e.g., `LDAH-3708`). |
| `SO` | Labelled alarm identifier used for grouped-by-tag validation (`GroupShuffleSplit`). |
| `CHB` | Binary retrospective chattering classification label (`0` / `1`). |
| `ATD` | Active duration; **unit unverified** and post-event (unsuitable for advance chattering prediction). |
| `M` / `H` / `Week` | Month, categorized hour, categorized week (labelled sheets). |
| `Alarm Tag Type / Naming` | Mapped to 5 canonical categories: **`Flow`**, **`Level`**, **`Pressure`**, **`Temperature`**, **`Others`**. |
| `Severity` | Source numeric codes **`1`, `2`, `3`, `4`** (urgency mapping unverified; rendered neutrally). |
| `Grouping of Alarms` | Verified groups: **`Evap 1`**, **`Evap 2`**, **`Evap 3`**, **`Evap 4`**, **`Evap 1&2`**, **`Evap 3 & 4`**, **`Miscellaneous`**. Do not assume every `3K` tag belongs to an evaporator. |
| Date / Timestamp | Recorded timezone-naive timestamp (`occurred_at`). No `ACTIVE`/`ACKNOWLEDGED`/`CLEARED` transition is inferred. |

## 3. Core Analytical Definitions

- **Observed 60-Second Chattering Proxy (Primary):** `>=3` records of the same tag inside a closed rolling 60-second window (third occurrence confirms repetition). Distinct from `CHB` labels, 30-minute supporting recurrence, unavailable lifecycle chattering, and disabled future forecasts.
- **Alarm Flood (Rolling 10-Minute):** Strictly **`>10`** alarm records inside a closed rolling 10-minute window. Unioned intervals prevent double counting overlapping durations.
  - `% of monitored time in flood`: **`Unavailable — verified monitoring coverage required`** (source lacks monitored hours and console IDs).
  - Reference fixed-bin figure: `1,218 / 30,922` nonempty 10-minute bins (`3.94%`, NOT `%` monitored time). Fixed peak `176` vs rolling minute-grid peak `177`.
- **Next Alarm Category Transitions:**
  $$P(\text{next}=j \mid \text{current}=i) = \frac{\text{eligible } i \to j \text{ transitions}}{\text{total eligible transitions from } i}$$
  Chronological views (`chronological_live`, `chronological_evaporator`) sort by `(occurred_at, source_row_id)` and exclude equal-timestamp ties, wrap-around pairs, and gaps `>120` minutes.
- **Bad Actors & Pareto:** Exact tag frequency, share `%`, cumulative `%`, average repeat interval (min), and bounded per-tag chronological history (`peak_60_second_count`, `median_gap_seconds`, `severity_counts`).

## 4. Three Primary Business KPIs (`/api/v1/historical/kpis`)

| KPI ID | Target | Recorded | Status |
|---|---|---|---|
| `chattering-detection` | Recall `>=90%` (`TP/(TP+FN)`) with Specificity `>=70%` | DT `63.0%` recall / `77.8%` spec | `NOT_ACHIEVED` |
| `alarm-flood-reduction` | `25%` fewer verified episodes / 1,000 monitored hrs (`<1%` guideline) | Unavailable (no uptime logs or 8w pilot) | `NOT_YET_MEASURABLE` |
| `next-alarm-category-accuracy` | `>=75%` top-1 accuracy beating Persistence & Majority | Markov `66.4%` ties Persistence (pres.) | `NOT_ACHIEVED` |
