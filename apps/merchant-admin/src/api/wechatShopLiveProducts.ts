export type LiveProductLevel = 'product' | 'sku'
export type LiveProductDetail = 'sessions' | 'orders' | 'refunds' | 'unassigned'

interface LiveProductIdentity {
  store_id: string
  store_name: string
  shop_appid: string
  product_id: string | null
  sku_id: string | null
  title: string | null
  sku_label: string | null
  session_id?: string
  session_title?: string
  started_at?: string | null
}

export interface LiveProductRow extends LiveProductIdentity {
  product_id: string
  paid_quantity: number
  paid_orders: number
  refunds: number
  refund_quantity: number | null
  refund_cents: number | null
  unknown_refund_quantity: number
  unknown_refund_cents: number
  session_count: number
}

export interface LiveProductEvidence extends LiveProductIdentity {
  session_id: string
  order_id: string
  order_snapshot_id: string
  refund_id?: string
  refund_snapshot_id?: string
  paid_at?: string | null
  wechat_updated_at?: string
  quantity: number | null
  amount_cents?: number | null
  attribution?: 'sku' | 'product' | 'unassigned'
}

export interface LiveProductQuality {
  unassigned_refunds: number
  unassigned_unknown_cents: number
  unassigned_refund_cents: number | null
  product_only_refunds: number
}

export interface LiveProductPage {
  items: (LiveProductRow | LiveProductEvidence)[]
  total: number
  quality: LiveProductQuality | null
}

export function isLiveProductRow(row: LiveProductRow | LiveProductEvidence): row is LiveProductRow {
  return 'paid_orders' in row
}

export function isLiveProductEvidence(row: LiveProductRow | LiveProductEvidence): row is LiveProductEvidence {
  return 'order_snapshot_id' in row
}
