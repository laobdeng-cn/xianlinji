"""Idempotent production launch bootstrap for 「自戎贡耕」.

Provisions baseline catalog categories, stored-value recharge tiers (no paid
membership tiers), and an optional founder private-domain invite code.
Does NOT create any fake demo accounts, fake orders, or hardcoded passwords.

Usage:
    # Preview changes (dry-run)
    python -m app.scripts.bootstrap_production --founder-code ZRGG2026 --founder-quota 50

    # Apply changes atomically
    python -m app.scripts.bootstrap_production --apply --founder-code ZRGG2026 --founder-quota 50
"""

from __future__ import annotations

import argparse
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.category import Category
from app.models.consumer_membership import MemberInviteCode
from app.models.phase5_p1 import StoredValueTier

DEFAULT_CATEGORIES: list[tuple[str, str, int]] = [
    ("新鲜蔬菜", "fresh-vegetables", 10),
    ("时令水果", "seasonal-fruits", 20),
    ("粮油副食", "grains-oils", 30),
    ("禽畜肉蛋", "meat-eggs", 40),
    ("水产海鲜", "seafood", 50),
    ("农家特产", "local-specialties", 60),
]

DEFAULT_WALLET_TIERS: list[dict] = [
    {
        "title": "家庭尝鲜储值卡",
        "pay_cents": 20000,
        "bonus_cents": 1500,
        "perk_note": "充 ¥200 立赠 ¥15 · 结算直接余额付款 · 售后原路退回",
        "sort_order": 10,
    },
    {
        "title": "邻里常备储值卡",
        "pay_cents": 50000,
        "bonus_cents": 4500,
        "perk_note": "充 ¥500 立赠 ¥45 · 适合日常蔬菜鲜果与本地自提复购",
        "sort_order": 20,
    },
    {
        "title": "家庭大额储值卡",
        "pay_cents": 100000,
        "bonus_cents": 10000,
        "perk_note": "充 ¥1000 立赠 ¥100 · 全年有效 · 无会员等级门槛",
        "sort_order": 30,
    },
]


def run_bootstrap(
    *,
    apply: bool,
    founder_code: str | None = None,
    founder_quota: int = 50,
    founder_welcome_points: int = 200,
    founder_expires_days: int = 180,
) -> dict:
    summary = {
        "apply": apply,
        "categories_created": [],
        "wallet_tiers_created": [],
        "founder_invite_created": None,
    }
    normalized_code = founder_code.strip().upper() if founder_code else None
    if normalized_code and not re.fullmatch(r"[A-Z0-9_-]{4,24}", normalized_code):
        raise SystemExit("--founder-code 必须为 4~24 位字母、数字、下划线或连字符")
    if founder_quota < 1 or founder_quota > 10000:
        raise SystemExit("--founder-quota 必须在 1..10000 之间")

    with SessionLocal() as db:
        existing_slugs = set(db.scalars(select(Category.slug)).all())
        for name, slug, sort_order in DEFAULT_CATEGORIES:
            if slug not in existing_slugs:
                summary["categories_created"].append(f"{name} ({slug})")
                if apply:
                    db.add(Category(name=name, slug=slug, sort_order=sort_order))

        existing_tier_titles = set(db.scalars(select(StoredValueTier.title)).all())
        for tier in DEFAULT_WALLET_TIERS:
            if tier["title"] not in existing_tier_titles:
                summary["wallet_tiers_created"].append(tier["title"])
                if apply:
                    db.add(StoredValueTier(**tier, is_active=True))

        if normalized_code:
            exists = db.scalar(select(MemberInviteCode.id).where(MemberInviteCode.code == normalized_code))
            if exists is None:
                summary["founder_invite_created"] = {
                    "code": normalized_code,
                    "max_uses": founder_quota,
                    "reward_points": founder_welcome_points,
                    "expires_days": founder_expires_days,
                }
                if apply:
                    db.add(
                        MemberInviteCode(
                            code=normalized_code,
                            kind="platform",
                            label="开服创始内部邀请码",
                            max_uses=founder_quota,
                            used_count=0,
                            reward_points=founder_welcome_points,
                            inviter_reward_points=0,
                            expires_at=datetime.now(timezone.utc) + timedelta(days=founder_expires_days),
                            is_active=True,
                        )
                    )

        if apply:
            db.commit()
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="自戎贡耕 · 生产环境幂等开服初始化脚本")
    parser.add_argument("--apply", action="store_true", help="提交写入数据库（默认仅预演输出）")
    parser.add_argument("--founder-code", default=None, help="可选：创建首批平台创始邀请码（如 ZRGG2026）")
    parser.add_argument("--founder-quota", type=int, default=50, help="创始邀请码可用名额（默认 50）")
    parser.add_argument("--welcome-points", type=int, default=200, help="受邀开通赠送积分（默认 200）")
    parser.add_argument("--expires-days", type=int, default=180, help="创始邀请码有效天数（默认 180）")
    args = parser.parse_args()

    result = run_bootstrap(
        apply=args.apply,
        founder_code=args.founder_code,
        founder_quota=args.founder_quota,
        founder_welcome_points=args.welcome_points,
        founder_expires_days=args.expires_days,
    )
    mode = "已提交写入" if args.apply else "预演模式（未修改数据库，加 --apply 生效）"
    print(f"[{mode}]")
    print(f"  新增商品分类: {result['categories_created'] or '无（已存在）'}")
    print(f"  新增储值档位: {result['wallet_tiers_created'] or '无（已存在）'}")
    print(f"  新增创始邀请码: {result['founder_invite_created'] or '无（未指定或已存在）'}")


if __name__ == "__main__":
    main()
