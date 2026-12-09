export const shippingReportLabels = {
  queued: '等待同步',
  processing: '正在同步',
  retry_wait: '等待核查',
  synced: '微信已接收',
  needs_review: '需平台处理',
} as const

export type ShippingReportStatus = keyof typeof shippingReportLabels
export type MerchantShippingStatus = ShippingReportStatus | 'waiting' | 'disabled'

export const merchantShippingLabels: Record<MerchantShippingStatus, string> = {
  ...shippingReportLabels,
  waiting: '等待整笔订单发货',
  disabled: '同步未启用',
}

export interface ShippingProvider { code: string; name: string }

export interface ShippingReport {
  order_id: string
  status: ShippingReportStatus
  attempts: number
  last_code: string | null
  submitted_at: string | null
  synced_at: string | null
  updated_at: string
}

export interface ShippingReportPage {
  enabled: boolean
  items: ShippingReport[]
  total: number
  status_counts: Record<ShippingReportStatus, number>
}
