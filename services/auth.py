"""Fail-closed service-token guard for the deprecated stateless prediction services.

The canonical, authenticated, site-scoped, rate-limited prediction API lives in
``backend/services/prediction_service.py`` (served by ``backend/app/main.py``).
These legacy standalone services are kept only for backwards compatibility and
refuse requests unless ``DRISHYA_LEGACY_SERVICES_TOKEN`` is explicitly configured
and matched via constant-time comparison.
"""

from __future__ import annotations

import hmac
import os

from fastapi import Header, HTTPException


def require_legacy_service_token(
    x_service_token: str | None = Header(default=None, alias="X-Service-Token"),
) -> None:
    expected = os.getenv("DRISHYA_LEGACY_SERVICES_TOKEN", "")
    if not expected:
        raise HTTPException(
            status_code=503,
            detail=(
                "Legacy prediction services are disabled. Use the main authenticated "
                "backend API (/api/v1/predictions/*), or set DRISHYA_LEGACY_SERVICES_TOKEN."
            ),
        )
    if not x_service_token or not hmac.compare_digest(x_service_token, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing service token")
