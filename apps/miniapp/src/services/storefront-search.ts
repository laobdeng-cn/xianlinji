import { requestCatalog, type Product, type ProductFilters, type Store } from './api'
import type { LiveSession } from './live'
import { regionParams, type BrowseRegion } from './browse-region'

export const searchPage = '/pages/search/index'
export const suggestedSearches = ['草莓', '时令蔬菜', '玉米', '农场', '脆梨', '土鸡蛋']
const historyKey = 'xianlinji:storefront-search-history:v1'

export function normalizeQuery(value: string) { return value.trim().replace(/\s+/g, ' ').slice(0, 80) }
export function searchUrl(value = '') {
  const q = normalizeQuery(value)
  return searchPage + (q ? '?q=' + encodeURIComponent(q) : '')
}
export function readSearchHistory(): string[] {
  try {
    const data: unknown = uni.getStorageSync(historyKey)
    if (Array.isArray(data)) return data.filter((item): item is string => typeof item === 'string').slice(0, 12)
  } catch { /* A storage failure must not block searching. */ }
  return []
}
export function rememberSearch(query: string) {
  if (!query) return
  const next = [query, ...readSearchHistory().filter(item => item.toLowerCase() !== query.toLowerCase())].slice(0, 12)
  try { uni.setStorageSync(historyKey, next) } catch { /* Search remains available. */ }
}
export function clearSearchHistory() { uni.removeStorageSync(historyKey) }

export interface ProductSearchFilter {
  category: string; sort: '' | NonNullable<ProductFilters['sort']>
  min: string; max: string; stock: boolean; discounted: boolean
}
export function initialProductFilter(): ProductSearchFilter {
  return { category: '', sort: '', min: '', max: '', stock: false, discounted: false }
}
export function parseSearchPrices(minimum: string, maximum: string) {
  function parse(draft: string) {
    const clean = draft.trim()
    if (!clean) return null
    if (!/^\d{1,8}(\.\d{1,2})?$/.test(clean)) throw new Error('请输入有效价格，最多保留两位小数')
    return Number(clean)
  }
  const min = parse(minimum)
  const max = parse(maximum)
  if (min !== null && max !== null && min > max) throw new Error('最低价不能高于最高价')
  return { min, max }
}
export type LiveSearchFilter = 'all' | 'live' | 'scheduled'
export interface SearchBatch<T> { items: T[]; next: number | null }

function searchCatalog<T>(kind: 'product'|'store'|'live', q: string, offset: number, region: BrowseRegion | null,
  filters: Record<string, string | boolean | number | null | undefined>) {
  const query = Object.entries({ kind, q, offset, ...regionParams(region), ...filters }).filter(([,value]) => value !== '' && value != null)
    .map(([key,value]) => key + '=' + encodeURIComponent(String(value))).join('&')
  return requestCatalog<SearchBatch<T>>('/api/v1/catalog/search?' + query)
}

export function searchProducts(q: string, filter: ProductSearchFilter, offset: number, region: BrowseRegion | null) {
  const { min, max } = parseSearchPrices(filter.min, filter.max)
  return searchCatalog<Product>('product',q,offset,region,{ category_id:filter.category, sort:filter.sort,
    in_stock:filter.stock, discounted:filter.discounted, min_price:min, max_price:max })
}

export function searchStores(q: string, region: BrowseRegion | null, offset: number, localOrigin: boolean) {
  return searchCatalog<Store>('store',q,offset,region,{ local_origin:localOrigin })
}

export function searchLive(q: string, filter: LiveSearchFilter, offset: number, region: BrowseRegion | null) {
  return searchCatalog<LiveSession>('live',q,offset,region,{ live_status:filter === 'all' ? undefined : filter })
}
