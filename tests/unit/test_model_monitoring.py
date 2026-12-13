from backend.services.prediction_service import model_status


def test_model_status_reports_disabled_and_unavailable_first():
    assert (
        model_status(
            enabled=False,
            available=False,
            verified_samples=100,
            minimum_samples=5,
            degradation=True,
        )
        == "MODEL_DISABLED"
    )
    assert (
        model_status(
            enabled=True,
            available=False,
            verified_samples=100,
            minimum_samples=5,
            degradation=True,
        )
        == "MODEL_UNAVAILABLE"
    )


def test_unverified_counts_are_not_drift_evidence():
    assert (
        model_status(
            enabled=True,
            available=True,
            verified_samples=0,
            minimum_samples=5,
            degradation=None,
        )
        == "INSUFFICIENT_VERIFIED_DATA"
    )


def test_status_requires_an_evaluated_degradation_result():
    assert (
        model_status(
            enabled=True,
            available=True,
            verified_samples=10,
            minimum_samples=5,
            degradation=None,
        )
        == "NOT_EVALUATED"
    )
    assert (
        model_status(
            enabled=True,
            available=True,
            verified_samples=10,
            minimum_samples=5,
            degradation=False,
        )
        == "NO_MEASURED_DEGRADATION"
    )
    assert (
        model_status(
            enabled=True,
            available=True,
            verified_samples=10,
            minimum_samples=5,
            degradation=True,
        )
        == "PERFORMANCE_DEGRADATION"
    )
