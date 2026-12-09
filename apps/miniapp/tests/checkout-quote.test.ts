import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import {
  addressBlocksDelivery,
  compareCheckoutQuotes,
  estimateCouponReduction,
  pickBestCouponId,
} from '../src/services/checkout-quote.ts'

describe('checkout-quote service', () => {
  it('flags out-of-range and paused delivery issues as blocking', () => {
    assert.equal(addressBlocksDelivery({ delivery_issue: 'address_out_of_range' } as never), true)
    assert.equal(addressBlocksDelivery({ delivery_issue: 'delivery_paused' } as never), true)
    assert.equal(addressBlocksDelivery({ delivery_issue: null } as never), false)
  })

  it('returns undefined when quote totals and store lines are unchanged', () => {
    const base = {
      total_amount: '58.00',
      points_applied: 0,
      coupon_discount: 0,
      stores: [
        {
          store_id: 's1',
          store_name: '青禾农场',
          subtotal_amount: '50.00',
          delivery_fee: '8.00',
          lines: [{ product_id: 'p1', name: '红颜草莓', unit_price: '25.00' }],
        },
      ],
    }
    assert.equal(compareCheckoutQuotes(base as never, structuredClone(base) as never), undefined)
  })

  it('detects unit price and delivery fee changes accurately', () => {
    const prev = {
      total_amount: '58.00',
      points_applied: 0,
      coupon_discount: 0,
      stores: [
        {
          store_id: 's1',
          store_name: '青禾农场',
          subtotal_amount: '50.00',
          delivery_fee: '8.00',
          lines: [{ product_id: 'p1', name: '红颜草莓', unit_price: '25.00' }],
        },
      ],
    }
    const next = {
      ...prev,
      total_amount: '66.00',
      stores: [
        {
          store_id: 's1',
          store_name: '青禾农场',
          subtotal_amount: '54.00',
          delivery_fee: '12.00',
          lines: [{ product_id: 'p1', name: '红颜草莓', unit_price: '27.00' }],
        },
      ],
    }
    const diff = compareCheckoutQuotes(prev as never, next as never)
    assert.ok(diff)
    assert.equal(diff.totalChanged, true)
    assert.equal(diff.before, '58.00')
    assert.equal(diff.after, '66.00')
    assert.equal(diff.stores.length, 1)
    assert.deepEqual(
      diff.stores[0].rows.map((r) => r.id),
      ['goods', 'p1', 'delivery'],
    )
  })
})

describe('coupon estimation and auto-best recommendation', () => {
  const cart = [
    { storeId: 'store-a', categoryId: 'cat-fruit', price: '40.00', quantity: 2 },
    { storeId: 'store-b', categoryId: 'cat-grain', price: '20.00', quantity: 1 },
  ]

  it('computes percentage-off discount coupons with cap and store scopes accurately', () => {
    const discountRes = estimateCouponReduction(
      {
        id: 'c-disc',
        status: 'available',
        scope_type: 'all',
        minimum_cents: 5000,
        discount_cents: 0,
        discount_bps: 8500,
        max_discount_cents: 1200,
      },
      cart,
    )
    assert.equal(discountRes.reason, '')
    assert.equal(discountRes.reduction, 1200)

    const storeMiss = estimateCouponReduction(
      {
        id: 'c-store-b',
        status: 'available',
        scope_type: 'store',
        store_id: 'store-b',
        minimum_cents: 3000,
        discount_cents: 500,
      },
      cart,
    )
    assert.equal(storeMiss.reduction, 0)
    assert.match(storeMiss.reason, /还差/)
  })

  it('picks the highest-savings eligible coupon and skips held/expired ones', () => {
    const best = pickBestCouponId(
      [
        { id: 'c-held', status: 'held', scope_type: 'all', minimum_cents: 1000, discount_cents: 3000 },
        { id: 'c-small', status: 'available', scope_type: 'all', minimum_cents: 5000, discount_cents: 800 },
        { id: 'c-best', status: 'available', scope_type: 'store', store_id: 'store-a', minimum_cents: 6000, discount_cents: 0, discount_bps: 8000, max_discount_cents: 1500 },
      ],
      cart,
    )
    assert.equal(best, 'c-best')
  })
})
