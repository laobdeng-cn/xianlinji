export interface PickupStoreLike {
  status: string
  after_sale_options?: {
    in_progress?: boolean
    fulfillment_skipped?: boolean
  }
}

export interface PickupOrderLike {
  id: string
  status: 'pending_payment' | 'cancelled' | 'expired' | 'paid'
  fulfillment_mode?: 'delivery' | 'pickup'
  payment_pending_confirmation?: boolean
  payment_requires_review?: boolean
  pickup_point_name?: string | null
  pickup_hours?: string | null
  pickup_code?: string | null
  pickup_verified_at?: string | null
  stores?: readonly PickupStoreLike[]
}

export type MinePickupBanner =
  | { kind: 'none' }
  | { kind: 'single'; orderId: string; pointName: string; hours: string; ctaLabel: '出示自提码' }
  | { kind: 'multiple'; count: number; pointsSummary: string; ctaLabel: '查自提订单' }
  | { kind: 'unverified'; ctaLabel: '查自提订单' }

const CLOSED_STORE_STATUSES = new Set(['cancelled', 'refunded', 'completed'])

function isStoreEligibleForPickup(store: PickupStoreLike): boolean {
  if (CLOSED_STORE_STATUSES.has(store.status)) return false
  if (store.after_sale_options?.fulfillment_skipped) return false
  if (store.after_sale_options?.in_progress) return false
  return true
}

export function isActivePaidPickupOrder(order: PickupOrderLike): boolean {
  if (order.status !== 'paid') return false
  if (order.fulfillment_mode !== 'pickup') return false
  if (order.payment_pending_confirmation || order.payment_requires_review) return false
  if (order.pickup_verified_at) return false
  if (!order.pickup_code || !order.pickup_code.trim()) return false
  if (order.stores && order.stores.length > 0) {
    const hasEligibleStore = order.stores.some(isStoreEligibleForPickup)
    if (!hasEligibleStore) return false
  }
  return true
}

/**
 * Computes the Mine page paid-pickup card strictly from authorized order records.
 * Excludes verified, cancelled, expired, unpaid, fully-refunded/fulfillment-skipped,
 * in-progress after-sale, and payment-review orders.
 */
export function resolveMinePickupBanner(params: {
  loggedIn: boolean
  orders: readonly PickupOrderLike[]
  fetchFailed: boolean
  hasPotentialOrdersHint?: boolean
}): MinePickupBanner {
  if (!params.loggedIn) return { kind: 'none' }
  if (params.fetchFailed) {
    return params.hasPotentialOrdersHint
      ? { kind: 'unverified', ctaLabel: '查自提订单' }
      : { kind: 'none' }
  }
  const active = params.orders.filter(isActivePaidPickupOrder)
  if (!active.length) return { kind: 'none' }
  if (active.length === 1) {
    const only = active[0]!
    return {
      kind: 'single',
      orderId: only.id,
      pointName: only.pickup_point_name?.trim() || '本地自提点',
      hours: only.pickup_hours?.trim() || '',
      ctaLabel: '出示自提码',
    }
  }
  const uniquePoints = [...new Set(active.map(o => o.pickup_point_name?.trim() || '本地自提点'))]
  const pointsSummary = uniquePoints.slice(0, 2).join('、') + (uniquePoints.length > 2 ? ` 等 ${uniquePoints.length} 个自提点` : '')
  return {
    kind: 'multiple',
    count: active.length,
    pointsSummary,
    ctaLabel: '查自提订单',
  }
}
