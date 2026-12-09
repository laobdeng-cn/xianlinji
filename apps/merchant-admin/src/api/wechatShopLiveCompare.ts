import type { LiveStatus } from './live'
import type { ShopReportSummary } from './wechatShopLiveReport'

export interface LiveCompareRow {
  session_id: string
  title: string
  store_id: string
  store_name: string
  started_at: string | null
  status: LiveStatus
  refund_rate: number | null
  receipt_cents: number | null
  refund_out_cents: number | null
  promoter_net_cents: number | null
  platform_net_cents: number | null
  supplier_net_cents: number | null
  summary: ShopReportSummary
}

export interface LiveComparePage { items: LiveCompareRow[]; total: number }
export interface LiveCompareScope { storeId: string; startDay: string; endDay: string }

export function liveCompareParams(scope: LiveCompareScope) {
  const params = new URLSearchParams()
  if (scope.storeId) params.set('store_id', scope.storeId)
  if (scope.startDay) params.set('start_day', scope.startDay)
  if (scope.endDay) params.set('end_day', scope.endDay)
  return params
}

export async function exportLiveComparison(role: 'merchant' | 'platform', token: string, params: URLSearchParams) {
  return downloadLiveWorkbook(role, token, 'shop-comparison', params, '微信小店直播场次对比.xlsx')
}

export async function downloadLiveWorkbook(role: 'merchant' | 'platform', token: string,
  report: 'shop-comparison' | 'shop-products', params: URLSearchParams, fallback: string) {
  const response = await fetch(`/api/v1/${role}/live/${report}/export?${params}`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  if (!response.ok) {
    const parsed = await response.json().catch(() => null) as { detail?: unknown } | null
    throw new Error(typeof parsed?.detail === 'string' ? parsed.detail : '暂时无法导出直播报表')
  }
  const disposition = response.headers.get('Content-Disposition') ?? ''
  const encoded = disposition.match(/filename\*=utf-8''([^;]+)/i)?.[1]
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  try {
    link.download = encoded ? decodeURIComponent(encoded) : fallback
    link.href = url
    document.body.appendChild(link)
    link.click()
  } finally {
    link.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 60000)
  }
}
