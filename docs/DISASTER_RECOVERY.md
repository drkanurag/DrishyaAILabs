# Disaster recovery plan

## Recovery targets

These are planning targets, not measured or achieved production results:

- Target RPO: 15 minutes for alarm events and 24 hours for a full database restore.
- Target RTO: 4 hours for the application and 8 hours for full service.

No production backup inventory, retention schedule, WAL archive, key custody,
restore rehearsal, or production RPO/RTO has been verified for this branch.
Production recovery readiness therefore remains unestablished.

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

GitHub Actions runs this isolated fixture drill on branch validation and
weekly. On PostgreSQL 16.2 against the schema at `242cb90`, one local run
measured a **0.279 s synthetic recovery-point lag**, with **one committed
fixture marker absent**, and **0.417 s** for authentication, restore and
validation against a pre-provisioned target. On the later schema rehearsal at
`37a24bb`, the local measurements were **0.257 s** lag (one post-snapshot
fixture marker unavailable) and **0.383 s** for recovery and validation. The
branch CI run measured **0.157 s** lag and **0.261 s** for restore and
validation. Each number describes that synthetic fixture run only. None is a
production RPO or RTO result, and none demonstrates that the planning targets
above have been met.

The latest branch run at `2944ca8` measured **0.179 s** synthetic recovery
lag (one committed fixture marker absent) and **0.271 s** restore and validation
time against a pre-provisioned target. This is also fixture-only evidence.

At branch commit `83e1aba`, CI run [49345590808](https://github.com/drkanurag/DrishyaAILabs/actions/runs/49345590808)
passed the recovery workflow. Recovery run
[49345590835](https://github.com/drkanurag/DrishyaAILabs/actions/runs/49345590835)
measured **0.182 s** synthetic lag with one fixture marker absent and **0.402 s**
for restore validation on a pre-provisioned target. These results describe the
fixture and test setup only; they do not establish production backup readiness,
production RPO/RTO, or achievement of the planning targets above.

The timing excludes cluster provisioning, production archive transfer, WAL
replay at representative volume, application restart and traffic recovery. The
drill reads no configured production database, backup or key. Production
readiness still requires evidence of offsite encrypted backups, independently
managed keys and roles, retention and point-in-time recovery, and authorized
representative-size restore and service recovery drills.

## Status in this branch

P1-015 remains **IN_PROGRESS**. The automated encrypted restore workflow and
the PostgreSQL migration/integration tests exercise disposable synthetic
fixtures. They do not validate actual production backup creation, retention,
offsite replication, key access, point-in-time recovery or recovery of the full
service. The measured sub-second synthetic lag and restore durations above are
test-fixture measurements only. The 15-minute/24-hour RPO and 4-hour/8-hour RTO
figures remain targets, not achieved results.

The current branch adds Alembic revision `0014_notification_payloads`; a
production recovery rehearsal must use an isolated restore and apply
`alembic upgrade head` before validating inbox delivery, site isolation and
audit history. No production backup, historical data or production key was used
for the local tests documented in `docs/V5_2_IMPLEMENTATION_TRACKER.md`.
