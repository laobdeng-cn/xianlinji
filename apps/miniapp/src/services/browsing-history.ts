import type { Product } from './api'
import { accountPreview, favoriteExamples } from './account-preview'
import { storefrontPhotos } from './storefront-media'
import { isLoggedIn } from './consumer'
import { saveLibraryItem } from './consumer-library'

const key = 'xianlinji:consumer-browsing-history:v1'
const maxRecords = 48

export interface BrowsingRecord {
  id: string
  storeId: string
  storeName: string
  name: string
  image: string
  price: string
  listPrice?: string | null
  tags: string[]
  status: 'available' | 'sold-out' | 'unlisted'
  visitedAt: number
  sample?: boolean
}

function sampleHistory(): BrowsingRecord[] {
  const items = favoriteExamples.filter(item => item.kind === 'product')
  const root = '/static/storefront/'
  const examples = [
    { product: 'strawberry', store: '青禾农场', tags: ['当季鲜果', '产地直发'], day: 0 },
    { product: 'orange', store: '柑坳果园', tags: ['维C丰富', '树上自然成熟'], day: 0 },
    { product: 'eggs', store: '狮市土鸡养殖场', tags: ['林下散养', '农家鲜蛋'], day: 0, status: 'unlisted' },
    { product: 'bacon', store: '富顺山味馆', tags: ['传统工艺', '风味地道'], day: 0, status: 'sold-out' },
    { product: 'bokchoy', store: '青禾农场', tags: ['当日采摘'], day: 1 },
    { product: 'rice', store: '釜江大米直供', tags: ['当季新米'], day: 1 },
    { product: 'chicken', store: '狮市土鸡养殖场', tags: ['山林散养'], day: 1 },
    { product: 'tomato', store: '青禾农场', tags: ['农场直发'], day: 2 },
    { product: 'carrot', store: '富顺农家', tags: ['自然成熟'], day: 2 },
    { product: 'corn', store: '柑坳果园', tags: ['当日采摘'], day: 2 },
  ] as const
  const extra: Record<string, { title: string; image: string; price: string; oldPrice?: string }> = {
    eggs: { title: '农家土鸡蛋（散养新鲜）', image: root + 'catalog-egg.png', price: '28.80', oldPrice: '32.80' },
    tomato: { title: '农场自然熟番茄', image: root + 'sample-tomato.jpg', price: '12.80' },
    carrot: { title: '农家胡萝卜', image: root + 'sample-carrot.jpg', price: '8.90' },
    corn: { title: '当季鲜甜玉米', image: root + 'sample-corn.jpg', price: '9.90' },
  }
  return examples.map((example, index) => {
    const item = items.find(item => item.id === example.product) || extra[example.product]
    const day = new Date()
    day.setDate(day.getDate() - example.day)
    day.setHours(12, 0, 0, -index)
    return {
      id: 'example-' + example.product, storeId: '', storeName: example.store, name: item.title, image: item.image,
      price: item.price || '', listPrice: item.oldPrice, tags: [...example.tags],
      status: 'status' in example ? example.status : 'available', visitedAt: day.getTime(), sample: true,
    }
  })
}

export function readBrowsingHistory(): BrowsingRecord[] {
  try {
    const stored: unknown = uni.getStorageSync(key)
    if (Array.isArray(stored)) return stored.filter((item): item is BrowsingRecord =>
      !!item && typeof item.id === 'string' && typeof item.visitedAt === 'number' && Array.isArray(item.tags))
  } catch {
    return []
  }
  return accountPreview ? sampleHistory() : []
}

export function saveBrowsingHistory(records: BrowsingRecord[]) {
  uni.setStorageSync(key, records)
}

export function currentProductFields(product: Product): Pick<BrowsingRecord, 'name' | 'image' | 'price' | 'listPrice' | 'tags' | 'status'> {
  return {
    name: product.name, image: storefrontPhotos(product)[0] || '', price: product.price, listPrice: product.list_price,
    tags: [product.origin_place, product.unit].filter((tag): tag is string => Boolean(tag)),
    status: product.stock_quantity > 0 ? 'available' : 'sold-out',
  }
}

export function recordProductVisit(product: Product) {
  const visitedAt = Date.now()
  if (isLoggedIn()) {
    void saveLibraryItem('history', product.id).catch(() => {})
    return visitedAt
  }
  try {
    const existing = readBrowsingHistory().filter(item => !item.sample)
    const previous = existing.find(item => item.id === product.id)
    const entry: BrowsingRecord = {
      id: product.id, storeId: product.store_id, storeName: previous?.storeName || '农场店铺',
      ...currentProductFields(product), visitedAt,
    }
    saveBrowsingHistory([entry, ...existing.filter(item => item.id !== product.id)].slice(0, maxRecords))
  } catch {
    // A storage failure must leave the product detail usable.
  }
  return visitedAt
}

export function updateVisitedStore(productId: string, visitedAt: number, storeName: string) {
  if (isLoggedIn()) return
  try {
    const records = readBrowsingHistory()
    const item = records.find(record => record.id === productId && record.visitedAt === visitedAt)
    if (!item || item.storeName === storeName) return
    item.storeName = storeName
    saveBrowsingHistory(records)
  } catch {
    // Browsing history is local and does not affect the catalog request.
  }
}
