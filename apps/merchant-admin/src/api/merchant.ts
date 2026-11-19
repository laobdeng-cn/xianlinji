import { reactive } from 'vue'
import type { Page, Product, Store } from './catalog'

export type ProductStatus = 'draft' | 'on_sale' | 'off_sale'
export type ProductReviewStatus = 'unsubmitted' | 'pending' | 'approved' | 'rejected'
export interface MerchantProduct extends Product {
  sku: string; status: ProductStatus; review_status: ProductReviewStatus; review_note: string | null
  review_submitted_at: string | null; reviewed_at: string | null; has_image: boolean
}
export interface MerchantStore extends Store { status: 'draft' | 'active' | 'inactive' }
export type QualificationStatus = 'unverified' | 'pending' | 'approved' | 'rejected'
export interface MerchantProfile { user_id: string; email: string; merchant_id: string; business_name: string; qualification_status: QualificationStatus; stores: MerchantStore[] }
export interface ProductCreate {
  store_id: string; category_id: string; sku: string; name: string
  description: string | null; unit: string; price: string; list_price: string | null
  stock_quantity: number; origin_place: string | null
}
export type ProductUpdate = Partial<Omit<ProductCreate, 'store_id' | 'stock_quantity'>>
export interface ProductReviewEvent { id: string; product_id: string; actor_user_id: string; action: string; note: string | null; created_at: string }
export interface Movement {
  id: string; product_id: string; request_id: string; delta: number
  quantity_before: number; quantity_after: number; reason: string; created_at: string
}

export interface LogisticsMilestone { id: string; event_type: string; description: string; source: string; created_at: string }
export interface AfterSaleHistory { id: string; action: string; note: string | null; created_at: string }
export interface RefundEventView {
  id: string; source: string; action: string; created_at: string
}
export interface RefundView {
  id: string; out_refund_no: string; amount: string
  status: 'submitting'|'processing'|'succeeded'|'closed'|'abnormal'|'verification_required'
  exception_code: string | null
  requested_at: string | null; verified_at: string | null
  events: RefundEventView[]; funds_settled: boolean
}
export interface AfterSaleRequest {
  id: string; merchant_order_id: string; status: 'requested'|'approved_pending_refund'|'rejected'
  reason: string; requested_amount: string; created_at: string
  review_note: string | null; reviewed_at: string | null
  events: AfterSaleHistory[]; refund: RefundView | null; funds_settled: boolean; notice: string
}
export interface MerchantOrderLine {
  product_id: string; name: string; quantity: number; unit: string
  unit_price: string; line_total: string
}
export interface MerchantOrder {
  id: string; consumer_order_id: string; store_id: string; store_name: string
  status: string; subtotal_amount: string; created_at: string
  shipping_carrier: string | null; shipping_tracking: string | null
  shipped_at: string | null; completed_at: string | null
  recipient: { name: string; phone: string; address: string; buyer_note: string | null } | null
  logistics: LogisticsMilestone[]; after_sale: AfterSaleRequest | null
  items: MerchantOrderLine[]
}
export const orderStatuses = {
  pending_payment: '待支付', awaiting_fulfillment: '待发货', shipped: '配送中',
  completed: '已完成', cancelled: '已取消', expired: '已超时',
} as const
export type OrderFilter = keyof typeof orderStatuses | 'ready_to_ship' | 'after_sale_requested'
export interface OrderPage extends Page<MerchantOrder> {
  status_counts: Record<OrderFilter | 'all', number>
}

const KEY = 'xianlinji.merchant.access'
export const merchantSession = reactive({
  token: sessionStorage.getItem(KEY) || '',
  profile: null as MerchantProfile | null,
})

export function setAccessToken(token: string) {
  sessionStorage.setItem(KEY, token)
  merchantSession.token = token
}

export function clearAccessToken() {
  sessionStorage.removeItem(KEY)
  merchantSession.token = ''
  merchantSession.profile = null
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  headers.set('Accept', 'application/json')
  if (options.body) headers.set('Content-Type', 'application/json')
  if (merchantSession.token) headers.set('Authorization', `Bearer ${merchantSession.token}`)
  let response: Response
  try {
    response = await fetch(`/api/v1/merchant${path}`, { ...options, headers })
  } catch {
    throw new ApiError(0, '无法连接后端，请检查 FastAPI 是否运行在 127.0.0.1:8000。')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({})) as { detail?: string | { msg?: string }[] }
    const detail = typeof body.detail === 'string'
      ? body.detail
      : Array.isArray(body.detail)
        ? body.detail.map((item) => item.msg || '字段校验失败').join('；')
        : `请求失败（HTTP ${response.status}）`
    if (response.status === 401 && merchantSession.token) {
      clearAccessToken()
      window.dispatchEvent(new Event('merchant-auth-expired'))
    }
    throw new ApiError(response.status, detail)
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export const merchantApi = {
  login: (email: string, password: string) => request<{ access_token: string; token_type: string; expires_in: number }>('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
  me: () => request<MerchantProfile>('/me'),
  products: (limit = 100) => request<Page<MerchantProduct>>(`/products?limit=${limit}`),
  createProduct: (data: ProductCreate) => request<MerchantProduct>('/products', { method: 'POST', body: JSON.stringify(data) }),
  updateProduct: (id: string, data: ProductUpdate) => request<MerchantProduct>(`/products/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteProduct: (id: string) => request<void>(`/products/${id}`, { method: 'DELETE' }),
  submitReview: (id: string) => request<MerchantProduct>(`/products/${id}/submit-review`, { method: 'POST' }),
  publish: (id: string) => request<MerchantProduct>(`/products/${id}/publish`, { method: 'POST' }),
  unpublish: (id: string) => request<MerchantProduct>(`/products/${id}/unpublish`, { method: 'POST' }),
  reviewEvents: (id: string) => request<ProductReviewEvent[]>(`/products/${id}/review-events`),
  uploadImage: async (id: string, file: File) => {
    const body = new FormData(); body.set('file', file)
    const response = await fetch(`/api/v1/merchant/products/${id}/image`, {
      method: 'POST', headers: { Authorization: `Bearer ${merchantSession.token}` }, body,
    })
    if (!response.ok) { const data = await response.json().catch(() => ({})) as { detail?: string }; throw new ApiError(response.status, data.detail || `上传失败（HTTP ${response.status}）`) }
    return await response.json() as MerchantProduct
  },
  imageBlob: async (id: string) => {
    const response = await fetch(`/api/v1/merchant/products/${id}/image`, { headers: { Authorization: `Bearer ${merchantSession.token}` } })
    if (!response.ok) throw new ApiError(response.status, `图片读取失败（HTTP ${response.status}）`)
    return await response.blob()
  },
  adjustStock: (id: string, data: { request_id: string; delta: number; reason: string }) => request<Movement>(`/products/${id}/inventory`, { method: 'POST', body: JSON.stringify(data) }),
  movements: (id: string) => request<Page<Movement>>(`/products/${id}/inventory?limit=30`),
  orders: (params: { limit?: number; offset?: number; status?: OrderFilter; q?: string } = {}) => {
    const query = new URLSearchParams({ limit: String(params.limit ?? 100), offset: String(params.offset ?? 0) })
    if (params.status) query.set('status', params.status)
    if (params.q) query.set('q', params.q)
    return request<OrderPage>('/orders?' + query)
  },
  orderDetail: (id:string) => request<MerchantOrder>(`/orders/${id}`),
  addLogisticsEvent: (id:string, event_type:string, description:string) =>
    request<{items:LogisticsMilestone[]}>(`/orders/${id}/logistics`, {
      method:'POST', body:JSON.stringify({event_type,description}),
    }),
  afterSales: () => request<Page<AfterSaleRequest>>('/after-sales?limit=100'),
  reviewAfterSale: (id:string, decision:'approved'|'rejected', note:string) =>
    request<AfterSaleRequest>(`/after-sales/${id}/review`, {
      method:'POST', body:JSON.stringify({decision,note}),
    }),
  shipOrder: (id: string, carrier: string, tracking_number: string) => request<MerchantOrder>(`/orders/${id}/ship`, {
    method: "POST", body: JSON.stringify({carrier, tracking_number}),
  }),
}
