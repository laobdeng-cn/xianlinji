import assert from 'node:assert/strict'
import test from 'node:test'
import { isActivePaidPickupOrder, resolveMinePickupBanner } from '../src/services/mine-pickup-helpers.ts'

test('single active paid pickup order renders direct 出示自提码 voucher banner', () => {
  const banner = resolveMinePickupBanner({
    loggedIn: true,
    fetchFailed: false,
    orders: [
      {
        id: 'ord-1',
        status: 'paid',
        fulfillment_mode: 'pickup',
        pickup_point_name: '青禾农场 · 东门自提点',
        pickup_hours: '08:00-18:00',
        pickup_code: 'ZT8842',
        pickup_verified_at: null,
        stores: [{ status: 'paid' }],
      },
    ],
  })
  assert.deepEqual(banner, {
    kind: 'single',
    orderId: 'ord-1',
    pointName: '青禾农场 · 东门自提点',
    hours: '08:00-18:00',
    ctaLabel: '出示自提码',
  })
})

test('verified, cancelled, expired, unpaid, delivery, or refunded orders never render a pickup voucher', () => {
  const nonActive = [
    { id: '1', status: 'paid' as const, fulfillment_mode: 'pickup' as const, pickup_code: 'ZT1', pickup_verified_at: '2026-12-24T08:00:00Z' },
    { id: '2', status: 'cancelled' as const, fulfillment_mode: 'pickup' as const, pickup_code: 'ZT2', pickup_verified_at: null },
    { id: '3', status: 'expired' as const, fulfillment_mode: 'pickup' as const, pickup_code: 'ZT3', pickup_verified_at: null },
    { id: '4', status: 'pending_payment' as const, fulfillment_mode: 'pickup' as const, pickup_code: 'ZT4', pickup_verified_at: null },
    { id: '5', status: 'paid' as const, fulfillment_mode: 'delivery' as const, pickup_code: null, pickup_verified_at: null },
    { id: '6', status: 'paid' as const, fulfillment_mode: 'pickup' as const, pickup_code: 'ZT6', pickup_verified_at: null, stores: [{ status: 'refunded' }] },
    { id: '7', status: 'paid' as const, fulfillment_mode: 'pickup' as const, pickup_code: '', pickup_verified_at: null },
    { id: '8', status: 'paid' as const, fulfillment_mode: 'pickup' as const, pickup_code: 'ZT8', pickup_verified_at: null, stores: [{ status: 'paid', after_sale_options: { fulfillment_skipped: true } }] },
    { id: '9', status: 'paid' as const, fulfillment_mode: 'pickup' as const, pickup_code: 'ZT9', pickup_verified_at: null, stores: [{ status: 'paid', after_sale_options: { in_progress: true } }] },
    { id: '10', status: 'paid' as const, fulfillment_mode: 'pickup' as const, pickup_code: 'ZT10', pickup_verified_at: null, payment_pending_confirmation: true, stores: [{ status: 'paid' }] },
    { id: '11', status: 'paid' as const, fulfillment_mode: 'pickup' as const, pickup_code: 'ZT11', pickup_verified_at: null, payment_requires_review: true, stores: [{ status: 'paid' }] },
  ]
  for (const order of nonActive) {
    assert.equal(isActivePaidPickupOrder(order), false)
  }
  const banner = resolveMinePickupBanner({ loggedIn: true, fetchFailed: false, orders: nonActive })
  assert.deepEqual(banner, { kind: 'none' })
})

test('multiple active paid pickup orders list pickup points and route to 查自提订单', () => {
  const banner = resolveMinePickupBanner({
    loggedIn: true,
    fetchFailed: false,
    orders: [
      { id: 'o1', status: 'paid', fulfillment_mode: 'pickup', pickup_point_name: '东门自提点', pickup_code: 'ZT1', stores: [{ status: 'paid' }] },
      { id: 'o2', status: 'paid', fulfillment_mode: 'pickup', pickup_point_name: '南门自提点', pickup_code: 'ZT2', stores: [{ status: 'paid' }] },
    ],
  })
  assert.deepEqual(banner, {
    kind: 'multiple',
    count: 2,
    pointsSummary: '东门自提点、南门自提点',
    ctaLabel: '查自提订单',
  })
})

test('unverified order fetch failure never fabricates a pickup code and only shows 查自提订单 when hinted', () => {
  assert.deepEqual(
    resolveMinePickupBanner({ loggedIn: true, fetchFailed: true, orders: [], hasPotentialOrdersHint: true }),
    { kind: 'unverified', ctaLabel: '查自提订单' },
  )
  assert.deepEqual(
    resolveMinePickupBanner({ loggedIn: true, fetchFailed: true, orders: [], hasPotentialOrdersHint: false }),
    { kind: 'none' },
  )
  assert.deepEqual(
    resolveMinePickupBanner({ loggedIn: false, fetchFailed: false, orders: [{ id: 'o1', status: 'paid', fulfillment_mode: 'pickup', pickup_code: 'ZT1' }] }),
    { kind: 'none' },
  )
})
