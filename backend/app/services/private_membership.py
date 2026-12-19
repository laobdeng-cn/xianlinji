"""Private-domain membership invitation codes, limited quotas, instant activation, and member-only gate."""

from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.consumer_membership import ConsumerMembership, MemberInviteCode, MemberInviteRedemption
from app.models.coupon import CouponCampaign
from app.models.user import User
from app.services.consumer_points import active_member, award_bonus_points, lock_wallet
from app.services.coupons import issue_campaign_coupon_to_user

_CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
_CODE_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9-]{3,23}$")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_invite_code(raw: str) -> str:
    return (raw or "").strip().upper().replace(" ", "")


def validate_code_format(code: str) -> str:
    cleaned = normalize_invite_code(code)
    if not _CODE_PATTERN.fullmatch(cleaned):
        raise HTTPException(422, "邀请码格式不正确，请输入 4-24 位字母、数字或连字符")
    return cleaned


def generate_invite_code(db: Session, *, prefix: str = "ZRGG") -> str:
    clean_prefix = re.sub(r"[^A-Z0-9]", "", prefix.upper())[:8]
    for _ in range(20):
        suffix = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(6))
        candidate = f"{clean_prefix}-{suffix}" if clean_prefix else suffix
        if db.scalar(select(MemberInviteCode.id).where(MemberInviteCode.code == candidate)) is None:
            return candidate
    raise HTTPException(500, "生成邀请码失败，请重试")


def is_active_member(db: Session, user_id: UUID, now: datetime | None = None) -> bool:
    return active_member(db, user_id, now or utc_now())


def membership_status(row: ConsumerMembership | None, now: datetime | None = None) -> str:
    now = now or utc_now()
    if row is None:
        return "inactive"
    if row.status == "suspended":
        return "suspended"
    if row.expires_at > now:
        return "active"
    return "expired"


def require_private_member_access(db: Session, user: User | None, *, action_label: str = "使用此功能") -> None:
    """Enforce private membership gate when PRIVATE_MEMBERSHIP_GATE_ENABLED=true."""
    settings = get_settings()
    if not settings.private_membership_gate_enabled:
        return
    if user is None:
        raise HTTPException(
            status_code=401,
            detail={
                "code": "membership_login_required",
                "message": f"自戎贡耕为会员推荐邀请制，请先登录并凭邀请码开通会员后再{action_label}",
            },
            headers={"WWW-Authenticate": "Bearer"},
        )
    now = utc_now()
    row = db.get(ConsumerMembership, user.id)
    status = membership_status(row, now)
    if status == "active":
        return
    if status == "suspended":
        raise HTTPException(
            status_code=403,
            detail={
                "code": "membership_suspended",
                "message": "您的会员资格当前已被暂停，请联系专属管家或平台处理",
            },
        )
    raise HTTPException(
        status_code=403,
        detail={
            "code": "membership_required",
            "message": f"自戎贡耕仅限受邀会员{action_label}，请先输入有效邀请码开通会员",
        },
    )


def _default_invite_coupon_ids(db: Session, now: datetime) -> tuple[UUID | None, UUID | None]:
    """Reuse the latest active platform invite code's coupon config as default for new member codes."""
    latest = db.scalar(
        select(MemberInviteCode)
        .where(
            MemberInviteCode.kind == "platform",
            MemberInviteCode.is_active.is_(True),
            MemberInviteCode.welcome_coupon_campaign_id.is_not(None),
        )
        .order_by(MemberInviteCode.created_at.desc())
        .limit(1)
    )
    if latest is not None:
        return latest.welcome_coupon_campaign_id, latest.inviter_coupon_campaign_id
    # Fall back to any active no-threshold platform coupon campaign if present.
    fallback = db.scalar(
        select(CouponCampaign.id)
        .where(
            CouponCampaign.scope_type == "all",
            CouponCampaign.minimum_cents == 0,
            CouponCampaign.starts_at <= now,
            CouponCampaign.ends_at > now,
        )
        .order_by(CouponCampaign.created_at.desc())
        .limit(1)
    )
    return fallback, fallback


def ensure_personal_invite_code(db: Session, user_id: UUID, now: datetime | None = None) -> MemberInviteCode | None:
    """Ensure an active member owns one personal invite code governed by their invite_quota."""
    now = now or utc_now()
    existing = db.scalar(
        select(MemberInviteCode).where(
            MemberInviteCode.kind == "member",
            MemberInviteCode.owner_user_id == user_id,
        )
    )
    if existing is not None:
        return existing
    # Serialize first-time creation on the member's row to prevent concurrent GET IntegrityError 500s.
    membership = db.scalar(
        select(ConsumerMembership).where(ConsumerMembership.user_id == user_id).with_for_update()
    )
    if membership is None or membership.status != "active" or membership.expires_at <= now:
        return None
    existing = db.scalar(
        select(MemberInviteCode).where(
            MemberInviteCode.kind == "member",
            MemberInviteCode.owner_user_id == user_id,
        )
    )
    if existing is not None:
        return existing
    settings = get_settings()
    welcome_cid, inviter_cid = _default_invite_coupon_ids(db, now)
    user = db.get(User, user_id)
    owner_name = (user.nickname or "自戎会员").strip()[:20] if user else "自戎会员"
    code = MemberInviteCode(
        code=generate_invite_code(db, prefix="ZRGG"),
        kind="member",
        owner_user_id=user_id,
        label=f"{owner_name}的专属邀请码",
        max_uses=max(1, membership.invite_quota),
        used_count=membership.invites_used,
        reward_points=settings.private_invite_welcome_points,
        inviter_reward_points=settings.private_invite_inviter_points,
        welcome_coupon_campaign_id=welcome_cid,
        inviter_coupon_campaign_id=inviter_cid,
        is_active=True,
        created_by_user_id=user_id,
    )
    db.add(code)
    db.flush()
    return code


def _remaining_uses_for_code(db: Session, invite: MemberInviteCode, now: datetime) -> tuple[int, str | None]:
    if not invite.is_active:
        return 0, "该邀请码已停用"
    if invite.expires_at is not None and invite.expires_at <= now:
        return 0, "该邀请码已过期"
    if invite.kind == "member":
        if invite.owner_user_id is None:
            return 0, "推荐人信息异常"
        owner_membership = db.get(ConsumerMembership, invite.owner_user_id)
        if owner_membership is None or owner_membership.status != "active" or owner_membership.expires_at <= now:
            return 0, "推荐人会员资格当前不可用"
        rem = max(0, owner_membership.invite_quota - owner_membership.invites_used)
        if rem <= 0:
            return 0, "该推荐人的邀请名额已用完"
        return rem, None
    rem = max(0, invite.max_uses - invite.used_count)
    if rem <= 0:
        return 0, "该邀请码名额已领完"
    return rem, None


def _coupon_summary(db: Session, campaign_id: UUID | None, now: datetime) -> dict | None:
    if campaign_id is None:
        return None
    row = db.get(CouponCampaign, campaign_id)
    if row is None or not (row.starts_at <= now < row.ends_at):
        return None
    return {
        "id": str(row.id),
        "title": row.title,
        "minimum_cents": row.minimum_cents,
        "discount_cents": row.discount_cents,
        "discount_bps": row.discount_bps,
        "max_discount_cents": row.max_discount_cents,
    }


def _inviter_display_name(db: Session, user_id: UUID | None) -> str | None:
    if user_id is None:
        return None
    user = db.get(User, user_id)
    if user is None:
        return None
    name = (user.nickname or "").strip()
    return name or "自戎贡耕会员"


def preview_invite_code(db: Session, raw_code: str, now: datetime | None = None) -> dict:
    now = now or utc_now()
    settings = get_settings()
    cleaned = normalize_invite_code(raw_code)
    base = {
        "valid": False,
        "code": cleaned,
        "kind": None,
        "label": "",
        "inviter_name": None,
        "remaining_uses": 0,
        "reward_points": 0,
        "inviter_reward_points": 0,
        "welcome_coupon": None,
        "term_days": settings.consumer_membership_days,
        "reason": "邀请码不存在或已失效",
    }
    if not cleaned or not _CODE_PATTERN.fullmatch(cleaned):
        base["reason"] = "请输入有效的 4-24 位邀请码"
        return base
    invite = db.scalar(select(MemberInviteCode).where(MemberInviteCode.code == cleaned))
    if invite is None:
        return base
    remaining, reason = _remaining_uses_for_code(db, invite, now)
    welcome_coupon = _coupon_summary(db, invite.welcome_coupon_campaign_id, now)
    inviter_name = _inviter_display_name(db, invite.owner_user_id) if invite.kind == "member" else "自戎贡耕官方"
    return {
        "valid": reason is None,
        "code": invite.code,
        "kind": invite.kind,
        "label": invite.label,
        "inviter_name": inviter_name,
        "remaining_uses": remaining,
        "reward_points": invite.reward_points,
        "inviter_reward_points": invite.inviter_reward_points if invite.kind == "member" else 0,
        "welcome_coupon": welcome_coupon,
        "term_days": settings.consumer_membership_days,
        "reason": reason,
    }


def redeem_invite_code(db: Session, user: User, raw_code: str, now: datetime | None = None) -> dict:
    """Validate invite code, enforce limited quota atomically, activate membership and issue points/coupons."""
    now = now or utc_now()
    settings = get_settings()
    cleaned = validate_code_format(raw_code)

    invite = db.scalar(
        select(MemberInviteCode).where(MemberInviteCode.code == cleaned).with_for_update()
    )
    if invite is None:
        raise HTTPException(404, "邀请码不存在，请核对后重试")

    # Lock invitee wallet first (or in consistent order) to avoid concurrent double redemptions.
    lock_wallet(db, user.id)
    existing_membership = db.get(ConsumerMembership, user.id)
    if existing_membership is not None:
        if existing_membership.status == "suspended":
            raise HTTPException(403, "您的会员资格当前已被暂停，无法通过邀请码重新开通")
        if existing_membership.expires_at > now:
            raise HTTPException(409, "您已是有效会员，无需重复使用邀请码")

    prior_redemption = db.scalar(
        select(MemberInviteRedemption).where(MemberInviteRedemption.invitee_user_id == user.id)
    )
    if prior_redemption is not None:
        raise HTTPException(409, "您的账号已使用过邀请资格，如需续期请联系专属管家")

    if not invite.is_active:
        raise HTTPException(409, "该邀请码已停用")
    if invite.expires_at is not None and invite.expires_at <= now:
        raise HTTPException(409, "该邀请码已过期")

    inviter_id: UUID | None = None
    inviter_membership: ConsumerMembership | None = None
    if invite.kind == "member":
        if invite.owner_user_id is None:
            raise HTTPException(409, "邀请码推荐人信息异常")
        if invite.owner_user_id == user.id:
            raise HTTPException(409, "不能使用自己的邀请码开通会员")
        inviter_id = invite.owner_user_id
        inviter_membership = db.scalar(
            select(ConsumerMembership).where(ConsumerMembership.user_id == inviter_id).with_for_update()
        )
        if inviter_membership is None or inviter_membership.status != "active" or inviter_membership.expires_at <= now:
            raise HTTPException(409, "推荐人会员资格当前不可用，请更换邀请码")
        if inviter_membership.invites_used >= inviter_membership.invite_quota:
            raise HTTPException(409, "该推荐人的邀请名额已用完，请联系推荐人或平台获取新名额")
    else:
        if invite.used_count >= invite.max_uses:
            raise HTTPException(409, "该邀请码名额已领完")

    # 1. Immediately activate invitee membership with default limited invite quota
    expires_at = now + timedelta(days=settings.consumer_membership_days)
    if existing_membership is None:
        membership = ConsumerMembership(
            user_id=user.id,
            activated_at=now,
            expires_at=expires_at,
            status="active",
            invited_by_user_id=inviter_id,
            invite_code_id=invite.id,
            invite_quota=settings.private_invite_default_quota,
            invites_used=0,
        )
        db.add(membership)
    else:
        membership = existing_membership
        membership.activated_at = now
        membership.expires_at = expires_at
        membership.status = "active"
        membership.invited_by_user_id = inviter_id
        membership.invite_code_id = invite.id
        if membership.invite_quota == 0:
            membership.invite_quota = settings.private_invite_default_quota

    # 2. Consume quota atomically
    invite.used_count += 1
    if inviter_membership is not None:
        inviter_membership.invites_used += 1
        invite.max_uses = max(invite.max_uses, inviter_membership.invite_quota)

    # 3. Record redemption first so we have a stable reference_id for idempotent point grants
    redemption = MemberInviteRedemption(
        invite_code_id=invite.id,
        inviter_user_id=inviter_id,
        invitee_user_id=user.id,
        invitee_points_granted=0,
        inviter_points_granted=0,
    )
    db.add(redemption)
    db.flush()

    # 4. Issue points & no-threshold coupons to invitee (and inviter if member referral)
    invitee_points = 0
    inviter_points = 0
    if settings.consumer_points_enabled:
        if invite.reward_points > 0:
            invitee_points = award_bonus_points(
                db, user.id, invite.reward_points, source_kind="invite_welcome", reference_id=redemption.id, now=now,
            )
        if inviter_id is not None and invite.inviter_reward_points > 0:
            inviter_points = award_bonus_points(
                db, inviter_id, invite.inviter_reward_points, source_kind="invite_referral", reference_id=redemption.id, now=now,
            )

    invitee_claim = issue_campaign_coupon_to_user(db, invite.welcome_coupon_campaign_id, user.id, now)
    inviter_claim = (
        issue_campaign_coupon_to_user(db, invite.inviter_coupon_campaign_id, inviter_id, now)
        if inviter_id is not None else None
    )

    redemption.invitee_points_granted = invitee_points
    redemption.inviter_points_granted = inviter_points
    redemption.invitee_coupon_claim_id = invitee_claim.id if invitee_claim else None
    redemption.inviter_coupon_claim_id = inviter_claim.id if inviter_claim else None

    # 5. Provision invitee's own personal limited invite code
    personal_code = ensure_personal_invite_code(db, user.id, now)

    welcome_coupon_info = _coupon_summary(db, invite.welcome_coupon_campaign_id, now) if invitee_claim else None
    return {
        "membership": membership,
        "redemption": redemption,
        "personal_code": personal_code,
        "inviter_name": _inviter_display_name(db, inviter_id) if inviter_id else "自戎贡耕官方",
        "invitee_points_granted": invitee_points,
        "inviter_points_granted": inviter_points,
        "welcome_coupon": welcome_coupon_info,
    }


def member_invite_stats(db: Session, user_id: UUID, now: datetime | None = None) -> dict:
    now = now or utc_now()
    membership = db.get(ConsumerMembership, user_id)
    status = membership_status(membership, now)
    personal = ensure_personal_invite_code(db, user_id, now) if status == "active" else None
    if personal is not None:
        db.flush()

    rows = db.execute(
        select(MemberInviteRedemption, User.nickname)
        .join(User, User.id == MemberInviteRedemption.invitee_user_id)
        .where(MemberInviteRedemption.inviter_user_id == user_id)
        .order_by(MemberInviteRedemption.created_at.desc())
        .limit(50)
    ).all()

    invite_quota = membership.invite_quota if membership else 0
    invites_used = membership.invites_used if membership else 0
    remaining_quota = max(0, invite_quota - invites_used) if status == "active" else 0
    welcome_coupon = _coupon_summary(db, personal.welcome_coupon_campaign_id, now) if personal else None
    inviter_coupon = _coupon_summary(db, personal.inviter_coupon_campaign_id, now) if personal else None

    return {
        "membership_status": status,
        "my_invite_code": personal.code if personal else None,
        "invite_quota": invite_quota,
        "invites_used": invites_used,
        "remaining_invites": remaining_quota,
        "reward_points": personal.reward_points if personal else get_settings().private_invite_welcome_points,
        "inviter_reward_points": personal.inviter_reward_points if personal else get_settings().private_invite_inviter_points,
        "welcome_coupon": welcome_coupon,
        "inviter_coupon": inviter_coupon,
        "invited_friends": [
            {
                "id": str(red.id),
                "nickname": (nick or "受邀会员")[:24],
                "joined_at": red.created_at,
                "inviter_points_granted": red.inviter_points_granted,
                "invitee_points_granted": red.invitee_points_granted,
                "inviter_coupon_issued": red.inviter_coupon_claim_id is not None,
            }
            for red, nick in rows
        ],
    }
