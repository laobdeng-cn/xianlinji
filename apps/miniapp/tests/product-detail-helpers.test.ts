import assert from 'node:assert/strict'
import test from 'node:test'
import {
  afterSalesQuestionForProduct,
  cartQuantityForLine,
  evaluateDetailAddResult,
  findCartLineForEntry,
  resolveLiveCartAddResult,
  resolveSheetSpecSelection,
} from '../src/services/product-detail-helpers.ts'

test('cross-spec cart precheck allows adding 5斤礼盒 when 500g尝鲜装 already has 25 in cart', () => {
  const cart = [
    { productId: 'corn-1', specId: 'spec-500g', quantity: 25 },
  ]
  // Adding 5斤礼盒 (stock 25) must see 0 existing in cart, not 25 from 500g
  assert.equal(cartQuantityForLine(cart, 'corn-1', 'spec-5jin'), 0)
  // Adding more 500g尝鲜装 must still see 25 existing and block exceeding stock
  assert.equal(cartQuantityForLine(cart, 'corn-1', 'spec-500g'), 25)
  // Legacy / spec-less product line must remain isolated
  assert.equal(cartQuantityForLine(cart, 'corn-1', null), 0)
})

test('fromCart entry lookup matches composite (productId, specId) and never inherits sibling spec quantity (P1-02)', () => {
  const cart = [
    { productId: 'corn-1', specId: 'spec-500g', quantity: 59 },
    { productId: 'corn-1', specId: 'spec-5jin', quantity: 2 },
  ]
  assert.equal(findCartLineForEntry(cart, 'corn-1', 'spec-5jin')?.quantity, 2)
  assert.equal(findCartLineForEntry(cart, 'corn-1', 'spec-500g')?.quantity, 59)
  assert.equal(findCartLineForEntry(cart, 'corn-1', 'spec-10jin'), undefined)
  assert.equal(findCartLineForEntry(cart, 'corn-1', null), undefined)
})

test('detail add-to-cart feedback uses refreshed stock limit and handles sold-out cleanly (P1-01)', () => {
  const full = evaluateDetailAddResult({ requested: 2, added: 2, maxQuantity: 10, unitLabel: '份', specLabel: '500g' })
  assert.equal(full.status, 'full')
  assert.equal(full.note, '')
  assert.equal(full.toastTitle, '已加入菜篮子')

  // Stock dropped from 59 to 27 during add: refreshed maxQuantity=27 must appear in note, never stale 59
  const partial = evaluateDetailAddResult({ requested: 5, added: 2, maxQuantity: 27, unitLabel: '份', specLabel: '500g' })
  assert.equal(partial.status, 'partial')
  assert.ok(partial.toastTitle.includes('已按余量加入 2 份'))
  assert.ok(!partial.toastTitle.includes('已加入菜篮子'))
  assert.ok(partial.note.includes('27'))
  assert.ok(!partial.note.includes('59'))

  const none = evaluateDetailAddResult({ requested: 3, added: 0, maxQuantity: 27, unitLabel: '份', specLabel: '500g' })
  assert.equal(none.status, 'none')
  assert.ok(none.toastTitle.includes('库存不足'))
  assert.ok(none.note.includes('27'))

  const soldout = evaluateDetailAddResult({ requested: 1, added: 0, maxQuantity: 0, unitLabel: '份', specLabel: '500g' })
  assert.equal(soldout.status, 'none')
  assert.ok(soldout.note.includes('暂无可买库存'))
})

test('live room add-to-cart reports actual added quantity on partial add and never over-reports (P1-03)', () => {
  const failed = resolveLiveCartAddResult({ requested: 5, added: 0, specLabel: '5斤礼盒装', unitLabel: '份' })
  assert.equal(failed.status, 'none')
  assert.equal(failed.ok, false)
  assert.equal(failed.closeSheet, false)
  assert.equal(failed.shouldRefresh, true)
  assert.ok(!failed.toastTitle.includes('已加入'))

  // Existing 57 / stock 59, user requests +5, only 2 actually added -> must say 2, never 5
  const partial = resolveLiveCartAddResult({ requested: 5, added: 2, specLabel: '500g 尝鲜装', unitLabel: '份' })
  assert.equal(partial.status, 'partial')
  assert.equal(partial.ok, false)
  assert.equal(partial.closeSheet, false)
  assert.equal(partial.shouldRefresh, true)
  assert.ok(partial.toastTitle.includes('2 份'))
  assert.ok(!partial.toastTitle.includes('5'))

  const ok = resolveLiveCartAddResult({ requested: 2, added: 2, specLabel: '500g 尝鲜装', unitLabel: '份' })
  assert.equal(ok.status, 'full')
  assert.equal(ok.ok, true)
  assert.equal(ok.closeSheet, true)
  assert.equal(ok.shouldRefresh, false)
  assert.ok(ok.toastTitle.includes('已加入菜篮子'))
  assert.ok(ok.toastTitle.includes('500g 尝鲜装 × 2'))
})

test('live room SKU sheet never silently switches to another spec when original spec becomes inactive or sold out (P1-03)', () => {
  const specsAfterDeactivate = [
    { id: 'spec-500g', is_active: false, stock_quantity: 0 },
    { id: 'spec-1500g', is_active: true, stock_quantity: 20 },
  ]
  const unavailable = resolveSheetSpecSelection(specsAfterDeactivate, 'spec-500g')
  assert.equal(unavailable.selected, null)
  assert.equal(unavailable.invalidReason, 'unavailable')

  const specsAfterSoldOut = [
    { id: 'spec-500g', is_active: true, stock_quantity: 0 },
    { id: 'spec-1500g', is_active: true, stock_quantity: 20 },
  ]
  const soldout = resolveSheetSpecSelection(specsAfterSoldOut, 'spec-500g')
  assert.equal(soldout.selected?.id, 'spec-500g')
  assert.equal(soldout.invalidReason, 'soldout')

  const explicitlyPicked = resolveSheetSpecSelection(specsAfterDeactivate, 'spec-1500g')
  assert.equal(explicitlyPicked.selected?.id, 'spec-1500g')
  assert.equal(explicitlyPicked.invalidReason, null)
})

test('after-sales question adapts to product category without mislabeling corn as fruit', () => {
  assert.equal(afterSalesQuestionForProduct('红颜草莓'), '碰伤、坏果怎么办？')
  assert.equal(afterSalesQuestionForProduct('青禾农场嫩小白菜'), '菜叶有损伤怎么办？')
  assert.equal(afterSalesQuestionForProduct('古法压榨菜籽油'), '破袋或漏油怎么办？')
  assert.equal(afterSalesQuestionForProduct('嫩甜玉米'), '收货有问题？')
  assert.equal(afterSalesQuestionForProduct(''), '收货有问题？')
})
