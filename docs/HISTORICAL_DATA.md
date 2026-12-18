# Historical SAGD alarm data

The historical workbook is stored as a site-scoped, immutable dataset revision.
It is never written to `alarm_events` and timestamp-only rows are never treated
as ACTIVE, ACKNOWLEDGED or CLEARED lifecycle events.

## Source handling

The workbook is not committed, placed in a public static directory, or sent to
an external service. Administrators may import an authorized `.xlsx` file from
Data Health or use the local CLI. Source timestamps remain timezone-naive until
the source timezone is confirmed. The import records the file SHA-256, parser
audit, source rows, normalized values, row identities, and duplicate
fingerprints. Repeated source rows are preserved; they are not silently
deduplicated.

The parser validates required sheets and columns, severity values, categorical
one-hot encodings, CHB labels and the published matrix. Unsupported source
labels, missing values, or inconsistent fields fail validation. A dry run
returns a bounded preview and audit summary without creating a dataset
revision. Upload jobs store their bounded payload in the site-scoped database
queue, use leases and retry limits, and remove the payload on completion or
final failure.

## Storage and isolation

Migration `0012_sagd_historical_datasets` creates:

- `dataset_revisions`: source hash, version, parser metadata, quality report and
  immutable revision status.
- `historical_alarm_observations`: one row per visualization-sheet source row,
  with original and normalized values and stable row/fingerprint identities.
- `historical_chb_samples`: labelled training/test rows, kept separate from
  timestamped observations.
- `historical_markov_matrices`: workbook-published and chronological-training
  matrices.
- `dataset_active`: the site's active revision pointer.
- `dataset_import_jobs` and `dataset_import_errors`: leased jobs, progress,
  bounded retries and safe failure messages.

PostgreSQL enables and forces row-level security for every new site-owned
table. Completed revisions are immutable. Replacing a dataset publishes a new
revision and changes only the site's active pointer; it does not delete the
previous revision.

## Import workflow

```powershell
python -m backend.import_sagd_dataset --path <authorized-workbook.xlsx> `
  --site-id <site-id> --dry-run

python -m backend.import_sagd_dataset --path <authorized-workbook.xlsx> `
  --site-id <site-id> --apply
```

In the web application, only an authorized administrator can submit a workbook.
Authentication, site authorization and CSRF validation happen before request
body spooling. The upload is bounded by `MAX_UPLOAD_BYTES`, checked as an XLSX
archive, queued, and deleted from its temporary upload path. Job status is
available from `GET /api/v1/datasets/imports/{job_id}`.

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/datasets/status` | Historical and operational data status, kept separate |
| `GET /api/v1/datasets/imports` | Revision and import-job history |
| `POST /api/v1/datasets/imports?mode=dry_run|apply` | Queue an administrator upload |
| `GET /api/v1/datasets/imports/{job_id}` | Site-scoped job progress and result |
| `GET /api/v1/historical/overview` | Counts, severity, type and area |
| `GET /api/v1/historical/timeline?bucket=year|month|week|day|hour|weekday` | Time buckets and shift totals |
| `GET /api/v1/historical/tags` | Tag and group counts |
| `GET /api/v1/historical/events` | Filtered, stably sorted, paginated source rows |
| `GET /api/v1/historical/events/export` | Site-scoped CSV export (maximum 10,000 rows) |
| `GET /api/v1/historical/floods` | Plant-wide rolling-window episodes |
| `GET /api/v1/historical/chattering` | Separate 60-second and 30-minute repetition proxies |
| `GET /api/v1/historical/markov` | Published descriptive matrix and chronological holdout evaluation |
| `GET /api/v1/historical/case-study` | Dataset-derived December 11 calculations and narrative comparison |
| `GET /api/v1/historical/data-quality` | Revision audit and import errors |
| `GET /api/v1/historical/kpis` | Targets with explicit measured/unmeasured status |

Analytics are site-scoped by the authenticated session. Time filters use
inclusive starts and exclusive ends. Offset timestamps are rejected while
source timezone is unknown.

## Interpretation limits

- The workbook has no console or asset identifiers; floods are plant-wide.
- A recorded alarm is not proof of monitoring coverage. Flood-time percentage
  is unavailable until monitored-time intervals are independently provided.
- More than ten alarms in a closed ten-minute window defines the historical
  flood proxy. Overlapping intervals are unioned and range-clipped.
- Three records for a tag in a closed 60-second window is a case-study
  chattering proxy. Thirty-minute recurrence is reported separately by
  tag/group/type. Neither is confirmed lifecycle chattering.
- CHB labels have no linked event timestamps and are reported separately from
  the observation-derived proxies.
- Equal timestamps are unordered. They are excluded from chronological Markov
  transitions; holdout metrics are shown separately from the workbook-published
  matrix. No historical endpoint enables operational predictions.
- An absent event bucket is not imputed as a measured zero. Narrative values are
  labelled as narrative claims and are compared with calculated workbook
  values rather than substituted for them.

## Blocked validation

The authorized workbook is available for offline import, but it does not supply
a confirmed source timezone, monitored-time intervals, console/asset identities,
clear events, or event timestamps linked to CHB labels. Consequently, timezone
normalization, monitored uptime, cross-console flood analysis, confirmed
lifecycle chattering, and time-based CHB forecasting cannot be validated from
this source.

No live historian/OPC/MQTT bridge or production database was authorized for
this work. PostgreSQL migration and isolation tests use disposable synthetic
records; they do not establish production-scale performance, backup restoration,
commissioning, or plant readiness.
