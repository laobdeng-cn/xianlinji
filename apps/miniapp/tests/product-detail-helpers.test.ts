import assert from 'node:assert/strict'
import test from 'node:test'
import {
  afterSalesQuestionForProduct,
  cartQuantityForLine,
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
