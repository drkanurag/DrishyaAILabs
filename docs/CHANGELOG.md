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
