"""Shared storefront visibility for catalog, checkout and inventory reports."""

from app.models.category import Category
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.store import Store


def public_store_conditions():
    return (Store.status == "active", Merchant.status == "approved",
            Merchant.qualification_status == "approved")


def product_catalog(stmt):
    return (stmt.select_from(Product)
            .join(Store, Product.store_id == Store.id)
            .join(Merchant, Store.merchant_id == Merchant.id)
            .join(Category, Product.category_id == Category.id))


def public_product_conditions():
    return (Product.deleted_at.is_(None), Product.status == "on_sale",
            Product.review_status == "approved", Category.is_active.is_(True),
            *public_store_conditions())
