/**
 * Isolated Merchant Miniapp Workbench API client.
 *
 * Strictly stores merchant JWTs under `xianlinji:merchant-token:v1`, completely
 * separate from consumer tokens (`xianlinji:consumer-token:v1`) so role
 * switching never leaks permissions across audiences.
 */
import { API_BASE } from './api'
import { isLoggedIn as isConsumerLoggedIn, request as consumerRequest } from './consumer'

const MERCHANT_TOKEN_KEY = 'xianlinji:merchant-token:v1'

export interface MerchantPortalStatus {
  linked: boolean
  can_enter: boolean
  merchant_id: string | null
  business_name: string | null
  status: string | null
  qualification_status: string | null
  role: 'owner' | 'host' | 'verifier' | null
}

export interface MerchantStoreBrief {
  id: string
  name: string
  status: string
}

export interface MerchantSessionInfo {
  access_token: string
  token_type?: string
  expires_in: number
  merchant_id?: string
  business_name?: string
  qualification_status?: string
  role?: string
  bound?: boolean
  stores?: MerchantStoreBrief[]
}

export interface MerchantMobileOverview {
  merchant_id: string
  business_name: string
  qualification_status: string
  role: string
  stores: MerchantStoreBrief[]
  kpis: {
    today_paid_orders: number
    today_gmv_yuan: string
    ready_to_ship: number
    pending_pickup: number
    after_sale_requested: number
    low_stock_products: number
    on_sale_products: number
    total_products: number
  }
}

export interface MerchantSpecItem {
  id: string
  product_id: string
  sku: string
  label: string
  unit: string
  price: string
  list_price: string | null
  stock_quantity: number
  sort_order: number
  is_default: boolean
  is_active: boolean
}

export interface MerchantProductItem {
  id: string
  store_id: string
  category_id: string
  sku: string
  name: string
  unit: string
  price: string
  list_price: string | null
  stock_quantity: number
  status: 'draft' | 'on_sale' | 'off_sale'
  review_status: 'unsubmitted' | 'pending' | 'approved' | 'rejected'
  review_note: string | null
  image_url: string | null
  origin: string | null
}

export interface MerchantOrderItemRow {
  id: string
  product_id: string
  name: string
  image_url?: string | null
  quantity: number
  unit: string
  unit_price: string
  line_total: string
}

export interface MerchantOrderRow {
  id: string
  consumer_order_id: string
  store_id: string
  store_name: string
  status: string
  subtotal_amount: string
  delivery_fee: string
  charge_amount: string
  created_at: string
  shipping_carrier: string | null
  shipping_tracking: string | null
  fulfillment_mode?: 'delivery' | 'pickup'
  pickup_point_name?: string | null
  pickup_point_address?: string | null
  pickup_hours?: string | null
  pickup_code?: string | null
  pickup_verified_at?: string | null
  wallet_applied_cents?: number
  payment_method?: 'wechat' | 'wallet' | 'wallet_wechat' | null
  shipment_blocked?: boolean
  delivery_slot?: { id: string; starts_at: string; ends_at: string } | null
  recipient?: { name: string; phone: string; address: string; buyer_note?: string | null } | null
  items: MerchantOrderItemRow[]
}

export interface MerchantPage<T> {
  items: T[]
  total: number
  limit: number
  offset: number
  status_counts?: Record<string, number>
}

export class MerchantApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

export function merchantToken(): string {
  try {
    return String(uni.getStorageSync(MERCHANT_TOKEN_KEY) || '')
  } catch {
    return ''
  }
}

export function hasMerchantSession(): boolean {
  return !!merchantToken()
}

export function saveMerchantToken(accessToken: string) {
  uni.setStorageSync(MERCHANT_TOKEN_KEY, accessToken)
}

export function clearMerchantSession() {
  try {
    uni.removeStorageSync(MERCHANT_TOKEN_KEY)
  } catch {
    // ignore storage errors
  }
}

export function merchantRoleLabel(role?: string | null): string {
  if (role === 'host') return '直播场控'
  if (role === 'verifier') return '自提核销员'
  return '店铺主理人'
}

function extractMessage(status: number, payload: unknown): string {
  const data = payload as { detail?: unknown } | undefined
  const detail = data?.detail
  if (typeof detail === 'string' && detail.trim()) return detail
  if (Array.isArray(detail) && detail.length) {
    const first = detail[0] as { msg?: string } | undefined
    if (first?.msg) return first.msg
  }
  return `商家接口请求失败（HTTP ${status}）`
}

export function merchantRequest<T>(
  method: 'GET' | 'POST' | 'PUT' | 'DELETE',
  path: string,
  body?: unknown,
  authorized = true,
): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  const access = authorized ? merchantToken() : ''
  if (authorized) {
    if (!access) return Promise.reject(new MerchantApiError(401, '请先登录商家工作台'))
    headers.Authorization = 'Bearer ' + access
  }
  return new Promise((resolve, reject) => {
    uni.request({
      url: API_BASE + path,
      method,
      header: headers,
      data: body as Record<string, any> | undefined,
      timeout: 15000,
      success(res) {
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data as T)
        } else {
          if (authorized && res.statusCode === 401 && merchantToken() === access) {
            clearMerchantSession()
          }
          reject(new MerchantApiError(res.statusCode, extractMessage(res.statusCode, res.data)))
        }
      },
      fail(err) {
        reject(new Error(err.errMsg || '网络连接失败'))
      },
    })
  })
}

// --- Consumer -> Merchant portal status & binding ---

export function fetchMerchantPortalStatus(): Promise<MerchantPortalStatus> {
  if (!isConsumerLoggedIn()) {
    return Promise.resolve({
      linked: false,
      can_enter: false,
      merchant_id: null,
      business_name: null,
      status: null,
      qualification_status: null,
      role: null,
    })
  }
  return consumerRequest<MerchantPortalStatus>('GET', '/api/v1/consumer/merchant-portal/status')
}

export async function enterLinkedMerchantPortal(): Promise<MerchantSessionInfo> {
  const res = await consumerRequest<MerchantSessionInfo>('POST', '/api/v1/consumer/merchant-portal/enter')
  saveMerchantToken(res.access_token)
  return res
}

export async function bindAndEnterMerchantPortal(
  email: string,
  password: string,
  bindCurrentWechat = true,
): Promise<MerchantSessionInfo> {
  const res = await consumerRequest<MerchantSessionInfo>('POST', '/api/v1/consumer/merchant-portal/bind', {
    email: email.trim(),
    password,
    bind_current_wechat: bindCurrentWechat,
  })
  saveMerchantToken(res.access_token)
  return res
}

export async function loginMerchantDirect(email: string, password: string): Promise<MerchantSessionInfo> {
  const res = await merchantRequest<MerchantSessionInfo>(
    'POST',
    '/api/v1/merchant/auth/login',
    { email: email.trim(), password },
    false,
  )
  saveMerchantToken(res.access_token)
  return res
}

export async function unbindMerchantPortal(): Promise<void> {
  if (isConsumerLoggedIn()) {
    await consumerRequest<void>('DELETE', '/api/v1/consumer/merchant-portal/bind')
  }
  clearMerchantSession()
}

// --- Merchant Workbench APIs ---

export function fetchMerchantOverview() {
  return merchantRequest<MerchantMobileOverview>('GET', '/api/v1/merchant/mobile/overview')
}

export function fetchMerchantProducts(params: { status?: string; q?: string; limit?: number; offset?: number } = {}) {
  const parts: string[] = []
  if (params.status) parts.push('status=' + encodeURIComponent(params.status))
  if (params.q?.trim()) parts.push('q=' + encodeURIComponent(params.q.trim()))
  parts.push('limit=' + String(params.limit ?? 50))
  parts.push('offset=' + String(params.offset ?? 0))
  return merchantRequest<MerchantPage<MerchantProductItem>>('GET', '/api/v1/merchant/products?' + parts.join('&'))
}

export function fetchMerchantProductSpecs(productId: string) {
  return merchantRequest<MerchantSpecItem[]>('GET', `/api/v1/merchant/products/${encodeURIComponent(productId)}/specs`)
}

export function quickUpdateMerchantProduct(
  productId: string,
  payload: {
    price?: string
    list_price?: string
    stock_quantity?: number
    status?: 'on_sale' | 'off_sale'
    specs?: { spec_id: string; price?: string; stock_quantity?: number; is_active?: boolean }[]
    reason?: string
  },
) {
  return merchantRequest<MerchantProductItem>(
    'POST',
    `/api/v1/merchant/products/${encodeURIComponent(productId)}/quick-update`,
    payload,
  )
}

export function uploadMerchantProductImage(productId: string, filePath: string): Promise<MerchantProductItem> {
  const access = merchantToken()
  if (!access) return Promise.reject(new MerchantApiError(401, '请先登录商家工作台'))
  return new Promise((resolve, reject) => {
    uni.uploadFile({
      url: API_BASE + `/api/v1/merchant/products/${encodeURIComponent(productId)}/image`,
      filePath,
      name: 'file',
      header: { Authorization: 'Bearer ' + access },
      success(res) {
        let parsed: unknown = null
        try {
          parsed = typeof res.data === 'string' ? JSON.parse(res.data) : res.data
        } catch {
          parsed = null
        }
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(parsed as MerchantProductItem)
        } else {
          reject(new MerchantApiError(res.statusCode, extractMessage(res.statusCode, parsed)))
        }
      },
      fail(err) {
        reject(new Error(err.errMsg || '图片上传失败'))
      },
    })
  })
}

export function fetchMerchantOrders(params: { status?: string; q?: string; limit?: number; offset?: number } = {}) {
  const parts: string[] = []
  if (params.status && params.status !== 'all') parts.push('status=' + encodeURIComponent(params.status))
  if (params.q?.trim()) parts.push('q=' + encodeURIComponent(params.q.trim()))
  parts.push('limit=' + String(params.limit ?? 30))
  parts.push('offset=' + String(params.offset ?? 0))
  return merchantRequest<MerchantPage<MerchantOrderRow>>('GET', '/api/v1/merchant/orders?' + parts.join('&'))
}

export function verifyMerchantPickupCode(pickupCode: string) {
  return merchantRequest<{
    kind: string
    order_id: string
    pickup_code: string
    pickup_point_name: string
    recipient_name: string
    total_amount: string
    verified_at: string
    completed_store_count: number
  }>('POST', '/api/v1/merchant/pickup/verify-code', {
    pickup_code: pickupCode.trim().toUpperCase(),
  })
}

export function shipMerchantOrder(orderId: string, carrier: string, trackingNumber?: string) {
  const body: Record<string, string> = { carrier: carrier.trim() }
  if (trackingNumber?.trim()) body.tracking_number = trackingNumber.trim()
  return merchantRequest<MerchantOrderRow>(
    'POST',
    `/api/v1/merchant/orders/${encodeURIComponent(orderId)}/ship`,
    body,
  )
}
