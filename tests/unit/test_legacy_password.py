import base64
import hashlib
import secrets

from backend.core.security import verify_password


def test_legacy_password_verification():
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", b"test-password", salt, 100000)
    stored = "$".join(base64.b64encode(value).decode() for value in (salt, digest))
    assert verify_password("test-password", stored)
    assert not verify_password("wrong-password", stored)
