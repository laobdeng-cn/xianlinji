import type { BillOutcome, BillReview, BillReviewEvent } from './tradeBills'

export type FundOutcome = BillOutcome | 'other'
export type FundFilter = FundOutcome | 'all' | 'attention' | 'missing' | 'reviewed'
export interface FundReviewEvent extends Omit<BillReviewEvent, 'outcome'> {
  outcome: FundOutcome
}

export interface FundTotals {
  count: number
  income_cents: number
  expense_cents: number
  opening_cents: number
  closing_cents: number
}

export interface FundBill {
  id: string
  bill_date: string
  merchant_no: string
  account_type: 'BASIC'
  file_sha256: string
  imported_by: string
  created_at: string
  totals: FundTotals
}
export interface FundBillHistory {
  configured: boolean
  merchant_no?: string
  items: FundBill[]
  total: number
}
export interface FundPosting {
  booked_at: string
  flow_id: string
  business_type: string
  direction: '收入' | '支出'
  cents: number
  balance_cents: number
}
export interface FundRow {
  record_key: string
  source: 'fund' | 'history'
  kind: 'payment' | 'refund' | 'balance' | 'other'
  business_id: string | null
  trade_number: string | null
  refund_number: string | null
  trade_time: string | null
  movements: FundPosting[]
  outcome: FundOutcome
  issues: string[]
  missing: boolean
  expected_principal: number | null
  posted_principal: number | null
  expected_fee: number | null
  posted_fee: number | null
  fee_treatment: 'refund_net' | null
  review: BillReview
}
export interface FundReport {
  bill: FundBill
  totals: FundTotals & Record<FundOutcome, number> & {
    fee_debits_cents: number
    fee_credits_cents: number
    missing: number
    continuity: 'verified' | 'unknown' | 'discrepancy'
    trade_days: string[]
    from_date: string
  }
  items: FundRow[]
  total: number
  is_current: boolean
}
