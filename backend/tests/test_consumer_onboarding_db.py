"""Exercise consumer applications through the shared platform qualification queue."""

import os
import uuid

import pytest
from fastapi.testclient import TestClient

from app.api.v1.routes import qualification
from app.core.consumer_auth import create_consumer_token
from app.core.security import create_platform_access_token
from app.db.session import SessionLocal
from app.main import app
from app.models.merchant import Merchant
from app.models.user import User

pytestmark = pytest.mark.skipif(os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1", reason="Disposable PostgreSQL required")


def test_consumer_qualification_uses_shared_review_and_private_evidence(monkeypatch, tmp_path):
    settings = qualification.get_settings().model_copy(update={"consumer_onboarding_enabled": True})
    monkeypatch.setattr(qualification, "get_settings", lambda: settings)
    monkeypatch.setattr(qualification, "EVIDENCE_DIR", tmp_path / "evidence")
    with SessionLocal() as db:
        owner = User(wechat_openid=f"wx-owner-{uuid.uuid4()}")
        stranger = User(wechat_openid=f"wx-other-{uuid.uuid4()}")
        admin = User(is_platform_admin=True)
        db.add_all([owner, stranger, admin])
        db.flush()
        owner_token, _ = create_consumer_token(owner.id)
        stranger_token, _ = create_consumer_token(stranger.id)
        admin_token, _ = create_platform_access_token(admin.id)
        db.commit()
    buyer = {"Authorization": f"Bearer {owner_token}"}
    other = {"Authorization": f"Bearer {stranger_token}"}
    platform = {"Authorization": f"Bearer {admin_token}"}
    client = TestClient(app)
    base = "/api/v1/consumer/merchant-onboarding"
    payload = {"entity_type": "farmer", "legal_name": "隔离测试种植户", "contact_name": "测试申请人",
               "contact_phone": "000-12345678", "business_address": "隔离测试街道演练地点"}
    assert client.get(base).status_code == 401
    assert client.get(base, headers=buyer).json()["applications"] == []
    first = client.post(base, json=payload, headers=buyer)
    assert first.status_code == 201, first.text
    assert client.post(base, json=payload, headers=buyer).status_code == 409
    application_id = first.json()["id"]
    path = f"{base}/{application_id}"
    assert client.put(path, json=payload, headers=other).status_code == 404
    assert client.get(base, headers=other).json()["applications"] == []
    changed = client.put(path, json={**payload, "legal_name": "已补全经营名称"}, headers=buyer)
    assert changed.status_code == 200, changed.text
    assert client.post(path + "/submit", headers=buyer).status_code == 422
    evidence = b"%PDF-1.4\n" + b"synthetic qualification evidence\n" * 2

    def upload(app_path):
        documents = []
        for kind in ("identity_proof", "agriculture_proof"):
            result = client.post(app_path + "/documents", headers=buyer, data={"document_type": kind},
                                 files={"file": ("test.pdf", evidence, "application/pdf")})
            assert result.status_code == 201, result.text
            documents.append(result.json()["id"])
        return documents

    document_id, _ = upload(path)
    private_file = f"{path}/documents/{document_id}"
    assert client.get(private_file, headers=other).status_code == 404
    assert client.get(private_file, headers=buyer).content == evidence
    assert client.post(path + "/submit", headers=other).status_code == 404
    first_submit = client.post(path + "/submit", headers=buyer)
    assert first_submit.json()["status"] == "submitted"
    assert client.post(path + "/submit", headers=buyer).json() == first_submit.json()
    assert client.delete(private_file, headers=buyer).status_code == 409

    review_url = f"/api/v1/platform/verifications/{application_id}"
    assert client.get(review_url, headers=platform).status_code == 200
    assert client.get(f"{review_url}/documents/{document_id}", headers=platform).content == evidence
    assert client.post(review_url + "/review", json={"decision": "rejected", "note": "请补充有效的证明"}, headers=platform).status_code == 200
    record = client.get(base, headers=buyer).json()["applications"][0]
    assert record["status"] == "rejected" and record["review_note"] == "请补充有效的证明"
    inbox = client.get("/api/v1/consumer/inbox", headers=buyer).json()["items"]
    assert len(inbox) == 1 and inbox[0]["target"] == "/pages/merchant/onboarding"
    assert client.get("/api/v1/consumer/inbox", headers=other).json()["items"] == []

    repeat = client.post(base, json=payload, headers=buyer)
    assert repeat.status_code == 201 and repeat.json()["merchant_id"] == first.json()["merchant_id"]
    new_id = repeat.json()["id"]
    second_path = f"{base}/{new_id}"
    upload(second_path)
    assert client.post(second_path + "/submit", headers=buyer).status_code == 200
    assert client.post(f"/api/v1/platform/verifications/{new_id}/review", json={"decision": "approved"}, headers=platform).status_code == 200
    assert client.post(base, json=payload, headers=buyer).status_code == 409
    with SessionLocal() as db:
        merchant = db.get(Merchant, uuid.UUID(first.json()["merchant_id"]))
        assert merchant.status == "pending" and merchant.qualification_status == "approved"
