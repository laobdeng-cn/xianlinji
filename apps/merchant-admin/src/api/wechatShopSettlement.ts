export const settlementLabels = {
  unchecked: '待核对',
  pending_settlement: '待结算',
  partial_settlement: '部分结算',
  awaiting_statement: '等待出账',
  no_settlement: '无需结算',
  matched: '已对平',
  amount_mismatch: '金额差异',
  missing_funds: '资金流水缺失',
  missing_order_flow: '订单结算明细缺失',
  incomplete: '资料不完整',
} as const

export type SettlementStatus = keyof typeof settlementLabels
export type SettlementCheckStatus = 'pending' | 'unknown' | 'matched' | 'missing' | 'mismatch'
export type SettlementReviewStatus = 'none' | 'unhandled' | 'reviewing' | 'reopened' | 'closed'
export type SettlementReviewAction = 'claim' | 'note' | 'close'

export const settlementReviewLabels: Record<SettlementReviewStatus, string> = {
  none: '无需复核', unhandled: '待领取', reviewing: '复核中', reopened: '证据已变更', closed: '已关闭',
}

export interface SettlementReviewEvent {
  revision: number
  action: SettlementReviewAction | 'reopen'
  outcome: SettlementStatus
  note: string | null
  actor_name: string | null
  created_at: string
}

export interface SettlementReviewPayload {
  action: SettlementReviewAction
  revision: number
  evidence_hash: string
  note: string
}

export interface SettlementBackfill {
  store_id: string
  start_day: string
  end_day: string
}

export interface SettlementBackfillResult { eligible: number; queued: number }

export interface SettlementRow {
  id: string
  store_id: string
  store_name: string
  order_id: string
  paid_at: string | null
  order_amount_cents: number | null
  status: SettlementStatus
  stale: boolean
  checked_at: string | null
  settlement_day: string | null
  review_status: SettlementReviewStatus
  job: { phase: 'queued' | 'running' | 'retrying' | 'scheduled'; due_at: string; error: string | null } | null
  amounts: Record<string, number | null | undefined>
  synced_refund_cents: number | null
}

export interface SettlementPage {
  items: SettlementRow[]
  total: number
  live_filter: { id: string; title: string } | null
  summary: { orders: number; matched: number; waiting: number; open_reviews: number; due: number; retrying: number }
  worker_heartbeat: string | null
}

export interface SettlementFlow {
  id: string
  kind: number
  direction: 1 | 2
  cents: number
  booked_at: string | null
  refund_ids: string[]
}

export interface SettlementDetail extends SettlementRow {
  review: {
    revision: number
    evidence_hash: string
    owner: string | null
    updated_at: string | null
    actions: SettlementReviewAction[]
    history: SettlementReviewEvent[]
  } | null
  evidence: {
    order_state?: number
    settled_at?: string | null
    published_through: string
    skipped_flows: number
    issues: string[]
    flows: SettlementFlow[]
    checks: {
      key: string
      expected_cents: number | null
      actual_cents: number | null
      status: SettlementCheckStatus
    }[]
  } | null
}

export const settlementCheckLabels: Record<string, string> = {
  receipt: '订单实收',
  buyer_paid: '买家实付',
  buyer_refund: '买家退款',
  booked_refund: '结算后退款',
  promoter_commission: '达人佣金',
  promoter_reversal: '达人佣金冲回',
  platform_commission: '平台技术服务费',
  supplier_commission: '机构服务费',
}

export const settlementCheckStatuses: Record<SettlementCheckStatus, string> = {
  pending: '待出账', unknown: '待核实', matched: '相符', missing: '缺少对应金额', mismatch: '金额不同',
}

export const settlementIssueLabels: Record<string, string> = {
  missing_settle_time: '微信未提供订单结算时间。',
  missing_transaction: '微信订单详情缺少支付单号，暂时无法定位资金流水。',
  truncated_flows: '流水超过单次读取上限，此结果需人工核实。',
  unassigned_flows: '部分流水无法确认归属或详情缺失，已排除在金额核对之外。',
}

export const settlementFlowLabels: Record<number, string> = {
  1: '订单收入', 3: '订单退款', 10: '达人佣金', 11: '平台技术服务费', 12: '机构服务费',
}
