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

export type PickupReservationStatus = 'reserved' | 'picked_up' | 'cancelled'

export interface PickupReservation {
  id: string
  pickup_code: string
  pickup_point_id: string
  pickup_point_name: string
  pickup_point_address: string
  pickup_hours: string
  product_id: string
  product_name: string
  product_image: string | null
  unit_price_yuan: string
  quantity: number
  total_yuan: string
  pickup_date: string
  contact_name: string
  contact_phone: string
  note: string
  status: PickupReservationStatus
  picked_up_at: string | null
  created_at: string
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
  listPickupReservations: () => request<{ items: PickupReservation[] }>('/pickup-reservations', 'platform'),
  verifyPickupReservation: (resId: string) =>
    request<PickupReservation>(`/pickup-reservations/${encodeURIComponent(resId)}/verify`, 'platform', {
      method: 'POST',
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
