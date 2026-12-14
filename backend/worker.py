"""Independent durable job worker; web-only installations may share the sweep."""

import logging
import time

from backend.api.routes import workspace
from backend.core.database import get_conn, init_database
from backend.services import dataset_jobs
from backend.services.notifications import deliver_inbox_batch

logger = logging.getLogger(__name__)


def sweep_notifications():
    with get_conn(site_directory=True) as db:
        sites = db.execute("SELECT site_id FROM sites ORDER BY site_id").fetchall()
    for row in sites:
        try:
            deliver_inbox_batch(row["site_id"])
        except Exception:
            logger.error("notification_site_recovery_unavailable")


def run_sweep():
    for name, sweep in (
        ("reports", workspace.recover_reports),
        ("datasets", dataset_jobs.sweep),
        ("notifications", sweep_notifications),
    ):
        try:
            sweep()
        except Exception:
            logger.error("%s_sweep_unavailable", name)


def main():
    logging.basicConfig(level=logging.INFO)
    init_database()
    while True:
        run_sweep()
        time.sleep(10)


if __name__ == "__main__":
    main()
