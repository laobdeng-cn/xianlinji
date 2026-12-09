"""Current documents and scoped consent records."""

from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models.consumer_access import ConsumerPolicyConsent, ConsumerPolicyDocument


def current_query():
    latest = (select(ConsumerPolicyDocument.kind, func.max(ConsumerPolicyDocument.effective_at).label("effective_at"))
              .where(ConsumerPolicyDocument.effective_at <= func.now())
              .group_by(ConsumerPolicyDocument.kind).subquery())
    return select(ConsumerPolicyDocument).join(latest, and_(
        ConsumerPolicyDocument.kind == latest.c.kind, ConsumerPolicyDocument.effective_at == latest.c.effective_at,
    )).order_by(ConsumerPolicyDocument.kind.desc())


def current_versions(db: Session) -> dict[str, str]:
    return dict(db.execute(current_query().with_only_columns(
        ConsumerPolicyDocument.kind, ConsumerPolicyDocument.version,
    )).all())


def consent_records(db: Session, user_id: UUID):
    return db.scalars(select(ConsumerPolicyConsent).where(ConsumerPolicyConsent.user_id == user_id)
                      .order_by(ConsumerPolicyConsent.accepted_at.desc(), ConsumerPolicyConsent.kind,
                                ConsumerPolicyConsent.version)).all()


def requires_consent(db: Session, user_id: UUID) -> bool:
    active = current_versions(db)
    if not active:
        return False
    accepted = set(db.execute(select(ConsumerPolicyConsent.kind, ConsumerPolicyConsent.version)
                             .where(ConsumerPolicyConsent.user_id == user_id)).all())
    return not accepted.issuperset(active.items())


def consent_status(db: Session, user_id: UUID):
    documents = db.scalars(current_query()).all()
    records = consent_records(db, user_id)
    accepted = {(item.kind, item.version) for item in records}
    return {
        "documents": documents,
        "records": records,
        "required": any((item.kind, item.version) not in accepted for item in documents),
    }
