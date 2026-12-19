import { requestCatalog } from './api'
import { ConsumerApiError, request } from './consumer'

export interface CouponGiftSummary {
  id: string
  title: string
  minimum_cents: number
  discount_cents: number
  discount_bps?: number | null
  max_discount_cents?: number | null
}

export interface Membership {
  status: 'inactive' | 'active' | 'expired' | 'suspended'
  activated_at: string | null
  expires_at: string | null
  can_activate: boolean
  term_days: number
  points_enabled: boolean
  invite_only?: boolean
  private_gate_enabled?: boolean
  invited_by_name?: string | null
  my_invite_code?: string | null
  invite_quota?: number
  invites_used?: number
  remaining_invites?: number
}

export interface InvitePreview {
  valid: boolean
  code: string
  kind: 'platform' | 'member' | null
  label: string
  inviter_name: string | null
  remaining_uses: number
  reward_points: number
  inviter_reward_points: number
  welcome_coupon: CouponGiftSummary | null
  term_days: number
  reason: string | null
}

export interface RedeemInviteResult {
  membership: Membership
  inviter_name: string | null
  invitee_points_granted: number
  inviter_points_granted: number
  welcome_coupon: CouponGiftSummary | null
}

export interface InvitedFriend {
  id: string
  nickname: string
  joined_at: string
  inviter_points_granted: number
  invitee_points_granted: number
  inviter_coupon_issued: boolean
}

export interface MemberInvites {
  membership_status: 'inactive' | 'active' | 'expired' | 'suspended'
  my_invite_code: string | null
  invite_quota: number
  invites_used: number
  remaining_invites: number
  reward_points: number
  inviter_reward_points: number
  welcome_coupon: CouponGiftSummary | null
  inviter_coupon: CouponGiftSummary | null
  invited_friends: InvitedFriend[]
}

export interface PointEvent { id: string; kind: string; order_id: string | null; delta: number; created_at: string }
export interface PointsWallet {
  enabled: boolean; balance: number; points_per_yuan: number; expiry_days: number; order_cap: number
  next_expiry: string | null; items: PointEvent[]; has_more: boolean
}

const path = '/api/v1/consumer/membership'
const PENDING_INVITE_KEY = 'xianlinji:pending-invite-code:v1'

export function fetchMembership() { return request<Membership>('GET', path) }
export function activateMembership() { return request<Membership>('POST', path + '/activate') }
export function fetchPoints(offset = 0) { return request<PointsWallet>('GET', path + '/points?offset=' + offset) }
export function previewInviteCode(code: string) {
  return requestCatalog<InvitePreview>(path + '/invites/preview?code=' + encodeURIComponent(code.trim().toUpperCase()))
}
export function redeemInviteCode(code: string) {
  return request<RedeemInviteResult>('POST', path + '/redeem-invite', { code: code.trim().toUpperCase() })
}
export function fetchMyInvites() { return request<MemberInvites>('GET', path + '/invites') }

export function membershipRequiredError(reason: unknown): { blocked: boolean; suspended: boolean; needsLogin: boolean; message: string } {
  if (reason instanceof ConsumerApiError) {
    if (reason.code === 'membership_required') {
      return { blocked: true, suspended: false, needsLogin: false, message: reason.message }
    }
    if (reason.code === 'membership_suspended') {
      return { blocked: true, suspended: true, needsLogin: false, message: reason.message }
    }
    if (reason.code === 'membership_login_required') {
      return { blocked: true, suspended: false, needsLogin: true, message: reason.message }
    }
  }
  return { blocked: false, suspended: false, needsLogin: false, message: '' }
}

export function capturePendingInvite(code?: string | null) {
  let candidate = (code || '').trim().toUpperCase()
  // #ifdef H5
  if (!candidate && typeof window !== 'undefined' && window.location) {
    try {
      const searchParams = new URLSearchParams(window.location.search)
      candidate = (searchParams.get('invite') || '').trim().toUpperCase()
      if (!candidate && window.location.hash.includes('?')) {
        const hashQuery = window.location.hash.slice(window.location.hash.indexOf('?') + 1)
        candidate = (new URLSearchParams(hashQuery).get('invite') || '').trim().toUpperCase()
      }
    } catch { /* ignore */ }
  }
  // #endif
  if (candidate && /^[A-Z0-9-]{4,24}$/.test(candidate)) {
    try { uni.setStorageSync(PENDING_INVITE_KEY, candidate) } catch { /* ignore */ }
    return candidate
  }
  return readPendingInvite()
}

export function readPendingInvite(): string {
  try { return String(uni.getStorageSync(PENDING_INVITE_KEY) || '').trim().toUpperCase() } catch { return '' }
}

export function clearPendingInvite() {
  try { uni.removeStorageSync(PENDING_INVITE_KEY) } catch { /* ignore */ }
}

export function buildInviteShareUrl(code: string): string {
  const raw = code.trim().toUpperCase()
  const clean = encodeURIComponent(raw)
  // #ifdef H5
  if (typeof window !== 'undefined' && window.location) {
    return `${window.location.origin}/#/pages/mine/membership?invite=${clean}`
  }
  // #endif
  return `自戎贡耕私域邀请码：${raw}（微信打开「自戎贡耕」小程序 → 我的 → 私域会员输入即刻开通）`
}

export function couponGiftLabel(coupon: CouponGiftSummary | null | undefined): string {
  if (!coupon) return ''
  const minText = coupon.minimum_cents === 0 ? '无门槛' : `满¥${(coupon.minimum_cents / 100).toFixed(0)}`
  const benefit = coupon.discount_bps
    ? `${(coupon.discount_bps / 1000).toFixed(1)}折`
    : `立减¥${(coupon.discount_cents / 100).toFixed(0)}`
  return `${minText}${benefit}礼券`
}
