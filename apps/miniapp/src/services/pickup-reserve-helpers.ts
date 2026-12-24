/**
 * Pure, zero-runtime-dependency helpers for pickup reservation idempotency,
 * confirmed-lookup locking (preventing silent UUID rotation after reconcile),
 * WeChat-safe query string encoding (no URLSearchParams), and sellable catalog selection.
 */

export interface ReserveIntentInput {
  pointId: string
  productId: string
  productSpecId: string
  quantity: number
  pickupDate: string
  contactName: string
  contactPhone: string
  note: string
}

export interface ConfirmedReservationBrief {
  id: string
  pickupCode: string
  status: 'reserved' | 'picked_up' | 'cancelled' | 'expired' | string
  productName: string
  quantity: number
  pickupDate: string
}

export interface PendingReserveEntry {
  requestId: string
  pointId: string
  createdAt: number
  confirmed?: ConfirmedReservationBrief | null
}

export interface StorageAdapter {
  get(key: string): unknown
  set(key: string, value: unknown): void
  remove(key: string): void
}

export interface SellableSpecLike {
  id: string
  stock_quantity: number
  is_active: boolean
}

export interface SellableProductLike {
  id: string
  stock_quantity: number
  specs?: SellableSpecLike[]
}

export const PENDING_RESERVE_MAP_KEY = 'zrgg:pending-pickup-reserve-map:v2'
export const LEGACY_PENDING_RESERVE_KEY = 'zrgg:pending-pickup-reserve:v1'
export const PENDING_RESERVE_TTL_MS = 48 * 3600 * 1000
const MAX_PENDING_ENTRIES_PER_USER = 20
const MAX_CONFIRMED_ENTRIES_PER_USER = 100

/**
 * WeChat-compatible query string builder (does NOT depend on global URLSearchParams).
 */
export function buildCatalogQueryString(storeId?: string, offset = 0, limit = 100): string {
  const safeLimit = Math.min(100, Math.max(1, Math.floor(Number(limit) || 100)))
  const safeOffset = Math.max(0, Math.floor(Number(offset) || 0))
  const parts: string[] = [`limit=${encodeURIComponent(String(safeLimit))}`]
  if (safeOffset > 0) parts.push(`offset=${encodeURIComponent(String(safeOffset))}`)
  if (storeId && storeId.trim()) parts.push(`store_id=${encodeURIComponent(storeId.trim())}`)
  return parts.join('&')
}

export function buildReservationQueryString(clientRequestId?: string): string {
  const cleaned = (clientRequestId || '').trim()
  if (!cleaned) return ''
  return `client_request_id=${encodeURIComponent(cleaned)}`
}

/** Deterministic dual-32-bit FNV-1a hash (16 hex chars). Avoids storing plaintext phone/name/note. */
export function stableHexHash(input: string): string {
  let h1 = 0x811c9dc5
  let h2 = 0x01000193
  for (let i = 0; i < input.length; i += 1) {
    const ch = input.charCodeAt(i)
    h1 ^= ch
    h1 = Math.imul(h1, 0x01000193)
    h2 ^= ch + ((i & 0xff) << 1)
    h2 = Math.imul(h2, 0x85ebca6b)
  }
  return `${(h1 >>> 0).toString(16).padStart(8, '0')}${(h2 >>> 0).toString(16).padStart(8, '0')}`
}

const B64_CHARS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'

function decodeBase64UrlAscii(segment: string): string {
  const norm = segment.replace(/-/g, '+').replace(/_/g, '/')
  const padLen = (4 - (norm.length % 4)) % 4
  const padded = norm + '='.repeat(padLen)
  let out = ''
  for (let i = 0; i < padded.length; i += 4) {
    const c1 = B64_CHARS.indexOf(padded[i] || '')
    const c2 = B64_CHARS.indexOf(padded[i + 1] || '')
    const c3 = padded[i + 2] === '=' ? -1 : B64_CHARS.indexOf(padded[i + 2] || '')
    const c4 = padded[i + 3] === '=' ? -1 : B64_CHARS.indexOf(padded[i + 3] || '')
    if (c1 < 0 || c2 < 0) return ''
    const n = (c1 << 18) | (c2 << 12) | ((c3 < 0 ? 0 : c3) << 6) | (c4 < 0 ? 0 : c4)
    out += String.fromCharCode((n >> 16) & 0xff)
    if (c3 >= 0) out += String.fromCharCode((n >> 8) & 0xff)
    if (c4 >= 0) out += String.fromCharCode(n & 0xff)
  }
  return out
}

/**
 * Derive an isolated, non-plaintext user scope key from the current Bearer JWT.
 * Uses JWT `sub` when parseable so re-login for the same user keeps scope while
 * switching accounts immediately isolates pending intents.
 */
export function deriveUserScopeFromToken(accessToken: string): string {
  const cleaned = (accessToken || '').trim()
  if (!cleaned) return ''
  const parts = cleaned.split('.')
  if (parts.length >= 2 && parts[1]) {
    try {
      const decoded = decodeBase64UrlAscii(parts[1])
      const payload = JSON.parse(decoded) as { sub?: unknown }
      if (typeof payload?.sub === 'string' && payload.sub.trim()) {
        return `u_${stableHexHash(payload.sub.trim())}`
      }
    } catch {
      // fall through to hashed token
    }
  }
  return `t_${stableHexHash(cleaned)}`
}

export function hashReserveIntent(input: ReserveIntentInput): string {
  const canonical = JSON.stringify([
    input.pointId.trim(),
    input.productId.trim(),
    (input.productSpecId || '').trim(),
    Math.max(1, Math.floor(Number(input.quantity) || 1)),
    input.pickupDate.trim(),
    input.contactName.trim(),
    input.contactPhone.trim(),
    input.note.trim(),
  ])
  return `i_${stableHexHash(canonical)}`
}

type PendingReserveMap = Record<string, Record<string, PendingReserveEntry>>

function sanitizeConfirmed(raw: unknown): ConfirmedReservationBrief | null {
  if (!raw || typeof raw !== 'object') return null
  const r = raw as Partial<ConfirmedReservationBrief>
  if (typeof r.id !== 'string' || typeof r.pickupCode !== 'string' || !r.pickupCode) return null
  return {
    id: r.id,
    pickupCode: r.pickupCode,
    status: typeof r.status === 'string' ? r.status : 'reserved',
    productName: typeof r.productName === 'string' ? r.productName : '',
    quantity: typeof r.quantity === 'number' && Number.isFinite(r.quantity) ? r.quantity : 1,
    pickupDate: typeof r.pickupDate === 'string' ? r.pickupDate : '',
  }
}

function readPendingMap(storage: StorageAdapter, nowMs: number): PendingReserveMap {
  try {
    const raw = storage.get(PENDING_RESERVE_MAP_KEY)
    if (!raw || typeof raw !== 'object') return {}
    const cleaned: PendingReserveMap = {}
    for (const [scope, bucket] of Object.entries(raw as Record<string, unknown>)) {
      if (!scope || !bucket || typeof bucket !== 'object') continue
      const validBucket: Record<string, PendingReserveEntry> = {}
      for (const [hashKey, item] of Object.entries(bucket as Record<string, unknown>)) {
        if (!item || typeof item !== 'object') continue
        const rec = item as Partial<PendingReserveEntry>
        if (
          typeof rec.requestId === 'string' &&
          rec.requestId &&
          typeof rec.pointId === 'string' &&
          typeof rec.createdAt === 'number' &&
          Number.isFinite(rec.createdAt) &&
          nowMs - rec.createdAt <= PENDING_RESERVE_TTL_MS
        ) {
          const confirmed = sanitizeConfirmed(rec.confirmed)
          validBucket[hashKey] = {
            requestId: rec.requestId,
            pointId: rec.pointId,
            createdAt: rec.createdAt,
            ...(confirmed ? { confirmed } : {}),
          }
        }
      }
      if (Object.keys(validBucket).length > 0) {
        cleaned[scope] = validBucket
      }
    }
    return cleaned
  } catch {
    return {}
  }
}

function writePendingMap(storage: StorageAdapter, map: PendingReserveMap): void {
  try {
    if (Object.keys(map).length === 0) {
      storage.remove(PENDING_RESERVE_MAP_KEY)
    } else {
      storage.set(PENDING_RESERVE_MAP_KEY, map)
    }
  } catch {
    // ignore storage quota/write failures gracefully
  }
}

export function getPendingEntryForIntent(
  storage: StorageAdapter,
  userScope: string,
  intentHash: string,
  nowMs = Date.now(),
): PendingReserveEntry | null {
  if (!userScope || !intentHash) return null
  const map = readPendingMap(storage, nowMs)
  return map[userScope]?.[intentHash] || null
}

export function getPendingRequestIdForIntent(
  storage: StorageAdapter,
  userScope: string,
  intentHash: string,
  nowMs = Date.now(),
): string | null {
  return getPendingEntryForIntent(storage, userScope, intentHash, nowMs)?.requestId || null
}

function pruneBucketRespectingConfirmedLocks(bucket: Record<string, PendingReserveEntry>): void {
  const pendingKeys: string[] = []
  const confirmedKeys: string[] = []
  for (const [k, v] of Object.entries(bucket)) {
    if (v.confirmed) confirmedKeys.push(k)
    else pendingKeys.push(k)
  }
  // R7-P1-03: Separate quotas — adding new unconfirmed pending intents NEVER evicts confirmed locks.
  if (pendingKeys.length > MAX_PENDING_ENTRIES_PER_USER) {
    pendingKeys
      .sort((a, b) => (bucket[a]?.createdAt || 0) - (bucket[b]?.createdAt || 0))
      .slice(0, pendingKeys.length - MAX_PENDING_ENTRIES_PER_USER)
      .forEach((oldKey) => {
        delete bucket[oldKey]
      })
  }
  if (confirmedKeys.length > MAX_CONFIRMED_ENTRIES_PER_USER) {
    // Only prune terminal-status confirmed entries first; keep active 'reserved' locks longest.
    confirmedKeys
      .sort((a, b) => {
        const aActive = bucket[a]?.confirmed?.status === 'reserved' ? 1 : 0
        const bActive = bucket[b]?.confirmed?.status === 'reserved' ? 1 : 0
        if (aActive !== bActive) return aActive - bActive
        return (bucket[a]?.createdAt || 0) - (bucket[b]?.createdAt || 0)
      })
      .slice(0, confirmedKeys.length - MAX_CONFIRMED_ENTRIES_PER_USER)
      .forEach((oldKey) => {
        delete bucket[oldKey]
      })
  }
}

export function syncConfirmedEntriesFromList(
  storage: StorageAdapter,
  userScope: string,
  serverItems: Array<{
    id: string
    client_request_id?: string | null
    pickup_code: string
    status: string
    product_name: string
    quantity: number
    pickup_date: string
  }>,
  nowMs = Date.now(),
): boolean {
  if (!userScope || !serverItems.length) return false
  const map = readPendingMap(storage, nowMs)
  const bucket = map[userScope]
  if (!bucket) return false
  const byReqId = new Map<string, (typeof serverItems)[number]>()
  const byResId = new Map<string, (typeof serverItems)[number]>()
  for (const item of serverItems) {
    if (item.client_request_id) byReqId.set(item.client_request_id, item)
    if (item.id) byResId.set(item.id, item)
  }
  let changed = false
  for (const entry of Object.values(bucket)) {
    const matched = byReqId.get(entry.requestId) || (entry.confirmed?.id ? byResId.get(entry.confirmed.id) : undefined)
    if (!matched) continue
    if (
      !entry.confirmed ||
      entry.confirmed.status !== matched.status ||
      entry.confirmed.pickupCode !== matched.pickup_code
    ) {
      entry.confirmed = sanitizeConfirmed({
        id: matched.id,
        pickupCode: matched.pickup_code,
        status: matched.status,
        productName: matched.product_name,
        quantity: matched.quantity,
        pickupDate: matched.pickup_date,
      })
      changed = true
    }
  }
  if (changed) writePendingMap(storage, map)
  return changed
}

export function markPendingEntryConfirmed(
  storage: StorageAdapter,
  userScope: string,
  intentHash: string,
  confirmed: ConfirmedReservationBrief,
  nowMs = Date.now(),
): void {
  if (!userScope || !intentHash) return
  const map = readPendingMap(storage, nowMs)
  const entry = map[userScope]?.[intentHash]
  if (!entry) return
  entry.confirmed = sanitizeConfirmed(confirmed)
  pruneBucketRespectingConfirmedLocks(map[userScope]!)
  writePendingMap(storage, map)
}

export type ReserveSubmitResolution =
  | { kind: 'already_confirmed'; requestId: string; confirmed: ConfirmedReservationBrief }
  | { kind: 'proceed'; requestId: string; reused: boolean }

/**
 * Resolve what submitting a given intent should do:
 * - If this intent already matched an existing server reservation (e.g. from reconcile after a lost response)
 *   and the user has NOT explicitly asked to book another one, BLOCK creating a new UUID and return
 *   'already_confirmed' so the UI displays the original reservation & status.
 * - If an unresolved pending requestId exists for this intent, REUSE that exact requestId.
 * - Otherwise allocate & persist a fresh requestId under (userScope, intentHash) without touching other intents.
 */
export function resolveSubmitReservationAction(
  storage: StorageAdapter,
  userScope: string,
  intentHash: string,
  pointId: string,
  uuidFactory: () => string,
  nowMs = Date.now(),
): ReserveSubmitResolution {
  if (!userScope) {
    return { kind: 'proceed', requestId: uuidFactory(), reused: false }
  }
  const map = readPendingMap(storage, nowMs)
  const bucket = map[userScope] || {}
  const existing = bucket[intentHash]
  if (existing && existing.confirmed) {
    return {
      kind: 'already_confirmed',
      requestId: existing.requestId,
      confirmed: existing.confirmed,
    }
  }
  if (existing && existing.requestId) {
    return { kind: 'proceed', requestId: existing.requestId, reused: true }
  }
  const requestId = uuidFactory()
  bucket[intentHash] = { requestId, pointId, createdAt: nowMs }
  pruneBucketRespectingConfirmedLocks(bucket)
  map[userScope] = bucket
  writePendingMap(storage, map)
  return { kind: 'proceed', requestId, reused: false }
}

export function getOrCreatePendingRequestId(
  storage: StorageAdapter,
  userScope: string,
  intentHash: string,
  pointId: string,
  uuidFactory: () => string,
  nowMs = Date.now(),
): { requestId: string; reused: boolean } {
  const res = resolveSubmitReservationAction(storage, userScope, intentHash, pointId, uuidFactory, nowMs)
  if (res.kind === 'already_confirmed') {
    return { requestId: res.requestId, reused: true }
  }
  return { requestId: res.requestId, reused: res.reused }
}

export function clearPendingRequestByIntent(
  storage: StorageAdapter,
  userScope: string,
  intentHash: string,
  nowMs = Date.now(),
): void {
  if (!userScope || !intentHash) return
  const map = readPendingMap(storage, nowMs)
  const bucket = map[userScope]
  if (!bucket || !bucket[intentHash]) return
  delete bucket[intentHash]
  if (Object.keys(bucket).length === 0) {
    delete map[userScope]
  } else {
    map[userScope] = bucket
  }
  writePendingMap(storage, map)
}

export function listPendingEntriesForPoint(
  storage: StorageAdapter,
  userScope: string,
  pointId: string,
  nowMs = Date.now(),
): Array<{
  intentHash: string
  requestId: string
  createdAt: number
  confirmed?: ConfirmedReservationBrief | null
}> {
  if (!userScope || !pointId) return []
  const map = readPendingMap(storage, nowMs)
  const bucket = map[userScope]
  if (!bucket) return []
  return Object.entries(bucket)
    .filter(([, entry]) => entry.pointId === pointId)
    .map(([intentHash, entry]) => ({
      intentHash,
      requestId: entry.requestId,
      createdAt: entry.createdAt,
      confirmed: entry.confirmed || null,
    }))
    .sort((a, b) => b.createdAt - a.createdAt)
}

export function confirmedReservationStatusNotice(confirmed: ConfirmedReservationBrief): string {
  const code = confirmed.pickupCode
  if (confirmed.status === 'reserved') {
    return `原预约已生效（待自提 · 自提码 ${code}），如需再约请点击「仍要再约一笔」`
  }
  if (confirmed.status === 'picked_up') {
    return `原预约已核销（自提码 ${code}），如需再次预约请点击「再约一笔」`
  }
  if (confirmed.status === 'cancelled') {
    return `原预约已取消（自提码 ${code}），如需重新预约请点击「再约一笔」`
  }
  if (confirmed.status === 'expired') {
    return `原预约已过期（自提码 ${code}），如需重新预约请点击「再约一笔」`
  }
  return `已查回原预约（自提码 ${code} · 状态 ${confirmed.status}），如需再约请点击「再约一笔」`
}

export function hasSellableStock(prod: SellableProductLike | null | undefined): boolean {
  if (!prod) return false
  const activeSpecs = (prod.specs || []).filter((s) => s.is_active)
  if (activeSpecs.length > 0) {
    return activeSpecs.some((s) => s.stock_quantity > 0)
  }
  return prod.stock_quantity > 0
}

export function pickSellableProductAndSpec(
  products: SellableProductLike[],
  currentProductId: string,
  currentSpecId: string,
): { productId: string; specId: string; allSoldOut: boolean } {
  const currentProd = products.find((p) => p.id === currentProductId) || null
  if (currentProd && hasSellableStock(currentProd)) {
    const activeSpecs = (currentProd.specs || []).filter((s) => s.is_active)
    if (activeSpecs.length === 0) {
      return { productId: currentProd.id, specId: '', allSoldOut: false }
    }
    const validCurrentSpec = activeSpecs.find((s) => s.id === currentSpecId && s.stock_quantity > 0)
    const chosenSpec = validCurrentSpec || activeSpecs.find((s) => s.stock_quantity > 0)
    if (chosenSpec) {
      return { productId: currentProd.id, specId: chosenSpec.id, allSoldOut: false }
    }
  }
  const firstSellable = products.find((p) => hasSellableStock(p)) || null
  if (!firstSellable) {
    return { productId: '', specId: '', allSoldOut: products.length > 0 }
  }
  const activeSpecs = (firstSellable.specs || []).filter((s) => s.is_active)
  const firstSellableSpec = activeSpecs.find((s) => s.stock_quantity > 0)
  return {
    productId: firstSellable.id,
    specId: firstSellableSpec ? firstSellableSpec.id : '',
    allSoldOut: false,
  }
}

export function cancelReservationNotice(stockReleaseStatus?: string | null): string {
  if (stockReleaseStatus === 'manual_review') {
    return '已取消预约，库存变动已转平台人工核库'
  }
  return '已取消预约并释放库存'
}
