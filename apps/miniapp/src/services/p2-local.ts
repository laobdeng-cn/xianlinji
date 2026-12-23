import { requestCatalog } from './api'
import { isLoggedIn, request } from './consumer'
import { buildCatalogQueryString, buildReservationQueryString } from './pickup-reserve-helpers'

export interface PickupPointItem {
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
}

export interface PickupReservationItem {
  id: string
  client_request_id?: string | null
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
  total_yuan: string
  pickup_date: string
  expires_at?: string | null
  contact_name: string
  contact_phone: string
  note: string
  status: 'reserved' | 'picked_up' | 'cancelled' | 'expired'
  stock_release_status?: 'not_needed' | 'released' | 'manual_review'
  picked_up_at: string | null
  created_at: string
}

export interface GroupInquiryItem {
  id: string
  org_name: string
  contact_name: string
  contact_phone: string
  product_id: string | null
  product_name: string
  expected_quantity: number
  budget_note: string
  delivery_mode: 'cards' | 'pickup' | 'delivery'
  note: string
  status: 'pending' | 'quoted' | 'issued' | 'closed'
  admin_reply: string
  issued_batch_name: string | null
  issued_card_count: number
  created_at: string
  updated_at: string
}

export interface ReferralInviteeRow {
  invitee_name: string
  has_ordered: boolean
  reward_points: number
  joined_at: string
}

export interface ReferralLeaderboardRow {
  rank: number
  user_id: string
  display_name: string
  invited_count: number
  points_earned: number
}

export interface ConsumerReferralSummary {
  my_invite_code: string | null
  invited_total: number
  ordered_friends_count: number
  earned_points: number
  free_membership_note: string
  recent_invitees: ReferralInviteeRow[]
  leaderboard: ReferralLeaderboardRow[]
}

export interface SimpleCatalogProductSpec {
  id: string
  label: string
  sku: string
  unit: string
  price: string
  stock_quantity: number
  is_active: boolean
}

export interface SimpleCatalogProduct {
  id: string
  store_id?: string
  name: string
  price: string
  unit: string
  stock_quantity: number
  specs?: SimpleCatalogProductSpec[]
}

export function fetchPublicPickupPoints() {
  return requestCatalog<{ items: PickupPointItem[] }>('/api/v1/storefront/pickup-points')
}

export function fetchSimpleCatalogProducts(storeId?: string, offset = 0, limit = 100) {
  const qs = buildCatalogQueryString(storeId, offset, limit)
  return requestCatalog<{ items: SimpleCatalogProduct[]; total?: number }>(`/api/v1/products?${qs}`)
}

export function fetchMyPickupReservations(clientRequestId?: string) {
  if (!isLoggedIn()) return Promise.resolve({ items: [] as PickupReservationItem[] })
  const qs = buildReservationQueryString(clientRequestId)
  return request<{ items: PickupReservationItem[] }>(
    'GET',
    qs ? `/api/v1/consumer/pickup-reservations?${qs}` : '/api/v1/consumer/pickup-reservations',
  )
}

export function createPickupReservation(payload: {
  pickup_point_id: string
  product_id: string
  product_spec_id?: string
  client_request_id?: string
  quantity: number
  pickup_date?: string
  contact_name: string
  contact_phone: string
  note?: string
}) {
  return request<PickupReservationItem>('POST', '/api/v1/consumer/pickup-reservations', payload)
}

export function cancelPickupReservation(id: string) {
  return request<PickupReservationItem>('POST', `/api/v1/consumer/pickup-reservations/${encodeURIComponent(id)}/cancel`)
}

export function fetchMyGroupInquiries() {
  if (!isLoggedIn()) return Promise.resolve({ items: [] as GroupInquiryItem[] })
  return request<{ items: GroupInquiryItem[] }>('GET', '/api/v1/consumer/group-inquiries')
}

export function createGroupInquiry(payload: {
  org_name: string
  contact_name: string
  contact_phone: string
  product_id?: string | null
  expected_quantity: number
  budget_note?: string
  delivery_mode: 'cards' | 'pickup' | 'delivery'
  note?: string
}) {
  return request<GroupInquiryItem>('POST', '/api/v1/consumer/group-inquiries', payload)
}

export function fetchReferralSummary() {
  if (!isLoggedIn()) return Promise.resolve(null)
  return request<ConsumerReferralSummary>('GET', '/api/v1/consumer/referrals/summary')
}
