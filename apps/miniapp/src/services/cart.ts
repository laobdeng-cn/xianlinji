/**
 * Phase 5 cart: browser / WeChat local storage only.
 * Prices and inventory are refreshed from public API when the cart opens.
 * Creating orders / collecting payment is intentionally NOT implemented.
 */
import { fetchProduct, type Product } from './api'

export interface CartItem {
  productId: string
  storeId: string
  name: string
  unit: string
  price: string
  imageUrl: string | null
  stock: number
  quantity: number
  available: boolean
}
const KEY = 'xianlinji:consumer-cart:v1'
const MAX_QTY = 99

export function getCart(): CartItem[] {
  try {
    const items: unknown = uni.getStorageSync(KEY)
    if (!Array.isArray(items)) return []
    return items.filter((line): line is CartItem =>
      !!line && typeof line === 'object' &&
      typeof line.productId === 'string' &&
      typeof line.quantity === 'number' &&
      Number.isInteger(line.quantity) && line.quantity > 0 &&
      typeof line.price === 'string' && typeof line.name === 'string'
    )
  } catch {
    return []
  }
}
function save(items: CartItem[]) {
  uni.setStorageSync(KEY, items)
  return items
}
export function addToCart(product: Product, count = 1) {
  if (product.stock_quantity < 1) return false
  const cart = getCart()
  const entry = cart.find(item => item.productId === product.id)
  const add = Math.max(1, Math.floor(count))
  const max = Math.min(MAX_QTY, product.stock_quantity)
  if (entry) {
    entry.quantity = Math.min(max, entry.quantity + add)
    entry.price = product.price
    entry.stock = product.stock_quantity
    entry.imageUrl = product.image_url
    entry.available = true
  } else {
    cart.push({
      productId: product.id,
      storeId: product.store_id,
      name: product.name,
      unit: product.unit,
      price: product.price,
      imageUrl: product.image_url,
      stock: product.stock_quantity,
      quantity: Math.min(max, add),
      available: true
    })
  }
  save(cart)
  return true
}
export function setCartQuantity(id: string, quantity: number) {
  const cart = getCart()
  const item = cart.find(row => row.productId === id)
  if (!item) return cart
  if (quantity <= 0) return save(cart.filter(row => row.productId !== id))
  item.quantity = Math.max(1, Math.min(MAX_QTY, item.stock, Math.floor(quantity)))
  return save(cart)
}
export function removeFromCart(id: string) {
  return save(getCart().filter(row => row.productId !== id))
}
export function cartCount() {
  return getCart().reduce((sum, item) => sum + item.quantity, 0)
}
export function cartTotal(cart: CartItem[]) {
  const cents = cart.filter(item => item.available).reduce((sum, item) =>
    sum + Math.round(Number(item.price) * 100) * item.quantity, 0)
  return (cents / 100).toFixed(2)
}
export async function refreshCart() {
  const current = getCart()
  const next = await Promise.all(current.map(async (item) => {
    try {
      const p = await fetchProduct(item.productId)
      return {
        ...item, storeId: p.store_id, name: p.name, price: p.price,
        imageUrl: p.image_url, unit: p.unit, stock: p.stock_quantity,
        available: p.stock_quantity > 0,
        quantity: Math.min(item.quantity, Math.max(1, p.stock_quantity))
      }
    } catch {
      return { ...item, available: false }
    }
  }))
  return save(next)
}
