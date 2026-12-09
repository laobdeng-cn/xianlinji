export type BillOutcome = 'matched' | 'pending' | 'discrepancy'
export type BillFilter = 'all' | 'attention' | 'missing' | 'reviewed' | BillOutcome
export type BillReviewAction = 'start' | 'close' | 'accept' | 'reopen'
export type BillReviewStatus = 'none' | 'unhandled' | 'reviewing' | 'reopened' | 'resolved' | 'accepted'

export interface BillReview {
  status: BillReviewStatus
  revision: number
  evidence_hash: string
  actor_name: string | null
  updated_at: string | null
  actions: BillReviewAction[]
}

export interface BillReviewEvent {
  revision: number
  bill_id: string
  actor_id: string
  actor_name: string
  action: BillReviewAction
  note: string
  created_at: string
  outcome: BillOutcome
  issues: string[]
}

export interface BillReviewDecision {
  action: BillReviewAction
  note: string
  revision: number
  evidence_hash: string
}

export interface TradeBill {
  id: string
  bill_date: string
  file_sha256: string
  imported_by: string
  created_at: string
  line_count: number
  ignored_count: number
}
export interface TradeBillHistory {
  configured: boolean
  items: TradeBill[]
  total: number
}
export interface TradeBillImport {
  bill: TradeBill
  duplicate: boolean
}
export interface TradeBillRow {
  line: number | null
  trade_time: string
  wechat_time: string | null
  kind: 'SUCCESS' | 'REFUND' | 'REVOKED'
  trade_number: string
  transaction_id: string
  refund_number: string | null
  refund_id: string | null
  refund_state: string | null
  cents: number | null
  local_cents: number | null
  local_status: string | null
  outcome: BillOutcome
  issues: string[]
  source: 'bill' | 'local' | 'history'
  record_key: string
  missing: boolean
  local_order_id: string | null
  local_refund_case_id: string | null
  review: BillReview
}
export interface TradeBillReport {
  bill: TradeBill
  checked_at: string
  is_current: boolean
  missing: number
  local_pending: number
  summary: Record<BillOutcome, number> & {
    payment_amount: string
    refund_requested_amount: string
  }
  items: TradeBillRow[]
  total: number
}
