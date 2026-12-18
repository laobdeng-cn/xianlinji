from types import SimpleNamespace

from app.services.consumer_points import refund_line_discounts
from app.services.delivery import quote_digest


def test_refund_rounding_conserves_both_discounts_and_cash():
    for count in range(1, 10):
        for price in range(1, 6):
            for total in range(count * (price - 1) + 1):
                for points in range(total + 1):
                    item = SimpleNamespace(quantity=count, points_discount=points, coupon_discount=total - points)
                    cumulative = restored = 0
                    for prior in range(count):
                        discount, credit = refund_line_discounts(item, prior, 1)
                        assert 0 <= credit <= discount < price
                        cumulative += discount
                        restored += credit
                        assert refund_line_discounts(item, 0, prior + 1) == (cumulative, restored)
                    assert (cumulative, restored) == (total, points)


def test_equal_total_reallocation_invalidates_quote():
    address = SimpleNamespace(id=1, recipient_name="A", recipient_phone="P",
                              province="Z", city="H", district="X", detail="D")
    def digest(coupons):
        return quote_digest(address, {}, [], "claim", coupons, {1: 5, 2: 3})

    assert digest({1: 8, 2: 2}) == digest({2: 2, 1: 8})
    assert digest({1: 8, 2: 2}) != digest({1: 2, 2: 8})
