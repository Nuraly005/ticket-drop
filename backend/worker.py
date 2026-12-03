"""Module 4: expired-hold sweeper. Safe in multiple replicas (FOR UPDATE SKIP LOCKED)."""
import logging
import os
import signal
import time

import psycopg

import orders_service
from db import get_conn

log = logging.getLogger("worker")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

BATCH_SIZE = int(os.getenv("WORKER_BATCH_SIZE", "50"))
INTERVAL_SECONDS = float(os.getenv("WORKER_INTERVAL_SECONDS", "5"))

_running = True

def _stop(signum, frame):
    global _running
    _running = False
    log.info("received signal %s, stopping", signum)

def expire_batch() -> int:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id FROM holds "
            "WHERE status = 'active' AND expires_at <= now() "
            "ORDER BY expires_at "
            "LIMIT %s "
            "FOR UPDATE SKIP LOCKED",
            (BATCH_SIZE,),
        ).fetchall()
        if not rows:
            return 0
        released = 0
        for (hold_id,) in rows:
            if orders_service.release_hold(conn, hold_id, "expired"):
                released += 1
        log.info("expired %s holds (claimed %s)", released, len(rows))
        return released

def main():
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    log.info("worker started: batch=%s interval=%ss", BATCH_SIZE, INTERVAL_SECONDS)
    while _running:
        try:
            expire_batch()
        except psycopg.OperationalError as exc:
            log.warning("database unavailable, retry: %s", exc)
        except Exception:
            log.exception("unexpected error")
        time.sleep(INTERVAL_SECONDS)
    log.info("worker stopped")

if __name__ == "__main__":
    main()
