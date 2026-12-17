from datetime import datetime

from backend.services.sagd_import import row_hash


def test_row_hash_uses_structured_serialization_for_delimiters_and_unicode():
    timestamp = datetime(2026, 12, 17, 12, 0)
    first = row_hash(timestamp, "tag", 1, "group|type", "value")
    second = row_hash(timestamp, "tag", 1, "group", "type|value")

    assert first != second
    assert row_hash(timestamp, "?|??", 2, "??", "??") == row_hash(
        timestamp, "?|??", 2, "??", "??"
    )


def test_row_hash_preserves_null_like_values_and_repeated_rows():
    timestamp = datetime(2026, 12, 17, 12, 0)

    assert row_hash(timestamp, "None", 1, "group", "type") != row_hash(
        timestamp, "", 1, "group", "type"
    )
    assert row_hash(timestamp, "tag", 1, "group", "type") == row_hash(
        timestamp, "tag", 1, "group", "type"
    )
