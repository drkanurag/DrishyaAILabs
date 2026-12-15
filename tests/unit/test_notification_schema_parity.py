from backend.core.models import Notification, NotificationRead
from database.schema_v1 import notification_reads, notifications


def test_notification_orm_matches_canonical_inbox_and_read_tables():
    assert set(notifications.columns.keys()) <= set(
        Notification.__table__.columns.keys()
    )
    assert set(Notification.__table__.columns.keys()) == {
        *notifications.columns.keys(),
        "recipient_username",
        "resource_type",
        "resource_id",
    }
    assert set(NotificationRead.__table__.columns.keys()) == set(
        notification_reads.columns.keys()
    )
    assert "title" not in Notification.__table__.columns
    assert "is_read" not in Notification.__table__.columns
