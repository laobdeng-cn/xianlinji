import { ApiError } from './merchant'
import { request } from './qualification'
import type { Page, Product, ProductSpec, Store } from './catalog'

export type { Page, Product, ProductSpec, Store }

export interface StoredValueTier {
  id: string
  title: string
  pay_cents: number
  bonus_cents: number
  pay_yuan: string
  bonus_yuan: string
  total_yuan: string
  perk_note: string
  sort_order: number
  is_active: boolean
}

export interface StoredValueTierCreatePayload {
  title: string
  pay_cents: number
  bonus_cents: number
  perk_note: string
  sort_order: number
  is_active: boolean
}

export interface StoredValueTierPatchPayload {
  title?: string
  pay_cents?: number
  bonus_cents?: number
  perk_note?: string
  sort_order?: number
  is_active?: boolean
}

export interface SubscriptionPlan {
  id: string
  store_id: string
  store_name: string
  product_id: string | null
  title: string
  subtitle: string
  cadence_days: number
  total_cycles: number
  price_cents: number
  price_yuan: string
  per_cycle_yuan: string
  unit_desc: string
  image_url: string | null
  sort_order: number
  is_active: boolean
}

export interface SubscriptionPlanCreatePayload {
  store_id: string
  product_id: string | null
  title: string
  subtitle: string
  cadence_days: number
  total_cycles: number
  price_cents: number
  unit_desc: string
  image_url: string | null
  sort_order: number
  is_active: boolean
}

export interface SubscriptionPlanPatchPayload {
  title?: string
  subtitle?: string
  price_cents?: number
  is_active?: boolean
}

export type RedemptionCardStatus = 'unused' | 'redeemed' | 'voided' | 'expired'

export interface RedemptionCard {
  id: string
  batch_name: string
  card_code: string
  store_id: string
  store_name: string
  product_id: string
  product_spec_id: string | null
  product_name: string
  product_image: string | null
  spec_label: string | null
  quantity: number
  status: RedemptionCardStatus
  expires_at: string
  redeemed_at: string | null
  recipient_name: string | null
  recipient_address: string | null
  grants_membership_on_redeem: boolean
  membership_auto_granted: boolean
  created_at: string
}

export interface RedemptionCardSummary {
  total: number
  unused: number
  redeemed: number
}

export interface RedemptionCardListResponse {
  summary: RedemptionCardSummary
  items: RedemptionCard[]
}

export interface BatchCardsCreatePayload {
  batch_name: string
  product_id: string
  product_spec_id: string | null
  quantity: number
  count: number
  expires_days: number
}

async function fetchPublicJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  let response: Response
  try {
    response = await fetch(url, { signal, headers: { Accept: 'application/json' } })
  } catch {
    throw new ApiError(0, '无法连接后端，请确认服务正在运行。')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({})) as { detail?: string }
    throw new ApiError(response.status, body.detail || `请求失败（HTTP ${response.status}）`)
  }
  return (await response.json()) as T
}

export const p1RetentionApi = {
  // P1-1: Stored-value wallet tiers
  listTiers: () => request<{ items: StoredValueTier[] }>('/wallet/tiers', 'platform'),
  createTier: (payload: StoredValueTierCreatePayload) =>
    request<StoredValueTier>('/wallet/tiers', 'platform', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  patchTier: (tierId: string, payload: StoredValueTierPatchPayload) =>
    request<StoredValueTier>(`/wallet/tiers/${encodeURIComponent(tierId)}`, 'platform', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  // P1-2: Seasonal subscription plans
  listPlans: () => request<{ items: SubscriptionPlan[] }>('/subscriptions/plans', 'platform'),
  createPlan: (payload: SubscriptionPlanCreatePayload) =>
    request<SubscriptionPlan>('/subscriptions/plans', 'platform', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  patchPlan: (planId: string, payload: SubscriptionPlanPatchPayload) =>
    request<SubscriptionPlan>(`/subscriptions/plans/${encodeURIComponent(planId)}`, 'platform', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  // P1-3: Corporate electronic redemption cards
  listCards: () => request<RedemptionCardListResponse>('/redemption-cards', 'platform'),
  batchGenerateCards: (payload: BatchCardsCreatePayload) =>
    request<{ items: RedemptionCard[] }>('/redemption-cards/batch', 'platform', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  voidCard: (cardId: string) =>
    request<RedemptionCard>(`/redemption-cards/${encodeURIComponent(cardId)}/void`, 'platform', {
      method: 'POST',
    }),

  // Selector data (public catalog)
  listStores: (signal?: AbortSignal) => fetchPublicJson<Page<Store>>('/api/v1/stores?limit=100', signal),
  listProducts: (signal?: AbortSignal) => fetchPublicJson<Page<Product>>('/api/v1/products?limit=100', signal),
}
