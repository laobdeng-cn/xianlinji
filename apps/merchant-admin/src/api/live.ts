export type LiveStatus = 'draft' | 'scheduled' | 'live' | 'ended'
export type LiveAction = 'publish' | 'unpublish' | 'start' | 'end'
export type LiveStreamMode = 'self_hosted' | 'cloud_cdn' | 'wechat_channels'

export const liveStreamModeLabels: Record<LiveStreamMode, string> = {
  self_hosted: '自建流媒体（本地 / H5）',
  cloud_cdn: '云直播 CDN（正式上线）',
  wechat_channels: '微信视频号（小程序跳转）',
}

export interface LivePlaybackDescriptor {
  mode: LiveStreamMode
  stream_online: boolean
  hls_url: string | null
  flv_url: string | null
  play_token?: string | null
}

export interface LiveStreamConfig {
  session_id: string
  stream_mode: LiveStreamMode
  stream_key: string
  publish_token: string
  rtmp_server: string
  rtmp_stream_key: string
  rtmp_url: string
  whip_url: string
  hls_url: string | null
  playback_hls_url: string | null
  playback_flv_url: string | null
  stream_online: boolean
}

export interface LiveCommentItem {
  id: string
  session_id: string
  user_id: string | null
  sender_role: 'consumer' | 'merchant' | 'system'
  sender_name: string
  content: string
  is_pinned: boolean
  created_at: string
}

export interface LiveCouponOption {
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

export interface LiveOrderTickerEvent {
  buyer_name: string
  product_name: string
  quantity: number
  session_id?: string
}

export interface MerchantRoomState {
  session_id: string
  store_id: string
  store_name: string
  status: LiveStatus
  stream_mode: LiveStreamMode
  stream_online: boolean
  playback: LivePlaybackDescriptor
  viewer_count: number
  peak_viewer_count?: number
  total_view_count?: number
  like_count: number
  featured_product_id: string | null
  active_coupon: LiveCouponOption | null
  pinned_comment: LiveCommentItem | null
  comments: LiveCommentItem[]
  stream_config: LiveStreamConfig
  available_coupons: LiveCouponOption[]
  muted_user_ids: string[]
  metrics?: LiveMetrics
}

export const replayTopics = ['农产直供', '产地溯源', '种养科普', '活动专场'] as const
export type ReplayTopic = typeof replayTopics[number]
export interface ReplayDraft { duration_seconds: number; expires_at: string; topic: ReplayTopic }
export interface MerchantReplay extends ReplayDraft {
  status: 'draft' | 'published' | 'withdrawn'
  published_at: string | null
  has_video: boolean
  has_cover: boolean
  expired: boolean
}
export interface MerchantReplayResult { replay: MerchantReplay | null }
export type ReplayMetricsWindow = '7d' | '30d' | 'all'
export interface ReplayMetrics {
  window: ReplayMetricsWindow
  first_day: string | null
  last_day: string
  viewers: number
  effective_plays: number
  completed_plays: number
  completion_bps: number | null
}

export const liveStatusLabels: Record<LiveStatus, string> = {
  draft: '草稿', scheduled: '已发布预告', live: '进行中', ended: '已结束',
}

export interface LiveSource { id: string; title: string }
export interface LiveMetrics { orders: number; paid_orders: number; gross_amount: string; refund_amount: string }
export interface ShopLiveMetrics { orders: number; paid_orders: number; gross_cents: number; refund_cents: number }
export interface ShopLiveCandidate {
  live_id: string; title: string | null; started_at: string | null; evidence_order_id: string | null
}
export interface ShopLiveBinding extends ShopLiveCandidate {
  shop_appid: string; finder_id: string; verified_at: string
}
export type ShopLiveLookup = { day: string } | { order_id: string }
export interface WechatChannelsEntry { finder_id: string; feed_id: string | null; nonce_id: string | null }
export interface WechatShopBindingInput { shop_appid: string; shop_product_id: string; shop_sku_id: string | null }
export const wechatConnectionLabels = {
  not_configured: '未配置', not_connected: '待验证连接', connected: '已连接',
  authorization_failed: '授权已失效或凭证无效', permission_denied: '缺少商品读取权限', ip_denied: '服务器 IP 未获允许',
} as const
export const wechatMappingLabels = {
  verified: '已核验', unchecked: '待核验', authorization_required: '待验证小店连接',
  authorization_failed: wechatConnectionLabels.authorization_failed, permission_denied: wechatConnectionLabels.permission_denied,
  ip_denied: wechatConnectionLabels.ip_denied, shop_mismatch: '原绑定属于其他小店', provider_unavailable: '微信小店暂不可用',
  product_missing: '小店商品不存在', product_off_sale: '小店商品未上架', sku_missing: '规格不属于此商品', sku_off_sale: '小店规格已下架',
} as const
export interface WechatShopConnection {
  status: keyof typeof wechatConnectionLabels
  shop_appid: string | null
  shop_name: string | null
  checked_at: string | null
}
export interface WechatShopBinding extends WechatShopBindingInput {
  verification_status: keyof typeof wechatMappingLabels
  checked_at: string | null
}
export interface WechatShopProduct {
  id: string; title: string; skus: { id: string; label: string; on_sale: boolean }[]
}
export interface WechatShopProductPage { items: WechatShopProduct[]; next_key: string | null }
export interface LiveSummary extends LiveSource {
  store_id: string; store_name: string; description: string; status: LiveStatus
  scheduled_at: string | null; started_at: string | null; ended_at: string | null
  featured_product_id: string | null
  stream_mode?: LiveStreamMode
  stream_online?: boolean
  like_count?: number
  viewer_count?: number
  playback?: LivePlaybackDescriptor
  metrics: LiveMetrics
  shop_metrics: ShopLiveMetrics
}
export interface LiveProduct {
  id: string; name: string; price: number; stock_quantity: number; wechat_shop: WechatShopBinding | null
}
export type LiveDetail = LiveSummary & {
  wechat_channels: WechatChannelsEntry | null
  playback_hls_url?: string | null
  playback_flv_url?: string | null
  active_coupon?: LiveCouponOption | null
  wechat_shop_connection: WechatShopConnection
  wechat_shop_attribution: ShopLiveBinding | null
  products: (LiveProduct & { available: boolean })[]
}
export interface LiveDraft {
  store_id: string; title: string; description: string; scheduled_at: string | null
  product_ids: string[]; featured_product_id: string | null
  wechat_channels: WechatChannelsEntry | null
  stream_mode?: LiveStreamMode
  playback_hls_url?: string | null
  playback_flv_url?: string | null
}
export interface LivePage<T> { items: T[]; total: number }

export const livePageSize = 20

export function liveQuery(page: number, extra: Record<string, string> = {}) {
  return new URLSearchParams({ limit: String(livePageSize), offset: String((page - 1) * livePageSize), ...extra })
}

const calendar = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Shanghai' })

export function liveDate(iso: string | null) {
  return iso ? calendar.format(new Date(iso)) : '—'
}
