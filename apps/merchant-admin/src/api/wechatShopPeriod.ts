import type { SettlementReviewAction } from './wechatShopSettlement'

export const periodPhases = { queued: '等待后台拉取', running: '拉取中', retrying: '等待重试', published: '流水拉取完成' } as const

export const periodOutcomes = {
  pending_check: '待核对', pending_source: '单据状态待确认', missing_order: '订单待补同步',
  missing_refund: '售后待补同步', unassigned: '无法归属', detail_missing: '流水详情缺失',
  outside_day: '记账日超出账期', amount_difference: '资金差异', check_incomplete: '逐单证据不完整',
  matched: '已对平', other: '其他资金流水', withdrawn: '流水已从账期移除',
} as const

export const periodCaseLabels = {
  unhandled: '待领取', reviewing: '复核中', reopened: '证据已变更', waiting: '等待重新核对',
  resolved: '已自动处理', closed: '已关闭',
} as const

export const periodKinds: Record<number, string> = {
  1: '订单收入', 3: '订单退款', 4: '提现', 5: '提现退票', 10: '达人佣金', 11: '平台技术服务费',
  12: '机构服务费', 14: '极速退款垫资', 15: '极速退款垫资回补', 16: '运费险', 17: '运费退回',
  19: '平台优惠补贴', 20: '补交运费', 21: '国补发放', 25: '平台赔付',
}

export type PeriodOutcome = keyof typeof periodOutcomes
export type PeriodTriage = 'all' | 'missing' | 'differences' | 'open' | 'history'

export interface ShopPeriod {
  id: string
  store_id: string
  store_name: string
  shop_appid: string
  day: string
  phase: keyof typeof periodPhases
  published_at: string | null
  next_page: number
  due_at: string | null
  error: string | null
}

export interface PeriodList { items: ShopPeriod[]; total: number; worker_heartbeat: string | null }

export interface PeriodFlow {
  flow_id: string
  outcome: PeriodOutcome
  case_status: keyof typeof periodCaseLabels | null
  kind: number | null
  direction: 1 | 2 | null
  cents: number | null
  booked_at: string | null
  order_id: string | null
  order_snapshot_id: string | null
  order_refs: string[]
  refund_refs: string[]
  can_repair: boolean
}

export interface PeriodEvent {
  revision: number
  action: SettlementReviewAction | 'detected' | 'reopen' | 'recheck' | 'resolved'
  note: string | null
  actor_name: string | null
  created_at: string
  outcome: PeriodOutcome
}

export interface PeriodFlowDetail extends PeriodFlow {
  audit: {
    revision: number; evidence_hash: string; owner: string | null; actions: SettlementReviewAction[]; history: PeriodEvent[]
  } | null
}

export interface PeriodDetail extends ShopPeriod {
  items: PeriodFlow[]
  total: number
  summary: {
    flows: number; pending: number; matched: number; missing: number; excluded: number; open: number
    totals: { kind: number; direction: 1 | 2; cents: number; count: number }[]
  } | null
}

export interface PeriodRequest { store_id: string; day: string; restart?: boolean }

export function periodPath(id: string, action: string, flow: string) {
  return '/wechat-shop/fund-periods/' + encodeURIComponent(id) + '/' + action + '?' + new URLSearchParams({ flow_id: flow })
}
