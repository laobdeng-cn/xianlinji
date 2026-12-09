export type AffiliateStatus = 'pending' | 'approved' | 'rejected' | 'disabled'

export const affiliateStatusLabels: Record<AffiliateStatus, string> = {
  pending: '待审核', approved: '已通过', rejected: '未通过', disabled: '已停用',
}

export interface AffiliateProfile {
  user_id: string
  nickname: string
  status: AffiliateStatus
  applied_at: string
  reviewed_at: string | null
  review_note: string | null
}

export interface AffiliateProduct {
  product_id: string
  name: string
  store_name: string
  price: string | number
  status: 'draft' | 'on_sale' | 'off_sale'
  review_status: string
  rate_bps: number
}

export interface LedgerEntry {
  id: string
  kind: 'earned' | 'reversed'
  amount: string
  created_at: string
  product_name: string
  store_name: string
  merchant_order_id: string
  rate_bps: number
}

export interface AffiliatePage<T> { items: T[]; total: number }
export interface AffiliateLedger extends AffiliatePage<LedgerEntry> { pending_amount: string }

export const affiliatePageSize = 20
export function pageQuery(page: number) {
  return 'limit=' + affiliatePageSize + '&offset=' + (page - 1) * affiliatePageSize
}
