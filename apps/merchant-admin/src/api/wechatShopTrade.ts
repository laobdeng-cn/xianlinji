import type { LiveSource, WechatShopConnection } from './live'

export type ShopTradeKind = 'orders' | 'refunds'
export type ShopSyncPhase = 'idle' | 'pending' | 'running' | 'failed'
export type ShopAttributionStatus = 'attributed' | 'pending' | 'other_channel'
export interface ShopOrderAttribution {
  status: ShopAttributionStatus
  scene: number | null
  finder_id: string | null
  live_id: string | null
  session_id: string | null
  session_title: string | null
}

export interface ShopSyncProgress {
  phase: ShopSyncPhase
  checkpoint: string | null
  last_attempt_at: string | null
  last_success_at: string | null
  last_automatic_at: string | null
  next_automatic_at: string | null
  authorization_blocked: boolean
  error: string | null
  processed: number
  run_start: string | null
  run_end: string | null
  window_end: string | null
  manual: boolean
}

export interface ShopTradeStore {
  id: string
  name: string
  connection: WechatShopConnection
  sync: Record<ShopTradeKind, ShopSyncProgress>
  worker_heartbeats: Record<ShopTradeKind, string | null>
}

interface ShopTradeBase {
  id: string
  store_id: string
  store_name: string
  shop_appid: string
  order_id: string
  wechat_created_at: string
  wechat_updated_at: string
  attribution: ShopOrderAttribution
}

export interface ShopOrder extends ShopTradeBase {
  status: number
  order_amount_cents: number | null
  freight_cents: number | null
  paid_at: string | null
  unmatched_items: number
  item_count: number
}

export interface ShopRefund extends ShopTradeBase {
  refund_id: string
  status: string
  refund_type: string | null
  refund_succeeded: boolean
  amount_cents: number | null
  product_id: string | null
  sku_id: string | null
  quantity: number | null
  local_product_id: string | null
}

export interface ShopOrderItem {
  product_id: string
  sku_id: string | null
  title: string
  sku_label: string
  quantity: number
  unit_price_cents: number | null
  refunded_quantity: number | null
  local_product_id: string | null
  local_product_name: string | null
}

export interface ShopOrderDetail extends ShopOrder {
  items: ShopOrderItem[]
  refunds: ShopRefund[]
  refund_count: number
  confirmed_refund_cents: number | null
}

export type ShopTradeRecord = ShopOrder | ShopRefund
export interface ShopTradePage { items: ShopTradeRecord[]; total: number; live_filter: LiveSource | null }
export interface PullShopTrade { kind: ShopTradeKind; start_at?: string; end_at?: string }

const orderLabels: Record<number, string> = {
  10: '待付款', 12: '礼物待收下', 13: '待成团', 17: '待核销', 20: '待发货', 21: '部分发货',
  30: '待收货', 100: '已完成', 200: '售后取消', 250: '未付款取消',
}

const refundLabels: Record<string, string> = {
  USER_CANCELD: '用户已取消', MERCHANT_PROCESSING: '商家受理中', MERCHANT_REJECT_REFUND: '商家拒绝退款',
  MERCHANT_REJECT_RETURN: '商家拒绝退货退款', USER_WAIT_RETURN: '待买家退货', RETURN_CLOSED: '退货退款关闭',
  MERCHANT_WAIT_RECEIPT: '待商家收货', MERCHANT_OVERDUE_REFUND: '逾期未退款',
  MERCHANT_REFUND_SUCCESS: '退款完成', MERCHANT_RETURN_SUCCESS: '退货退款完成',
  PLATFORM_REFUNDING: '平台退款中', PLATFORM_REFUND_FAIL: '平台退款失败',
  USER_WAIT_CONFIRM: '待用户确认', MERCHANT_REFUND_RETRY_FAIL: '打款失败，售后已关闭', MERCHANT_FAIL: '售后关闭',
  USER_WAIT_CONFIRM_UPDATE: '待用户处理协商', USER_WAIT_HANDLE_MERCHANT_AFTER_SALE: '待用户处理商家代发起售后',
  WAIT_PACKAGE_INTERCEPT: '物流拦截中', MERCHANT_REJECT_EXCHANGE: '商家拒绝换货', MERCHANT_REJECT_RESHIP: '商家拒绝补寄',
  USER_WAIT_RECEIPT: '待用户收货', MERCHANT_EXCHANGE_SUCCESS: '换货完成', MERCHANT_WAIT_RESHIP: '待商家补寄',
  MERCHANT_RESHIP_OVERDUE: '补寄发货超时', RESHIP_SUCCESS: '补寄完成',
}

export const tradeKinds = { orders: '小店订单', refunds: '退款与售后' } as const
export const syncLabels: Record<ShopSyncPhase, string> = {
  idle: '空闲', pending: '等待下一批', running: '同步中', failed: '同步失败',
}
const errorLabels: Record<string, string> = {
  authorization_failed: '微信小店授权失效，请重新验证小店连接。',
  permission_denied: '微信小店缺少订单或售后读取权限。',
  ip_denied: '微信小店拒绝了服务器 IP。',
  provider_unavailable: '暂时无法读取微信小店，进度已保留。',
  invalid_response: '微信返回的单据格式异常，进度已保留。',
  cursor_reset: '微信翻页凭据已失效，重试将从本时间段起点重读。',
  window_reduced: '时间段内订单过多，已缩短当前查询区间，可以重试。',
  connection_changed: '小店连接已更新，请在验证连接后重试。',
  rate_limited: '微信小店接口限流，后台将延后重试。',
  quota_exhausted: '微信小店接口日配额已达上限，后台将间隔重试。',
}

export const shopTradeError = (code: string) => errorLabels[code] ?? '微信小店读取失败，进度已保留。'
export const shopTradeCents = (cents: number | null) => cents === null ? '—' : '¥' + (cents / 100).toFixed(2)
export const shopTradeStatus = (row: ShopTradeRecord) => 'refund_id' in row
  ? refundLabels[row.status] ?? row.status : orderLabels[row.status] ?? '状态 ' + row.status

const syncCalendar = new Intl.DateTimeFormat('zh-CN', {
  dateStyle: 'short', timeStyle: 'medium', timeZone: 'Asia/Shanghai',
})
export const shopSyncDate = (iso: string | null) => iso ? syncCalendar.format(new Date(iso)) : '—'

export const shopAttributionLabels: Record<ShopAttributionStatus, string> = {
  attributed: '已归因', pending: '场次待核验', other_channel: '其他来源',
}

export function shopAttributionLabel(source: ShopOrderAttribution) {
  if (source.status === 'other_channel') {
    const scenes: Record<number, string> = { 3: '短视频', 4: '商品分享', 5: '商品橱窗', 6: '公众号商品卡' }
    if (source.scene !== null && scenes[source.scene]) return scenes[source.scene]
  }
  return shopAttributionLabels[source.status]
}
