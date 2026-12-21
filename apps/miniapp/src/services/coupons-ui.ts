export const couponPreview = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'
export const couponWalletUrl = '/pages/coupons/index'
export const couponCenterUrl = '/pages/coupons/center'
export const featuredCouponId = 'market-30'

export type CouponKind = 'reduction' | 'discount' | 'new' | 'shop'
export type CouponScope = 'all' | 'fresh' | 'grain' | 'farm'
export type CouponStatus = 'available' | 'used' | 'expired'

type Benefit = { amount: number; rate?: never; cap?: never } | { amount?: never; rate: number; cap: number }
export type Coupon = Benefit & {
  id: string
  title: string
  kind: CouponKind
  badge: string
  scope: CouponScope
  threshold: number
  start: string
  end: string
  tags?: string[]
  tone?: 'orange' | 'rose'
}

const claimKey = 'xianlinji:coupon-preview-claims:v1'
const begins = '2026-11-26'
export const couponFilters = [
  { key:'all', label:'全部' }, { key:'reduction', label:'满减券' }, { key:'discount', label:'折扣券' },
  { key:'new', label:'新人券' }, { key:'shop', label:'店铺券' },
] as const

export const couponScopes: Record<CouponScope, string> = {
  all:'平台活动适用商品', fresh:'生鲜蔬果类商品', grain:'粮油副食类商品', farm:'青禾农场店铺商品',
}

export const claimableCoupons: Coupon[] = [
  { id:'first-10', title:'新人首单立减券', kind:'new', badge:'新人专享', scope:'all',
    threshold:59, amount:10, start:begins, end:'2026-12-10', tags:['新人首单','平台活动'], tone:'orange' },
  { id:featuredCouponId, title:'全场通用满减券', kind:'reduction', badge:'满减券', scope:'all',
    threshold:199, amount:30, start:begins, end:'2026-12-05', tags:['全品类活动','满额立减'] },
  { id:'fresh-85', title:'生鲜蔬果折扣券', kind:'discount', badge:'折扣券', scope:'fresh',
    threshold:99, rate:8.5, cap:50, start:begins, end:'2026-12-03', tags:['生鲜蔬果','限时优惠'] },
  { id:'grain-15', title:'粮油副食满减券', kind:'reduction', badge:'满减券', scope:'grain',
    threshold:89, amount:15, start:begins, end:'2026-12-31', tags:['粮油副食','品类专享'], tone:'orange' },
  { id:'farm-20', title:'青禾农场店铺券', kind:'shop', badge:'店铺券', scope:'farm',
    threshold:129, amount:20, start:begins, end:'2026-12-20', tags:['青禾农场','店铺专享'], tone:'orange' },
  { id:'selected-90', title:'农产品精选折扣券', kind:'discount', badge:'折扣券', scope:'all',
    threshold:149, rate:9, cap:40, start:begins, end:'2026-12-15', tags:['本地好物','限时领取'] },
]

const walletStarters: Coupon[] = [
  { id:'owned-cart-5', title:'购物满减体验券', kind:'reduction', badge:'平台券', scope:'all', threshold:39, amount:5, start:begins, end:'2026-12-31' },
  { id:'owned-20', title:'全场通用券', kind:'reduction', badge:'平台券', scope:'all', threshold:199, amount:20, start:begins, end:'2026-12-10' },
  { id:'owned-farm-10', title:'青禾农场店铺券', kind:'shop', badge:'店铺券', scope:'farm', threshold:89, amount:10, start:begins, end:'2026-12-05', tone:'orange' },
  { id:'owned-fresh-15', title:'生鲜蔬果专享券', kind:'reduction', badge:'品类券', scope:'fresh', threshold:129, amount:15, start:begins, end:'2026-12-08' },
  { id:'owned-new-30', title:'新用户专享大额券', kind:'new', badge:'新客券', scope:'all', threshold:299, amount:30, start:begins, end:'2026-12-31', tone:'orange' },
  { id:'owned-timed-5', title:'限时优惠券', kind:'reduction', badge:'限时券', scope:'all', threshold:39, amount:5, start:begins, end:'2026-11-28', tone:'rose' },
]
const usedCoupons: Coupon[] = [
  { ...walletStarters[1], id:'used-20', start:'2026-11-15', end:'2026-12-01' },
  { ...walletStarters[2], id:'used-farm-10', start:'2026-11-18', end:'2026-11-30' },
  { ...walletStarters[3], id:'used-fresh-15', start:'2026-11-12', end:'2026-11-26' },
]
const expiredCoupons: Coupon[] = [
  { ...walletStarters[4], id:'expired-new-30', start:'2026-10-20', end:'2026-11-20' },
  { ...walletStarters[5], id:'expired-timed-5', start:'2026-11-10', end:'2026-11-18' },
]
const seedClaim = 'grain-15'

export function couponActivityUrl(id = featuredCouponId) {
  return '/pages/coupons/activity?id=' + encodeURIComponent(id)
}

export function couponById(id: string) {
  if (!couponPreview) return undefined
  return [...claimableCoupons, ...walletStarters].find(coupon => coupon.id === id)
}

export function startsAt(coupon: Coupon) { return Date.parse(coupon.start + 'T00:00:00+08:00') }
export function expiresAt(coupon: Coupon) { return Date.parse(coupon.end + 'T23:59:59.999+08:00') }
export function claimIsOpen(coupon: Coupon, now = Date.now()) { return startsAt(coupon) <= now && now <= expiresAt(coupon) }

export function formatCouponMoney(value: number): string {
  return Number.isFinite(value) ? Number(value).toFixed(2) : '0.00'
}
export function formatCouponDate(date: string) { return date.replace(/-/g,'.') }
export function couponBenefit(coupon: Coupon) {
  return coupon.amount
    ? (coupon.threshold <= 0
        ? '无门槛立减 ¥' + formatCouponMoney(coupon.amount)
        : '满 ¥' + formatCouponMoney(coupon.threshold) + ' 减 ¥' + formatCouponMoney(coupon.amount))
    : '满 ¥' + formatCouponMoney(coupon.threshold) + ' 享 ' + coupon.rate + ' 折，最高减 ¥' + formatCouponMoney(coupon.cap ?? 0)
}
export function isOwned(id: string, claims: string[]) { return walletStarters.some(coupon => coupon.id === id) || claims.includes(id) }

export function readCouponClaims(): string[] {
  if (!couponPreview) return []
  try {
    const saved: unknown = uni.getStorageSync(claimKey)
    if (Array.isArray(saved)) return [...new Set([seedClaim, ...claimableCoupons.filter(row => saved.includes(row.id)).map(row => row.id)])]
  } catch {
    // The sample wallet remains visible when local storage is unavailable.
  }
  return [seedClaim]
}

export function claimCoupon(id: string): string[] {
  if (!couponPreview) throw new Error('当前暂无可领取优惠券')
  const coupon = claimableCoupons.find(row => row.id === id)
  if (!coupon || !claimIsOpen(coupon)) throw new Error('优惠券已结束或未开始')
  const claimed = readCouponClaims()
  if (claimed.includes(id)) return claimed
  const next = [...claimed,id]
  uni.setStorageSync(claimKey,next)
  return next
}

export function couponWallet(claims: string[], now = Date.now()): Record<CouponStatus,Coupon[]> {
  if (!couponPreview) return { available:[], used:[], expired:[] }
  const owned = [...walletStarters, ...claimableCoupons.filter(row => claims.includes(row.id))]
  return {
    available:owned.filter(row => expiresAt(row) >= now),
    used:usedCoupons,
    expired:[...owned.filter(row => expiresAt(row) < now), ...expiredCoupons],
  }
}
