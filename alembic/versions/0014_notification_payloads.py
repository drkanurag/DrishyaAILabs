"""Persist inbox payloads in the notification delivery outbox.

Revision ID: 0014_notification_payloads
Revises: 0013_canonical_alarm_identity
"""

from alembic import op
import sqlalchemy as sa

revision = "0014_notification_payloads"
down_revision = "0013_canonical_alarm_identity"
branch_labels = None
depends_on = None


def _add_missing(table: str, columns: list[sa.Column]) -> None:
    existing = {item["name"] for item in sa.inspect(op.get_bind()).get_columns(table)}
    for column in columns:
        if column.name not in existing:
            op.add_column(table, column)
            existing.add(column.name)


def upgrade() -> None:
    _add_missing(
        "notifications",
        [
            sa.Column("resource_type", sa.String(64)),
            sa.Column("resource_id", sa.String(128)),
        ],
    )
    _add_missing(
        "notification_deliveries",
        [
            sa.Column("inbox_category", sa.String(64)),
            sa.Column("priority", sa.String(32)),
            sa.Column("message", sa.Text()),
            sa.Column("resource_type", sa.String(64)),
            sa.Column("resource_id", sa.String(128)),
            sa.Column(
                "needs_review", sa.Boolean(), nullable=False, server_default=sa.false()
            ),
        ],
    )
    op.execute(
        sa.text(
            """UPDATE notification_deliveries AS d SET
                 inbox_category=(SELECT n.category FROM notifications n
                   WHERE n.notification_id=d.delivery_id AND n.site_id=d.site_id
                     AND n.recipient_username=d.recipient),
                 priority=(SELECT n.priority FROM notifications n
                   WHERE n.notification_id=d.delivery_id AND n.site_id=d.site_id
                     AND n.recipient_username=d.recipient),
                 message=(SELECT n.message FROM notifications n
                   WHERE n.notification_id=d.delivery_id AND n.site_id=d.site_id
                     AND n.recipient_username=d.recipient),
                 resource_type=(SELECT n.resource_type FROM notifications n
                   WHERE n.notification_id=d.delivery_id AND n.site_id=d.site_id
                     AND n.recipient_username=d.recipient),
                 resource_id=(SELECT n.resource_id FROM notifications n
                   WHERE n.notification_id=d.delivery_id AND n.site_id=d.site_id
                     AND n.recipient_username=d.recipient)
               WHERE EXISTS (SELECT 1 FROM notifications n
                   WHERE n.notification_id=d.delivery_id AND n.site_id=d.site_id
                     AND n.recipient_username=d.recipient)"""
        )
    )
    index_names = {
        index["name"]
        for index in sa.inspect(op.get_bind()).get_indexes(
            "sagd_historical_alarm_records"
        )
    }
    if "idx_sagd_site_import_time" not in index_names:
        if op.get_bind().dialect.name == "postgresql":
            with op.get_context().autocommit_block():
                op.create_index(
                    "idx_sagd_site_import_time",
                    "sagd_historical_alarm_records",
                    ["site_id", "import_id", "occurred_at", "row_hash"],
                    postgresql_concurrently=True,
                )
        else:
            op.create_index(
                "idx_sagd_site_import_time",
                "sagd_historical_alarm_records",
                ["site_id", "import_id", "occurred_at", "row_hash"],
            )
    op.execute(
        sa.text(
            """UPDATE notification_deliveries SET status='FAILED',
                 needs_review=TRUE,
                 last_error='Legacy delivery payload unavailable; manual review required'
               WHERE message IS NULL"""
        )
    )
    op.execute(
        sa.text(
            """INSERT INTO audit_logs
                 (audit_id,site_id,actor,role_name,action,resource_type,resource_id,details,created_at)
               SELECT 'legacy-review:' || d.delivery_id,d.site_id,'system','system',
                      'NOTIFICATION_REVIEW_REQUIRED','notification_delivery',d.delivery_id,
                      '{"reason":"legacy_payload_unavailable"}',CURRENT_TIMESTAMP
               FROM notification_deliveries d
               WHERE d.needs_review=TRUE AND d.message IS NULL
                 AND NOT EXISTS (SELECT 1 FROM audit_logs a
                   WHERE a.action='NOTIFICATION_REVIEW_REQUIRED'
                     AND a.resource_id=d.delivery_id)"""
        )
    )


def downgrade() -> None:
    # Payload is the durable source for pending/retryable deliveries. Removing it
    # would make those deliveries unrecoverable, so this migration is forward-only.
    raise RuntimeError("notification payload migration is forward-only")
