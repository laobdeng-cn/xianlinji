import { claimIsOpen, couponPreview, couponWallet, readCouponClaims, type Coupon } from './coupons-ui'
import type { CartItem } from './cart'

const selectionKey = 'xianlinji:checkout-coupon-preview:v1'
export type BenefitsPanel = '' | 'coupons' | 'details'
export const cents = (amount: string | number) => Math.round(Number(amount) * 100)

export function itemPriceComparison(items: CartItem[]) {
  return items.reduce((amount, item) => {
    const current = cents(item.price) * item.quantity
    const listed = Math.max(cents(item.listPrice || item.price) * item.quantity, current)
    return { goods: amount.goods + current, listed: amount.listed + listed, savings: amount.savings + listed - current }
  }, { goods: 0, listed: 0, savings: 0 })
}

export interface CheckoutCouponOption { coupon: Coupon; reduction: number; reason: string }

export function previewCouponOptions(items: CartItem[], storeNames: Record<string,string>, categoryNames: Record<string,string>, now = Date.now()): CheckoutCouponOption[] {
  if (!couponPreview) return []
  const wallet = couponWallet(readCouponClaims(), now)
  return [...wallet.available, ...wallet.expired].map(coupon => {
    const fail = (reason: string) => ({ coupon, reduction: 0, reason })
    if (!claimIsOpen(coupon, now)) return fail('活动未开始或已过期')
    if (coupon.kind === 'new') return fail('首单资格需正式结算校验')
    const basis = items.reduce((sum, item) => {
      const category = categoryNames[item.categoryId || ''] || ''
      const includes = coupon.scope === 'all' ||
        (coupon.scope === 'farm' && /^青禾(?:预发布)?农场$/.test(storeNames[item.storeId] || '')) ||
        (coupon.scope === 'fresh' && /果蔬|蔬菜|水果|鲜果|鲜蔬/.test(category)) ||
        (coupon.scope === 'grain' && /粮|米面|谷物/.test(category))
      return includes ? sum + cents(item.price) * item.quantity : sum
    }, 0)
    if (!basis) return fail(items.length ? '所选商品暂不符合适用范围' : '请先选择商品')
    if (basis < cents(coupon.threshold)) return fail('适用商品还差 ¥' + ((cents(coupon.threshold) - basis) / 100).toFixed(2))
    const reduction = coupon.amount
      ? Math.min(basis, cents(coupon.amount))
      : Math.min(cents(coupon.cap || 0), Math.round(basis * (1 - (coupon.rate || 10) / 10)))
    return reduction > 0 ? { coupon, reduction, reason: '' } : fail('当前商品暂无可预览抵扣')
  })
}

export function readCheckoutCoupon() {
  if (!couponPreview) return ''
  try {
    const id: unknown = uni.getStorageSync(selectionKey)
    return typeof id === 'string' ? id : ''
  } catch { return '' }
}

export function saveCheckoutCoupon(id: string) {
  if (!couponPreview) return
  if (id) uni.setStorageSync(selectionKey, id)
  else uni.removeStorageSync(selectionKey)
}
