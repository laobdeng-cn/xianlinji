import type { Product, Store } from './api'

const assetRoot = '/static/storefront/'
const previewEnabled = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'
const sampleStrawberry = 'ed678f7d-d7b8-5cbb-bf50-d49c73913134'
const sampleBokChoy = '51f28cbf-886d-53a1-ad71-f907dc8de9c7'
const productPhotos: Record<string, string[]> = {
  [sampleStrawberry]: ['sample-strawberry.jpg', 'sample-strawberry-detail.jpg'],
  [sampleBokChoy]: ['sample-bokchoy.jpg'],
  '2a6bc4ab-22ac-5b34-a09c-2c6d49096c49': ['sample-corn.jpg'],
  '83f6f922-8444-521e-8857-82afe22ee19a': ['sample-tomato.jpg'],
  '89b8944a-5d16-5994-8ced-95c3d0337959': ['sample-carrot.jpg'],
  '8cb34a02-aa26-532c-8877-2bdf576abd3c': ['sample-dried-veggies.jpg'],
  '31e95ce4-6397-5688-b2e6-e7754fc8941d': ['sample-pear.jpg'],
  '2f5d0f1f-8c02-4c69-ba00-bbed73a70ca0': ['market-morning.jpg'],
  'cb700e4d-c80e-4ccc-9fc2-b903bbab5547': ['market-morning.jpg'],
}
const storePhotos: Record<string, string> = {
  'pilot-farm': 'sample-farm.jpg',
  'business-demo-orchard': 'sample-orchard.jpg',
}

export const marketHero = assetRoot + 'market-morning.jpg'

export function storefrontPhotos(product: Pick<Product, 'id' | 'image_url' | 'image_urls'>): string[] {
  if (product.image_urls?.length) return product.image_urls
  if (product.image_url) return [product.image_url]
  return previewEnabled ? (productPhotos[product.id] || []).map(file => assetRoot + file) : []
}

export function storefrontCover(store: Store): string {
  if (store.cover_url) return store.cover_url
  const sample = previewEnabled ? storePhotos[store.slug] : undefined
  return sample ? assetRoot + sample : ''
}

export function orderPreviewProducts(products: Product[]): Product[] {
  if (!previewEnabled) return products
  const featured = [sampleStrawberry, sampleBokChoy]
  const ranks = new Map(featured.map((id, index) => [id, index]))
  return [...products].sort((a, b) => (ranks.get(a.id) ?? featured.length) - (ranks.get(b.id) ?? featured.length))
}

export function displayPrice(value: string | number): string {
  const num = Number(value)
  if (Number.isFinite(num)) return num.toFixed(2)
  return String(value ?? '0.00')
}
