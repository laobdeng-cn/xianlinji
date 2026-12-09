import { request } from './consumer'
import type { Coupon, CouponKind, CouponScope } from './coupons-ui'

export interface CouponCampaign {
  id: string
  title: string
  coupon_kind?: CouponKind
  scope_type?: 'all' | 'store' | 'category'
  store_id?: string | null
  store_name?: string | null
  category_id?: string | null
  category_name?: string | null
  minimum_cents: number
  discount_cents: number
  discount_bps?: number | null
  max_discount_cents?: number | null
  new_user_only?: boolean
  starts_at: string
  ends_at: string
  remaining: number
}
export interface CouponClaim extends CouponCampaign {
  campaign_id: string
  status: 'available' | 'held' | 'used' | 'expired'
  order_id: string | null
}

const campaigns = '/api/v1/coupon-campaigns'
export function fetchCampaigns(offset = 0) {
  return request<{ items: CouponCampaign[]; has_more: boolean }>('GET', campaigns + '?offset=' + offset, undefined, false)
}
export function fetchCampaign(id: string) {
  return request<CouponCampaign>('GET', campaigns + '/' + encodeURIComponent(id), undefined, false)
}
export function claimCampaign(id: string) { return request<CouponClaim>('POST', campaigns + '/' + encodeURIComponent(id) + '/claim') }
export async function fetchCouponWallet() {
  const items: CouponClaim[] = []
  let more = true
  while (more) {
    const page = await request<{ items: CouponClaim[]; has_more: boolean }>('GET', '/api/v1/consumer/coupons?offset=' + items.length)
    items.push(...page.items)
    more = page.has_more && page.items.length > 0
  }
  return items
}

export function marketCouponTime(value: string) {
  return new Date(Date.parse(value) + 8 * 60 * 60 * 1000).toISOString().slice(0,16).replace('T',' ')
}

function resolveKind(campaign: CouponCampaign): CouponKind {
  if (campaign.coupon_kind === 'discount' || campaign.discount_bps) return 'discount'
  if (campaign.coupon_kind === 'shop' || campaign.scope_type === 'store') return 'shop'
  if (campaign.coupon_kind === 'new' || campaign.new_user_only) return 'new'
  return 'reduction'
}

function resolveScope(campaign: CouponCampaign): CouponScope {
  if (campaign.scope_type === 'store') return 'farm'
  if (campaign.scope_type === 'category') {
    const name = campaign.category_name || ''
    return /粮|油|米|面|副食/.test(name) ? 'grain' : 'fresh'
  }
  return 'all'
}

function resolveBadge(campaign: CouponCampaign, kind: CouponKind): string {
  if (kind === 'shop') return '店铺券'
  if (kind === 'new') return '新人专享'
  if (kind === 'discount') return '折扣券'
  if (campaign.scope_type === 'category') return '品类券'
  return '平台券'
}

export function campaignTicket(campaign: CouponCampaign): Coupon {
  const kind = resolveKind(campaign)
  const scope = resolveScope(campaign)
  const badge = resolveBadge(campaign, kind)
  const tags: string[] = []
  if (campaign.store_name) tags.push(campaign.store_name)
  else if (campaign.category_name) tags.push(campaign.category_name)
  else tags.push('全场通用')
  if (campaign.new_user_only) tags.push('新人首单')
  const base = {
    id: campaign.id,
    title: campaign.title,
    kind,
    scope,
    badge,
    threshold: campaign.minimum_cents / 100,
    start: marketCouponTime(campaign.starts_at).slice(0, 10),
    end: marketCouponTime(campaign.ends_at).slice(0, 10),
    tags,
    tone: (kind === 'new' || kind === 'shop' ? 'orange' : undefined) as 'orange' | undefined,
  }
  if (campaign.discount_bps) {
    return {
      ...base,
      rate: Number((campaign.discount_bps / 1000).toFixed(1)),
      cap: (campaign.max_discount_cents ?? campaign.minimum_cents) / 100,
    }
  }
  return { ...base, amount: campaign.discount_cents / 100 }
}
