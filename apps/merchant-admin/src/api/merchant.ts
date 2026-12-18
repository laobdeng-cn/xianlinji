import type { LiveComparePage } from './wechatShopLiveCompare'
import type { LiveProductPage } from './wechatShopLiveProducts'
import type { LiveShopDataStatus, ShopOperationsPage } from './wechatShopOperations'
import type { ShopAlertDetail, ShopAlertPage } from './wechatShopAlerts'
import type { AcceptanceRecord, ReadinessResult, TrialStore } from './wechatShopReadiness'
import type { ShopReport } from './wechatShopLiveReport'
import { periodPath, type PeriodDetail, type PeriodFlowDetail, type PeriodList, type PeriodRequest, type ShopPeriod } from './wechatShopPeriod'
import type { SettlementBackfill, SettlementBackfillResult, SettlementDetail, SettlementPage } from './wechatShopSettlement'
import {
  liveQuery, type LiveAction, type LiveCommentItem, type LiveCouponOption, type LiveDetail, type LiveDraft,
  type LivePage, type LiveProduct, type LiveSource, type LiveStreamConfig, type LiveSummary, type MerchantReplayResult,
  type MerchantRoomState, type ReplayDraft, type ReplayMetrics, type ReplayMetricsWindow,
  type WechatShopBinding, type WechatShopBindingInput, type WechatShopConnection,
  type WechatShopProduct, type WechatShopProductPage, type ShopLiveCandidate, type ShopLiveLookup,
} from './live'
import { reactive } from 'vue'
import type { Page, Product, ProductSpec, Store } from './catalog'
import type { MerchantShippingStatus, ShippingProvider } from './shipping'
import type { ShipmentBatches, TraceBatch } from './productTrace'
import type { PullShopTrade, ShopOrderDetail, ShopSyncProgress, ShopTradeKind, ShopTradePage, ShopTradeStore } from './wechatShopTrade'
import { pageQuery, type AffiliateLedger, type AffiliatePage, type AffiliateProduct } from './affiliate'

export type ProductStatus = 'draft' | 'on_sale' | 'off_sale'
export type ProductReviewStatus = 'unsubmitted' | 'pending' | 'approved' | 'rejected'
export interface MerchantProduct extends Product {
  sku: string; status: ProductStatus; review_status: ProductReviewStatus; review_note: string | null
  review_submitted_at: string | null; reviewed_at: string | null; has_image: boolean
  image_ids?: string[]
}
export interface MerchantStore extends Store {
  status: 'draft' | 'active' | 'inactive'
  uploaded_logo?: boolean
  uploaded_cover?: boolean
}
export type StoreProfileUpdate = Pick<
  Store,
  'description' | 'province' | 'city' | 'district' | 'address_line' | 'concierge_name' | 'concierge_wechat' | 'concierge_phone'
>
export interface ProductSpecInput {
  label: string; sku: string; unit: string; price: string; list_price: string | null
  stock_quantity: number; sort_order: number; is_default: boolean; is_active: boolean
}
export type StoreImageKind = 'cover' | 'logo'
export type QualificationStatus = 'unverified' | 'pending' | 'approved' | 'rejected'
export interface MerchantProfile { user_id: string; email: string; merchant_id: string; business_name: string; qualification_status: QualificationStatus; stores: MerchantStore[] }
export interface ProductCreate {
  store_id: string; category_id: string; sku: string; name: string
  description: string | null; unit: string; price: string; list_price: string | null
  stock_quantity: number; origin_place: string | null
  is_presale?: boolean
  solar_term?: string | null
  presale_ship_date?: string | null
  presale_limit?: number | null
}
export type ProductUpdate = Partial<Omit<ProductCreate, 'store_id' | 'stock_quantity'>>
export interface ProductReviewEvent { id: string; product_id: string; actor_user_id: string; action: string; note: string | null; created_at: string }
export interface Movement {
  id: string; product_id: string; request_id: string; delta: number
  quantity_before: number; quantity_after: number; reason: string; created_at: string
}

export interface LogisticsMilestone { id: string; event_type: string; description: string; source: string; created_at: string }
export interface AfterSaleHistory { id: string; action: string; note: string | null; created_at: string }
export interface AfterSaleItem { order_item_id: string; name: string; unit: string; quantity: number; amount: string }
export interface RefundEventView {
  id: string; source: string; action: string; created_at: string
}
export interface RefundView {
  id: string; out_refund_no: string; amount: string
  status: 'submitting'|'processing'|'succeeded'|'closed'|'abnormal'|'verification_required'
  exception_code: string | null
  requested_at: string | null; verified_at: string | null
  wechat_accepted_at?: string | null
  events: RefundEventView[]; funds_settled: boolean
}
export interface ReturnAddress { recipient: string; phone: string; detail: string }
export type ReturnAction = 'receive' | 'accept' | 'reject'
export interface AfterSaleRequest {
  id: string; merchant_order_id: string; status: 'requested'|'awaiting_return'|'return_in_transit'|'return_received'|'approved_pending_refund'|'rejected'
  kind?: 'refund_only' | 'return_refund'; return_address?: ReturnAddress | null; return_waybill?: { carrier: string; number: string } | null
  return_tracking?: LogisticsMilestone[]
  reason: string; requested_amount: string; created_at: string
  scope: 'items' | 'whole_order'; items: AfterSaleItem[]
  review_note: string | null; reviewed_at: string | null
  events: AfterSaleHistory[]; refund: RefundView | null; funds_settled: boolean; notice: string
}
export interface MerchantCouponCampaign {
  id: string
  title: string
  coupon_kind: 'reduction' | 'discount' | 'new' | 'shop'
  scope_type: 'all' | 'store' | 'category'
  store_id: string | null
  store_name: string | null
  minimum_cents: number
  discount_cents: number
  discount_bps: number | null
  max_discount_cents: number | null
  new_user_only: boolean
  starts_at: string
  ends_at: string
  remaining: number
}
export interface MerchantCouponCreate {
  request_id: string
  store_id: string
  title: string
  minimum_cents: number
  discount_cents: number
  discount_bps: number | null
  max_discount_cents: number | null
  new_user_only: boolean
  quantity_limit: number
  starts_at: string
  ends_at: string
}
export interface DeliveryWindow { id: string; starts_at: string; ends_at: string }
export interface DeliverySlot extends DeliveryWindow { capacity: number; enabled: boolean; booked: number }
export interface DeliveryRule {
  enabled: boolean; province: string; city: string; districts: string[]; fee: string
  free_shipping_threshold?: string | null
  express_enabled?: boolean
  express_fee?: string
  express_free_threshold?: string | null
}
export interface MerchantDelivery { rule: DeliveryRule | null; slots: DeliverySlot[] }

export function deliveryWindowLabel(slot: DeliveryWindow): string {
  const format = new Intl.DateTimeFormat('zh-CN', {
    month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit',
    hourCycle: 'h23', timeZone: 'Asia/Shanghai',
  })
  return format.format(new Date(slot.starts_at)) + ' – ' + format.format(new Date(slot.ends_at))
}

export interface MerchantOrderLine {
  id: string; available_batches?: TraceBatch[]; trace_batches?: (TraceBatch & { quantity: number })[]
  product_id: string; name: string; image_url?: string | null; quantity: number; unit: string
  fulfillment_quantity: number
  unit_price: string; line_total: string; live_session_id?: string | null
}
export interface MerchantOrderReconciliation {
  goods_cents: number
  coupon_cents: number
  points_cents: number
  delivery_cents: number
  charged_cents: number
  paid_cents: number
  refunded_cents: number
  net_cents: number
  pending_refunds: number
  needs_review: boolean
}
export interface MerchantOrder {
  id: string; consumer_order_id: string; store_id: string; store_name: string
  status: string; subtotal_amount: string; created_at: string
  delivery_fee: string; charge_amount: string; delivery_slot: DeliveryWindow | null
  shipping_carrier: string | null; shipping_tracking: string | null
  shipped_at: string | null; completed_at: string | null
  shipment_reminded_at?: string | null; receipt_due_at?: string | null
  live_sources?: LiveSource[]
  wechat_shipping_enabled: boolean
  wechat_shipping: { status: MerchantShippingStatus; synced_at: string | null }
  recipient: { name: string; phone: string; address: string; buyer_note: string | null } | null
  logistics: LogisticsMilestone[]; after_sale: AfterSaleRequest | null
  after_sales: AfterSaleRequest[]; after_sale_count: number; shipment_blocked: boolean
  reconciliation?: MerchantOrderReconciliation | null
  items: MerchantOrderLine[]
}
export const orderStatuses = {
  pending_payment: '待支付', awaiting_fulfillment: '待发货', shipped: '配送中',
  completed: '已完成', cancelled: '已取消', expired: '已超时',
} as const
export function orderStatusLabel(status: string) {
  return orderStatuses[status as keyof typeof orderStatuses] || status
}

export type OrderFilter = keyof typeof orderStatuses | 'ready_to_ship' | 'after_sale_requested'
export interface OrderPage extends Page<MerchantOrder> {
  status_counts: Record<OrderFilter | 'all', number>
  live_filter?: LiveSource | null
}

const KEY = 'xianlinji.merchant.access'
export const merchantSession = reactive({
  token: sessionStorage.getItem(KEY) || '',
  profile: null as MerchantProfile | null,
})

export function setAccessToken(token: string) {
  sessionStorage.setItem(KEY, token)
  merchantSession.token = token
}

export function clearAccessToken() {
  sessionStorage.removeItem(KEY)
  merchantSession.token = ''
  merchantSession.profile = null
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  headers.set('Accept', 'application/json')
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  if (merchantSession.token) headers.set('Authorization', `Bearer ${merchantSession.token}`)
  let response: Response
  try {
    response = await fetch(`/api/v1/merchant${path}`, { ...options, headers })
  } catch {
    throw new ApiError(0, '无法连接后端，请检查 FastAPI 是否运行在 127.0.0.1:8000。')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({})) as { detail?: string | { msg?: string }[] }
    const detail = typeof body.detail === 'string'
      ? body.detail
      : Array.isArray(body.detail)
        ? body.detail.map((item) => item.msg || '字段校验失败').join('；')
        : `请求失败（HTTP ${response.status}）`
    if (response.status === 401 && merchantSession.token) {
      clearAccessToken()
      window.dispatchEvent(new Event('merchant-auth-expired'))
    }
    throw new ApiError(response.status, detail)
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export const merchantApi = {
  shopSettlements: (filters: URLSearchParams) => request<SettlementPage>('/wechat-shop/settlements?' + filters),
  backfillShopSettlements: (data: SettlementBackfill) =>
    request<SettlementBackfillResult>('/wechat-shop/settlements/backfill', { method: 'POST', body: JSON.stringify(data) }),
  shopSettlement: (id: string) => request<SettlementDetail>('/wechat-shop/settlements/' + encodeURIComponent(id)),
  refreshShopSettlement: (id: string) =>
    request<SettlementDetail>('/wechat-shop/settlements/' + encodeURIComponent(id) + '/refresh', { method: 'POST' }),
  shopFundPeriods: (filters: URLSearchParams) => request<PeriodList>('/wechat-shop/fund-periods?' + filters),
  queueShopFundPeriod: (data: PeriodRequest) =>
    request<ShopPeriod>('/wechat-shop/fund-periods', { method: 'POST', body: JSON.stringify(data) }),
  shopFundPeriod: (id: string, filters: URLSearchParams) =>
    request<PeriodDetail>('/wechat-shop/fund-periods/' + encodeURIComponent(id) + '?' + filters),
  shopPeriodFlow: (id: string, flow: string) => request<PeriodFlowDetail>(periodPath(id, 'flow', flow)),
  repairPeriodFlow: (id: string, flow: string) =>
    request<PeriodFlowDetail>(periodPath(id, 'repair', flow), { method: 'POST' }),
  shopTradeStores: () => request<ShopTradeStore[]>('/wechat-shop/stores'),
  shopOperations: (filters: URLSearchParams) => request<ShopOperationsPage>('/wechat-shop/operations?' + filters),
  shopReadinessStores: () => request<TrialStore[]>('/wechat-shop/operations/readiness/stores'),
  shopReadiness: (id: string, filters: URLSearchParams) =>
    request<ReadinessResult>('/wechat-shop/operations/readiness/' + encodeURIComponent(id) + '?' + filters),
  recordShopAcceptance: (id: string, filters: URLSearchParams, record: AcceptanceRecord) =>
    request<void>('/wechat-shop/operations/readiness/' + encodeURIComponent(id) + '/manual?' + filters, {
      method: 'PUT', body: JSON.stringify(record),
    }),
  shopAlerts: (filters: URLSearchParams) => request<ShopAlertPage>('/wechat-shop/operations/alerts?' + filters),
  shopAlert: (id: string, filters = new URLSearchParams()) =>
    request<ShopAlertDetail>('/wechat-shop/operations/alerts/' + encodeURIComponent(id) + '?' + filters),
  shopLiveDataStatus: (id: string) => request<LiveShopDataStatus>('/wechat-shop/operations/live/' + encodeURIComponent(id)),
  shopTradeRecords: (kind: ShopTradeKind, filters: URLSearchParams) =>
    request<ShopTradePage>('/wechat-shop/records/' + kind + '?' + filters),
  shopTradeOrder: (id: string) => request<ShopOrderDetail>('/wechat-shop/orders/' + encodeURIComponent(id)),
  syncShopTrade: (store: string, data: PullShopTrade) =>
    request<ShopSyncProgress>('/wechat-shop/stores/' + encodeURIComponent(store) + '/sync', {
      method: 'POST', body: JSON.stringify(data),
    }),
  cancelShopTrade: (store: string, kind: ShopTradeKind) =>
    request<ShopSyncProgress>('/wechat-shop/stores/' + encodeURIComponent(store) + '/sync/' + kind + '/cancel', { method: 'POST' }),
  login: (email: string, password: string) => request<{ access_token: string; token_type: string; expires_in: number }>('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
  me: () => request<MerchantProfile>('/me'),
  updateStoreProfile: (id: string, data: StoreProfileUpdate) =>
    request<MerchantStore>(`/stores/${id}/profile`, { method: 'PATCH', body: JSON.stringify(data) }),
  uploadStoreImage: (id: string, kind: StoreImageKind, file: File) => {
    const body = new FormData()
    body.set('file', file)
    return request<MerchantStore>(`/stores/${id}/images/${kind}`, { method: 'PUT', body })
  },
  storeImageBlob: async (id: string, kind: StoreImageKind) => {
    const response = await fetch(`/api/v1/merchant/stores/${id}/images/${kind}`, { headers: { Authorization: `Bearer ${merchantSession.token}` } })
    if (!response.ok) throw new ApiError(response.status, '店铺图片读取失败')
    return response.blob()
  },
  products: (limit = 100) => request<Page<MerchantProduct>>(`/products?limit=${limit}`),
  createProduct: (data: ProductCreate) => request<MerchantProduct>('/products', { method: 'POST', body: JSON.stringify(data) }),
  updateProduct: (id: string, data: ProductUpdate) => request<MerchantProduct>(`/products/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteProduct: (id: string) => request<void>(`/products/${id}`, { method: 'DELETE' }),
  submitReview: (id: string) => request<MerchantProduct>(`/products/${id}/submit-review`, { method: 'POST' }),
  publish: (id: string) => request<MerchantProduct>(`/products/${id}/publish`, { method: 'POST' }),
  unpublish: (id: string) => request<MerchantProduct>(`/products/${id}/unpublish`, { method: 'POST' }),
  reviewEvents: (id: string) => request<ProductReviewEvent[]>(`/products/${id}/review-events`),
  uploadImage: async (id: string, file: File) => {
    const body = new FormData(); body.set('file', file)
    const response = await fetch(`/api/v1/merchant/products/${id}/image`, {
      method: 'POST', headers: { Authorization: `Bearer ${merchantSession.token}` }, body,
    })
    if (!response.ok) { const data = await response.json().catch(() => ({})) as { detail?: string }; throw new ApiError(response.status, data.detail || `上传失败（HTTP ${response.status}）`) }
    return await response.json() as MerchantProduct
  },
  saveGallery: (id: string, expected: string[], order: string[], files: File[]) => {
    const body = new FormData()
    body.set('layout', JSON.stringify({ expected, order }))
    for (const file of files) body.append('files', file)
    return request<MerchantProduct>(`/products/${id}/gallery`, { method: 'PUT', body })
  },
  imageBlob: async (id: string, photoId?: string) => {
    const suffix = photoId ? '/gallery/' + encodeURIComponent(photoId) : '/image'
    const response = await fetch(`/api/v1/merchant/products/${id}${suffix}`, { headers: { Authorization: `Bearer ${merchantSession.token}` } })
    if (!response.ok) throw new ApiError(response.status, `图片读取失败（HTTP ${response.status}）`)
    return await response.blob()
  },
  adjustStock: (id: string, data: { request_id: string; delta: number; reason: string }) => request<Movement>(`/products/${id}/inventory`, { method: 'POST', body: JSON.stringify(data) }),
  movements: (id: string) => request<Page<Movement>>(`/products/${id}/inventory?limit=30`),
  productSpecs: (productId: string) => request<ProductSpec[]>(`/products/${productId}/specs`),
  createProductSpec: (productId: string, data: ProductSpecInput) =>
    request<ProductSpec>(`/products/${productId}/specs`, { method: 'POST', body: JSON.stringify(data) }),
  updateProductSpec: (productId: string, specId: string, data: Partial<ProductSpecInput>) =>
    request<ProductSpec>(`/products/${productId}/specs/${specId}`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteProductSpec: (productId: string, specId: string) =>
    request<void>(`/products/${productId}/specs/${specId}`, { method: 'DELETE' }),
  orders: (params: { limit?: number; offset?: number; status?: OrderFilter; q?: string; liveSessionId?: string } = {}) => {
    const query = new URLSearchParams({ limit: String(params.limit ?? 100), offset: String(params.offset ?? 0) })
    if (params.status) query.set('status', params.status)
    if (params.q) query.set('q', params.q)
    if (params.liveSessionId) query.set('live_session_id', params.liveSessionId)
    return request<OrderPage>('/orders?' + query)
  },
  delivery: (storeId: string) => request<MerchantDelivery>(`/stores/${storeId}/delivery`),
  saveDeliveryRule: (storeId: string, data: DeliveryRule) =>
    request<DeliveryRule>(`/stores/${storeId}/delivery`, { method: 'PUT', body: JSON.stringify(data) }),
  createDeliverySlot: (storeId: string, data: Pick<DeliverySlot, 'starts_at' | 'ends_at' | 'capacity'>) =>
    request<DeliverySlot>(`/stores/${storeId}/delivery/slots`, { method: 'POST', body: JSON.stringify(data) }),
  setDeliverySlotEnabled: (storeId: string, slotId: string, enabled: boolean) =>
    request<DeliverySlot>(`/stores/${storeId}/delivery/slots/${slotId}`, {
      method: 'PATCH', body: JSON.stringify({ enabled }),
    }),
  orderDetail: (id:string) => request<MerchantOrder>(`/orders/${id}`),
  orderAfterSales: (id: string, offset: number) =>
    request<{ items: AfterSaleRequest[]; total: number }>(`/orders/${id}/after-sales?offset=${offset}`),
  addLogisticsEvent: (id:string, event_type:string, description:string) =>
    request<{items:LogisticsMilestone[]}>(`/orders/${id}/logistics`, {
      method:'POST', body:JSON.stringify({event_type,description}),
    }),
  afterSales: () => request<Page<AfterSaleRequest>>('/after-sales?limit=100'),
  reviewAfterSale: (id:string, decision:'approved'|'rejected', note:string, return_address?: ReturnAddress) =>
    request<AfterSaleRequest>(`/after-sales/${id}/review`, {
      method:'POST', body:JSON.stringify({decision,note,return_address}),
    }),
  processReturn: (id: string, action: ReturnAction, note?: string) =>
    request<AfterSaleRequest>(`/after-sales/${id}/return-action`, {
      method:'POST', body:JSON.stringify({action,note}),
    }),
  refreshReturnTracking: (id: string) =>
    request<{
      request_id: string
      return_waybill: { carrier: string; number: string } | null
      items: LogisticsMilestone[]
      tracking_type: string
      refresh: 'manual' | 'recent' | 'unavailable' | 'updated'
    }>(`/after-sales/${id}/return-tracking/refresh`, { method: 'POST' }),
  coupons: (offset = 0) =>
    request<{ items: MerchantCouponCampaign[]; has_more: boolean }>(`/coupon-campaigns?offset=${offset}`),
  createCoupon: (data: MerchantCouponCreate) =>
    request<MerchantCouponCampaign>('/coupon-campaigns', { method: 'POST', body: JSON.stringify(data) }),
  shopLiveComparison: (filters: URLSearchParams) =>
    request<LiveComparePage>('/live/shop-comparison?' + filters),
  shopLiveProducts: (filters: URLSearchParams) =>
    request<LiveProductPage>('/live/shop-products?' + filters),
  shopLiveReport: (id: string, filters: URLSearchParams) =>
    request<ShopReport>('/live/sessions/' + encodeURIComponent(id) + '/wechat-shop-report?' + filters),
  liveSessions: (page: number) => request<LivePage<LiveSummary>>('/live/sessions?' + liveQuery(page)),
  liveDetail: (id: string) => request<LiveDetail>('/live/sessions/' + id),
  liveReplay: (id: string) => request<MerchantReplayResult>(`/live/sessions/${id}/replay`),
  liveReplayMetrics: (id: string, window: ReplayMetricsWindow) =>
    request<ReplayMetrics>(`/live/sessions/${encodeURIComponent(id)}/replay/metrics?window=${window}`),
  saveReplay: (id: string, draft: ReplayDraft) => request<MerchantReplayResult>(`/live/sessions/${id}/replay`, {
    method: 'PUT', body: JSON.stringify(draft),
  }),
  uploadReplayMedia: (id: string, kind: 'video' | 'cover', file: File) => {
    const body = new FormData()
    body.set('file', file)
    return request<MerchantReplayResult>(`/live/sessions/${id}/replay/media/${kind}`, { method: 'PUT', body })
  },
  replayAction: (id: string, action: 'publish' | 'withdraw') =>
    request<MerchantReplayResult>(`/live/sessions/${id}/replay/state`, { method: 'POST', body: JSON.stringify({ action }) }),
  shopLiveCandidates: (id: string, lookup: ShopLiveLookup) =>
    request<{ items: ShopLiveCandidate[] }>('/live/sessions/' + id + '/wechat-shop-attribution/candidates?' + new URLSearchParams(lookup)),
  saveShopLiveSource: (id: string, lookup: ShopLiveLookup, liveId: string) =>
    request<LiveDetail>('/live/sessions/' + id + '/wechat-shop-attribution', {
      method: 'PUT', body: JSON.stringify({ ...lookup, live_id: liveId }),
    }),
  removeShopLiveSource: (id: string) =>
    request<LiveDetail>('/live/sessions/' + id + '/wechat-shop-attribution', { method: 'DELETE' }),
  liveProducts: (storeId: string, page: number, q: string) =>
    request<LivePage<LiveProduct>>('/live/stores/' + storeId + '/products?' + liveQuery(page, { q })),
  wechatShopConnection: (storeId: string, method: 'GET' | 'PUT' | 'DELETE' = 'GET') =>
    request<WechatShopConnection>('/live/stores/' + encodeURIComponent(storeId) + '/wechat-shop', { method }),
  wechatShopProducts: (storeId: string, cursor: string | null) =>
    request<WechatShopProductPage>('/live/stores/' + encodeURIComponent(storeId) + '/wechat-shop/products'
      + (cursor ? '?' + new URLSearchParams({ cursor }) : '')),
  wechatShopProduct: (storeId: string, shopProductId: string) =>
    request<WechatShopProduct>('/live/stores/' + encodeURIComponent(storeId) + '/wechat-shop/products/' + encodeURIComponent(shopProductId)),
  saveWechatShopBinding: (productId: string, data: WechatShopBindingInput) =>
    request<WechatShopBinding>('/live/products/' + encodeURIComponent(productId) + '/wechat-shop', {
      method: 'PUT', body: JSON.stringify(data),
    }),
  removeWechatShopBinding: (productId: string) =>
    request<void>('/live/products/' + encodeURIComponent(productId) + '/wechat-shop', { method: 'DELETE' }),
  recheckWechatShopBinding: (productId: string) =>
    request<WechatShopBinding>('/live/products/' + encodeURIComponent(productId) + '/wechat-shop/recheck', { method: 'POST' }),
  saveLive: (data: LiveDraft, id?: string) => request<LiveDetail>('/live/sessions' + (id ? '/' + id : ''), {
    method: id ? 'PUT' : 'POST', body: JSON.stringify(data),
  }),
  liveAction: (id: string, action: LiveAction) =>
    request<LiveDetail>('/live/sessions/' + id + '/' + action, { method: 'POST' }),
  liveRoomState: (id: string) =>
    request<MerchantRoomState>('/live/sessions/' + encodeURIComponent(id) + '/room-state'),
  liveStreamConfig: (id: string) =>
    request<LiveStreamConfig>('/live/sessions/' + encodeURIComponent(id) + '/stream-config'),
  rotateLiveStreamKey: (id: string) =>
    request<LiveStreamConfig>('/live/sessions/' + encodeURIComponent(id) + '/stream-key/rotate', { method: 'POST' }),
  setLiveFeaturedProduct: (id: string, product_id: string | null) =>
    request<{ session_id: string; featured_product_id: string | null }>(
      '/live/sessions/' + encodeURIComponent(id) + '/featured-product',
      { method: 'POST', body: JSON.stringify({ product_id }) },
    ),
  pushLiveCoupon: (id: string, coupon_id: string | null) =>
    request<{ session_id: string; active_coupon: LiveCouponOption | null }>(
      '/live/sessions/' + encodeURIComponent(id) + '/push-coupon',
      { method: 'POST', body: JSON.stringify({ coupon_id }) },
    ),
  postLiveHostComment: (id: string, content: string, is_pinned = false) =>
    request<LiveCommentItem>('/live/sessions/' + encodeURIComponent(id) + '/comments', {
      method: 'POST', body: JSON.stringify({ content, is_pinned }),
    }),
  deleteLiveComment: (id: string, commentId: string) =>
    request<void>('/live/sessions/' + encodeURIComponent(id) + '/comments/' + encodeURIComponent(commentId), {
      method: 'DELETE',
    }),
  muteLiveViewer: (id: string, userId: string) =>
    request<void>('/live/sessions/' + encodeURIComponent(id) + '/mutes/' + encodeURIComponent(userId), {
      method: 'POST',
    }),
  unmuteLiveViewer: (id: string, userId: string) =>
    request<void>('/live/sessions/' + encodeURIComponent(id) + '/mutes/' + encodeURIComponent(userId), {
      method: 'DELETE',
    }),
  affiliateProducts: (page: number) => request<AffiliatePage<AffiliateProduct>>('/affiliate/products?' + pageQuery(page)),
  affiliateLedger: (page: number) => request<AffiliateLedger>('/affiliate/ledger?' + pageQuery(page)),
  saveAffiliateRate: (id: string, rate_bps: number) => request<{ product_id: string; rate_bps: number }>(
    '/affiliate/products/' + encodeURIComponent(id), { method: 'PUT', body: JSON.stringify({ rate_bps }) },
  ),
  shippingProviders: () => request<{ enabled: boolean; items: ShippingProvider[] }>('/shipping/providers'),
  shipOrder: (id: string, carrier: string, tracking_number?: string, shipping_provider_code?: string, batches?: ShipmentBatches) => request<MerchantOrder>(`/orders/${id}/ship`, {
    method: "POST", body: JSON.stringify({ carrier, tracking_number, shipping_provider_code, batches }),
  }),
}
