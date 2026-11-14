"""Optional idempotent local seed for the XianLinJi UI prototype.

Run from backend/ with: python -m app.scripts.seed_demo --apply
This script is NEVER executed on API startup or during migrations.
"""

import argparse
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models import Category, Merchant, Product, Store, User


DEMO_OWNER_EMAIL = "demo-owner@xianlinji.invalid"
DEMO_STORE_SLUG = "qinghe-farm-demo"


def seed(db: Session) -> None:
    user = db.scalar(select(User).where(User.email == DEMO_OWNER_EMAIL))
    if user is None:
        user = User(email=DEMO_OWNER_EMAIL, nickname="青禾农场运营")
        db.add(user)
        db.flush()

    merchant = db.scalar(
        select(Merchant).where(
            Merchant.owner_user_id == user.id,
            Merchant.business_name == "青禾农场",
        )
    )
    if merchant is None:
        merchant = Merchant(
            owner_user_id=user.id,
            business_name="青禾农场",
            description="本地直供 · 新鲜履约",
            status="approved",
        )
        db.add(merchant)
        db.flush()

    store = db.scalar(select(Store).where(Store.slug == DEMO_STORE_SLUG))
    if store is None:
        store = Store(
            merchant_id=merchant.id,
            name="青禾农场",
            slug=DEMO_STORE_SLUG,
            description="渝北本地绿色农场，时令鲜货每日采摘。",
            province="重庆市",
            city="重庆市",
            district="渝北区",
            address_line="演示店铺地址（非真实地址）",
            status="active",
        )
        db.add(store)
        db.flush()
    elif store.merchant_id != merchant.id:
        raise ValueError("演示店铺 slug 已被其他商家占用，已取消初始化。")

    category_by_slug = {}
    for name, slug, sort_order in (
        ("时令蔬菜", "seasonal-vegetables", 1),
        ("新鲜水果", "fresh-fruits", 2),
        ("地方特产", "local-specialties", 3),
    ):
        category = db.scalar(select(Category).where(Category.slug == slug))
        if category is None:
            category = Category(name=name, slug=slug, sort_order=sort_order)
            db.add(category)
            db.flush()
        category_by_slug[slug] = category

    for sku, name, category_slug, unit, price, list_price, stock, origin in (
        ("DEMO-QH-BOKCHOY-500G", "有机小白菜", "seasonal-vegetables", "500g", "12.80", "15.90", 120, "渝北"),
        ("DEMO-QH-CITRUS-1KG", "渝北柑橘", "fresh-fruits", "1kg", "18.90", "23.90", 80, "渝北"),
        ("DEMO-QH-STRAWBERRY-500G", "本地奶油草莓", "fresh-fruits", "500g", "29.90", "39.90", 60, "重庆"),
    ):
        existing = db.scalar(select(Product).where(Product.store_id == store.id, Product.sku == sku))
        if existing is None:
            db.add(
                Product(
                    store_id=store.id,
                    category_id=category_by_slug[category_slug].id,
                    sku=sku,
                    name=name,
                    unit=unit,
                    price=Decimal(price),
                    list_price=Decimal(list_price),
                    stock_quantity=stock,
                    origin_place=origin,
                    status="on_sale",
                )
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Create optional demo merchant/store/product data")
    parser.add_argument("--apply", action="store_true", help="Commit demo records to the local database")
    args = parser.parse_args()

    if not args.apply:
        print("No changes made. Run with --apply to insert demo data.")
        return

    with SessionLocal.begin() as db:
        seed(db)
    print("Demo data ready: 青禾农场, 3 categories, 3 sample products.")


if __name__ == "__main__":
    main()
