import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import {
  addressBlocksDelivery,
  compareCheckoutQuotes,
  estimateCouponReduction,
  pickBestCouponId,
  resolvePickupRestrictionNote,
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

describe('Round 10 multi-spec quote comparison and pickup restriction fallback', () => {
  it('returns undefined for identical multi-spec quotes of the same product (NEW-P1-01)', () => {
    const quote = {
      total_amount: '72.00',
      points_applied: 0,
      coupon_discount: 0,
      stores: [
        {
          store_id: 's1',
          store_name: '自戎农场',
          subtotal_amount: '72.00',
          delivery_fee: '0.00',
          lines: [
            { product_id: 'p1', spec_id: 'sp-small', spec_label: '500g小装', name: '甜玉米', unit_price: '20.00' },
            { product_id: 'p1', spec_id: 'sp-large', spec_label: '1.5kg家庭装', name: '甜玉米', unit_price: '52.00' },
          ],
        },
      ],
    }
    assert.equal(compareCheckoutQuotes(quote as never, structuredClone(quote) as never), undefined)
  })

  it('reports exact spec label when only one spec of a multi-spec product changes price', () => {
    const prev = {
      total_amount: '72.00',
      points_applied: 0,
      coupon_discount: 0,
      stores: [
        {
          store_id: 's1',
          store_name: '自戎农场',
          subtotal_amount: '72.00',
          delivery_fee: '0.00',
          lines: [
            { product_id: 'p1', spec_id: 'sp-small', spec_label: '500g小装', name: '甜玉米', unit_price: '20.00' },
            { product_id: 'p1', spec_id: 'sp-large', spec_label: '1.5kg家庭装', name: '甜玉米', unit_price: '52.00' },
          ],
        },
      ],
    }
    const next = structuredClone(prev)
    next.total_amount = '75.00'
    next.stores[0].subtotal_amount = '75.00'
    next.stores[0].lines[1].unit_price = '55.00'
    const diff = compareCheckoutQuotes(prev as never, next as never)
    assert.ok(diff)
    assert.equal(diff.totalChanged, true)
    const specRow = diff.stores[0].rows.find(r => r.id === 'p1:sp-large')
    assert.ok(specRow)
    assert.match(specRow.label, /1\.5kg家庭装/)
    assert.equal(specRow.before, '52.00')
    assert.equal(specRow.after, '55.00')
  })

  it('produces accurate pickup restriction fallback notes for cross-store, paused pickup, and empty pickup stores (R3-P1-02 / R4-P2-02)', () => {
    assert.match(
      resolvePickupRestrictionNote({ storeIds: ['s1', 's2'], eligiblePointsCount: 0 }),
      /跨店/,
    )
    assert.match(
      resolvePickupRestrictionNote({ storeIds: ['s1'], eligiblePointsCount: 0, pickupServicePaused: true }),
      /暂停自提/,
    )
    assert.match(
      resolvePickupRestrictionNote({ storeIds: ['s1'], eligiblePointsCount: 0, pickupServicePaused: false }),
      /暂无可用自提点/,
    )
    assert.equal(
      resolvePickupRestrictionNote({ storeIds: ['s1'], eligiblePointsCount: 2 }),
      '',
    )
  })
})
