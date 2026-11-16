"""Pure contract tests; do not require Docker or test database."""

import unittest
import uuid
from decimal import Decimal

from pydantic import ValidationError

from app.schemas.consumer import AddressIn, CreateOrderIn, OrderLineIn
from app.services.checkout import fingerprint


class Phase6ContractTests(unittest.TestCase):
    def test_duplicate_cart_items_rejected(self):
        product = uuid.uuid4()
        with self.assertRaises(ValidationError):
            CreateOrderIn(
                client_request_id=uuid.uuid4(), address_id=uuid.uuid4(),
                items=[OrderLineIn(product_id=product, quantity=1),
                       OrderLineIn(product_id=product, quantity=2)],
            )

    def test_quantity_must_be_positive(self):
        with self.assertRaises(ValidationError):
            OrderLineIn(product_id=uuid.uuid4(), quantity=0)

    def test_idempotency_fingerprint_independent_of_item_order(self):
        a, b, address = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        common = {"client_request_id": uuid.uuid4(), "address_id": address}
        one = CreateOrderIn(**common, items=[OrderLineIn(product_id=a, quantity=2),
                                              OrderLineIn(product_id=b, quantity=3)])
        two = CreateOrderIn(**common, items=[OrderLineIn(product_id=b, quantity=3),
                                              OrderLineIn(product_id=a, quantity=2)])
        self.assertEqual(fingerprint(one), fingerprint(two))

    def test_address_phone_validation(self):
        with self.assertRaises(ValidationError):
            AddressIn(recipient_name="张三", recipient_phone="abc", province="重庆市",
                      city="重庆市", district="渝北区", detail="金开大道100号")


if __name__ == "__main__":
    unittest.main()
