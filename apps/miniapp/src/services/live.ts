import { API_BASE, requestCatalog, type Product } from './api'
import { fetchPilotLiveDetail, isLoggedIn, registerLiveVisit, request, token } from './consumer'
import { makeVisitTracker } from './source-visits'
import { regionParams, type BrowseRegion } from './browse-region'

export type LiveStreamMode = 'self_hosted' | 'cloud_cdn' | 'wechat_channels'

export interface LivePlaybackDescriptor {
  mode: LiveStreamMode
  stream_online: boolean
  hls_url: string | null
  flv_url: string | null
  play_token?: string | null
}

export interface LiveOrderTickerEvent {
  buyer_name: string
  product_name: string
  quantity: number
}

export interface LiveCouponBanner {
  id: string
  title: string
  coupon_kind: string
  scope_type: string
  store_id: string | null
  minimum_cents: number
  discount_cents: number
  discount_bps: number | null
  max_discount_cents: number | null
  starts_at: string
  ends_at: string
}

export interface LiveComment {
  id: string
  session_id: string
  user_id: string | null
  sender_role: 'consumer' | 'merchant' | 'system'
  sender_name: string
  content: string
  is_pinned: boolean
  created_at: string
}

export interface LiveRoomState {
  session_id: string
  store_id: string
  store_name: string
  status: 'scheduled' | 'live' | 'ended'
  stream_mode: LiveStreamMode
  stream_online: boolean
  playback: LivePlaybackDescriptor
  viewer_count: number
  like_count: number
  featured_product_id: string | null
  featured_product: Product | null
  active_coupon: LiveCouponBanner | null
  pinned_comment: LiveComment | null
  comments: LiveComment[]
  muted: boolean
}

export interface LiveSession {
  id: string; store_id: string; store_name: string; title: string; description: string
  status: 'scheduled' | 'live' | 'ended'
  scheduled_at: string | null; started_at: string | null; ended_at: string | null
  featured_product_id: string | null
  stream_mode?: LiveStreamMode
  stream_online?: boolean
  like_count?: number
  viewer_count?: number
  member_locked?: boolean
  playback?: LivePlaybackDescriptor | null
}

export interface WechatChannelsEntry { finder_id: string; feed_id: string | null; nonce_id: string | null }
export interface WechatShopEntry { shop_appid: string; shop_product_id: string }
export type LiveDetail = LiveSession & {
  wechat_channels: WechatChannelsEntry | null
  active_coupon?: LiveCouponBanner | null
  products: (Product & { wechat_shop: WechatShopEntry | null })[]
}

export const liveLabels = { scheduled: '直播预告', live: '进行中', ended: '已结束' }

export function liveTime(iso: string | null) {
  if (!iso) return ''
  const instant = Date.parse(iso)
  if (!Number.isFinite(instant)) return ''
  return new Date(instant + 8 * 60 * 60 * 1000).toISOString().slice(0, 16).replace('T', ' ')
}

export function resolvePlaybackUrl(url: string | null | undefined): string {
  if (!url) return ''
  if (/^https?:\/\//i.test(url)) return url
  return API_BASE ? `${API_BASE}${url.startsWith('/') ? url : '/' + url}` : url
}

export function deriveWhepUrl(hlsUrl: string | null | undefined): string {
  if (!hlsUrl) return ''
  const match = hlsUrl.match(/^(https?:\/\/[^/]+)?\/live-hls\/(.+?)\/index\.m3u8(\?.*)?$/i)
  if (!match) return ''
  const origin = match[1] || ''
  const streamPath = match[2]
  const query = match[3] || ''
  return `${origin}/live-rtc/${streamPath}/whep${query}`
}

export function liveRoomWsUrl(sessionId: string): string {
  const access = token()
  const qs = access ? '?token=' + encodeURIComponent(access) : ''
  const path = '/api/v1/live/sessions/' + encodeURIComponent(sessionId) + '/ws' + qs
  // #ifdef H5
  if (typeof window !== 'undefined' && window.location) {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    return `${proto}//${window.location.host}${path}`
  }
  // #endif
  const base = API_BASE || 'http://127.0.0.1:8000'
  return base.replace(/^http/i, 'ws') + path
}

export function fetchLiveSessions(offset = 0, region?: BrowseRegion | null) {
  const suffix = Object.entries(regionParams(region)).map(([key,value]) => '&' + key + '=' + encodeURIComponent(value)).join('')
  const url = '/api/v1/live/sessions?limit=20&offset=' + offset + suffix
  if (isLoggedIn()) return request<{ items: LiveSession[]; total: number }>('GET', url, undefined, true)
  return requestCatalog<{ items: LiveSession[]; total: number }>(url)
}

export function fetchLiveDetail(id: string, pilotPreview = false) {
  if (pilotPreview) return fetchPilotLiveDetail<LiveDetail>(id)
  const url = '/api/v1/live/sessions/' + encodeURIComponent(id)
  if (isLoggedIn()) return request<LiveDetail>('GET', url, undefined, true)
  return requestCatalog<LiveDetail>(url)
}

export function fetchLiveRoomState(id: string) {
  return request<LiveRoomState>('GET', '/api/v1/live/sessions/' + encodeURIComponent(id) + '/room-state', undefined, isLoggedIn())
}

export function postLiveComment(id: string, content: string) {
  return request<LiveComment>('POST', '/api/v1/live/sessions/' + encodeURIComponent(id) + '/comments', { content })
}

export function sendLiveLike(id: string, delta = 1) {
  return request<{ session_id: string; like_count: number }>(
    'POST',
    '/api/v1/live/sessions/' + encodeURIComponent(id) + '/like',
    { delta: Math.max(1, Math.min(20, Math.round(delta))) },
    isLoggedIn(),
  )
}

export const { capture: captureLiveVisit, tokens: liveTokens } = makeVisitTracker('xianlinji:live-visits:v1', registerLiveVisit)
