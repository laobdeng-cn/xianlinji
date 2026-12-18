export interface Category { id: string; parent_id: string | null; name: string; slug: string; sort_order: number }

export interface Store {
  id: string; merchant_id: string; name: string; slug: string; description: string | null
  logo_url: string | null; cover_url: string | null; province: string | null; city: string | null
  district: string | null; address_line: string | null; latitude: string | null; longitude: string | null
  concierge_name?: string | null; concierge_wechat?: string | null; concierge_phone?: string | null
}

export interface ProductSpec {
  id: string; label: string; sku: string; unit: string; price: string; list_price: string | null
  stock_quantity: number; sort_order: number; is_default: boolean; is_active: boolean
}

export interface Product {
  id: string; store_id: string; category_id: string; name: string; description: string | null
  unit: string; price: string; list_price: string | null; stock_quantity: number
  origin_place: string | null; image_url: string | null
  specs?: ProductSpec[]
  is_presale?: boolean
  solar_term?: string | null
  presale_ship_date?: string | null
  presale_limit?: number | null
  presale_sold_count?: number
}

export interface Page<T> { items: T[]; total: number; limit: number; offset: number }

async function request<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(path, { signal, headers: { Accept: 'application/json' } })
  if (!response.ok) throw new Error(`请求失败（HTTP ${response.status}），请检查后端服务。`)
  return (await response.json()) as T
}

export const catalogApi = {
  categories: (signal?: AbortSignal) => request<Category[]>('/api/v1/categories', signal),
  stores: (signal?: AbortSignal) => request<Page<Store>>('/api/v1/stores?limit=100', signal),
  products: (signal?: AbortSignal) => request<Page<Product>>('/api/v1/products?limit=100', signal),
}

export function money(value: string | number): string {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? `¥${parsed.toFixed(2)}` : '—'
}

export function productEmoji(name: string): string {
  if (/草莓/.test(name)) return '🍓'
  if (/柑|橘|橙/.test(name)) return '🍊'
  if (/白菜|青菜|蔬菜|生菜/.test(name)) return '🥬'
  if (/苹果/.test(name)) return '🍎'
  if (/番茄|西红柿/.test(name)) return '🍅'
  if (/玉米/.test(name)) return '🌽'
  return '🥕'
}

export function productTone(name: string): string {
  if (/草莓|苹果/.test(name)) return 'berry'
  if (/柑|橘|橙/.test(name)) return 'citrus'
  return 'leaf'
}
