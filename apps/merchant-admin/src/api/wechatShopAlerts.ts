export const alertKindLabels = { connection: '小店连接', trade: '同步异常', worker: '后台巡检', period: '账期拉取' } as const
export const alertStatusLabels = { open: '待领取', handling: '处理中', recovered: '已恢复', inactive: '原连接已替换' } as const
export const alertEventLabels = {
  detected: '发现异常', changed: '异常依据更新', claim: '领取处理', note: '记录进展', release: '退回待领取',
  recovered: '系统确认恢复', inactive: '原小店连接已替换',
} as const
export const alertSubjectLabels: Record<string, string> = { orders: '订单', refunds: '售后', settlement: '资金对账' }

export type ShopAlertAction = 'claim' | 'note' | 'release'
export type ShopAlertKind = keyof typeof alertKindLabels
export type ShopAlertStatus = keyof typeof alertStatusLabels

export interface ShopAlertPeriod { id: string; day: string }
export interface ShopAlert {
  id: string
  store_id: string
  store_name: string
  shop_appid: string
  kind: ShopAlertKind
  subject: string
  reason: string
  status: ShopAlertStatus
  owner: string | null
  opened_at: string
  last_failure_at: string
  ended_at: string | null
  period: ShopAlertPeriod | null
  period_count: number
}
export interface ShopAlertPage { items: ShopAlert[]; total: number; monitor_at: string | null }
export interface ShopAlertDetail extends ShopAlert {
  revision: number
  allowed_actions: ShopAlertAction[]
  affected_periods: ShopAlertPeriod[]
  event_total: number
  events: {
    revision: number; action: keyof typeof alertEventLabels; reason: string; created_at: string
    note?: string | null; actor?: string | null
  }[]
}

export interface ShopAlertDecision { action: ShopAlertAction; revision: number; note?: string }
