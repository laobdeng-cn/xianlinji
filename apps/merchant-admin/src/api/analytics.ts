import { ApiError } from './merchant'
import { clearPlatformToken, platformSession } from './qualification'

export interface AnalyticsDaily {
  date: string; paid_orders: number; gmv: string; refunds: string; refund_count: number
}
export interface AnalyticsResponse {
  window: {start: string; end: string; timezone: string; generated_at: string; note: string}
  summary: {
    created_orders: number; paid_orders: number; verified_gmv: string
    verified_refunds: string; net_verified_flow: string; refund_success_count: number
  }
  lifecycle: Record<'pending_payment' | 'expired' | 'cancelled' | 'paid', number>
  fulfillment: Record<'awaiting_fulfillment' | 'shipped' | 'completed', number>
  after_sales: Record<'requested' | 'approved_pending_refund' | 'rejected', number>
  refund_cases: Record<'submitting' | 'processing' | 'succeeded' | 'closed' | 'abnormal' | 'verification_required', number>
  daily: AnalyticsDaily[]
  top_stores: {id: string; name: string; paid_orders: number; gmv: string}[]
  top_products: {id: string; name: string; units: number; gmv: string}[]
  catalog: {stores: number; active_stores: number; products: number; on_sale_approved: number}
  inventory: {
    threshold: number; low_stock_total: number; limit: number
    items: {id: string; name: string; sku: string; stock: number; store_name: string}[]
  }
}

export interface AnalyticsQuery {start: string; end: string; low_stock_threshold: number}

function search(query: AnalyticsQuery) {
  return new URLSearchParams({
    start: query.start, end: query.end,
    low_stock_threshold: String(query.low_stock_threshold),
  })
}

async function call(path: string): Promise<Response> {
  const token = platformSession.token
  if (!token) throw new ApiError(401, '请先登录平台审核员账号')
  let response: Response
  try {
    response = await fetch('/api/v1/platform/analytics/' + path, {
      headers: { Authorization: 'Bearer ' + token, Accept: 'application/json' },
      cache: 'no-store',
    })
  } catch { throw new ApiError(0, '无法连接 FastAPI，检查 127.0.0.1:8000 是否运行') }
  if (!response.ok) {
    const body = await response.json().catch(() => ({})) as {detail?: string}
    if (response.status === 401) {
      clearPlatformToken()
      window.dispatchEvent(new Event('platform-auth-expired'))
    }
    throw new ApiError(response.status, typeof body.detail === 'string' ? body.detail : '运营统计请求失败')
  }
  return response
}

export const analyticsApi = {
  overview: async (query: AnalyticsQuery) =>
    await (await call('overview?' + search(query))).json() as AnalyticsResponse,
  exportDaily: async (query: AnalyticsQuery) => {
    const params = new URLSearchParams({start: query.start, end: query.end})
    const response = await call('daily.csv?' + params)
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    try {
      const link = document.createElement('a')
      link.href = url
      link.download = `xianlinji-operations-${query.start}-${query.end}.csv`
      link.click()
    } finally {
      window.setTimeout(() => URL.revokeObjectURL(url), 4000)
    }
  },
}
