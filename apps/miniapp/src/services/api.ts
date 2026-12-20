/**
 * Consumer-only public catalog client.
 * No merchant/admin credentials are used by this mini program.
 *
 * H5: relative /api paths via Vite proxy.
 * WeChat simulator: 127.0.0.1 refers to the Mac running Developer Tools.
 * Real devices: set VITE_API_BASE_URL to an accessible LAN/HTTPS host.
 */
let defaultBase = 'http://127.0.0.1:8000'
// #ifdef H5
defaultBase = ''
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
  concierge_name?: string | null
  concierge_wechat?: string | null
  concierge_phone?: string | null
}
export interface ProductSpec {
  id: string
  label: string
  sku: string
  unit: string
  price: string
  list_price: string | null
  stock_quantity: number
  sort_order: number
  is_default: boolean
  is_active: boolean
}
export interface StoreShippingPolicy {
  store_id: string
  local_enabled: boolean
  local_province: string | null
  local_city: string | null
  local_districts: string[]
  local_fee: string
  local_free_threshold: string | null
  express_enabled: boolean
  express_fee: string
  express_free_threshold: string | null
}
export interface HomeBannerItem {
  id: string
  kicker: string
  title: string
  headline: string
  caption: string
  image_url: string | null
  link_type: 'category' | 'product' | 'live' | 'membership' | 'none'
  link_target: string
  sort_order: number
}
export interface HomeConfig {
  banners: HomeBannerItem[]
  hot_searches: string[]
  club_banner_copy: string
  private_gate_enabled: boolean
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
  image_urls?: string[]
  specs?: ProductSpec[]
  is_presale?: boolean
  solar_term?: string | null
  presale_ship_date?: string | null
  presale_limit?: number | null
  presale_sold_count?: number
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

export class CatalogApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

export function requestCatalog<T>(path: string): Promise<T> {
  return new Promise((resolve, reject) => {
    uni.request({
      url: `${API_BASE}${path}`,
      method: 'GET',
      timeout: 12000,
      success(response) {
        if (response.statusCode >= 200 && response.statusCode < 300) {
          resolve(response.data as T)
        } else {
          reject(new CatalogApiError(response.statusCode, `请求失败（HTTP ${response.statusCode}）`))
        }
      },
      fail() {
        reject(new CatalogApiError(0, '网络连接失败，请检查网络后重试'))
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
  return requestCatalog<Category[]>('/api/v1/categories')
}
export function fetchStores(params: { city?: string; district?: string; q?: string; limit?: number; offset?: number;
  region_province?: string; region_city?: string; region_district?: string } = {}) {
  const qs = query(params)
  return requestCatalog<Page<Store>>(`/api/v1/stores${qs ? '?' + qs : ''}`)
}
export function fetchStore(id: string) {
  return requestCatalog<Store>(`/api/v1/stores/${encodeURIComponent(id)}`)
}
export function fetchStoreShippingPolicy(id: string) {
  return requestCatalog<StoreShippingPolicy>(`/api/v1/stores/${encodeURIComponent(id)}/shipping-policy`)
}
export interface StorefrontFeatures {
  private_membership_gate_enabled: boolean
  wallet_topup_enabled: boolean
  social_gift_enabled: boolean
  subscription_box_enabled: boolean
}
export function fetchHomeConfig() {
  return requestCatalog<HomeConfig & { features?: StorefrontFeatures }>('/api/v1/storefront/home-config')
}
export function fetchStorefrontFeatures() {
  return requestCatalog<StorefrontFeatures>('/api/v1/storefront/features')
}
export type ProductSort = 'price_asc' | 'price_desc'

export interface ProductFilters {
  store_id?: string
  category_id?: string
  q?: string
  origin?: string
  sort?: ProductSort
  in_stock?: boolean
  discounted?: boolean
  limit?: number
  offset?: number
  region_province?: string
  region_city?: string
  region_district?: string
}
export function fetchProducts(params: ProductFilters = {}) {
  const { in_stock, discounted, ...fields } = params
  const qs = query({ ...fields, in_stock: in_stock ? 'true' : undefined, discounted: discounted ? 'true' : undefined })
  return requestCatalog<Page<Product>>(`/api/v1/products${qs ? '?' + qs : ''}`)
}
export function fetchProduct(id: string) {
  return requestCatalog<Product>(`/api/v1/products/${encodeURIComponent(id)}`)
}
export function yuan(value: string | number) {
  const amount = Number(value)
  return Number.isFinite(amount) ? amount.toFixed(2) : '0.00'
}
export function produceEmoji(name: string) {
  if (/草莓|莓/.test(name)) return '🍓'
  if (/橘|橙|柑/.test(name)) return '🍊'
  if (/番茄|西红柿/.test(name)) return '🍅'
  if (/白菜|青菜|蔬菜|生菜|油菜/.test(name)) return '🥬'
  if (/苹果/.test(name)) return '🍎'
  if (/梨/.test(name)) return '🍐'
  if (/玉米/.test(name)) return '🌽'
  if (/蛋/.test(name)) return '🥚'
  if (/小米|大米|杂粮/.test(name)) return '🌾'
  return '🌱'
}
