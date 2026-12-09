export const withdrawalLabels = {
  requested: '待审核', approved: '待打款', processing: '打款处理中',
  payout_pending: '出款结果待确认',
  paid: '已登记打款', rejected: '已驳回', cancelled: '已撤销',
} as const

export type WithdrawalStatus = keyof typeof withdrawalLabels
export type ManualAction = 'approve' | 'reject' | 'begin' | 'return_approved' | 'record_paid'
export const payoutActions = {
  payout_start: '发起模拟出款', payout_timeout: '模拟结果超时',
  payout_paid: '确认模拟出款成功', payout_failed: '确认模拟出款失败',
} as const
export type SandboxAction = keyof typeof payoutActions
export type PayoutAction = ManualAction | SandboxAction
export function isSandboxAction(action: PayoutAction): action is SandboxAction {
  return Object.prototype.hasOwnProperty.call(payoutActions, action)
}

export const actionLabels: Record<PayoutAction | 'apply' | 'cancel', string> = {
  apply: '提交申请', cancel: '推广员撤销', approve: '审核通过', reject: '审核驳回',
  begin: '进入打款处理', return_approved: '退回待打款', record_paid: '登记外部打款凭证',
  ...payoutActions,
}

interface Withdrawal {
  id: string; amount: string; status: WithdrawalStatus; revision: number
  created_at: string; paid_at: string | null; payout_reference: string | null
  payout_mode?: 'sandbox' | 'wechat_transfer' | null
}

export function withdrawalLabel(row: Withdrawal) {
  return row.status === 'paid' && row.payout_mode === 'sandbox' ? '模拟出款成功' : withdrawalLabels[row.status]
}

export const attemptLabels = { processing: '处理中', unknown: '结果待确认', succeeded: '成功', failed: '已确认失败' } as const
export interface PayoutAttempt {
  id: string; amount: string; mode: 'sandbox' | 'wechat_transfer'; status: keyof typeof attemptLabels
  created_at: string; resolved_at: string | null
  channel: string | null; channel_reference: string | null
}
export const evidenceOutcomeLabels: Record<string, string> = {
  applied: '已应用', pending: '结果待确认', already_applied: '已处理', terminal_unchanged: '终态保持',
  review_required: '等待主动查单核实', account_mismatch: '渠道账户不符', amount_mismatch: '金额或币种不符',
  recipient_mismatch: '收款人不符', reference_mismatch: '渠道凭证不符', reference_in_use: '渠道凭证已使用',
  timestamp_mismatch: '回执时间不符', terminal_conflict: '渠道终态冲突', matched: '一致', duplicate: '账单记录重复',
  appid_mismatch: '小程序 AppID 不一致',
  missing_platform: '渠道有单，平台缺单', missing_channel: '平台有单，渠道缺单', not_settled: '平台尚未结算',
  date_mismatch: '结算日期不符',
}
export interface PayoutEvidence {
  id: string; attempt_id: string; source: 'query' | 'callback'; result: 'pending' | 'succeeded' | 'failed'
  amount: string; channel_reference: string | null; channel_state?: string | null; outcome: string; occurred_at: string; recorded_at: string
}
export interface WithdrawalRow extends Withdrawal { promoter_id: string; nickname: string }
export interface WithdrawalQueue {
  items: WithdrawalRow[]; total: number; manual_payout_enabled: boolean; sandbox_payout_enabled: boolean
  sandbox_channel_ready: boolean; sandbox_channel_query_enabled: boolean; wechat_payout_verify_enabled: boolean
}

export interface WithdrawalDetail extends Withdrawal {
  balance: {
    pending_amount: string; held_amount: string; available_amount: string
    reserved_amount: string; paid_amount: string; shortfall_amount: string
  }
  payout_attempts: PayoutAttempt[]
  payout_evidence: PayoutEvidence[]
  events: { id: string; action: keyof typeof actionLabels; note: string | null; created_at: string; actor_user_id: string | null;
    payout_attempt_id: string | null }[]
}

export interface WithdrawalDecision {
  action: ManualAction; note: string; expected_revision: number; payout_reference?: string
}
export interface SandboxPayoutDecision {
  action: SandboxAction; request_id: string; expected_revision: number; note: string; attempt_id?: string
}
export interface PayoutStatementRow {
  attempt_id: string; account: string; recipient_ref: string; amount_cents: number; currency: string; reference?: string
}
export interface PayoutReconciliation {
  day: string; matched: number; attention: number
  items: { attempt_id: string; channel_reference: string | null; platform_amount: string | null; channel_amount: string | null;
    outcome: string }[]
}
