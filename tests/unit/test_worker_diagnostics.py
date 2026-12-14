from backend import worker


def test_sweep_records_progress_and_degraded_state(monkeypatch):
    monkeypatch.setattr(worker.settings, "REDIS_URL", None)
    monkeypatch.setattr(worker, "_heartbeat", None)
    monkeypatch.setattr(worker.time, "time", lambda: 1_700_000_000)

    def assert_running():
        assert worker.heartbeat_status()["state"] == "running"

    def fail():
        raise RuntimeError("private error not returned")

    monkeypatch.setattr(worker.workspace, "recover_reports", assert_running)
    monkeypatch.setattr(worker.dataset_jobs, "sweep", fail)
    monkeypatch.setattr(worker, "sweep_notifications", assert_running)
    assert worker.heartbeat_status()["state"] == "unknown"
    worker.run_sweep()
    status = worker.heartbeat_status()
    assert status == {
        "state": "degraded",
        "source": "process",
        "last_progress_utc": "2023-11-14T22:13:20+00:00",
    }
    monkeypatch.setattr(worker.time, "time", lambda: 1_700_000_091)
    assert worker.heartbeat_status()["state"] == "stale_progress"
    assert worker.heartbeat_status(shared=True)["state"] == "unknown"
