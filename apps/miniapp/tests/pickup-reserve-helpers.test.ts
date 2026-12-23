import assert from 'node:assert/strict'
import test from 'node:test'

import {
  buildCatalogQueryString,
  buildReservationQueryString,
  cancelReservationNotice,
  clearPendingRequestByIntent,
  confirmedReservationStatusNotice,
  deriveUserScopeFromToken,
  getOrCreatePendingRequestId,
  getPendingEntryForIntent,
  getPendingRequestIdForIntent,
  hashReserveIntent,
  listPendingEntriesForPoint,
  markPendingEntryConfirmed,
  PENDING_RESERVE_MAP_KEY,
  pickSellableProductAndSpec,
  resolveSubmitReservationAction,
  type StorageAdapter,
} from '../src/services/pickup-reserve-helpers.ts'

function createMemoryStorage(): StorageAdapter & { dump: () => Record<string, unknown> } {
  const store = new Map<string, unknown>()
  return {
    get: (k) => store.get(k),
    set: (k, v) => {
      store.set(k, JSON.parse(JSON.stringify(v)))
    },
    remove: (k) => {
      store.delete(k)
    },
    dump: () => Object.fromEntries(store.entries()),
  }
}

function makeFakeJwt(sub: string, nonce: string): string {
  const b64 = (obj: unknown) =>
    Buffer.from(JSON.stringify(obj), 'utf8').toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
  return `${b64({ alg: 'HS256', typ: 'JWT' })}.${b64({ sub, nonce })}.sig`
}

test('buildCatalogQueryString and buildReservationQueryString work without global URLSearchParams', () => {
  const orig = (globalThis as Record<string, unknown>).URLSearchParams
  try {
    delete (globalThis as Record<string, unknown>).URLSearchParams
    assert.equal(typeof (globalThis as Record<string, unknown>).URLSearchParams, 'undefined')
    assert.equal(buildCatalogQueryString('store-a/1', 100, 100), 'limit=100&offset=100&store_id=store-a%2F1')
    assert.equal(buildCatalogQueryString(undefined, 0, 50), 'limit=50')
    assert.equal(
      buildReservationQueryString('11111111-2222-3333-4444-555555555555'),
      'client_request_id=11111111-2222-3333-4444-555555555555',
    )
    assert.equal(buildReservationQueryString(''), '')
  } finally {
    ;(globalThis as Record<string, unknown>).URLSearchParams = orig
  }
})

test('multi-pending pickup intents preserve A requestId when B succeeds and never store plaintext phone/note', () => {
  const storage = createMemoryStorage()
  const userScope = deriveUserScopeFromToken(makeFakeJwt('user-alpha', 'tok-1'))
  let seq = 0
  const nextUuid = () => `00000000-0000-4000-8000-00000000000${++seq}`

  const intentA = hashReserveIntent({
    pointId: 'pt-1',
    productId: 'prod-1',
    productSpecId: 'spec-1',
    quantity: 2,
    pickupDate: '2026-12-24',
    contactName: '王大爷',
    contactPhone: '13899998888',
    note: '晚饭后取货',
  })
  const intentB = hashReserveIntent({
    pointId: 'pt-1',
    productId: 'prod-2',
    productSpecId: '',
    quantity: 1,
    pickupDate: '2026-12-24',
    contactName: '王大爷',
    contactPhone: '13899998888',
    note: '另一单',
  })

  // 1. Submit A (network timeout -> response lost)
  const firstA = getOrCreatePendingRequestId(storage, userScope, intentA, 'pt-1', nextUuid, 1000)
  assert.equal(firstA.reused, false)

  // Verify zero plaintext PII in storage
  const rawDump = JSON.stringify(storage.dump()[PENDING_RESERVE_MAP_KEY])
  assert.equal(rawDump.includes('13899998888'), false)
  assert.equal(rawDump.includes('王大爷'), false)
  assert.equal(rawDump.includes('晚饭后取货'), false)

  // 2. Submit B and B succeeds -> clears ONLY B
  const firstB = getOrCreatePendingRequestId(storage, userScope, intentB, 'pt-1', nextUuid, 2000)
  assert.notEqual(firstB.requestId, firstA.requestId)
  clearPendingRequestByIntent(storage, userScope, intentB, 2500)

  // 3. Retry A -> MUST reuse A's exact original requestId!
  const retryA = getOrCreatePendingRequestId(storage, userScope, intentA, 'pt-1', nextUuid, 3000)
  assert.equal(retryA.reused, true)
  assert.equal(retryA.requestId, firstA.requestId)

  const pendingForPt = listPendingEntriesForPoint(storage, userScope, 'pt-1', 3000)
  assert.equal(pendingForPt.length, 1)
  assert.equal(pendingForPt[0]?.requestId, firstA.requestId)
})

test('user scope isolates accounts on logout/switch and preserves scope across token refresh for same user', () => {
  const storage = createMemoryStorage()
  const scopeA1 = deriveUserScopeFromToken(makeFakeJwt('user-A', 'login-1'))
  const scopeA2 = deriveUserScopeFromToken(makeFakeJwt('user-A', 'login-2'))
  const scopeB = deriveUserScopeFromToken(makeFakeJwt('user-B', 'login-1'))

  assert.equal(scopeA1, scopeA2)
  assert.notEqual(scopeA1, scopeB)
  assert.equal(deriveUserScopeFromToken(''), '')

  const intent = hashReserveIntent({
    pointId: 'pt-1',
    productId: 'prod-1',
    productSpecId: '',
    quantity: 1,
    pickupDate: '2026-12-24',
    contactName: '李四',
    contactPhone: '13900001111',
    note: '',
  })
  const created = getOrCreatePendingRequestId(storage, scopeA1, intent, 'pt-1', () => 'req-a-1', 1000)
  assert.equal(getPendingRequestIdForIntent(storage, scopeA2, intent, 2000), created.requestId)
  assert.equal(getPendingRequestIdForIntent(storage, scopeB, intent, 2000), null)
})

test('pickSellableProductAndSpec skips sold-out items and auto-selects 101st in-stock item after pagination', () => {
  const first100SoldOut = Array.from({ length: 100 }, (_, i) => ({
    id: `sold-${i}`,
    stock_quantity: 0,
    specs: [{ id: `sp-${i}`, stock_quantity: 0, is_active: true }],
  }))
  const page1Pick = pickSellableProductAndSpec(first100SoldOut, '', '')
  assert.equal(page1Pick.productId, '')
  assert.equal(page1Pick.specId, '')
  assert.equal(page1Pick.allSoldOut, true)

  const with101stInStock = [
    ...first100SoldOut,
    {
      id: 'prod-101',
      stock_quantity: 5,
      specs: [
        { id: 'sp-101-out', stock_quantity: 0, is_active: true },
        { id: 'sp-101-ok', stock_quantity: 5, is_active: true },
      ],
    },
  ]
  const page2Pick = pickSellableProductAndSpec(with101stInStock, page1Pick.productId, page1Pick.specId)
  assert.equal(page2Pick.productId, 'prod-101')
  assert.equal(page2Pick.specId, 'sp-101-ok')
  assert.equal(page2Pick.allSoldOut, false)
})

test('cancelReservationNotice distinguishes manual_review from released', () => {
  assert.equal(cancelReservationNotice('manual_review'), '已取消预约，库存变动已转平台人工核库')
  assert.equal(cancelReservationNotice('released'), '已取消预约并释放库存')
  assert.equal(cancelReservationNotice(undefined), '已取消预约并释放库存')
})

test('reconcile-confirmed A blocks silent new UUID rotation until user explicitly confirms another booking (same & cross store)', () => {
  const storage = createMemoryStorage()
  const scope = deriveUserScopeFromToken(makeFakeJwt('user-reconcile', 'tok-1'))
  let seq = 0
  const nextUuid = () => `00000000-0000-4000-8000-00000000010${++seq}`

  const intentA = hashReserveIntent({
    pointId: 'pt-1',
    productId: 'prod-1',
    productSpecId: 'spec-1',
    quantity: 1,
    pickupDate: '2026-12-24',
    contactName: '赵大叔',
    contactPhone: '13800001414',
    note: '晚点取',
  })
  const intentB = hashReserveIntent({
    pointId: 'pt-2',
    productId: 'prod-2',
    productSpecId: '',
    quantity: 1,
    pickupDate: '2026-12-24',
    contactName: '赵大叔',
    contactPhone: '13800001414',
    note: '跨店预约',
  })

  // 1. Submit A (A1) -> server succeeds but response lost
  const actA1 = resolveSubmitReservationAction(storage, scope, intentA, 'pt-1', nextUuid, 1000)
  assert.equal(actA1.kind, 'proceed')
  assert.equal(actA1.reused, false)
  const reqA1 = actA1.requestId

  // 2. Submit B on another store (pt-2) -> B succeeds & clears ONLY B
  const actB = resolveSubmitReservationAction(storage, scope, intentB, 'pt-2', nextUuid, 2000)
  assert.equal(actB.kind, 'proceed')
  clearPendingRequestByIntent(storage, scope, intentB, 2500)

  // 3. Reopen A -> passive reconcile finds A on server -> marks confirmed instead of silently clearing!
  markPendingEntryConfirmed(
    storage,
    scope,
    intentA,
    {
      id: 'res-a-id',
      pickupCode: 'ZT-A001',
      status: 'reserved',
      productName: '鲜草莓',
      quantity: 1,
      pickupDate: '2026-12-24',
    },
    3000,
  )
  assert.equal(getPendingEntryForIntent(storage, scope, intentA, 3100)?.confirmed?.pickupCode, 'ZT-A001')

  // 4. User taps submit again without explicitly confirming "仍要再约一笔" -> MUST block & NOT allocate a new UUID!
  const actBlocked = resolveSubmitReservationAction(storage, scope, intentA, 'pt-1', nextUuid, 3200)
  assert.equal(actBlocked.kind, 'already_confirmed')
  assert.equal(actBlocked.requestId, reqA1)
  assert.equal(seq, 2) // No 3rd UUID was generated!

  // 5. User explicitly clicks "仍要再约一笔" -> clears confirmed lock -> next submit allocates fresh UUID
  clearPendingRequestByIntent(storage, scope, intentA, 3300)
  const actNew = resolveSubmitReservationAction(storage, scope, intentA, 'pt-1', nextUuid, 3400)
  assert.equal(actNew.kind, 'proceed')
  assert.equal(actNew.reused, false)
  assert.notEqual(actNew.requestId, reqA1)
})

test('confirmedReservationStatusNotice reports exact status for reserved, cancelled, expired, and picked_up', () => {
  const base = { id: 'r1', pickupCode: 'ZT-8888', productName: '生态蛋', quantity: 2, pickupDate: '2026-12-24' }
  assert.match(confirmedReservationStatusNotice({ ...base, status: 'reserved' }), /待自提.*ZT-8888/)
  assert.match(confirmedReservationStatusNotice({ ...base, status: 'cancelled' }), /已取消.*ZT-8888/)
  assert.match(confirmedReservationStatusNotice({ ...base, status: 'expired' }), /已过期.*ZT-8888/)
  assert.match(confirmedReservationStatusNotice({ ...base, status: 'picked_up' }), /已核销.*ZT-8888/)
})
