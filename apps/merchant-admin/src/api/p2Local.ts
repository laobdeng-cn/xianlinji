import { ApiError } from './merchant'
import { request } from './qualification'
import type { Page, Product, ProductSpec, Store } from './catalog'
import type { RedemptionCard } from './p1Retention'

export type { Page, Product, ProductSpec, Store, RedemptionCard }

export interface PickupPoint {
  id: string
  store_id: string
  store_name: string
  name: string
  district: string
  address: string
  pickup_hours: string
  contact_name: string
  contact_phone: string
  note: string
  sort_order: number
  is_active: boolean
  created_at: string
}

export interface PickupPointCreatePayload {
  store_id: string
  name: string
  district: string
  address: string
  pickup_hours: string
  contact_name: string
  contact_phone: string
  note: string
  sort_order: number
  is_active: boolean
}

export interface PickupPointPatchPayload {
  name?: string
  district?: string
  address?: string
  pickup_hours?: string
  contact_name?: string
  contact_phone?: string
  note?: string
  sort_order?: number
  is_active?: boolean
}

export type PickupReservationStatus = 'reserved' | 'picked_up' | 'cancelled' | 'expired'
export type PickupStockReleaseStatus = 'not_needed' | 'released' | 'manual_review'

export interface PickupReservation {
  id: string
  pickup_code: string
  pickup_point_id: string
  pickup_point_name: string
  pickup_point_address: string
  pickup_hours: string
  product_id: string
  product_spec_id?: string | null
  product_name: string
  product_image: string | null
  unit_price_yuan: string
  quantity: number
  presale_reserved_qty?: number
  total_yuan: string
  pickup_date: string
  expires_at?: string | null
  contact_name: string
  contact_phone: string
  note: string
  status: PickupReservationStatus
  stock_release_status?: PickupStockReleaseStatus
  picked_up_at: string | null
  created_at: string
}

export interface PlatformPickupOrder {
  id: string
  consumer_order_id?: string
  store_id?: string
  store_name?: string
  stores?: string[]
  status: string
  pickup_code: string | null
  pickup_point_name: string | null
  pickup_point_address?: string | null
  pickup_hours?: string | null
  pickup_verified_at: string | null
  contact_name?: string | null
  contact_phone?: string | null
  recipient_name?: string | null
  recipient_phone?: string | null
  recipient?: { name: string; phone: string; address?: string | null; buyer_note?: string | null } | null
  charge_amount?: string
  total_amount?: string
  charge_yuan?: string
  wallet_applied_cents?: number
  wallet_applied_yuan?: string
  payment_method?: 'wechat' | 'wallet' | 'wallet_wechat' | null
  items?: { name: string; unit?: string; quantity: number }[]
  created_at: string
}

export interface PickupCodePreviewResponse {
  kind: 'reservation' | 'order'
  pickup_code: string
  status: string
  is_paid_online: boolean
  requires_offline_payment_confirm: boolean
  pickup_point_name: string
  recipient_name: string
  recipient_phone: string
  total_amount: string
  items_summary: string
  expires_at?: string | null
  payment_notice: string
  order_id?: string
  reservation_id?: string
}

export interface PickupVerifyCodeResponse {
  kind?: 'reservation' | 'order' | string
  pickup_code?: string
  status?: string
  message?: string
  detail?: string
  payment_notice?: string
  order_id?: string
  reservation_id?: string
}

export type GroupDeliveryMode = 'cards' | 'pickup' | 'delivery'
export type GroupInquiryStatus = 'pending' | 'quoted' | 'issued' | 'closed'

export interface GroupProcurementInquiry {
  id: string
  org_name: string
  contact_name: string
  contact_phone: string
  product_id: string | null
  product_name: string
  expected_quantity: number
  budget_note: string
  delivery_mode: GroupDeliveryMode
  note: string
  status: GroupInquiryStatus
  admin_reply: string
  issued_batch_name: string | null
  issued_card_count: number
  created_at: string
  updated_at: string
}

export interface GroupInquiryPatchPayload {
  status?: GroupInquiryStatus
  admin_reply?: string
}

export interface GroupInquiryIssueCardsPayload {
  product_id?: string | null
  product_spec_id?: string | null
  batch_name?: string | null
  count: number
  quantity: number
  expires_days: number
}

export interface GroupInquiryIssueCardsResponse {
  inquiry: GroupProcurementInquiry
  cards: RedemptionCard[]
}

export interface ReferralLeaderboardItem {
  rank: number
  user_id: string
  display_name: string
  invited_count: number
  points_earned: number
}

export interface PlatformReferralOverview {
  total_active_members: number
  total_redemptions: number
  member_referred_count: number
  total_inviter_points: number
  leaderboard: ReferralLeaderboardItem[]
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

export const p2LocalApi = {
  // P2-1: Pickup points & reservations
  listPickupPoints: () => request<{ items: PickupPoint[] }>('/pickup-points', 'platform'),
  createPickupPoint: (payload: PickupPointCreatePayload) =>
    request<PickupPoint>('/pickup-points', 'platform', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  patchPickupPoint: (pointId: string, payload: PickupPointPatchPayload) =>
    request<PickupPoint>(`/pickup-points/${encodeURIComponent(pointId)}`, 'platform', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  listPickupReservations: (params?: {
    status?: string
    stock_release_status?: string
    q?: string
    limit?: number
    offset?: number
  }) => {
    const qs = new URLSearchParams()
    if (params?.status && params.status !== 'all') qs.set('status', params.status)
    if (params?.stock_release_status) qs.set('stock_release_status', params.stock_release_status)
    if (params?.q?.trim()) qs.set('q', params.q.trim())
    if (params?.limit != null) qs.set('limit', String(params.limit))
    if (params?.offset != null) qs.set('offset', String(params.offset))
    const suffix = qs.toString() ? `?${qs.toString()}` : ''
    return request<{
      items: PickupReservation[]
      total: number
      manual_review_count: number
      limit: number
      offset: number
    }>(`/pickup-reservations${suffix}`, 'platform')
  },
  verifyPickupReservation: (resId: string, confirmOfflinePayment = true) =>
    request<PickupReservation>(`/pickup-reservations/${encodeURIComponent(resId)}/verify`, 'platform', {
      method: 'POST',
      body: JSON.stringify({ confirm_offline_payment: confirmOfflinePayment }),
    }),
  resolveReservationStockReview: (resId: string, note = '') =>
    request<PickupReservation>(`/pickup-reservations/${encodeURIComponent(resId)}/resolve-stock-review`, 'platform', {
      method: 'POST',
      body: JSON.stringify({ note }),
    }),
  listPlatformPickupOrders: () =>
    request<{ items: PlatformPickupOrder[] }>('/pickup-orders', 'platform'),
  previewPickupByCode: (pickupCode: string) =>
    request<PickupCodePreviewResponse>('/pickup-preview-code', 'platform', {
      method: 'POST',
      body: JSON.stringify({ pickup_code: pickupCode.trim().toUpperCase() }),
    }),
  verifyPickupByCode: (pickupCode: string, confirmOfflinePayment = false) =>
    request<PickupVerifyCodeResponse>('/pickup-verify-code', 'platform', {
      method: 'POST',
      body: JSON.stringify({
        pickup_code: pickupCode.trim().toUpperCase(),
        confirm_offline_payment: confirmOfflinePayment,
      }),
    }),

  // P2-2: Group procurement inquiries & 1-click card issuance
  listGroupInquiries: () => request<{ items: GroupProcurementInquiry[] }>('/group-inquiries', 'platform'),
  patchGroupInquiry: (inquiryId: string, payload: GroupInquiryPatchPayload) =>
    request<GroupProcurementInquiry>(`/group-inquiries/${encodeURIComponent(inquiryId)}`, 'platform', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  issueCardsForInquiry: (inquiryId: string, payload: GroupInquiryIssueCardsPayload) =>
    request<GroupInquiryIssueCardsResponse>(`/group-inquiries/${encodeURIComponent(inquiryId)}/issue-cards`, 'platform', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // P2-3: Simple internal referral overview
  getReferralOverview: () => request<PlatformReferralOverview>('/referrals/overview', 'platform'),

  // Selector data (public catalog)
  listStores: (signal?: AbortSignal) => fetchPublicJson<Page<Store>>('/api/v1/stores?limit=100', signal),
  listProducts: (signal?: AbortSignal) => fetchPublicJson<Page<Product>>('/api/v1/products?limit=100', signal),
}
