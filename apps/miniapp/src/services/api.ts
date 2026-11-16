/**
 * Consumer-only public catalog client.
 * No merchant/admin credentials are used by this mini program.
 *
 * H5: relative /api paths via Vite proxy.
 * WeChat simulator: 127.0.0.1 refers to the Mac running Developer Tools.
 * Real devices: set VITE_API_BASE_URL to an accessible LAN/HTTPS host.
 */
// #ifdef H5
const defaultBase = ''
// #endif
// #ifdef MP-WEIXIN
const defaultBase = 'http://127.0.0.1:8000'
// #endif
// #ifndef H5 || MP-WEIXIN
const defaultBase = 'http://127.0.0.1:8000'
// #endif

export const API_BASE = String(import.meta.env.VITE_API_BASE_URL || defaultBase).replace(/\/+$/, '')

export interface Category {
  id: string
  parent_id: string | null
  name: string
  slug: string
  sort_order: number
}
export interface Store {
  id: string
  merchant_id: string
  name: string
  slug: string
  description: string | null
  logo_url: string | null
  cover_url: string | null
  province: string | null
  city: string | null
  district: string | null
  address_line: string | null
  latitude: string | null
  longitude: string | null
}
export interface Product {
  id: string
  store_id: string
  category_id: string
  name: string
  description: string | null
  unit: string
  price: string
  list_price: string | null
  stock_quantity: number
  origin_place: string | null
  image_url: string | null
}
export interface Page<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

function query(params: Record<string, string | number | undefined | null>) {
  return Object.entries(params)
    .filter(([, value]) => value !== undefined && value !== null && value !== '')
    .map(([key, value]) => `${encodeURIComponent(key)}=${encodeURIComponent(String(value))}`)
    .join('&')
}

function request<T>(path: string): Promise<T> {
  return new Promise((resolve, reject) => {
    uni.request({
      url: `${API_BASE}${path}`,
      method: 'GET',
      timeout: 12000,
      success(response) {
        if (response.statusCode >= 200 && response.statusCode < 300) {
          resolve(response.data as T)
        } else {
          reject(new Error(`请求失败（HTTP ${response.statusCode}）`))
        }
      },
      fail(error) {
        reject(new Error(error.errMsg || '网络连接失败，请检查 API 地址'))
      }
    })
  })
}

export function imageUrl(path: string | null | undefined) {
  if (!path) return ''
  if (/^https?:\/\//.test(path)) return path
  return `${API_BASE}${path.startsWith('/') ? '' : '/'}${path}`
}
export function fetchCategories() {
  return request<Category[]>('/api/v1/categories')
}
export function fetchStores(params: { city?: string; district?: string; q?: string; limit?: number; offset?: number } = {}) {
  const qs = query(params)
  return request<Page<Store>>(`/api/v1/stores${qs ? '?' + qs : ''}`)
}
export function fetchStore(id: string) {
  return request<Store>(`/api/v1/stores/${encodeURIComponent(id)}`)
}
export function fetchProducts(params: { store_id?: string; category_id?: string; q?: string; limit?: number; offset?: number } = {}) {
  const qs = query(params)
  return request<Page<Product>>(`/api/v1/products${qs ? '?' + qs : ''}`)
}
export function fetchProduct(id: string) {
  return request<Product>(`/api/v1/products/${encodeURIComponent(id)}`)
}
export function yuan(value: string | number) {
  const amount = Number(value)
  return Number.isFinite(amount) ? amount.toFixed(2) : '0.00'
}
export function produceEmoji(name: string) {
  if (/草莓|莓/.test(name)) return '🍓'
  if (/橘|橙|柑/.test(name)) return '🍊'
  if (/白菜|青菜|蔬菜|生菜/.test(name)) return '🥬'
  if (/苹果/.test(name)) return '🍎'
  if (/玉米/.test(name)) return '🌽'
  if (/蛋/.test(name)) return '🥚'
  return '🌱'
}
