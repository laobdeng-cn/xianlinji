"""Run a bounded WeChat Shop sync or a supervised periodic worker."""

import argparse
import logging
import signal
from threading import Event
from uuid import UUID

from fastapi import HTTPException

from app.db.session import SessionLocal
from app.services.wechat_shop_settlement_queue import SETTLEMENT_STREAM
from app.services.wechat_shop_sync import DEFAULT_SYNC_INTERVAL, KINDS, sync_once
from app.services.wechat_shop_worker import run_due

log = logging.getLogger(__name__)


def _pull_store(store_id: UUID, kinds: tuple[str, ...], max_batches: int) -> int:
    failed = False
    for kind in kinds:
        try:
            for _ in range(max_batches):
                with SessionLocal() as db:
                    progress = sync_once(db, store_id, kind)
                if progress["phase"] != "pending":
                    break
        except HTTPException as error:
            print(f"{kind}: HTTP {error.status_code} {error.detail}")
            failed = True
            continue
        print(f"{kind}: {progress['phase']}, checkpoint {progress['checkpoint']}, "
              f"records read {progress['processed']}, reason {progress['error'] or '-'}")
        failed |= progress["phase"] == "failed"
    return int(failed)


def _watch(kinds: tuple[str, ...], interval: int, max_batches: int, poll_seconds: int) -> int:
    stop = Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    log.info("WeChat Shop sync worker started (streams=%s interval=%ss poll=%ss)", ",".join(kinds), interval, poll_seconds)
    while not stop.is_set():
        result = run_due(kinds=kinds, interval=interval, max_batches=max_batches, poll_seconds=poll_seconds, stop=stop)
        if result["batches"] or result["failed"]:
            log.info("WeChat Shop sync pass finished (batches=%s failures=%s)", result["batches"], result["failed"])
        stop.wait(poll_seconds)
    log.info("WeChat Shop sync worker stopped")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store_id", nargs="?", type=UUID, help="Local store UUID for a manual pull")
    parser.add_argument("--watch", action="store_true", help="Poll due streams for all verified shops")
    parser.add_argument("--kind", choices=(*KINDS, SETTLEMENT_STREAM, "all"), default="all")
    parser.add_argument("--max-batches", type=int, help="Maximum batches per stream in a pass")
    parser.add_argument("--interval", type=int, default=DEFAULT_SYNC_INTERVAL, help="Seconds between completed automatic runs")
    parser.add_argument("--poll", type=int, default=15, help="Seconds between automatic worker scans")
    args = parser.parse_args()
    if args.watch == (args.store_id is not None):
        parser.error("Specify a store UUID for a manual pull or use --watch for automatic sync")
    if args.interval < 1 or args.poll < 1 or (args.max_batches is not None and args.max_batches < 1):
        parser.error("Interval, poll and max-batches must be positive")
    kinds = KINDS if args.kind == "all" else (args.kind,)
    if not args.watch:
        if args.kind == SETTLEMENT_STREAM:
            parser.error("Use --watch for the settlement queue and use the settlement workbench to queue a date range")
        return _pull_store(args.store_id, kinds, args.max_batches or 20)
    if args.kind == "all":
        kinds = (*kinds, SETTLEMENT_STREAM)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return _watch(kinds, args.interval, args.max_batches or 2, args.poll)


if __name__ == "__main__":
    raise SystemExit(main())
