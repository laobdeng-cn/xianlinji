"""Consumer private-domain membership, limited invitation redemption, points wallet, and platform governance."""

import base64
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.cache import redis_client
from app.core.config import get_settings
from app.core.consumer_auth import get_current_consumer
from app.core.security import client_ip, get_current_platform_admin
from app.db.session import get_db
from app.models.consumer_membership import ConsumerMembership, MemberInviteCode, MemberInviteRedemption
from app.models.consumer_points import PointEvent, PointGrant
from app.models.coupon import CouponCampaign
from app.models.user import User
from app.services.consumer_points import POINTS_PER_YUAN, expire_points, lock_wallet, point_balance
from app.services.wechat_subscribe import _fetch_access_token, _invalidate_access_token
from app.services.private_membership import (
    ensure_personal_invite_code,
    generate_invite_code,
    member_invite_stats,
    membership_status,
    preview_invite_code,
    redeem_invite_code,
    utc_now,
    validate_code_format,
)

router = APIRouter(prefix="/consumer/membership", tags=["消费者会员"])
platform_router = APIRouter(prefix="/platform/membership", tags=["平台私域会员与邀请"])
Db = Annotated[Session, Depends(get_db)]
Auth = Annotated[User, Depends(get_current_consumer)]
Admin = Annotated[User, Depends(get_current_platform_admin)]


class CouponGiftSummary(BaseModel):
    id: str
    title: str
    minimum_cents: int
    discount_cents: int
    discount_bps: int | None = None
    max_discount_cents: int | None = None


class MembershipOut(BaseModel):
    status: Literal["inactive", "active", "expired", "suspended"]
    activated_at: datetime | None
    expires_at: datetime | None
    can_activate: bool
    term_days: int
    points_enabled: bool
    invite_only: bool = False
    private_gate_enabled: bool = False
    invited_by_name: str | None = None
    my_invite_code: str | None = None
    invite_quota: int = 0
    invites_used: int = 0
    remaining_invites: int = 0


def view(db: Session, user_id: UUID, row: ConsumerMembership | None, now: datetime):
    settings = get_settings()
    status = membership_status(row, now)
    gate_enabled = settings.private_membership_gate_enabled
    inviter_name: str | None = None
    if row is not None and row.invited_by_user_id is not None:
        inviter = db.get(User, row.invited_by_user_id)
        inviter_name = (inviter.nickname or "自戎贡耕会员").strip() if inviter else None
    elif row is not None and row.invite_code_id is not None:
        inviter_name = "自戎贡耕官方"

    personal_code = ensure_personal_invite_code(db, user_id, now) if status == "active" else None
    invite_quota = row.invite_quota if row else 0
    invites_used = row.invites_used if row else 0
    remaining_invites = max(0, invite_quota - invites_used) if status == "active" else 0

    return {
        "status": status,
        "activated_at": row.activated_at if row else None,
        "expires_at": row.expires_at if row else None,
        "can_activate": (not gate_enabled) and settings.consumer_membership_open_enabled and status != "active",
        "term_days": settings.consumer_membership_days,
        "points_enabled": settings.consumer_points_enabled,
        "invite_only": gate_enabled,
        "private_gate_enabled": gate_enabled,
        "invited_by_name": inviter_name,
        "my_invite_code": personal_code.code if personal_code else None,
        "invite_quota": invite_quota,
        "invites_used": invites_used,
        "remaining_invites": remaining_invites,
    }


@router.get("", response_model=MembershipOut)
def membership(db: Db, user: Auth, response: Response):
    response.headers["Cache-Control"] = "no-store"
    now = utc_now()
    row = db.get(ConsumerMembership, user.id)
    result = view(db, user.id, row, now)
    db.commit()
    return result


@router.post("/activate", response_model=MembershipOut)
def activate(db: Db, user: Auth):
    settings = get_settings()
    if settings.private_membership_gate_enabled:
        raise HTTPException(403, "自戎贡耕为会员推荐邀请制，请输入有效邀请码开通会员")
    lock_wallet(db, user.id)
    now = utc_now()
    row = db.get(ConsumerMembership, user.id)
    if row and row.status == "suspended":
        raise HTTPException(403, "您的会员资格当前已被暂停，请联系客服处理")
    if row and row.expires_at > now:
        result = view(db, user.id, row, now)
        db.commit()
        return result
    if not settings.consumer_membership_open_enabled:
        raise HTTPException(409, "当前暂未开放会员开通")
    if row is None:
        row = ConsumerMembership(
            user_id=user.id,
            status="active",
            invite_quota=settings.private_invite_default_quota,
            invites_used=0,
        )
        db.add(row)
    row.activated_at = now
    row.expires_at = now + timedelta(days=settings.consumer_membership_days)
    row.status = "active"
    db.flush()
    result = view(db, user.id, row, now)
    db.commit()
    return result


class InvitePreviewOut(BaseModel):
    valid: bool
    code: str
    kind: Literal["platform", "member"] | None = None
    label: str = ""
    inviter_name: str | None = None
    remaining_uses: int = 0
    reward_points: int = 0
    inviter_reward_points: int = 0
    welcome_coupon: CouponGiftSummary | None = None
    term_days: int
    reason: str | None = None


@router.get("/invites/preview", response_model=InvitePreviewOut)
def invite_preview(
    request: Request,
    db: Db,
    response: Response,
    code: Annotated[str, Query(min_length=1, max_length=32)],
):
    """Public invite preview so guests clicking ?invite=CODE can see inviter & welcome rewards before signing in."""
    response.headers["Cache-Control"] = "no-store"
    rate_key = f"xianlinji:invite_preview:ip:{client_ip(request)}"
    try:
        count = redis_client.incr(rate_key)
        if count == 1:
            redis_client.expire(rate_key, 60)
        if count > 30:
            raise HTTPException(429, "邀请码核验请求过于频繁，请 1 分钟后再试")
    except RedisError:
        pass
    return preview_invite_code(db, code, utc_now())


class RedeemInviteIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    code: str = Field(min_length=4, max_length=24)


class RedeemInviteOut(BaseModel):
    membership: MembershipOut
    inviter_name: str | None = None
    invitee_points_granted: int = 0
    inviter_points_granted: int = 0
    welcome_coupon: CouponGiftSummary | None = None


@router.post("/redeem-invite", response_model=RedeemInviteOut)
def redeem_invite(payload: RedeemInviteIn, db: Db, user: Auth, response: Response):
    """Validate invite code, immediately activate private membership, and grant points/no-threshold coupons."""
    response.headers["Cache-Control"] = "no-store"
    now = utc_now()
    outcome = redeem_invite_code(db, user, payload.code, now)
    membership_data = view(db, user.id, outcome["membership"], now)
    db.commit()
    return {
        "membership": membership_data,
        "inviter_name": outcome["inviter_name"],
        "invitee_points_granted": outcome["invitee_points_granted"],
        "inviter_points_granted": outcome["inviter_points_granted"],
        "welcome_coupon": outcome["welcome_coupon"],
    }


class InvitedFriendOut(BaseModel):
    id: str
    nickname: str
    joined_at: datetime
    inviter_points_granted: int
    invitee_points_granted: int
    inviter_coupon_issued: bool


class MemberInvitesOut(BaseModel):
    membership_status: Literal["inactive", "active", "expired", "suspended"]
    my_invite_code: str | None
    invite_quota: int
    invites_used: int
    remaining_invites: int
    reward_points: int
    inviter_reward_points: int
    welcome_coupon: CouponGiftSummary | None = None
    inviter_coupon: CouponGiftSummary | None = None
    invited_friends: list[InvitedFriendOut]


@router.get("/invites", response_model=MemberInvitesOut)
def my_invites(db: Db, user: Auth, response: Response):
    response.headers["Cache-Control"] = "no-store"
    data = member_invite_stats(db, user.id, utc_now())
    db.commit()
    return data


def _fetch_official_invite_wxacode(appid: str, secret: str, *, scene: str, page: str) -> tuple[bytes, str]:
    """Fetch official WeChat unlimited mini-program code PNG/JPEG via getwxacodeunlimit."""
    cache_key = f"xianlinji:wxacode:invite:{appid}:{scene}"
    try:
        cached = redis_client.get(cache_key)
        if cached:
            raw = base64.b64decode(str(cached))
            if raw.startswith(b"\x89PNG"):
                return raw, "image/png"
            if raw.startswith(b"\xff\xd8\xff"):
                return raw, "image/jpeg"
    except (RedisError, ValueError):
        pass

    payload = {
        "scene": scene,
        "page": page,
        "width": 430,
        "check_path": False,
        "env_version": "release",
    }
    for attempt in range(2):
        try:
            access_token = _fetch_access_token(appid, secret, force_refresh=(attempt == 1))
            resp = httpx.post(
                "https://api.weixin.qq.com/wxa/getwxacodeunlimit",
                params={"access_token": access_token},
                json=payload,
                timeout=8.0,
            )
            resp.raise_for_status()
        except Exception as exc:
            raise HTTPException(503, "微信小程序码生成暂不可用，请改用邀请码或转发微信好友") from exc

        content = resp.content
        if content.startswith(b"\x89PNG") or content.startswith(b"\xff\xd8\xff"):
            media_type = "image/png" if content.startswith(b"\x89PNG") else "image/jpeg"
            try:
                redis_client.set(cache_key, base64.b64encode(content).decode("ascii"), ex=3600)
            except RedisError:
                pass
            return content, media_type

        errcode = None
        try:
            body = resp.json()
            if isinstance(body, dict):
                errcode = body.get("errcode")
        except ValueError:
            body = None
        if attempt == 0 and errcode in (40001, 40014, 42001):
            _invalidate_access_token(appid)
            continue
        raise HTTPException(503, "微信小程序码生成暂不可用，请改用邀请码或转发微信好友")

    raise HTTPException(503, "微信小程序码生成暂不可用，请改用邀请码或转发微信好友")


@router.get("/invites/wxacode")
def my_invite_wxacode(db: Db, user: Auth):
    """Return official WeChat mini-program code embedding scene=i=<INVITE_CODE>."""
    now = utc_now()
    row = db.get(ConsumerMembership, user.id)
    if membership_status(row, now) != "active":
        raise HTTPException(403, "仅有效私域会员可生成专属小程序邀请码")
    personal = ensure_personal_invite_code(db, user.id, now)
    if personal is None:
        raise HTTPException(403, "当前暂无法获取专属邀请码")
    db.commit()

    settings = get_settings()
    secret = settings.wechat_appsecret.get_secret_value().strip() if settings.wechat_appsecret else ""
    if not settings.wechat_appid or not secret:
        raise HTTPException(503, "当前环境暂未配置微信小程序码服务")

    scene = f"i={personal.code}"[:32]
    image_bytes, media_type = _fetch_official_invite_wxacode(
        settings.wechat_appid.strip(),
        secret,
        scene=scene,
        page="pages/mine/membership",
    )
    return Response(
        content=image_bytes,
        media_type=media_type,
        headers={
            "Cache-Control": "private, max-age=1800",
            "X-Wxacode-Scene": scene,
        },
    )


class PointEventOut(BaseModel):
    id: UUID
    kind: str
    order_id: UUID | None
    delta: int
    created_at: datetime


class PointsOut(BaseModel):
    enabled: bool
    balance: int
    points_per_yuan: int
    expiry_days: int
    order_cap: int
    next_expiry: datetime | None
    items: list[PointEventOut]
    has_more: bool


@router.get("/points", response_model=PointsOut)
def points(db: Db, user: Auth, response: Response, offset: int = Query(default=0, ge=0)):
    response.headers["Cache-Control"] = "no-store"
    now = utc_now()
    lock_wallet(db, user.id)
    expire_points(db, user.id, now)
    db.flush()
    balance = point_balance(db, user.id, now)
    expiration = db.scalar(select(PointGrant.expires_at).where(PointGrant.user_id == user.id,
                           PointGrant.remaining > 0, PointGrant.expires_at > now).order_by(PointGrant.expires_at).limit(1))
    items = db.scalars(select(PointEvent).where(PointEvent.user_id == user.id)
                       .order_by(PointEvent.created_at.desc(), PointEvent.id.desc()).offset(offset).limit(21)).all()
    settings = get_settings()
    result = {"enabled": settings.consumer_points_enabled, "balance": balance, "points_per_yuan": POINTS_PER_YUAN,
              "expiry_days": settings.consumer_points_expiry_days, "order_cap": settings.consumer_points_order_cap,
              "next_expiry": expiration, "items": [PointEventOut.model_validate(row, from_attributes=True) for row in items[:20]],
              "has_more": len(items) > 20}
    db.commit()
    return result


# ---------------------------------------------------------------------------
# Platform Admin: Private Membership & Invite Code Governance
# ---------------------------------------------------------------------------

class PlatformInviteCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    code: str | None = Field(default=None, min_length=4, max_length=24)
    label: str = Field(default="创始尊享邀请码", min_length=1, max_length=80)
    max_uses: int = Field(default=10, ge=1, le=10000)
    reward_points: int = Field(default=200, ge=0, le=100000)
    inviter_reward_points: int = Field(default=300, ge=0, le=100000)
    welcome_coupon_campaign_id: UUID | None = None
    inviter_coupon_campaign_id: UUID | None = None
    expires_days: int | None = Field(default=90, ge=1, le=3650)


class PlatformInvitePatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    label: str | None = Field(default=None, min_length=1, max_length=80)
    max_uses: int | None = Field(default=None, ge=1, le=10000)
    is_active: bool | None = None
    reward_points: int | None = Field(default=None, ge=0, le=100000)
    inviter_reward_points: int | None = Field(default=None, ge=0, le=100000)


class PlatformMemberPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["active", "suspended"] | None = None
    invite_quota: int | None = Field(default=None, ge=0, le=1000)
    extend_days: int | None = Field(default=None, ge=1, le=3650)


def _serialize_platform_invite(
    row: MemberInviteCode,
    owner_names: dict[UUID, str],
    coupon_titles: dict[UUID, str],
    owner_memberships: dict[UUID, ConsumerMembership],
) -> dict:
    if row.kind == "member" and row.owner_user_id in owner_memberships:
        om = owner_memberships[row.owner_user_id]
        max_uses = om.invite_quota
        used_count = om.invites_used
    else:
        max_uses = row.max_uses
        used_count = row.used_count
    return {
        "id": str(row.id),
        "code": row.code,
        "kind": row.kind,
        "label": row.label,
        "owner_user_id": str(row.owner_user_id) if row.owner_user_id else None,
        "owner_name": owner_names.get(row.owner_user_id) if row.owner_user_id else "平台官方",
        "max_uses": max_uses,
        "used_count": used_count,
        "remaining_uses": max(0, max_uses - used_count),
        "reward_points": row.reward_points,
        "inviter_reward_points": row.inviter_reward_points,
        "welcome_coupon_campaign_id": str(row.welcome_coupon_campaign_id) if row.welcome_coupon_campaign_id else None,
        "welcome_coupon_title": coupon_titles.get(row.welcome_coupon_campaign_id) if row.welcome_coupon_campaign_id else None,
        "inviter_coupon_campaign_id": str(row.inviter_coupon_campaign_id) if row.inviter_coupon_campaign_id else None,
        "inviter_coupon_title": coupon_titles.get(row.inviter_coupon_campaign_id) if row.inviter_coupon_campaign_id else None,
        "expires_at": row.expires_at,
        "is_active": row.is_active,
        "created_at": row.created_at,
    }


@platform_router.get("/overview")
def platform_membership_overview(db: Db, _admin: Admin):
    now = utc_now()
    active_members = db.scalar(
        select(func.count(ConsumerMembership.user_id)).where(
            ConsumerMembership.status == "active",
            ConsumerMembership.expires_at > now,
        )
    ) or 0
    suspended_members = db.scalar(
        select(func.count(ConsumerMembership.user_id)).where(ConsumerMembership.status == "suspended")
    ) or 0
    active_codes = db.scalar(
        select(func.count(MemberInviteCode.id)).where(MemberInviteCode.is_active.is_(True))
    ) or 0
    total_redemptions = db.scalar(select(func.count(MemberInviteRedemption.id))) or 0
    total_points_granted = db.scalar(
        select(func.coalesce(func.sum(MemberInviteRedemption.invitee_points_granted + MemberInviteRedemption.inviter_points_granted), 0))
    ) or 0
    settings = get_settings()
    return {
        "private_gate_enabled": settings.private_membership_gate_enabled,
        "default_invite_quota": settings.private_invite_default_quota,
        "default_welcome_points": settings.private_invite_welcome_points,
        "default_inviter_points": settings.private_invite_inviter_points,
        "active_members": active_members,
        "suspended_members": suspended_members,
        "active_codes": active_codes,
        "total_redemptions": total_redemptions,
        "total_points_granted": int(total_points_granted),
    }


@platform_router.get("/invites")
def platform_list_invites(
    db: Db,
    _admin: Admin,
    kind: Literal["platform", "member"] | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    stmt = select(MemberInviteCode)
    if kind is not None:
        stmt = stmt.where(MemberInviteCode.kind == kind)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(MemberInviteCode.created_at.desc(), MemberInviteCode.id.desc()).offset(offset).limit(limit)).all()

    owner_ids = {r.owner_user_id for r in rows if r.owner_user_id is not None}
    coupon_ids = {cid for r in rows for cid in (r.welcome_coupon_campaign_id, r.inviter_coupon_campaign_id) if cid is not None}
    owner_names = dict(db.execute(select(User.id, User.nickname).where(User.id.in_(owner_ids))).all()) if owner_ids else {}
    coupon_titles = dict(db.execute(select(CouponCampaign.id, CouponCampaign.title).where(CouponCampaign.id.in_(coupon_ids))).all()) if coupon_ids else {}
    owner_memberships = (
        {m.user_id: m for m in db.scalars(select(ConsumerMembership).where(ConsumerMembership.user_id.in_(owner_ids))).all()}
        if owner_ids else {}
    )
    return {
        "items": [_serialize_platform_invite(r, owner_names, coupon_titles, owner_memberships) for r in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@platform_router.post("/invites", status_code=201)
def platform_create_invite(payload: PlatformInviteCreateIn, db: Db, admin: Admin):
    now = utc_now()
    code_str = validate_code_format(payload.code) if payload.code else generate_invite_code(db, prefix="ZRGG")
    if db.scalar(select(MemberInviteCode.id).where(MemberInviteCode.code == code_str)) is not None:
        raise HTTPException(409, "该邀请码已存在，请更换后重试")

    for cid in (payload.welcome_coupon_campaign_id, payload.inviter_coupon_campaign_id):
        if cid is not None and db.get(CouponCampaign, cid) is None:
            raise HTTPException(404, "指定的优惠券活动不存在")

    expires_at = now + timedelta(days=payload.expires_days) if payload.expires_days else None
    row = MemberInviteCode(
        code=code_str,
        kind="platform",
        owner_user_id=None,
        label=payload.label,
        max_uses=payload.max_uses,
        used_count=0,
        reward_points=payload.reward_points,
        inviter_reward_points=payload.inviter_reward_points,
        welcome_coupon_campaign_id=payload.welcome_coupon_campaign_id,
        inviter_coupon_campaign_id=payload.inviter_coupon_campaign_id,
        expires_at=expires_at,
        is_active=True,
        created_by_user_id=admin.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    coupon_ids = {cid for cid in (row.welcome_coupon_campaign_id, row.inviter_coupon_campaign_id) if cid is not None}
    coupon_titles = dict(db.execute(select(CouponCampaign.id, CouponCampaign.title).where(CouponCampaign.id.in_(coupon_ids))).all()) if coupon_ids else {}
    return _serialize_platform_invite(row, {}, coupon_titles, {})


@platform_router.patch("/invites/{invite_id}")
def platform_patch_invite(invite_id: UUID, payload: PlatformInvitePatchIn, db: Db, _admin: Admin):
    row = db.scalar(select(MemberInviteCode).where(MemberInviteCode.id == invite_id).with_for_update())
    if row is None:
        raise HTTPException(404, "邀请码不存在")
    if payload.label is not None:
        row.label = payload.label
    if payload.is_active is not None:
        row.is_active = payload.is_active
    if payload.reward_points is not None:
        row.reward_points = payload.reward_points
    if payload.inviter_reward_points is not None:
        row.inviter_reward_points = payload.inviter_reward_points
    if payload.max_uses is not None:
        row.max_uses = payload.max_uses
        if row.kind == "member" and row.owner_user_id is not None:
            om = db.scalar(
                select(ConsumerMembership).where(ConsumerMembership.user_id == row.owner_user_id).with_for_update()
            )
            if om is not None:
                om.invite_quota = payload.max_uses
    db.commit()
    db.refresh(row)

    owner_names = {}
    owner_memberships = {}
    if row.owner_user_id is not None:
        u = db.get(User, row.owner_user_id)
        if u:
            owner_names[u.id] = u.nickname
        om = db.get(ConsumerMembership, row.owner_user_id)
        if om:
            owner_memberships[om.user_id] = om
    coupon_ids = {cid for cid in (row.welcome_coupon_campaign_id, row.inviter_coupon_campaign_id) if cid is not None}
    coupon_titles = dict(db.execute(select(CouponCampaign.id, CouponCampaign.title).where(CouponCampaign.id.in_(coupon_ids))).all()) if coupon_ids else {}
    return _serialize_platform_invite(row, owner_names, coupon_titles, owner_memberships)


@platform_router.get("/members")
def platform_list_members(
    db: Db,
    _admin: Admin,
    q: str = Query(default="", max_length=60),
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    now = utc_now()
    stmt = select(ConsumerMembership, User).join(User, User.id == ConsumerMembership.user_id)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(User.nickname.ilike(like) | User.phone.ilike(like))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(
        stmt.order_by(ConsumerMembership.activated_at.desc(), ConsumerMembership.user_id.desc())
        .offset(offset)
        .limit(limit)
    ).all()

    user_ids = [m.user_id for m, _ in rows]
    inviter_ids = {m.invited_by_user_id for m, _ in rows if m.invited_by_user_id is not None}
    inviter_names = dict(db.execute(select(User.id, User.nickname).where(User.id.in_(inviter_ids))).all()) if inviter_ids else {}
    personal_codes = (
        dict(db.execute(
            select(MemberInviteCode.owner_user_id, MemberInviteCode.code).where(
                MemberInviteCode.kind == "member",
                MemberInviteCode.owner_user_id.in_(user_ids),
            )
        ).all())
        if user_ids else {}
    )

    items = []
    for m, user in rows:
        bal = point_balance(db, user.id, now)
        items.append({
            "user_id": str(user.id),
            "nickname": user.nickname,
            "phone": user.phone,
            "status": membership_status(m, now),
            "raw_status": m.status,
            "activated_at": m.activated_at,
            "expires_at": m.expires_at,
            "invited_by_user_id": str(m.invited_by_user_id) if m.invited_by_user_id else None,
            "invited_by_name": inviter_names.get(m.invited_by_user_id) if m.invited_by_user_id else ("官方邀请" if m.invite_code_id else None),
            "my_invite_code": personal_codes.get(user.id),
            "invite_quota": m.invite_quota,
            "invites_used": m.invites_used,
            "remaining_invites": max(0, m.invite_quota - m.invites_used),
            "points_balance": bal,
        })
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@platform_router.patch("/members/{user_id}")
def platform_patch_member(user_id: UUID, payload: PlatformMemberPatchIn, db: Db, _admin: Admin):
    now = utc_now()
    row = db.scalar(select(ConsumerMembership).where(ConsumerMembership.user_id == user_id).with_for_update())
    if row is None:
        raise HTTPException(404, "会员记录不存在")
    if payload.status is not None:
        row.status = payload.status
    if payload.invite_quota is not None:
        row.invite_quota = payload.invite_quota
        personal = db.scalar(
            select(MemberInviteCode).where(MemberInviteCode.kind == "member", MemberInviteCode.owner_user_id == user_id)
        )
        if personal is not None:
            personal.max_uses = max(1, payload.invite_quota)
    if payload.extend_days is not None:
        base = max(row.expires_at, now)
        row.expires_at = base + timedelta(days=payload.extend_days)
    db.commit()
    db.refresh(row)
    user = db.get(User, user_id)
    return {
        "user_id": str(user_id),
        "nickname": user.nickname if user else "",
        "status": membership_status(row, now),
        "invite_quota": row.invite_quota,
        "invites_used": row.invites_used,
        "remaining_invites": max(0, row.invite_quota - row.invites_used),
        "expires_at": row.expires_at,
    }
