import assert from 'node:assert/strict'
import test from 'node:test'
import {
  afterSalesQuestionForProduct,
  cartQuantityForLine,
  evaluateDetailAddResult,
  findCartLineForEntry,
  resolveLiveCartAddResult,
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

test('detail add-to-cart feedback distinguishes full, partial, and zero-added results (P1-01)', () => {
  const full = evaluateDetailAddResult({ requested: 2, added: 2, maxQuantity: 10, unitLabel: '份', specLabel: '500g' })
  assert.equal(full.status, 'full')
  assert.equal(full.note, '')
  assert.equal(full.toastTitle, '已加入菜篮子')

  const partial = evaluateDetailAddResult({ requested: 5, added: 2, maxQuantity: 59, unitLabel: '份', specLabel: '500g' })
  assert.equal(partial.status, 'partial')
  assert.ok(partial.toastTitle.includes('已按余量加入 2 份'))
  assert.ok(!partial.toastTitle.includes('已加入菜篮子'))
  assert.ok(partial.note.includes('59'))

  const none = evaluateDetailAddResult({ requested: 3, added: 0, maxQuantity: 59, unitLabel: '份', specLabel: '500g' })
  assert.equal(none.status, 'none')
  assert.ok(none.toastTitle.includes('库存不足'))
  assert.ok(none.note.includes('59'))
})

test('live room add-to-cart feedback keeps sheet open and requests stock refresh when addToCart returns false', () => {
  const failed = resolveLiveCartAddResult(false, '5斤礼盒装', 1)
  assert.equal(failed.ok, false)
  assert.equal(failed.closeSheet, false)
  assert.equal(failed.shouldRefresh, true)
  assert.ok(!failed.toastTitle.includes('已加入'))

  const ok = resolveLiveCartAddResult(true, '500g 尝鲜装', 2)
  assert.equal(ok.ok, true)
  assert.equal(ok.closeSheet, true)
  assert.equal(ok.shouldRefresh, false)
  assert.ok(ok.toastTitle.includes('已加入菜篮子'))
  assert.ok(ok.toastTitle.includes('500g 尝鲜装 × 2'))
})

test('after-sales question adapts to product category without mislabeling corn as fruit', () => {
  assert.equal(afterSalesQuestionForProduct('红颜草莓'), '碰伤、坏果怎么办？')
  assert.equal(afterSalesQuestionForProduct('青禾农场嫩小白菜'), '菜叶有损伤怎么办？')
  assert.equal(afterSalesQuestionForProduct('古法压榨菜籽油'), '破袋或漏油怎么办？')
  assert.equal(afterSalesQuestionForProduct('嫩甜玉米'), '收货有问题？')
  assert.equal(afterSalesQuestionForProduct(''), '收货有问题？')
})
