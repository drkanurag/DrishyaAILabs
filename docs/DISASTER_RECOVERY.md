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

### Automated synthetic encrypted backup verification

`scripts/verify_encrypted_backup.sh` creates two disposable PostgreSQL 16
clusters on random loopback ports with temporary SCRAM credentials. It runs the
application migrations, produces an authenticated encrypted fixture backup with
a fresh key, rejects wrong-key and truncated ciphertext, and restores to the
second cluster without writing a plaintext dump to disk. It verifies the
migration revision, fixture site/alarm/audit records, restricted-role site
isolation and audit immutability. All temporary credentials, clusters, and the
backup are removed when the drill exits. No configured database, production
backup, or production keys are read. The test is bounded to a small fixture and
is not a production backup program.

Run on Linux as a non-root user with Python dependencies from
`docker/runtime.txt` plus `cryptography==50.0.0`, OpenSSL and PostgreSQL 16
server/client binaries on PATH (or set `PGBIN` to their directory):

```sh
scripts/verify_encrypted_backup.sh
```

GitHub Actions runs the drill on branch validation and weekly. In the local
PostgreSQL 16.2 rehearsal against the schema at `242cb90`, the recovered marker
preceded the simulated outage by **0.279 s** and **one committed fixture marker**
was absent. Authentication, restore and validation took **0.417 s** against a
pre-provisioned target. These are measurements for this fixture, not production
RPO/RTO guarantees. The restore timing excludes cluster provisioning, archive
transfer, WAL replay, application restart and traffic recovery. Production
requires offsite encrypted backups, independently managed keys/roles, real
retention/PITR validation and authorized representative-size recovery drills.
