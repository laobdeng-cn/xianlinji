import type { CheckoutQuote, StoreQuote } from './consumer'

export function cartLineKey(productId: string, specId?: string | null): string {
  return specId ? `${productId}:${specId}` : productId
}

export function resolvePickupRestrictionNote(params: {
  storeIds: string[]
  eligiblePointsCount: number
  storeDeliveryPaused?: boolean
}): string {
  if (params.storeIds.length > 1) {
    return '跨店合并结算暂不支持统一自提，请分店单独结算或改用送货上门'
  }
  if (params.eligiblePointsCount > 0) return ''
  if (params.storeDeliveryPaused) {
    return '当前门店已暂停自提服务，已为您切换为送货上门'
  }
  return '当前商品所属门店暂无可用自提点，已为您切换为送货上门'
}

export interface CouponClaimLike {
  id: string
  status: string
  scope_type?: 'all' | 'store' | 'category'
  store_id?: string | null
  category_id?: string | null
  minimum_cents: number
  discount_cents: number
  discount_bps?: number | null
  max_discount_cents?: number | null
  starts_at?: string
  ends_at?: string
}

export interface CouponCartItemLike {
  storeId: string
  categoryId?: string | null
  price: string | number
  quantity: number
}

export function estimateCouponReduction(
  claim: CouponClaimLike,
  items: CouponCartItemLike[],
  nowMs = Date.now(),
): { reduction: number; reason: string } {
  if (claim.status === 'held') return { reduction: 0, reason: '已被待付款订单占用' }
  if (claim.status === 'used') return { reduction: 0, reason: '已使用' }
  if (claim.status === 'expired') return { reduction: 0, reason: '已过期' }
  if (claim.starts_at && Date.parse(claim.starts_at) > nowMs) return { reduction: 0, reason: '未到使用时间' }
  if (claim.ends_at && Date.parse(claim.ends_at) < nowMs) return { reduction: 0, reason: '已过期' }

  const eligibleCents = items.reduce((sum, item) => {
    if (claim.scope_type === 'store' && claim.store_id && item.storeId !== claim.store_id) return sum
    if (claim.scope_type === 'category' && claim.category_id && item.categoryId && item.categoryId !== claim.category_id) return sum
    return sum + Math.round(Number(item.price) * 100) * item.quantity
  }, 0)

  if (eligibleCents <= 0) return { reduction: 0, reason: '所选商品不在适用范围' }
  if (eligibleCents < claim.minimum_cents) {
    const gap = ((claim.minimum_cents - eligibleCents) / 100).toFixed(2)
    return { reduction: 0, reason: `还差 ¥${gap} 可用` }
  }
  const reduction = claim.discount_bps
    ? Math.min(claim.max_discount_cents ?? eligibleCents, Math.round(eligibleCents * (10000 - claim.discount_bps) / 10000))
    : Math.min(eligibleCents, claim.discount_cents)
  return reduction > 0 ? { reduction, reason: '' } : { reduction: 0, reason: '当前商品暂不可抵扣' }
}

export function pickBestCouponId(claims: CouponClaimLike[], items: CouponCartItemLike[], nowMs = Date.now()): string {
  let bestId = ''
  let bestReduction = 0
  for (const claim of claims) {
    const { reduction, reason } = estimateCouponReduction(claim, items, nowMs)
    if (!reason && reduction > bestReduction) {
      bestReduction = reduction
      bestId = claim.id
    }
  }
  return bestId
}

interface AmountChange {
  id: string
  label: string
  before: string
  after: string
}

export function addressBlocksDelivery(store: StoreQuote) {
  return store.delivery_issue === 'address_out_of_range' || store.delivery_issue === 'delivery_paused'
}

export function compareCheckoutQuotes(previous: CheckoutQuote, current: CheckoutQuote) {
  if (previous.total_amount === null || current.total_amount === null) return
  const oldStores = new Map(previous.stores.map(store => [store.store_id, store]))
  const stores = current.stores.flatMap(store => {
    const old = oldStores.get(store.store_id)
    if (!old) return []
    const oldLines = new Map(old.lines?.map(line => [cartLineKey(line.product_id, line.spec_id), line]))
    const lineChanges = (store.lines || []).flatMap(line => {
      const key = cartLineKey(line.product_id, line.spec_id)
      const before = oldLines.get(key)
      const title = line.spec_label ? `${line.name}（${line.spec_label} · 单价）` : `${line.name}（单价）`
      return before && Number(before.unit_price) !== Number(line.unit_price)
        ? [{ id: key, label: title, before: before.unit_price, after: line.unit_price }]
        : []
    })
    const repeatsLine = store.lines?.length === 1 && lineChanges.some(line =>
      Number(line.before) === Number(old.subtotal_amount) && Number(line.after) === Number(store.subtotal_amount))
    const rows: AmountChange[] = []
    if (!repeatsLine && Number(old.subtotal_amount) !== Number(store.subtotal_amount)) {
      rows.push({ id:'goods', label:'商品小计', before:old.subtotal_amount, after:store.subtotal_amount })
    }
    rows.push(...lineChanges)
    if (Number(old.delivery_fee) !== Number(store.delivery_fee)) {
      rows.push({ id:'delivery', label:'配送费', before:old.delivery_fee, after:store.delivery_fee })
    }
    return rows.length ? [{ id:store.store_id, name:store.store_name, rows }] : []
  })
  const grossCents = (quote: CheckoutQuote) => Math.round(Number(quote.total_amount) * 100)
    + (quote.points_applied || 0) + (quote.coupon_discount || 0)
  const totalChanged = grossCents(previous) !== grossCents(current)
  if (!stores.length && !totalChanged) return
  return { before:previous.total_amount, after:current.total_amount, totalChanged, stores }
}
