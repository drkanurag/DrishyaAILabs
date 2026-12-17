from copy import deepcopy
from types import SimpleNamespace

from backend.api.routes import historical


class DB:
    def __init__(self, site_revisions):
        self.conn = SimpleNamespace(engine=object())
        self.site_revisions = site_revisions

    def execute(self, query, args):
        assert "sagd_active_revisions" in query
        scoped = self.site_revisions.get(args[0])
        return SimpleNamespace(
            fetchone=lambda: {"active_import_id": scoped} if scoped else None
        )


def test_overview_cache_pins_revision_and_isolates_sites_and_filters(monkeypatch):
    db = DB({"a": "r1", "b": "r1"})
    calls = []

    def load(db, filters):
        key = (filters.site_id, filters.revision_id, filters.tag)
        calls.append(key)
        return {"data": [key]}

    monkeypatch.setattr(historical.analytics, "overview", load)
    historical._overview_cache.clear()
    expected = historical._cached_overview(
        db, historical.analytics.Filter("a", tag="data")
    )
    copy = deepcopy(expected)
    expected["data"].clear()
    assert (
        historical._cached_overview(db, historical.analytics.Filter("a", tag="data"))
        == copy
    )
    historical._cached_overview(db, historical.analytics.Filter("b", tag="data"))
    historical._cached_overview(db, historical.analytics.Filter("a"))
    db.site_revisions["a"] = "r2"
    historical._cached_overview(db, historical.analytics.Filter("a", tag="data"))
    assert calls == [
        ("a", "r1", "data"),
        ("b", "r1", "data"),
        ("a", "r1", None),
        ("a", "r2", "data"),
    ]
