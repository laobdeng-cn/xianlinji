"""Background worker for WeChat subscribe dispatch and expired auth artifact cleanup.

Usage (from backend/):
    python -m app.scripts.consumer_maintenance                 # one bounded pass
    python -m app.scripts.consumer_maintenance --watch         # supervised loop
    python -m app.scripts.consumer_maintenance --health        # verify Redis heartbeat
"""

import argparse
import json
import logging
import sys
import time
from datetime import datetime, timedelta, timezone

from redis.exceptions import RedisError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.cache import redis_client
from app.db.session import SessionLocal
from app.models.consumer_access import ConsumerSession, ConsumerSessionRevocation
from app.models.consumer_phone import ConsumerPhoneChallenge
from app.models.phase4_growth import GiftOrder
from app.services.live_notifications import queue_live_notifications
from app.services.wechat_subscribe import dispatch_pending_subscribe_deliveries

log = logging.getLogger("xianlinji.consumer_maintenance")
HEARTBEAT_KEY = "xianlinji:worker:consumer_maintenance:heartbeat"
HEARTBEAT_TTL_SECONDS = 300


def cleanup_expired_auth_artifacts(
    db: Session,
    *,
    batch_size: int = 500,
    session_retention_days: int = 30,
    now: datetime | None = None,
) -> dict[str, int]:
    """Safely purge expired revocations, OTP challenges, and stale session records in bounded batches."""
    current = now or datetime.now(timezone.utc)
    session_cutoff = current - timedelta(days=session_retention_days)

    revocation_ids = select(ConsumerSessionRevocation.token_id).where(
        ConsumerSessionRevocation.expires_at <= current,
    ).order_by(ConsumerSessionRevocation.expires_at).limit(batch_size).with_for_update(skip_locked=True)
    deleted_revocations = db.execute(
        delete(ConsumerSessionRevocation).where(ConsumerSessionRevocation.token_id.in_(revocation_ids))
    ).rowcount or 0

    challenge_ids = select(ConsumerPhoneChallenge.id).where(
        ConsumerPhoneChallenge.expires_at <= current,
    ).order_by(ConsumerPhoneChallenge.expires_at).limit(batch_size).with_for_update(skip_locked=True)
    deleted_challenges = db.execute(
        delete(ConsumerPhoneChallenge).where(ConsumerPhoneChallenge.id.in_(challenge_ids))
    ).rowcount or 0

    session_ids = select(ConsumerSession.token_id).where(
        ConsumerSession.expires_at <= session_cutoff,
    ).order_by(ConsumerSession.expires_at).limit(batch_size).with_for_update(skip_locked=True)
    deleted_sessions = db.execute(
        delete(ConsumerSession).where(ConsumerSession.token_id.in_(session_ids))
    ).rowcount or 0

    db.commit()
    return {
        "revocations_deleted": int(deleted_revocations),
        "challenges_deleted": int(deleted_challenges),
        "sessions_deleted": int(deleted_sessions),
    }


def record_heartbeat(stats: dict) -> None:
    payload = json.dumps({
        "at": datetime.now(timezone.utc).isoformat(),
        "stats": stats,
    }, ensure_ascii=False)
    try:
        redis_client.set(HEARTBEAT_KEY, payload, ex=HEARTBEAT_TTL_SECONDS)
    except RedisError:
        log.warning("Failed to write consumer_maintenance heartbeat to Redis")


def check_heartbeat() -> bool:
    try:
        return bool(redis_client.get(HEARTBEAT_KEY))
    except RedisError:
        return False


def expire_unclaimed_gifts(db: Session, *, batch_size: int = 100, now: datetime | None = None) -> int:
    """Release reserved inventory and presale quota for expired unclaimed GiftOrder rows."""
    from app.api.v1.routes.gifts_presale import _restore_gift_inventory

    current = now or datetime.now(timezone.utc)
    expired_rows = db.scalars(
        select(GiftOrder)
        .where(GiftOrder.status == "pending_claim", GiftOrder.expires_at <= current)
        .order_by(GiftOrder.expires_at)
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    ).all()
    count = 0
    for gift in expired_rows:
        _restore_gift_inventory(db, gift)
        gift.status = "expired"
        count += 1
    if count:
        db.commit()
    return count


def run_once(
    *,
    dispatch_limit: int = 50,
    cleanup_batch: int = 500,
    session_retention_days: int = 30,
) -> dict:
    with SessionLocal() as db:
        live_queued = queue_live_notifications(db)
        dispatch = dispatch_pending_subscribe_deliveries(db, limit=dispatch_limit)
        gifts_expired = expire_unclaimed_gifts(db, batch_size=min(cleanup_batch, 200))
        cleanup = cleanup_expired_auth_artifacts(
            db, batch_size=cleanup_batch, session_retention_days=session_retention_days,
        )
    stats = {"live_queued": live_queued, "dispatch": dispatch, "gifts_expired": gifts_expired, "cleanup": cleanup}
    record_heartbeat(stats)
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="WeChat subscribe dispatch and expired auth cleanup worker")
    parser.add_argument("--watch", action="store_true", help="Run continuously as a supervised worker")
    parser.add_argument("--interval", type=int, default=60, help="Seconds between passes in --watch mode (>= 10)")
    parser.add_argument("--dispatch-limit", type=int, default=50, help="Max subscribe messages per pass (1..200)")
    parser.add_argument("--cleanup-batch", type=int, default=500, help="Max expired rows per table per pass (1..2000)")
    parser.add_argument("--retention-days", type=int, default=30, help="Retention days for expired sessions (>= 1)")
    parser.add_argument("--health", action="store_true", help="Exit 0 if worker heartbeat is fresh, 1 otherwise")
    args = parser.parse_args()

    if args.health:
        sys.exit(0 if check_heartbeat() else 1)
    if args.interval < 10:
        parser.error("--interval must be >= 10")
    if not 1 <= args.dispatch_limit <= 200:
        parser.error("--dispatch-limit must be 1..200")
    if not 1 <= args.cleanup_batch <= 2000:
        parser.error("--cleanup-batch must be 1..2000")
    if args.retention_days < 1:
        parser.error("--retention-days must be >= 1")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    from app.core.config import enforce_production_safety
    enforce_production_safety()
    while True:
        try:
            stats = run_once(
                dispatch_limit=args.dispatch_limit,
                cleanup_batch=args.cleanup_batch,
                session_retention_days=args.retention_days,
            )
            log.info("consumer_maintenance pass complete: %s", json.dumps(stats, ensure_ascii=False))
        except Exception:
            log.exception("consumer_maintenance pass failed")
        if not args.watch:
            break
        try:
            time.sleep(args.interval)
        except KeyboardInterrupt:
            break


if __name__ == "__main__":
    main()
