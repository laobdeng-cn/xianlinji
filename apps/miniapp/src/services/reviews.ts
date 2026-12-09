import { API_BASE, imageUrl } from './api'
import { downloadConsumerPhoto, request, token, type ConsumerOrder, type StoreOrder } from './consumer'

const storagePrefix = 'xianlinji:reviews:v1:'
export const reviewPreview = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'
export const DEMO_REVIEW_OWNER = 'preview'
export const DEMO_REVIEW_PRODUCT = 'ed678f7d-d7b8-5cbb-bf50-d49c73913134'
export const DEMO_REVIEW_STORE = '43269e07-d570-5f27-97b4-9e98f69a99d2'
export const MAX_REVIEW_IMAGES = 4
export const MAX_REVIEW_LENGTH = 500
export const reviewTags = ['描述相符', '新鲜度高', '口感香甜', '包装很好', '物流很快', '服务周到']
export const serviceFields = [
  { key: 'delivery', title: '物流服务', icon: 'truck', filter: '物流快' },
  { key: 'service', title: '商家服务', icon: 'headset', filter: '服务好' },
  { key: 'packing', title: '商品包装', icon: 'mine-package', filter: '包装好' },
] as const
export type ServiceRatings = Record<typeof serviceFields[number]['key'], number>

export interface ReviewTarget {
  id: string
  orderId: string
  orderNumber?: string
  storeOrderId: string
  storeId: string
  storeName: string
  productId: string
  name: string
  unit: string
  price: string
  orderedAt: string
  completedAt?: string | null
  image?: string
}

export interface Review {
  target: ReviewTarget
  score: number
  service: ServiceRatings
  comment: string
  images: string[]
  tags: string[]
  anonymous: boolean
  author: string
  createdAt: string
  avatar?: string
  reply?: string
  helpful?: number
  sample?: boolean
  status?: 'pending' | 'published' | 'hidden'
  moderation_note?: string | null
}

const remoteRoot = '/api/v1/consumer/reviews'
const remoteItem = (id: string) => remoteRoot + '/' + encodeURIComponent(id)
export function fetchAccountReview(id: string) { return request<Review>('GET',remoteItem(id)) }
export function saveAccountReview(id: string, value: Pick<Review,'score'|'service'|'comment'|'tags'|'anonymous'>, imageSlots: number[]) {
  return request<Review>('PUT', remoteItem(id), { ...value, image_slots:imageSlots })
}
export async function fetchPublicReviews(kind: 'product' | 'store', id: string) {
  let more = true
  const items: Review[] = []
  while (more) {
    const page = await request<{ items: Review[]; has_more: boolean }>('GET',
      '/api/v1/reviews/' + kind + '/' + encodeURIComponent(id) + '?offset=' + items.length, undefined, false)
    items.push(...page.items.map(row => ({ ...row, images:row.images.map(imageUrl) })))
    more = page.has_more && page.items.length > 0
  }
  return items
}
export function uploadReviewPhoto(id: string, slot: number, path: string) {
  const access = token()
  if (!access) return Promise.reject(new Error('请先登录'))
  return new Promise<void>((resolve,reject) => uni.uploadFile({
    filePath:path, name:'file', url:API_BASE + remoteItem(id) + '/images/' + slot,
    header:{ Authorization:'Bearer ' + access }, timeout:30000,
    success(result) {
      if (result.statusCode === 201) return resolve()
      let detail = '评价图片上传失败'
      try { const data = JSON.parse(result.data); if (typeof data.detail === 'string') detail = data.detail } catch {}
      reject(new Error(detail))
    },
    fail: () => reject(new Error('上传图片超时，请检查网络再重试')),
  }))
}
export const downloadReviewPhoto = downloadConsumerPhoto

export function reviewableItems(order: ConsumerOrder, store: StoreOrder) {
  if (order.status !== 'paid' || store.status !== 'completed' || store.after_sale_options.fulfillment_skipped) return []
  return store.items.filter(item => item.refundable_quantity > 0)
}

export function readReviews(owner: string): Review[] {
  if (!owner) return []
  try {
    const items: unknown = uni.getStorageSync(storagePrefix + owner)
    return Array.isArray(items) ? items : []
  } catch {
    return []
  }
}

export function reviewedIds(owner: string) {
  return new Set(readReviews(owner).map(review => review.target.id))
}

export function saveReview(owner: string, review: Review) {
  if (!owner) throw new Error('需要登录后评价')
  const existing = readReviews(owner)
  if (existing.some(item => item.target.id === review.target.id)) throw new Error('这件订单商品已经评价')
  const ratings = [review.score, ...serviceFields.map(field => review.service[field.key])]
  if (ratings.some(value => !Number.isInteger(value) || value < 1 || value > 5)
    || review.comment.length > MAX_REVIEW_LENGTH || review.images.length > MAX_REVIEW_IMAGES) {
    throw new Error('请检查星级、评价字数和图片数量')
  }
  uni.setStorageSync(storagePrefix + owner, [review, ...existing])
}

export function ratingLabel(score: number) {
  return ['请选择评分', '1星 · 很不满意', '2星 · 不满意', '3星 · 一般', '4星 · 满意', '5星 · 非常满意'][score] || '请选择评分'
}
export function reviewTime(value: string | null | undefined) {
  const date = new Date(value || '')
  if (Number.isNaN(date.getTime())) return ''
  const pad = (part: number) => String(part).padStart(2, '0')
  return date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' + pad(date.getDate())
    + ' ' + pad(date.getHours()) + ':' + pad(date.getMinutes())
}

export function reviewFormUrl(orderId: string, storeOrderId: string, sample = false) {
  return '/pages/reviews/write?order=' + encodeURIComponent(orderId) + '&shop=' + encodeURIComponent(storeOrderId)
    + (sample ? '&demo=1' : '')
}

export function reviewFeedUrl(kind: 'product' | 'store', id: string, sample = false) {
  return '/pages/reviews/feed?kind=' + kind + '&id=' + encodeURIComponent(id) + (sample ? '&demo=1' : '')
}
