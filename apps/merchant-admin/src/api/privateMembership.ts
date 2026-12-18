import { request } from './qualification'

export interface PrivateMembershipOverview {
  private_gate_enabled: boolean
  default_invite_quota: number
  default_welcome_points: number
  default_inviter_points: number
  active_members: number
  suspended_members: number
  active_codes: number
  total_redemptions: number
  total_points_granted: number
}

export interface PlatformInviteCode {
  id: string
  code: string
  kind: 'platform' | 'member'
  label: string
  owner_user_id: string | null
  owner_name: string
  max_uses: number
  used_count: number
  remaining_uses: number
  reward_points: number
  inviter_reward_points: number
  welcome_coupon_campaign_id: string | null
  welcome_coupon_title: string | null
  inviter_coupon_campaign_id: string | null
  inviter_coupon_title: string | null
  expires_at: string | null
  is_active: boolean
  created_at: string
}

export interface PlatformMemberRow {
  user_id: string
  nickname: string
  phone: string | null
  status: 'inactive' | 'active' | 'expired' | 'suspended'
  raw_status: 'active' | 'suspended'
  activated_at: string
  expires_at: string
  invited_by_user_id: string | null
  invited_by_name: string | null
  my_invite_code: string | null
  invite_quota: number
  invites_used: number
  remaining_invites: number
  points_balance: number
}

export interface PlatformInviteCreatePayload {
  code?: string | null
  label: string
  max_uses: number
  reward_points: number
  inviter_reward_points: number
  welcome_coupon_campaign_id?: string | null
  inviter_coupon_campaign_id?: string | null
  expires_days?: number | null
}

export const privateMembershipApi = {
  overview: () => request<PrivateMembershipOverview>('/membership/overview', 'platform'),
  invites: (kind?: 'platform' | 'member') => {
    const query = new URLSearchParams({ limit: '100', offset: '0' })
    if (kind) query.set('kind', kind)
    return request<{ items: PlatformInviteCode[]; total: number }>(`/membership/invites?${query}`, 'platform')
  },
  createInvite: (payload: PlatformInviteCreatePayload) =>
    request<PlatformInviteCode>('/membership/invites', 'platform', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  patchInvite: (id: string, payload: Partial<{ label: string; max_uses: number; is_active: boolean; reward_points: number; inviter_reward_points: number }>) =>
    request<PlatformInviteCode>(`/membership/invites/${encodeURIComponent(id)}`, 'platform', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  members: (q = '') => {
    const query = new URLSearchParams({ limit: '100', offset: '0' })
    if (q.trim()) query.set('q', q.trim())
    return request<{ items: PlatformMemberRow[]; total: number }>(`/membership/members?${query}`, 'platform')
  },
  patchMember: (userId: string, payload: Partial<{ status: 'active' | 'suspended'; invite_quota: number; extend_days: number }>) =>
    request<PlatformMemberRow>(`/membership/members/${encodeURIComponent(userId)}`, 'platform', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
}
