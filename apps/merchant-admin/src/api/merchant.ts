import { reactive } from 'vue'
import type { Page, Product, Store } from './catalog'

export type ProductStatus = 'draft' | 'on_sale' | 'off_sale'
export interface MerchantProduct extends Product { sku: string; status: ProductStatus }
export interface MerchantStore extends Store { status: 'draft' | 'active' | 'inactive' }
export type QualificationStatus = 'unverified' | 'pending' | 'approved' | 'rejected'
export interface MerchantProfile { user_id: string; email: string; merchant_id: string; business_name: string; qualification_status: QualificationStatus; stores: MerchantStore[] }
export interface ProductCreate {
  store_id: string; category_id: string; sku: string; name: string
  description: string | null; unit: string; price: string; list_price: string | null
  stock_quantity: number; origin_place: string | null; image_url: string | null; status: ProductStatus
}
export type ProductUpdate = Partial<Omit<ProductCreate, 'store_id' | 'stock_quantity'>>
export interface Movement {
  id: string; product_id: string; request_id: string; delta: number
  quantity_before: number; quantity_after: number; reason: string; created_at: string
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
  products: () => request<Page<MerchantProduct>>('/products?limit=100'),
  createProduct: (data: ProductCreate) => request<MerchantProduct>('/products', { method: 'POST', body: JSON.stringify(data) }),
  updateProduct: (id: string, data: ProductUpdate) => request<MerchantProduct>(`/products/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteProduct: (id: string) => request<void>(`/products/${id}`, { method: 'DELETE' }),
  adjustStock: (id: string, data: { request_id: string; delta: number; reason: string }) => request<Movement>(`/products/${id}/inventory`, { method: 'POST', body: JSON.stringify(data) }),
  movements: (id: string) => request<Page<Movement>>(`/products/${id}/inventory?limit=30`),
}
