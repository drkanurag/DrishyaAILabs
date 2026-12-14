# Disaster recovery plan

## Objectives

- Recovery Point Objective: 15 minutes for alarm events, 24 hours for full database.
- Recovery Time Objective: 4 hours for the application, 8 hours for full service.

## Backups

- PostgreSQL: nightly full backup plus write-ahead log archiving where supported.
- Application configuration and secrets: stored outside the repository, rotated on a schedule.
- Audit records: retained in a protected store with a longer retention than operational data.

## Restore

1. Restore the database to an isolated environment first.
2. Run `alembic upgrade head` to apply pending migrations.
3. Run `scripts/verify_all.sh` (Python gates) against the restored database.
4. Start the application in read-only validation mode.
5. Confirm alarm counts, site isolation and audit triggers before reopening writes.

## Failure handling

- Redis failure: the application continues with in-memory rate limiting; SSE reconnects with cursor expiry handled safely.
- Backend worker failure: the load balancer routes around the failed worker; events are replayed from the cursor.
- Database failover: read replicas serve reads; writes queue until the primary returns.
- SSE cursor expiry: clients re-establish from the last acknowledged event id.

## Testing

Recovery is rehearsed in an isolated environment only. Production data is never used for a test restore.
