"""Exercise legacy records and media on the disposable P0 rehearsal database."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
import json
from pathlib import Path
import sys
from uuid import NAMESPACE_URL, uuid5

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import MetaData, Table, text

from app.core import product_images
from app.core.consumer_auth import create_consumer_token
from app.core.security import create_access_token, create_platform_access_token
from app.db.session import engine
from app.main import app


IDS = {name: uuid5(NAMESPACE_URL, f"xianlinji.invalid/p0/{name}") for name in
       ("buyer", "owner", "reviewer", "merchant", "store", "category", "product", "order", "child", "line", "request")}
COVER = "7" * 48
LEGACY_REVISION = "20261122_0030"


def photo(color, image_format="PNG"):
    buffer = BytesIO()
    Image.new("RGB", (96, 96), color).save(buffer, format=image_format)
    return buffer.getvalue()


def seed():
    metadata = MetaData()
    with engine.begin() as db:
        assert db.scalar(text("SELECT version_num FROM alembic_version")) == LEGACY_REVISION

        def insert(table, **fields):
            db.execute(Table(table, metadata, autoload_with=db).insert().values(**fields))

        insert("users", id=IDS["buyer"], nickname="迁移演练买家", wechat_openid="dev:p0-migration")
        insert("users", id=IDS["owner"], nickname="迁移演练商家")
        insert("users", id=IDS["reviewer"], nickname="迁移演练审核", is_platform_admin=True)
        insert("merchants", id=IDS["merchant"], owner_user_id=IDS["owner"], business_name="迁移演练农场",
               status="approved", qualification_status="approved")
        insert("stores", id=IDS["store"], merchant_id=IDS["merchant"], name="旧版店铺", slug="migration-p0", status="active")
        insert("categories", id=IDS["category"], name="迁移鲜果", slug="migration-p0")
        insert("products", id=IDS["product"], store_id=IDS["store"], category_id=IDS["category"], sku="P0-01",
               name="旧版商品", unit="盒", price=Decimal("12.50"), stock_quantity=8, status="on_sale",
               review_status="approved", image_storage_key=f"{COVER}.webp",
               image_url=f"/api/v1/products/{IDS['product']}/image")
        insert("consumer_orders", id=IDS["order"], user_id=IDS["buyer"], client_request_id=IDS["request"],
               request_fingerprint="0" * 64, status="pending_payment", total_amount=Decimal("25.00"),
               expires_at=datetime.now(timezone.utc) + timedelta(minutes=30), recipient_name="迁移演练买家",
               recipient_phone="13800000000", province="重庆市", city="重庆市", district="渝北区", address_detail="演练地址")
        insert("merchant_orders", id=IDS["child"], consumer_order_id=IDS["order"], store_id=IDS["store"],
               store_name_snapshot="旧版店铺", status="pending_payment", subtotal_amount=Decimal("25.00"))
        insert("order_items", id=IDS["line"], merchant_order_id=IDS["child"], product_id=IDS["product"],
               product_name_snapshot="旧版商品", product_sku_snapshot="P0-01", unit_snapshot="盒",
               unit_price=Decimal("12.50"), quantity=2, line_total=Decimal("25.00"))
    (product_images.IMAGE_DIR / f"{COVER}.webp").write_bytes(photo("green", "WEBP"))
    print("0030 样本已保存（店铺、商品、旧封面、整单、拆单、订单行）")


def verify_backup():
    with engine.connect() as db:
        assert db.scalar(text("SELECT version_num FROM alembic_version")) == LEGACY_REVISION
        for table, name in (("stores", "store"), ("products", "product"), ("consumer_orders", "order"),
                            ("merchant_orders", "child"), ("order_items", "line")):
            assert db.scalar(text(f"SELECT id FROM {table}")) == IDS[name]
        assert db.scalar(text("SELECT total_amount FROM consumer_orders")) == Decimal("25.00")
        assert db.scalar(text("SELECT image_storage_key FROM products")) == f"{COVER}.webp"
    assert (product_images.IMAGE_DIR / f"{COVER}.webp").read_bytes() == photo("green", "WEBP")
    print("备份恢复验证通过（独立恢复库仍为 0030，旧封面与订单数据一致）")


def ok(response):
    assert response.status_code == 200, response.text
    return response


def verify_upgrade():
    buyer = {"Authorization": f"Bearer {create_consumer_token(IDS['buyer'])[0]}"}
    merchant = {"Authorization": f"Bearer {create_access_token(IDS['owner'], IDS['merchant'])[0]}"}
    reviewer = {"Authorization": f"Bearer {create_platform_access_token(IDS['reviewer'])[0]}"}
    product = f"/api/v1/products/{IDS['product']}"
    store = f"/api/v1/stores/{IDS['store']}"
    order = f"/api/v1/consumer/orders/{IDS['order']}"
    upload = f"/api/v1/merchant/products/{IDS['product']}"
    with TestClient(app) as client:
        original_order = ok(client.get(order, headers=buyer)).json()
        assert original_order["total_amount"] == "25.00"
        assert original_order["stores"][0]["items"][0]["quantity"] == 2
        assert ok(client.get(store)).json()["name"] == "旧版店铺"
        original_product = ok(client.get(product)).json()
        assert original_product["name"] == "旧版商品" and original_product["stock_quantity"] == 8
        assert original_product["image_urls"] == [f"{product}/gallery/{COVER}"]
        original_cover = ok(client.get(f"{product}/image")).content
        assert original_cover[:2] == b"\xff\xd8"
        print("升级后旧交易、商品和封面读取通过")

        for kind in ("logo", "cover"):
            upload_url = f"/api/v1/merchant/stores/{IDS['store']}/images/{kind}"
            result = ok(client.put(upload_url, headers=merchant, files={"file": ("photo.png", photo("blue"), "image/png")}))
            assert ok(client.get(result.json()[f"{kind}_url"])).headers["content-type"] == "image/jpeg"

        result = ok(client.put(f"{upload}/gallery", headers=merchant,
                               data={"layout": json.dumps({"expected": [COVER], "order": [COVER, "new"]})},
                               files=[("files", ("gallery.png", photo("red"), "image/png"))]))
        ids = result.json()["image_ids"]
        assert len(ids) == 2 and ids[0] == COVER
        ok(client.post(f"{upload}/submit-review", headers=merchant))
        ok(client.post(f"/api/v1/platform/products/{IDS['product']}/review", headers=reviewer,
                       json={"decision": "approved"}))
        ok(client.post(f"{upload}/publish", headers=merchant))
        gallery = ok(client.get(product)).json()["image_urls"]
        assert gallery == [f"{product}/gallery/{image_id}" for image_id in ids]
        assert ok(client.get(gallery[0])).content == original_cover
        assert ok(client.get(gallery[1])).headers["content-type"] == "image/jpeg"
        assert ok(client.get(order, headers=buyer)).json() == original_order
        print("商家写入店铺封面和头像、商品有序图集及公开读取通过，旧订单快照保持一致")


if __name__ == "__main__":
    if engine.url.host != "127.0.0.1" or engine.url.database not in {"p0_rehearsal", "p0_restore"}:
        sys.exit("迁移样本仅用于本机演练库")
    product_images.IMAGE_DIR = Path(sys.argv[2]).resolve()
    {"seed": seed, "verify-upgrade": verify_upgrade, "verify-backup": verify_backup}[sys.argv[1]]()
