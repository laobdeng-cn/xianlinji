/** Guest cart and account cart. Catalog and checkout remain authoritative for price and stock. */
import { CatalogApiError, fetchProduct, fetchStore, type Product, type Store } from './api'
import { cartLineKey } from './checkout-quote'
import { fetchMe, newRequestId, request, token } from './consumer'

export { cartLineKey }

export type ProductStock = 'available' | 'sold-out' | 'insufficient'
export type CartAvailability = ProductStock | 'unlisted' | 'unchecked'

export interface CartItem {
  productId: string
  specId?: string | null
  specLabel?: string | null
  storeId: string
  categoryId?: string
  name: string
  unit: string
  price: string
  listPrice?: string | null
  origin?: string | null
  imageUrl: string | null
  stock: number
  quantity: number
  availability: CartAvailability
  selected?: boolean
}
const KEY = 'xianlinji:consumer-cart:v1'
const MERGE_KEY = 'xianlinji:consumer-cart-merge:v1'
export const MAX_PURCHASE_QUANTITY = 99

type CartMutation = 'merge' | 'add' | 'quantity' | 'select' | 'remove'
type CartCommand = { product_id: string; spec_id?: string | null; quantity?: number; selected?: boolean }
type CartReply = { items: { product_id: string; spec_id?: string | null; label: string; quantity: number; selected: boolean; product?: Product }[]; added: number }
type GuestBatch = { id: string; owner: string; lines: CartCommand[] }
let snapshot: { session: string; items: CartItem[] } | undefined
let pending: Promise<unknown> = Promise.resolve()

export const availabilityLabel: Record<Exclude<CartAvailability, 'available'>, string> = {
  'sold-out': '已售罄',
  unlisted: '已下架',
  insufficient: '库存不足',
  unchecked: '待核对库存',
}

export function resolveQuickAddSpec(product: Product): { needsPicker: boolean; specId?: string } {
  const activeSpecs = (product.specs || []).filter(s => s.is_active)
  if (activeSpecs.length > 1) return { needsPicker: true }
  if (activeSpecs.length === 1) return { needsPicker: false, specId: activeSpecs[0].id }
  return { needsPicker: false, specId: undefined }
}

export function productStock(stock: number, quantity: number): ProductStock {
  if (stock <= 0) return 'sold-out'
  return quantity > Math.min(stock, MAX_PURCHASE_QUANTITY) ? 'insufficient' : 'available'
}

export function purchaseLine(product: Product, quantity: number, specId?: string | null): CartItem {
  const spec = specId ? product.specs?.find(s => s.id === specId && s.is_active) : undefined
  const missingRequestedSpec = Boolean(specId && !spec)
  const unit = spec ? spec.unit : product.unit
  const price = spec ? spec.price : product.price
  const listPrice = spec ? spec.list_price : product.list_price
  const stock = missingRequestedSpec ? 0 : (spec ? spec.stock_quantity : product.stock_quantity)
  return {
    productId: product.id,
    specId: spec ? spec.id : (specId ?? null),
    specLabel: spec ? spec.label : (missingRequestedSpec ? '原规格已失效' : null),
    storeId: product.store_id, categoryId: product.category_id, name: product.name,
    unit, price, listPrice,
    origin: product.origin_place, imageUrl: product.image_urls?.[0] || product.image_url,
    stock, quantity,
    availability: missingRequestedSpec ? 'unlisted' : productStock(stock, quantity),
  }
}

function guestCart(): CartItem[] {
  try {
    const items: unknown = uni.getStorageSync(KEY)
    if (!Array.isArray(items)) return []
    return items.filter((line): line is CartItem & { available?: boolean } =>
      !!line && typeof line === 'object' &&
      typeof line.productId === 'string' &&
      typeof line.quantity === 'number' &&
      Number.isInteger(line.quantity) && line.quantity > 0 &&
      typeof line.price === 'string' && typeof line.name === 'string'
    ).map(({ available, ...line }) => {
      if (line.availability === 'unlisted' || line.availability === 'unchecked') return line
      if (!Number.isFinite(line.stock) || (!line.availability && available === false)) {
        return { ...line, availability:'unchecked' }
      }
      return { ...line, availability:productStock(line.stock, line.quantity) }
    })
  } catch {
    return []
  }
}
export function getCart(): CartItem[] {
  const access = token()
  return access ? (snapshot?.session === access ? snapshot.items : []) : guestCart()
}
function saveGuest(items: CartItem[]) {
  uni.setStorageSync(KEY, items)
  return items
}

function cartReply(access: string, value: CartReply) {
  if (token() !== access) throw new Error('账号已切换，请重新加载菜篮子')
  const items = value.items.map((row): CartItem => row.product
    ? { ...purchaseLine(row.product, row.quantity, row.spec_id), selected: row.selected }
    : { productId: row.product_id, specId: row.spec_id ?? null, storeId: '', name: row.label, unit: '', price: '0.00', imageUrl: null,
        stock: 0, quantity: row.quantity, selected: row.selected, availability: 'unlisted' })
  snapshot = { session: access, items }
  return { items, added: value.added }
}

function sendChange(operation: CartMutation, lines: CartCommand[], requestId = newRequestId()) {
  return request<CartReply>('POST', '/api/v1/consumer/cart/changes', { operation, request_id: requestId, lines })
}

async function mergeGuest(access: string) {
  const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
  let stored = uni.getStorageSync(MERGE_KEY) as GuestBatch | undefined
  if (!stored?.lines?.length && !guestCart().length) return
  const owner = (await fetchMe()).id
  while (token() === access) {
    const seenKeys = new Set<string>()
    const guests = guestCart().filter(line => {
      const key = cartLineKey(line.productId, line.specId)
      if (!uuid.test(line.productId) || seenKeys.has(key)) return false
      seenKeys.add(key)
      return true
    })
    if (stored?.lines?.length && stored.id) {
      if (stored.owner !== owner) break
      await sendChange('merge', stored.lines, stored.id)
      const merged = new Map(stored.lines.map(line => [cartLineKey(line.product_id, line.spec_id), line]))
      saveGuest(guestCart().filter(line => {
        const sent = merged.get(cartLineKey(line.productId, line.specId))
        return !sent || sent.quantity !== Math.min(MAX_PURCHASE_QUANTITY, line.quantity) || sent.selected !== (line.selected !== false)
      }))
      uni.removeStorageSync(MERGE_KEY)
      stored = undefined
    } else if (guests.length) {
      stored = { id: newRequestId(), owner, lines: guests.slice(0, 100).map(line => ({ product_id: line.productId,
        ...(line.specId ? { spec_id: line.specId } : {}),
        quantity: Math.min(MAX_PURCHASE_QUANTITY, line.quantity), selected: line.selected !== false })) }
      uni.setStorageSync(MERGE_KEY, stored)
    } else break
  }
}

function accountCart(access: string, operation?: CartMutation, lines: CartCommand[] = []) {
  const task = pending.then(async () => {
    if (token() !== access) throw new Error('账号已切换，请重新加载菜篮子')
    await mergeGuest(access)
    if (token() !== access) throw new Error('账号已切换，请重新加载菜篮子')
    let result: CartReply | undefined
    let added = 0
    if (operation) {
      for (let offset = 0; offset < lines.length; offset += 100) {
        if (token() !== access) throw new Error('账号已切换，请重新加载菜篮子')
        result = await sendChange(operation, lines.slice(offset, offset + 100))
        added += result.added
      }
    }
    if (result) return cartReply(access, { ...result, added })
    result = await request<CartReply>('GET', '/api/v1/consumer/cart')
    return cartReply(access, result)
  })
  pending = task.catch(() => {})
  return task
}

export async function syncCart() {
  const access = token()
  return access ? (await accountCart(access)).items : guestCart()
}

export interface AddToCartResult {
  ok: boolean
  added: number
  requested: number
}

export async function addToCartDetailed(product: Product, count = 1, specId?: string | null): Promise<AddToCartResult> {
  const requested = Math.max(1, Math.min(MAX_PURCHASE_QUANTITY, Math.floor(count)))
  const activeSpecs = (product.specs || []).filter(s => s.is_active)
  if (!specId && activeSpecs.length > 1) return { ok: false, added: 0, requested }
  const effectiveSpecId = specId || (activeSpecs.length === 1 ? activeSpecs[0].id : null)
  const chosenSpec = effectiveSpecId ? activeSpecs.find(s => s.id === effectiveSpecId) : undefined
  if (effectiveSpecId && !chosenSpec) return { ok: false, added: 0, requested }
  const availStock = chosenSpec ? chosenSpec.stock_quantity : product.stock_quantity
  if (availStock < 1) return { ok: false, added: 0, requested }
  const session = token()
  if (session) {
    const reply = await accountCart(session, 'add', [{
      product_id: product.id,
      ...(chosenSpec ? { spec_id: chosenSpec.id } : {}),
      quantity: requested,
    }])
    return { ok: reply.added >= requested, added: reply.added, requested }
  }
  const cart = getCart()
  const targetKey = cartLineKey(product.id, chosenSpec?.id ?? null)
  const entry = cart.find(item => cartLineKey(item.productId, item.specId) === targetKey)
  const max = Math.min(MAX_PURCHASE_QUANTITY, availStock)
  let added = 0
  if (entry) {
    if (entry.quantity >= max) {
      Object.assign(entry, purchaseLine(product, entry.quantity, chosenSpec?.id))
      saveGuest(cart)
      return { ok: false, added: 0, requested }
    }
    const next = Math.min(max, entry.quantity + requested)
    added = Math.max(0, next - entry.quantity)
    Object.assign(entry, purchaseLine(product, next, chosenSpec?.id))
  } else {
    const next = Math.min(max, requested)
    added = next
    cart.push(purchaseLine(product, next, chosenSpec?.id))
  }
  saveGuest(cart)
  return { ok: added >= requested, added, requested }
}

export async function addToCart(product: Product, count = 1, specId?: string | null) {
  const result = await addToCartDetailed(product, count, specId)
  return result.added > 0
}

export async function addReorderedProducts(lines: { product: Product; quantity: number; specId?: string | null }[]) {
  const access = token()
  if (access) {
    return (await accountCart(access, 'add', lines.map(line => ({
      product_id: line.product.id,
      ...(line.specId ? { spec_id: line.specId } : {}),
      quantity: line.quantity,
    })))).added
  }
  const cart = getCart()
  let added = 0
  for (const { product, quantity, specId } of lines) {
    const chosenSpec = specId ? product.specs?.find(s => s.id === specId && s.is_active) : undefined
    const targetKey = cartLineKey(product.id, chosenSpec?.id ?? null)
    const index = cart.findIndex(item => cartLineKey(item.productId, item.specId) === targetKey)
    const previous = cart[index]
    const current = previous?.quantity || 0
    const availStock = chosenSpec ? chosenSpec.stock_quantity : product.stock_quantity
    const next = Math.min(current + quantity, MAX_PURCHASE_QUANTITY, availStock)
    if (next <= current) continue
    const line = { ...purchaseLine(product, next, chosenSpec?.id), selected: previous?.selected }
    if (previous) cart[index] = line
    else cart.push(line)
    added += next - current
  }
  if (added) saveGuest(cart)
  return added
}
export async function setCartQuantity(id: string, quantity: number, specId?: string | null) {
  if (!Number.isFinite(quantity)) return getCart()
  if (quantity <= 0) return removeFromCart(id, specId)
  const access = token()
  if (access) return (await accountCart(access, 'quantity', [{ product_id: id,
    ...(specId ? { spec_id: specId } : {}),
    quantity: Math.max(1, Math.min(MAX_PURCHASE_QUANTITY, Math.floor(quantity))) }])).items
  const cart = getCart()
  const targetKey = cartLineKey(id, specId)
  const item = cart.find(row => cartLineKey(row.productId, row.specId) === targetKey)
  if (!item) return cart
  if (item.availability !== 'available' && item.availability !== 'insufficient') return cart
  item.quantity = Math.max(1, Math.min(MAX_PURCHASE_QUANTITY, item.stock, Math.floor(quantity)))
  item.availability = productStock(item.stock, item.quantity)
  return saveGuest(cart)
}
export async function removeFromCart(id: string, specId?: string | null) {
  const access = token()
  if (access) {
    return (await accountCart(access, 'remove', [{ product_id: id, ...(specId ? { spec_id: specId } : {}) }])).items
  }
  const targetKey = cartLineKey(id, specId)
  return saveGuest(getCart().filter(row => cartLineKey(row.productId, row.specId) !== targetKey))
}

export async function setCartSelection(
  targets: (string | { productId: string; specId?: string | null })[],
  selected: boolean,
) {
  const normalized = targets.map(t => (typeof t === 'string' ? { productId: t, specId: null } : t))
  const keys = new Set(normalized.map(t => cartLineKey(t.productId, t.specId)))
  const access = token()
  return access
    ? (await accountCart(
        access,
        'select',
        normalized.map(t => ({ product_id: t.productId, ...(t.specId ? { spec_id: t.specId } : {}), selected })),
      )).items
    : saveGuest(
        getCart().map(item =>
          item.availability === 'available' && (keys.has(cartLineKey(item.productId, item.specId)) || keys.has(item.productId))
            ? { ...item, selected }
            : item,
        ),
      )
}
export function cartCount() {
  return getCart().reduce((sum, item) => sum + item.quantity, 0)
}
export function groupCartItems(items: CartItem[]) {
  const grouped = new Map<string, CartItem[]>()
  for (const item of items) {
    const key = item.storeId || ''
    const group = grouped.get(key)
    if (group) group.push(item)
    else grouped.set(key, [item])
  }
  return [...grouped].map(([storeId, items]) => ({ storeId, items }))
}

export async function loadCartStores(items: CartItem[]): Promise<Record<string, Store>> {
  const ids = [...new Set(items.map(item => item.storeId).filter(Boolean))]
  const stores = await Promise.allSettled(ids.map(id => fetchStore(id)))
  return Object.fromEntries(stores.flatMap(result => result.status === 'fulfilled' ? [[result.value.id, result.value]] : []))
}

export async function loadCartStoreNames(items: CartItem[]) {
  const stores = await loadCartStores(items)
  return Object.fromEntries(Object.values(stores).map(store => [store.id, store.name]))
}

export function cartTotal(cart: CartItem[]) {
  const cents = cart.filter(item => item.availability === 'available').reduce((sum, item) =>
    sum + Math.round(Number(item.price) * 100) * item.quantity, 0)
  return (cents / 100).toFixed(2)
}
export async function refreshCart(lineKeys?: string[]) {
  if (token()) return syncCart()
  const requested = lineKeys ? new Set(lineKeys) : undefined
  const lines = getCart().filter(
    item => !requested || requested.has(cartLineKey(item.productId, item.specId)) || requested.has(item.productId),
  )
  const uniqueProductIds = [...new Set(lines.map(item => item.productId))]
  const checked = await Promise.all(uniqueProductIds.map(async (pid) => {
    try {
      return [pid, await fetchProduct(pid)] as const
    } catch (reason) {
      if (reason instanceof CatalogApiError && reason.status === 404) return [pid, null] as const
      throw reason
    }
  }))
  const refreshed = new Map(checked)
  if (token()) return syncCart()
  return saveGuest(getCart().map(item => {
    const latest = refreshed.get(item.productId)
    if (latest === undefined) return item
    if (latest === null) return { ...item, stock: 0, availability: 'unlisted' }
    if (item.specId && !latest.specs?.some(s => s.id === item.specId && s.is_active)) {
      return { ...item, stock: 0, availability: 'unlisted' }
    }
    return { ...purchaseLine(latest, item.quantity, item.specId), selected: item.selected }
  }))
}
