import { requestCatalog } from './api'
import { isLoggedIn, request } from './consumer'

export interface WalletTier {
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

export interface WalletLedgerRow {
  id: string
  kind: 'topup' | 'topup_bonus' | 'consume' | 'refund' | 'admin_adjust'
  delta_cents: number
  delta_yuan: string
  sign: '+' | '-'
  balance_after_yuan: string
  note: string
  created_at: string
}

export interface ConsumerWallet {
  balance_cents: number
  principal_cents: number
  bonus_cents: number
  balance_yuan: string
  principal_yuan: string
  bonus_yuan: string
  tiers: WalletTier[]
  ledger: WalletLedgerRow[]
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

export interface ConsumerSubscription {
  id: string
  plan_id: string
  plan_title: string
  cadence_days: number
  total_cycles: number
  delivered_cycles: number
  remaining_cycles: number
  skipped_cycles: number
  paid_yuan: string
  status: 'active' | 'paused' | 'completed' | 'cancelled'
  next_delivery_date: string
  recipient_name: string
  recipient_phone: string
  recipient_address: string
  created_at: string
}

export interface RedemptionCardPreview {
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
  status: 'unused' | 'redeemed' | 'voided' | 'expired'
  expires_at: string
  redeemed_at: string | null
  recipient_name: string | null
  recipient_address: string | null
  grants_membership_on_redeem: boolean
  membership_auto_granted: boolean
}

export function fetchPublicWalletTiers() {
  return requestCatalog<{ items: WalletTier[] }>('/api/v1/storefront/wallet-tiers')
}

export function fetchMyWallet() {
  return request<ConsumerWallet>('GET', '/api/v1/consumer/wallet', undefined, true)
}

export function topupWallet(tierId: string) {
  return request<{ balance_cents: number; balance_yuan: string; credited_yuan: string; bonus_yuan: string }>(
    'POST',
    '/api/v1/consumer/wallet/topup',
    { tier_id: tierId },
    true,
  )
}

export function fetchPublicSubscriptionPlans() {
  return requestCatalog<{ items: SubscriptionPlan[] }>('/api/v1/storefront/subscription-plans')
}

export function fetchMySubscriptions() {
  return request<{ items: ConsumerSubscription[] }>('GET', '/api/v1/consumer/subscriptions', undefined, true)
}

export function createSubscription(payload: {
  plan_id: string
  client_request_id?: string
  recipient_name: string
  recipient_phone: string
  recipient_address: string
  use_wallet: boolean
}) {
  return request<ConsumerSubscription>('POST', '/api/v1/consumer/subscriptions', payload, true)
}

export function skipSubscriptionCycle(subId: string) {
  return request<ConsumerSubscription>(
    'POST',
    '/api/v1/consumer/subscriptions/' + encodeURIComponent(subId) + '/skip',
    {},
    true,
  )
}

export function togglePauseSubscription(subId: string) {
  return request<ConsumerSubscription>(
    'POST',
    '/api/v1/consumer/subscriptions/' + encodeURIComponent(subId) + '/toggle-pause',
    {},
    true,
  )
}

export function previewRedemptionCard(cardCode: string) {
  const path = '/api/v1/redemption-cards/' + encodeURIComponent(cardCode.trim().toUpperCase())
  if (isLoggedIn()) return request<RedemptionCardPreview>('GET', path, undefined, true)
  return requestCatalog<RedemptionCardPreview>(path)
}

export function redeemCorporateCard(
  cardCode: string,
  payload: { recipient_name: string; recipient_phone: string; recipient_address: string },
) {
  return request<RedemptionCardPreview>(
    'POST',
    '/api/v1/consumer/redemption-cards/' + encodeURIComponent(cardCode.trim().toUpperCase()) + '/redeem',
    payload,
    true,
  )
}
