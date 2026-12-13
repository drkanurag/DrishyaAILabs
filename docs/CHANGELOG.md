# Change log

## Transformation branch, based on e039ee6

- Replaced the runtime SQLite-only path with a shared SQLAlchemy layer, PostgreSQL migrations and explicit simulation configuration.
- Added site-resolved sessions, CSRF, audit controls, protected operational routes and bootstrap administration.
- Changed feed recovery to a persisted cursor, accepted bounded CSV imports and added site notifications.
- Corrected date buckets, state across shifts, repeat windows, console episodes and observed on-delay comparisons.
- Added label diagnostics, validation-only model selection, baseline reporting and artifact checks. The learned chattering forecast is disabled.
- Added incident and evidence review, a registry-based twin, workload comparisons, background handover generation, independent review and failure recovery in the UI.
- Added local checks, hosted builds, a legacy database upgrade rehearsal, authenticated replay and a browser screenshot workflow.

Existing notebooks, historical SQL, research artifacts and the legacy dashboard remain in the tree. The [file inventory](FILES.md) enumerates changes and the [testing record](TESTING.md) distinguishes local checks from hosted checks.

## Verification branch

- Migrated SQLite and PostgreSQL through Alembic 0002, added site delegation, optional engineer review and recoverable report jobs.
- Re-evaluated the synthetic flag and registered the 2.1.0 sequence experiment with manual simulation-only selection and rollback.
- Added site search, optional evidence reranking, approved handover retrieval, historical grouping and handling-time scenarios, and mobile table fixes.
- Locked browser and lint tooling, updated PostCSS, and expanded the deployment journey and dependency checks.
