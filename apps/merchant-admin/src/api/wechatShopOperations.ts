import type { WechatShopConnection } from './live'
import type { ShopTradeKind } from './wechatShopTrade'

export const tradeHealthLabels = {
  connection_required: '等待连接', blocked: '授权异常，已暂停', failed: '同步失败', running: '同步中',
  worker_unseen: '暂无后台巡检', overdue: '已过预计同步时间', pending: '等待继续同步',
  ready: '有增量进度', awaiting_first: '等待首次增量',
} as const

export interface ShopTradeHealth {
  state: keyof typeof tradeHealthLabels
  checkpoint: string | null
  last_success_at: string | null
  next_automatic_at: string | null
  error: string | null
}

interface ReconciliationHealth {
  last_success_at: string | null
  pending: number
  failed: number
}

export interface ShopOperationsRow {
  id: string
  name: string
  connection: WechatShopConnection
  data_appid: string | null
  trade: Record<ShopTradeKind, ShopTradeHealth>
  period: ReconciliationHealth & {
    latest_day: string | null
    last_failure: { id: string; day: string; error: string } | null
    reviews: number
  }
  settlement: ReconciliationHealth & { errors: string[] | null }
  attribution: {
    pending_live_orders: number
    unknown_source_orders: number
    unlinked_session: { count: number; id: string; title: string } | null
  }
  attention: boolean
}

export interface ShopOperationsPage {
  as_of: string
  workers: Record<ShopTradeKind | 'settlement', string | null>
  summary: { stores: number; attention: number; connected: number; active_alerts: number }
  items: ShopOperationsRow[]
  total: number
}

export interface LiveShopDataStatus {
  store_id: string
  title: string
  bound: boolean
  historical: boolean
  connection: WechatShopConnection
  trade: Record<ShopTradeKind, ShopTradeHealth & { behind_end: boolean }> | null
}

export const financeHealthErrors: Record<string, string> = {
  authorization: '缺少资金接口授权',
  rate_limited: '微信资金接口限流',
  provider_unavailable: '微信资金接口暂不可用',
  invalid_response: '微信资金数据格式异常',
  source_changed: '订单或售后证据已更新',
  page_limit: '账期页数超出限制',
}
