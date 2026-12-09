import { request } from './consumer'

export interface Membership {
  status: 'inactive' | 'active' | 'expired'
  activated_at: string | null
  expires_at: string | null
  can_activate: boolean
  term_days: number
  points_enabled: boolean
}

export interface PointEvent { id: string; kind: string; order_id: string | null; delta: number; created_at: string }
export interface PointsWallet {
  enabled: boolean; balance: number; points_per_yuan: number; expiry_days: number; order_cap: number
  next_expiry: string | null; items: PointEvent[]; has_more: boolean
}

const path = '/api/v1/consumer/membership'
export function fetchMembership() { return request<Membership>('GET', path) }
export function activateMembership() { return request<Membership>('POST', path + '/activate') }
export function fetchPoints(offset = 0) { return request<PointsWallet>('GET', path + '/points?offset=' + offset) }
