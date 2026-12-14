"""Interactive first-administrator provisioning. Never accepts passwords in argv."""

import uuid
from datetime import datetime, timezone
from getpass import getpass

from backend.app.config import settings
from backend.core.database import get_conn, init_database, record_audit
from backend.core.security import hash_password


def main():
    init_database(administration=True)
    user = input("Administrator username ").strip()
    site = input("Site code ").strip()
    name = input("Plant name ").strip()
    pwd = getpass("Passphrase (16+ characters) ")
    if (
        len(pwd) < 16
        or not site
        or not name
        or not user
        or not site.replace("-", "").replace("_", "").isalnum()
    ):
        raise SystemExit("Invalid account or site")
    with get_conn() as db:
        if db.conn.dialect.name == "postgresql":
            db.execute("LOCK TABLE users IN EXCLUSIVE MODE")
        if db.execute("SELECT user_id FROM users LIMIT 1").fetchone():
            raise SystemExit("Already initialized")
        now = datetime.now(timezone.utc).isoformat()
        uid = str(uuid.uuid4())
        db.execute(
            "INSERT INTO sites(site_id,name,environment,created_at) VALUES(:p0,:p1,:p2,:p3)",
            (site, name, settings.ENVIRONMENT, now),
        )
        db.execute(
            "INSERT INTO users(user_id,username,full_name,role_name,password_hash,created_at) VALUES(:p0,:p1,:p1,'admin',:p2,:p3)",
            (uid, user, hash_password(pwd), now),
        )
        db.execute(
            "INSERT INTO memberships(user_id,site_id,role_name) VALUES(:p0,:p1,'admin')",
            (uid, site),
        )
        record_audit(db, user, "admin", "BOOTSTRAP", "user", uid, site_id=site)


if __name__ == "__main__":
    main()
