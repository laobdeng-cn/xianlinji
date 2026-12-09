"""Inspect WeChat Shop local evidence once, or run an independent alert monitor with --watch."""

import argparse
import logging
import signal
from threading import Event

from sqlalchemy.exc import SQLAlchemyError

from app.db.session import SessionLocal
from app.services.live import utc_now
from app.services.wechat_shop_alerts import POLL_SECONDS, scan_with_heartbeat

log = logging.getLogger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", action="store_true", help="Repeat the alert check until stopped")
    parser.add_argument("--poll", default=POLL_SECONDS, type=int, help="Seconds between checks")
    args = parser.parse_args()
    if args.poll < 1:
        parser.error("Poll interval must be positive")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    stop = Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    while not stop.is_set():
        try:
            counts = scan_with_heartbeat(SessionLocal, utc_now(), args.poll)
            if not args.watch or any(counts[key] for key in ("created", "recovered", "inactive")):
                log.info("WeChat Shop alerts %s", counts)
        except SQLAlchemyError as error:
            log.error("WeChat Shop alert check could not finish (%s)", type(error).__name__)
            if not args.watch:
                return 1
        if not args.watch:
            break
        stop.wait(args.poll)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
