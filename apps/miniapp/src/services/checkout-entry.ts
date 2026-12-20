import { MAX_PURCHASE_QUANTITY } from './cart'

export type CheckoutEntry =
  | { mode: 'cart'; productIds?: string[] }
  | { mode: 'direct'; productId: string; quantity: number; specId?: string }
  | { mode: 'invalid' }
export type PurchaseEntry = Exclude<CheckoutEntry, { mode: 'invalid' }>

const productIdPattern = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i
const cartLinePattern = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?::[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})?$/i
export const MAX_CHECKOUT_PRODUCTS = 30

export function parseCheckoutEntry(query?: Record<string, unknown>): CheckoutEntry {
  const { mode, productId, productIds, quantity, specId } = query ?? {}
  if ((mode === undefined || mode === 'cart') && productId === undefined && quantity === undefined) {
    if (productIds === undefined) return { mode: 'cart' }
    if (typeof productIds !== 'string') return { mode: 'invalid' }
    const ids = productIds.toLowerCase().split(/,|%2c/)
    if (ids.length > MAX_CHECKOUT_PRODUCTS || !ids.every(id => cartLinePattern.test(id))) return { mode: 'invalid' }
    return { mode: 'cart', productIds: [...new Set(ids)] }
  }
  if (mode !== 'direct' || typeof productId !== 'string' || !productIdPattern.test(productId)
    || productIds !== undefined || typeof quantity !== 'string' || !/^\d{1,2}$/.test(quantity)) return { mode: 'invalid' }
  const count = Number(quantity)
  if (count < 1 || count > MAX_PURCHASE_QUANTITY) return { mode: 'invalid' }
  const validSpec = typeof specId === 'string' && productIdPattern.test(specId) ? specId.toLowerCase() : undefined
  return { mode: 'direct', productId: productId.toLowerCase(), quantity: count, ...(validSpec ? { specId: validSpec } : {}) }
}

export function checkoutQuery(entry: PurchaseEntry): string {
  if (entry.mode === 'direct') {
    const specPart = entry.specId ? `&specId=${encodeURIComponent(entry.specId)}` : ''
    return `mode=direct&productId=${encodeURIComponent(entry.productId)}&quantity=${entry.quantity}${specPart}`
  }
  return entry.productIds ? 'mode=cart&productIds=' + encodeURIComponent(entry.productIds.join(',')) : 'mode=cart'
}

export function checkoutUrl(entry: PurchaseEntry): string {
  return '/pages/checkout/index?' + checkoutQuery(entry)
}

export function checkoutLoginUrl(entry: PurchaseEntry, expired: boolean): string {
  return '/pages/auth/login?checkout=1&' + checkoutQuery(entry) + (expired ? '&expired=1' : '')
}

export function checkoutSourceLabel(entry: CheckoutEntry): string {
  if (entry.mode === 'direct') return '返回商品详情'
  if (entry.mode === 'cart') return '返回购物车'
  return '返回选购'
}

export function returnToCheckoutSource(entry: CheckoutEntry, depth: number) {
  const path = entry.mode === 'direct' ? 'pages/product/detail'
    : entry.mode === 'cart' ? 'pages/cart/index' : 'pages/index/index'
  const query = entry.mode === 'direct'
    ? '?id=' + encodeURIComponent(entry.productId) + '&quantity=' + entry.quantity : ''
  const open = () => uni.reLaunch({ url: '/' + path + query })
  const pages = getCurrentPages()
  const previous = pages[pages.length - 1 - depth] as
    | { route?: string; $page?: { fullPath?: string } }
    | undefined
  const productId = previous?.$page?.fullPath?.match(/[?&]id=([a-f0-9-]+)(?:&|$)/i)?.[1]
  if (previous?.route !== path
    || (entry.mode === 'direct' && productId?.toLowerCase() !== entry.productId)) return open()
  uni.navigateBack({ delta: depth, fail: open })
}
