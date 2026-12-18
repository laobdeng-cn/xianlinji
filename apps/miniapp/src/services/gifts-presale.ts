import { requestCatalog } from './api'
import { isLoggedIn, request } from './consumer'

export interface GiftRecipientSummary {
  name: string | null
  phone_masked: string | null
  region: string
  address_line: string | null
}

export interface GiftCard {
  id: string
  gift_code: string
  status: 'pending_claim' | 'claimed' | 'expired' | 'cancelled'
  sender_name: string
  product_id: string
  product_spec_id: string | null
  store_id: string
  store_name: string
  product_name: string
  product_image: string | null
  spec_label: string | null
  unit: string
  quantity: number
  unit_price: string
  total_amount: string
  blessing_text: string
  expires_at: string
  claimed_at: string | null
  created_at: string
  is_sender: boolean
  is_claimer: boolean
  viewer_is_member: boolean
  grants_membership_on_claim: boolean
  membership_auto_granted: boolean
  share_path: string
  recipient_summary?: GiftRecipientSummary | null
}

export interface PresaleItem {
  id: string
  store_id: string
  store_name: string
  name: string
  unit: string
  price: string
  list_price: string | null
  origin_place: string | null
  image_url: string | null
  stock_quantity: number
  solar_term: string
  presale_ship_date: string | null
  presale_limit: number
  presale_sold_count: number
  progress_percent: number
  reminder_count: number
  reminded: boolean
}

export function createGiftOrder(payload: {
  product_id: string
  product_spec_id?: string | null
  quantity: number
  blessing_text: string
}) {
  return request<GiftCard>('POST', '/api/v1/consumer/gifts', payload, true)
}

export function fetchMyGifts() {
  return request<{ sent: GiftCard[]; received: GiftCard[] }>('GET', '/api/v1/consumer/gifts/mine', undefined, true)
}

export function fetchPublicGift(giftCode: string) {
  const path = '/api/v1/gifts/' + encodeURIComponent(giftCode.trim().toUpperCase())
  if (isLoggedIn()) return request<GiftCard>('GET', path, undefined, true)
  return requestCatalog<GiftCard>(path)
}

export function claimGiftOrder(
  giftCode: string,
  payload: {
    recipient_name: string
    recipient_phone: string
    recipient_province: string
    recipient_city: string
    recipient_district: string
    recipient_address_line: string
  },
) {
  return request<GiftCard>(
    'POST',
    '/api/v1/consumer/gifts/' + encodeURIComponent(giftCode.trim().toUpperCase()) + '/claim',
    payload,
    true,
  )
}

export function cancelGiftOrder(giftCode: string) {
  return request<GiftCard>(
    'POST',
    '/api/v1/consumer/gifts/' + encodeURIComponent(giftCode.trim().toUpperCase()) + '/cancel',
    {},
    true,
  )
}

export function fetchPresaleCalendar() {
  const path = '/api/v1/storefront/presale-calendar'
  if (isLoggedIn()) return request<{ items: PresaleItem[] }>('GET', path, undefined, true)
  return requestCatalog<{ items: PresaleItem[] }>(path)
}

export function togglePresaleReminder(productId: string, currentlyReminded: boolean) {
  const path = '/api/v1/consumer/presale/' + encodeURIComponent(productId) + '/remind'
  return request<{ product_id: string; reminded: boolean; reminder_count: number }>(
    currentlyReminded ? 'DELETE' : 'POST',
    path,
    currentlyReminded ? undefined : {},
    true,
  )
}
