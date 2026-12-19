"""Mobile Merchant Miniapp Workbench Phase M3 API.

Provides:
1. Staff sub-role management & 24h one-time invite codes (STF-XXXXXX) for owner -> host/verifier.
2. Directed platform invite codes (MCH-XXXXXX) unlocking private mobile farmer onboarding.
3. Per-user merchant alert toggles & WeChat subscribe message quota tracking.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.consumer_auth import get_current_consumer
from app.core.security import (
    MerchantIdentity,
    create_access_token,
    get_current_merchant,
    get_current_platform_admin,
    require_merchant_roles,
)
from app.db.session import get_db
from app.models.merchant import (
    Merchant,
    MerchantAlertPreference,
    MerchantOnboardingInvite,
    MerchantStaffBinding,
    MerchantStaffInvite,
)
from app.models.store import Store
from app.models.user import User

router = APIRouter(tags=["小程序商家端三期"])
Db = Annotated[Session, Depends(get_db)]
Consumer = Annotated[User, Depends(get_current_consumer)]
MerchantAuth = Annotated[MerchantIdentity, Depends(get_current_merchant)]
PlatformAdmin = Annotated[User, Depends(get_current_platform_admin)]

_CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def _gen_code(prefix: str, length: int = 6) -> str:
    body = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(length))
    return f"{prefix}-{body}"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _merchant_stores(db: Session, merchant_id: uuid.UUID) -> list[dict]:
    stores = db.scalars(
        select(Store).where(Store.merchant_id == merchant_id).order_by(Store.created_at.asc())
    ).all()
    return [{"id": str(s.id), "name": s.name, "status": s.status} for s in stores]


# ===========================================================================
# 1. Staff Sub-Role Management (Owner-only) & Employee Invite Acceptance
# ===========================================================================


class StaffInviteCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    role: Literal["host", "verifier"]
    note: str = Field(default="", max_length=100)
    expires_hours: int = Field(default=24, ge=1, le=168)


class StaffRoleUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    role: Literal["host", "verifier"]
    label: str | None = Field(default=None, max_length=64)


class AcceptStaffInviteIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    code: str = Field(min_length=4, max_length=24)


@router.get("/merchant/mobile/staff")
def list_merchant_staff(db: Db, auth: MerchantAuth, response: Response):
    """List bound staff members and active unused invites (owner only)."""
    response.headers["Cache-Control"] = "no-store"
    require_merchant_roles(auth, "owner")
    now = _utc_now()

    bindings = db.execute(
        select(MerchantStaffBinding, User)
        .join(User, User.id == MerchantStaffBinding.user_id)
        .where(
            MerchantStaffBinding.merchant_id == auth.merchant.id,
            MerchantStaffBinding.is_active.is_(True),
        )
        .order_by(MerchantStaffBinding.created_at.asc())
    ).all()

    invites = db.scalars(
        select(MerchantStaffInvite)
        .where(
            MerchantStaffInvite.merchant_id == auth.merchant.id,
            MerchantStaffInvite.used_at.is_(None),
            MerchantStaffInvite.expires_at > now,
        )
        .order_by(MerchantStaffInvite.created_at.desc())
        .limit(20)
    ).all()

    staff_items = []
    for binding, user in bindings:
        staff_items.append(
            {
                "id": str(binding.id),
                "user_id": str(user.id),
                "nickname": user.nickname or user.email or "微信绑定成员",
                "role": binding.role,
                "label": binding.label,
                "is_owner_account": user.id == auth.merchant.owner_user_id,
                "bound_at": binding.created_at.isoformat(),
            }
        )

    invite_items = [
        {
            "id": str(inv.id),
            "code": inv.code,
            "role": inv.role,
            "note": inv.note,
            "expires_at": inv.expires_at.isoformat(),
            "created_at": inv.created_at.isoformat(),
        }
        for inv in invites
    ]

    return {
        "merchant_id": str(auth.merchant.id),
        "business_name": auth.merchant.business_name,
        "staff": staff_items,
        "invites": invite_items,
    }


@router.post("/merchant/mobile/staff/invites", status_code=201)
def create_staff_invite(payload: StaffInviteCreateIn, db: Db, auth: MerchantAuth):
    """Generate a one-time staff invite code (STF-XXXXXX) for host or verifier."""
    require_merchant_roles(auth, "owner")
    now = _utc_now()
    active_count = (
        db.scalar(
            select(func.count(MerchantStaffInvite.id)).where(
                MerchantStaffInvite.merchant_id == auth.merchant.id,
                MerchantStaffInvite.used_at.is_(None),
                MerchantStaffInvite.expires_at > now,
            )
        )
        or 0
    )
    if active_count >= 20:
        raise HTTPException(409, "当前有效员工邀请码已达上限（20个），请先撤销旧邀请码")

    code = _gen_code("STF", 6)
    for _ in range(6):
        if db.scalar(select(MerchantStaffInvite.id).where(MerchantStaffInvite.code == code)) is None:
            break
        code = _gen_code("STF", 6)

    invite = MerchantStaffInvite(
        merchant_id=auth.merchant.id,
        role=payload.role,
        code=code,
        note=payload.note,
        expires_at=now + timedelta(hours=payload.expires_hours),
        created_by_user_id=auth.user.id,
    )
    db.add(invite)
    db.commit()
    db.refresh(invite)
    return {
        "id": str(invite.id),
        "code": invite.code,
        "role": invite.role,
        "note": invite.note,
        "expires_at": invite.expires_at.isoformat(),
        "created_at": invite.created_at.isoformat(),
    }


@router.delete("/merchant/mobile/staff/invites/{invite_id}", status_code=204)
def revoke_staff_invite(invite_id: uuid.UUID, db: Db, auth: MerchantAuth):
    require_merchant_roles(auth, "owner")
    invite = db.scalar(
        select(MerchantStaffInvite).where(
            MerchantStaffInvite.id == invite_id,
            MerchantStaffInvite.merchant_id == auth.merchant.id,
        )
    )
    if invite is None:
        raise HTTPException(404, "员工邀请码不存在")
    db.delete(invite)
    db.commit()


@router.post("/merchant/mobile/staff/{binding_id}/role")
def update_staff_role(binding_id: uuid.UUID, payload: StaffRoleUpdateIn, db: Db, auth: MerchantAuth):
    """Switch a bound staff member's workspace role between host and verifier (owner only)."""
    require_merchant_roles(auth, "owner")
    binding = db.scalar(
        select(MerchantStaffBinding)
        .where(
            MerchantStaffBinding.id == binding_id,
            MerchantStaffBinding.merchant_id == auth.merchant.id,
            MerchantStaffBinding.is_active.is_(True),
        )
        .with_for_update()
    )
    if binding is None:
        raise HTTPException(404, "员工绑定记录不存在")
    if binding.user_id == auth.merchant.owner_user_id or binding.user_id == auth.user.id:
        raise HTTPException(409, "主店主或当前登录账号不可降级")
    if binding.role == "owner" and auth.user.id != auth.merchant.owner_user_id:
        raise HTTPException(403, "仅主店主可调整其他管理员绑定的角色")
    binding.role = payload.role
    if payload.label is not None:
        binding.label = payload.label
    db.commit()
    db.refresh(binding)
    return {"id": str(binding.id), "role": binding.role, "label": binding.label}


@router.delete("/merchant/mobile/staff/{binding_id}", status_code=204)
def remove_staff_binding(binding_id: uuid.UUID, db: Db, auth: MerchantAuth):
    """Revoke a bound staff member's access immediately (owner only)."""
    require_merchant_roles(auth, "owner")
    binding = db.scalar(
        select(MerchantStaffBinding)
        .where(
            MerchantStaffBinding.id == binding_id,
            MerchantStaffBinding.merchant_id == auth.merchant.id,
            MerchantStaffBinding.is_active.is_(True),
        )
        .with_for_update()
    )
    if binding is None:
        raise HTTPException(404, "员工绑定记录不存在")
    if binding.user_id == auth.merchant.owner_user_id or binding.user_id == auth.user.id:
        raise HTTPException(409, "不能移除主店主或当前登录账号的绑定")
    if binding.role == "owner" and auth.user.id != auth.merchant.owner_user_id:
        raise HTTPException(403, "仅主店主可解除其他管理员绑定")
    binding.is_active = False
    db.commit()


@router.post("/consumer/merchant-portal/accept-staff-invite")
def accept_staff_invite(payload: AcceptStaffInviteIn, db: Db, user: Consumer):
    """Redeem a one-time STF-XXXXXX invite code to bind current WeChat user as host/verifier."""
    code = payload.code.strip().upper()
    now = _utc_now()
    invite = db.scalar(
        select(MerchantStaffInvite).where(MerchantStaffInvite.code == code).with_for_update()
    )
    if invite is None:
        raise HTTPException(404, "员工邀请码不存在，请核对后重试")
    if invite.used_at is not None:
        raise HTTPException(409, "该员工邀请码已被使用，请联系店主重新生成")
    if invite.expires_at <= now:
        raise HTTPException(409, "该员工邀请码已过期，请联系店主重新生成")

    merchant = db.get(Merchant, invite.merchant_id)
    if merchant is None or merchant.status != "approved":
        raise HTTPException(403, "所属合作商家当前不可用")
    if merchant.owner_user_id == user.id:
        raise HTTPException(409, "您已是该店铺主理人，无需使用员工邀请码")

    # Deactivate any stale binding to other merchants for this user to keep 1:1 clean switching
    db.execute(
        delete(MerchantStaffBinding).where(
            MerchantStaffBinding.user_id == user.id,
            MerchantStaffBinding.merchant_id != merchant.id,
        )
    )
    db.execute(
        pg_insert(MerchantStaffBinding)
        .values(
            id=uuid.uuid4(),
            merchant_id=merchant.id,
            user_id=user.id,
            role=invite.role,
            label=invite.note or ("主播场控" if invite.role == "host" else "自提核销员"),
            is_active=True,
        )
        .on_conflict_do_update(
            constraint="uq_merchant_staff_member",
            set_={
                "role": invite.role,
                "label": invite.note or ("主播场控" if invite.role == "host" else "自提核销员"),
                "is_active": True,
                "updated_at": now,
            },
        )
    )
    invite.used_by_user_id = user.id
    invite.used_at = now
    db.commit()

    access_token, expires_in = create_access_token(user.id, merchant.id)
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "merchant_id": str(merchant.id),
        "business_name": merchant.business_name,
        "qualification_status": merchant.qualification_status,
        "role": invite.role,
        "bound": True,
        "stores": _merchant_stores(db, merchant.id),
    }


# ===========================================================================
# 2. Directed Platform Merchant Onboarding Invites (MCH-XXXXXX, Never Public)
# ===========================================================================


class MerchantOnboardingInviteIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    label: str = Field(min_length=2, max_length=120)
    max_uses: int = Field(default=1, ge=1, le=50)
    expires_days: int = Field(default=30, ge=1, le=365)


class UnlockOnboardingIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    code: str = Field(min_length=4, max_length=24)


@router.get("/platform/merchant-invites")
def list_platform_merchant_invites(
    db: Db,
    admin: PlatformAdmin,
    limit: int = Query(default=30, ge=1, le=100),
):
    rows = db.scalars(
        select(MerchantOnboardingInvite)
        .order_by(MerchantOnboardingInvite.created_at.desc())
        .limit(limit)
    ).all()
    return {
        "items": [
            {
                "id": str(r.id),
                "code": r.code,
                "label": r.label,
                "max_uses": r.max_uses,
                "used_count": r.used_count,
                "is_active": r.is_active,
                "expires_at": r.expires_at.isoformat() if r.expires_at else None,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.post("/platform/merchant-invites", status_code=201)
def create_platform_merchant_invite(
    payload: MerchantOnboardingInviteIn,
    db: Db,
    admin: PlatformAdmin,
):
    """Issue a directed merchant onboarding invite code (MCH-XXXXXX)."""
    code = _gen_code("MCH", 6)
    for _ in range(6):
        if db.scalar(select(MerchantOnboardingInvite.id).where(MerchantOnboardingInvite.code == code)) is None:
            break
        code = _gen_code("MCH", 6)
    row = MerchantOnboardingInvite(
        code=code,
        label=payload.label,
        max_uses=payload.max_uses,
        used_count=0,
        is_active=True,
        expires_at=_utc_now() + timedelta(days=payload.expires_days),
        created_by_user_id=admin.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": str(row.id),
        "code": row.code,
        "label": row.label,
        "max_uses": row.max_uses,
        "used_count": row.used_count,
        "is_active": row.is_active,
        "expires_at": row.expires_at.isoformat() if row.expires_at else None,
    }


@router.post("/platform/merchant-invites/{invite_id}/disable")
def disable_platform_merchant_invite(invite_id: uuid.UUID, db: Db, admin: PlatformAdmin):
    row = db.get(MerchantOnboardingInvite, invite_id)
    if row is None:
        raise HTTPException(404, "入驻邀请码不存在")
    row.is_active = False
    db.commit()
    return {"id": str(row.id), "is_active": False}


@router.post("/consumer/merchant-onboarding/unlock-invite")
def unlock_directed_onboarding(payload: UnlockOnboardingIn, db: Db, user: Consumer):
    """Unlock private mobile farmer onboarding using a platform-issued MCH-XXXXXX code."""
    code = payload.code.strip().upper()
    now = _utc_now()

    # Serialize per user
    db.scalar(select(User.id).where(User.id == user.id).with_for_update())

    existing_onboarding = db.scalar(
        select(Merchant).where(Merchant.owner_user_id == user.id, Merchant.consumer_onboarding.is_(True))
    )
    if existing_onboarding is not None:
        return {
            "unlocked": True,
            "merchant_id": str(existing_onboarding.id),
            "merchant_status": existing_onboarding.status,
            "qualification_status": existing_onboarding.qualification_status,
            "label": existing_onboarding.business_name,
        }
    if db.scalar(select(Merchant.id).where(Merchant.owner_user_id == user.id).limit(1)) is not None:
        raise HTTPException(409, "当前账号已是合作商家，请直接进入商家工作台")

    invite = db.scalar(
        select(MerchantOnboardingInvite)
        .where(MerchantOnboardingInvite.code == code)
        .with_for_update()
    )
    if invite is None or not invite.is_active:
        raise HTTPException(404, "入驻邀请码无效或已停用，请联系平台获取")
    if invite.expires_at is not None and invite.expires_at <= now:
        raise HTTPException(409, "该入驻邀请码已过期")
    if invite.used_count >= invite.max_uses:
        raise HTTPException(409, "该入驻邀请码名额已用完")

    invite.used_count += 1
    merchant = Merchant(
        owner_user_id=user.id,
        business_name=(invite.label or "受邀合作农户")[:150],
        status="pending",
        qualification_status="unverified",
        consumer_onboarding=True,
    )
    db.add(merchant)
    db.commit()
    db.refresh(merchant)
    return {
        "unlocked": True,
        "merchant_id": str(merchant.id),
        "merchant_status": merchant.status,
        "qualification_status": merchant.qualification_status,
        "label": invite.label,
    }


# ===========================================================================
# 3. Merchant Mobile Alert Preferences & WeChat Subscribe Quota
# ===========================================================================


class MerchantAlertsUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    notify_new_order: bool | None = None
    notify_pickup_order: bool | None = None
    notify_after_sale: bool | None = None
    notify_low_stock: bool | None = None
    subscribe_granted_count: int = Field(default=0, ge=0, le=10)


def _alert_templates() -> dict[str, str | None]:
    settings = get_settings()
    return {
        "new_order": getattr(settings, "wechat_subscribe_template_order_shipped", None) or None,
        "after_sale": getattr(settings, "wechat_subscribe_template_refund_updated", None) or None,
    }


def _serialize_alerts(pref: MerchantAlertPreference | None) -> dict:
    templates = _alert_templates()
    return {
        "notify_new_order": True if pref is None else bool(pref.notify_new_order),
        "notify_pickup_order": True if pref is None else bool(pref.notify_pickup_order),
        "notify_after_sale": True if pref is None else bool(pref.notify_after_sale),
        "notify_low_stock": False if pref is None else bool(pref.notify_low_stock),
        "subscribe_quota": 0 if pref is None else int(pref.subscribe_quota),
        "wechat_templates": templates,
        "wechat_subscribe_ready": any(bool(v) for v in templates.values()),
    }


@router.get("/merchant/mobile/alerts")
def get_merchant_alert_prefs(db: Db, auth: MerchantAuth, response: Response):
    response.headers["Cache-Control"] = "no-store"
    pref = db.scalar(
        select(MerchantAlertPreference).where(
            MerchantAlertPreference.merchant_id == auth.merchant.id,
            MerchantAlertPreference.user_id == auth.user.id,
        )
    )
    return _serialize_alerts(pref)


@router.post("/merchant/mobile/alerts")
def update_merchant_alert_prefs(payload: MerchantAlertsUpdateIn, db: Db, auth: MerchantAuth):
    now = _utc_now()
    pref = db.scalar(
        select(MerchantAlertPreference)
        .where(
            MerchantAlertPreference.merchant_id == auth.merchant.id,
            MerchantAlertPreference.user_id == auth.user.id,
        )
        .with_for_update()
    )
    if pref is None:
        pref = MerchantAlertPreference(
            merchant_id=auth.merchant.id,
            user_id=auth.user.id,
            notify_new_order=True if payload.notify_new_order is None else payload.notify_new_order,
            notify_pickup_order=True if payload.notify_pickup_order is None else payload.notify_pickup_order,
            notify_after_sale=True if payload.notify_after_sale is None else payload.notify_after_sale,
            notify_low_stock=False if payload.notify_low_stock is None else payload.notify_low_stock,
            subscribe_quota=min(100, payload.subscribe_granted_count),
        )
        db.add(pref)
    else:
        if payload.notify_new_order is not None:
            pref.notify_new_order = payload.notify_new_order
        if payload.notify_pickup_order is not None:
            pref.notify_pickup_order = payload.notify_pickup_order
        if payload.notify_after_sale is not None:
            pref.notify_after_sale = payload.notify_after_sale
        if payload.notify_low_stock is not None:
            pref.notify_low_stock = payload.notify_low_stock
        if payload.subscribe_granted_count > 0:
            pref.subscribe_quota = min(100, pref.subscribe_quota + payload.subscribe_granted_count)
        pref.updated_at = now
    db.commit()
    db.refresh(pref)
    return _serialize_alerts(pref)
