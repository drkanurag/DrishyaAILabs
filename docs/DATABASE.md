# Data storage and upgrades

## Ownership

`backend/core/database.py` chooses the engine from `DATABASE_URL`. PostgreSQL uses psycopg 3, connection pre-ping, a pool of 10 and up to 20 overflow connections per worker. SQLite enables foreign keys and uses the shared schema builder. A `get_conn()` block commits on success and rolls back on exceptions.

| Area | Tables and boundaries |
| --- | --- |
| Identity | users and roles, with memberships keyed by user and site. The role on the membership controls access. |
| Registry | sites, process_units, assets, asset_relationships, alarm_tags and policies. Use globally unique unit and asset IDs. Tags on fresh databases are keyed by site and name. |
| Ingestion | alarm_events is unique on site and source event ID. event_stream has a monotonic cursor per stored record. Invalid ingestion attempts produce quarantined_events. |
| Workflow | incidents, incident_events, shift_reports, rationalization_requests, operator_feedback and refresh_jobs. Approval is stored separately from the saved handover summary. |
| Evidence | document_sources, document_chunks, investigations and investigation_evidence. Stored excerpts reproduce the evidence at question time. |
| History | notifications and notification_reads track recipients' read state. audit_logs rejects ordinary updates and deletes. |
| Experiments | model_registry and model_evaluations store selection snapshots. model_choices records version changes by site. The file manifest is the source of approved experiment files. saved_dashboards is reserved. |

## Site isolation

Revision `0008_site_isolation_rls` enables PostgreSQL row-level security on every
table that has a `site_id` column, including `alarm_instances` and
`alarm_instance_events`. One policy, `site_isolation`, allows a row only when its
`site_id` equals the `drishya.site_id` session setting. The same policy covers
reads and writes.

Two restricted roles exist. Neither can bypass row-level security:

| Role | Access |
| --- | --- |
| `drishya_app` | SELECT, INSERT, UPDATE and DELETE on site tables; no access to `alembic_version`. |
| `drishya_readonly` | SELECT on site tables only. |

A connection that uses a restricted role must set the site at the start of each
transaction:

```sql
SELECT set_config('drishya.site_id', 'sagd-demo-01', true);
```

The third argument `true` makes the setting transaction-local, so a pooled
connection cannot leak one site's setting into the next request. Without the
setting the restricted role sees no site rows, and a write to another site is
rejected with a row-level security error.

The table owner keeps its current access, because PostgreSQL applies RLS to an
owner only when the table forces it. This migration does not force RLS, so the
application login is unchanged. To enforce isolation for the application, give
it a login that is a member of `drishya_app` and set `drishya.site_id` in
`get_conn()` from the request's site.

SQLite has no roles or row-level security. `0008` does nothing there.

Indexes cover time, tag and asset searches within a site, incident status, replay position and selected history tables. The portable schema stores UTC ISO timestamps and serialized JSON as text. PostgreSQL ingestion locks the site row during insertion and stream allocation. This trades throughput on a busy site for ordered commits. Profile before increasing producer concurrency.

## Upgrade procedure

1. Stop writers, inventory each site's record totals and verify the existing schema. Back up credentials separately. On PostgreSQL run `docker compose exec -T postgres pg_dump -U drishya -Fc -f /tmp/before.dump drishya` and `docker compose cp postgres:/tmp/before.dump ./before.dump`. Protect the dump outside source control. For SQLite, stop the application and create a consistent backup with the SQLite backup API.
2. Restore into a separate empty database first. Use `docker compose exec -T postgres createdb -U drishya restore_check` and `docker compose exec -T postgres pg_restore -U drishya --exit-on-error -d restore_check /tmp/before.dump` while the dump is still present, or copy it into the container again. Keep the source volume untouched.
3. Start one backend against the copy with demo seeding disabled. Both engines run Alembic to head. PostgreSQL takes an advisory transaction lock. SQLite uses BEGIN IMMEDIATE. Do not apply the historical SQL scripts on top of this schema.
4. Revision 0001 detects the supplied legacy PostgreSQL users table by its missing token_version column. It archives matching tables under `drishya_legacy_v1` and copies matching columns, converting native values. The unscoped legacy model registry stays archived. SQLite adds missing columns and indexes in place. Existing SQLite primary keys are not rebuilt.
5. Revision 0002 adds site review settings, experimental selections, queue leases and indexes. It marks previously unfinished jobs as failed because the first revision lacked the requester and reporting period. Requeue these manually. Compare counts, timestamps, JSON, sampled IDs, replay rows and relationships. Check the audit trigger and sign in under each role. Old roles carry over automatically only for a single-site database. A trusted administrator must assign ambiguous memberships explicitly. Unscoped historical audit rows are retained outside site views. Rotate legacy passwords.
6. Rehearse a second start and restore test. Only then schedule a separate deployment. For rollback, stop writers, restore the verified snapshot to a fresh database and reconnect the previous application. Reconcile intervening events from source. There is no automatic destructive downgrade.

Custom or partially upgraded databases, orphan references, large installations and historic multi-site records require independent reconciliation. The migration is not a generic cross-engine importer.

### Runtime rollout

For PostgreSQL production the web process refuses the schema-owner login and
requires a migrated database and an inheriting, restricted `drishya_app` login.
Run Alembic (or the Compose `migrate` service) with the maintenance login before
starting the web process. Do not provide that credential to the web container.
For an existing Compose volume, first run `docker compose run --rm migrate`,
then provision a separate PostgreSQL LOGIN role with INHERIT and membership in
`drishya_app`, using psql's `\\password` prompt or your secret manager. Set
`DRISHYA_RUNTIME_DATABASE_URL` to its URL; URL-encode credential components.
Do not grant ownership, CREATEROLE, SUPERUSER, or BYPASSRLS to the runtime login.
No rollback should reintroduce the database owner's credentials into the app.

Application queries bind the active site for each transaction, including pooled
connections. The only unscoped directory reads are site metadata and the
verified login's memberships; tenant data is not visible without a site.

### Upgrading canonical alarm identities

Rehearse migration `0013_canonical_alarm_identity` on a restored backup
before upgrading a deployed database. An old delimiter-based identity may
have let a clearance for one alarm close another alarm's activation. If that
clearance also caused a later repeat to get its own instance ID, the migration
stops and rolls back instead of discarding a referenced instance, moving an
acknowledgement, or inventing a clearance. Review the original events and
audit trail on the rehearsal copy before deciding how to resolve the
ambiguous records. Roll back a completed identity upgrade by restoring the
verified pre-upgrade backup, not by reverting hashes to their old keys.

Mixed histories retain event-stream commit order. An unsequenced event is
replayed between stream events only when its recorded receipt time is
strictly later than every preceding stream receipt and strictly earlier than
every following one for the same canonical alarm. A shared timestamp or
inverted receipts that leave no valid position stop the upgrade. To recheck
ordering for a database already on 0013, rehearse from a pre-0013 backup:
Alembic does not rerun a revision it has already applied.
