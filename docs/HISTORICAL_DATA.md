# Historical SAGD alarm data

The historical module stores the authorized SAGD alarm workbook in its own
tables. Historical records never enter the live `alarm_events` table, and a
timestamp-only row is never treated as an ACTIVE or CLEARED lifecycle event.

## Source workbook

| Sheet | Rows | Use |
|---|---:|---|
| `Training Data 20000` | 20,000 | Labelled chattering training data |
| `Test Data for LR and DT` | 2,000 | Model evaluation |
| `Data for Visualization` | 85,397 | Historical alarm analytics |
| `Markov Matrix for next alarm ` | 5 x 5 | Next alarm type probability |

- Coverage: 2018-01-12 01:02 to 2020-12-11 23:59, 701 unique tags.
- Severity is the original numeric value 1 to 4.
- The workbook has no console ids, no asset ids, no clear events and no stated
  source timezone. Timestamps are stored exactly as given, without conversion.
- The workbook and the case text carry IIM Bangalore copyright. They are not
  committed, published or served from a static URL. The parser path defaults to
  `data/IM009B-XLS-ENG.xlsx` or `DRISHYA_SAGD_DATASET_PATH`.

## Tables (migration `0009_sagd_historical`)

- `sagd_imports`: one row per import attempt with file SHA-256, status, counts,
  coverage, importing administrator and completion time.
- `sagd_historical_alarm_records`: one row per source alarm record, with
  `source_order` and `row_hash` preserved. Repeated fields are kept, because
  each row is a separate alarm.
- `sagd_markov_transitions`: the 5 x 5 count and probability matrix per import.

Indexes cover `(site_id, occurred_at)`, `(site_id, tag_name, occurred_at)`,
`(site_id, alarm_group, occurred_at)`, `(site_id, alarm_type)` and
`(import_id, occurred_at)`.

The migration also adds the `0008` row-level security policies to the new
tables, including an `EXISTS` join for the Markov table. The `drishya_app` and
`drishya_readonly` roles therefore see only their own site.

Idempotency: an import with the same file SHA-256 and site is refused with
`ALREADY_IMPORTED`. Use `--replace` (CLI) or the replace switch (UI) for a new
authorized dataset version. `replace` deletes only that site's previous
records.

## Import

```bash
python -m backend.import_sagd_dataset --path data/IM009B-XLS-ENG.xlsx \
  --site-id sagd-demo-01 --dry-run

python -m backend.import_sagd_dataset --path data/IM009B-XLS-ENG.xlsx \
  --site-id sagd-demo-01 --apply
```

Administrators can also use Settings -> Data Health. The browser sends the
workbook as a raw `application/octet-stream` body, so the 2 MB JSON limit does
not apply. The upload uses `MAX_UPLOAD_BYTES` (15 MB), validates the XLSX
archive (required parts and a 400 MB decompressed limit), streams to a private
temporary file and deletes it afterwards. Anonymous users get 401 and
non-administrators get 403.

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/datasets/status` | Historical records, live events, latest import |
| `GET /api/v1/datasets/imports` | Import history |
| `POST /api/v1/datasets/imports?mode=dry_run|apply` | Administrator upload |
| `GET /api/v1/historical/overview` | Totals, severity, type, plant area |
| `GET /api/v1/historical/timeline?bucket=day|week|month|hour|weekday` | Charts and shift totals |
| `GET /api/v1/historical/tags` | Top or least frequent tags |
| `GET /api/v1/historical/floods` | Plant-wide rolling-window floods |
| `GET /api/v1/historical/chattering` | Per-minute repetition proxy |
| `GET /api/v1/historical/markov` | Next alarm type probabilities |
| `GET /api/v1/historical/case-study` | Documented 11 December 2020 figures |

All endpoints accept `start`, `end`, `tag`, `alarm_group`, `alarm_type` and
`severity` where they apply and are site-scoped by the session.

## Interpretation limits

- Floods are plant-wide. The workbook has no console identifiers, so no
  per-console flood statistic is produced.
- Repetition uses occurrence timestamps only. It is a proxy, not verified
  chattering, and it is separate from the 30-minute operational policy.
- Stale alarms are not computed: the workbook has no active duration.
- The Markov matrix gives P(next alarm type | current alarm type). It does not
  predict the next tag, equipment failure or remaining useful life.
