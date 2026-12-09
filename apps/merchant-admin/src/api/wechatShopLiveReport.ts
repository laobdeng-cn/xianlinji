import type { LiveSummary } from './live'
import type { SettlementReviewStatus, SettlementStatus } from './wechatShopSettlement'
import type { periodCaseLabels, PeriodOutcome } from './wechatShopPeriod'

export type ShopReportTab = 'orders' | 'refunds' | 'funds' | 'unassigned' | 'fund_reviews'
export type ShopReportOrderFilter = 'all' | 'paid' | 'waiting' | 'unchecked' | 'stale' | 'review'

export interface ShopReportOrder {
  order_snapshot_id: string
  order_id: string
  cash_paid: boolean
  paid_at: string | null
  wechat_created_at: string
  order_amount_cents: number | null
  refund_cents: number
  settlement_status: SettlementStatus
  settlement_day: string | null
  checked_at: string | null
  stale: boolean
  review_status: SettlementReviewStatus
}

export interface ShopReportRefund {
  refund_snapshot_id: string
  refund_id: string
  order_id: string
  order_snapshot_id: string
  status: string
  amount_cents: number | null
  wechat_updated_at: string
}

export interface ShopReportFlow {
  flow_id: string
  kind: number | null
  direction: 1 | 2 | null
  cents: number | null
  booked_at: string | null
  booked_day: string | null
  period_id: string | null
  source: 'statement' | 'order'
  order_snapshot_id: string | null
  order_id: string | null
  review_status: keyof typeof periodCaseLabels | null
  issue: PeriodOutcome | 'pending_link' | 'statement_missing' | 'ambiguous_flow' | 'unsupported_type' | null
}

export interface ShopReportSummary {
  orders: number
  paid_orders: number
  paid_cents: number
  unknown_paid: number
  refunds: number
  refund_cents: number
  unknown_refunds: number
  waiting: number
  unchecked: number
  stale: number
  open_order_reviews: number
  booked_flows: number
  unassigned_flows: number
  open_fund_reviews: number
  funds: { kind: number; direction: 1 | 2; cents: number; count: number }[]
}

export interface ShopReport {
  session: Omit<LiveSummary, 'metrics' | 'shop_metrics'>
  summary: ShopReportSummary
  items: (ShopReportOrder | ShopReportRefund | ShopReportFlow)[]
  total: number
}
