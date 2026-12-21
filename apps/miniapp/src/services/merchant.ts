/**
 * Isolated Merchant Miniapp Workbench API client.
 *
 * Strictly stores merchant JWTs under `xianlinji:merchant-token:v1`, completely
 * separate from consumer tokens (`xianlinji:consumer-token:v1`) so role
 * switching never leaks permissions across audiences.
 */
import { API_BASE } from './api'
import { isLoggedIn as isConsumerLoggedIn, request as consumerRequest } from './consumer'

const MERCHANT_TOKEN_KEY = 'xianlinji:merchant-token:v1'

export interface MerchantPortalStatus {
  linked: boolean
  can_enter: boolean
  merchant_id: string | null
  business_name: string | null
  status: string | null
  qualification_status: string | null
  role: 'owner' | 'host' | 'verifier' | null
}

export interface MerchantStoreBrief {
  id: string
  name: string
  status: string
}

export interface MerchantSessionInfo {
  access_token: string
  token_type?: string
  expires_in: number
  merchant_id?: string
  business_name?: string
  qualification_status?: string
  role?: string
  bound?: boolean
  stores?: MerchantStoreBrief[]
}

export interface MerchantActiveLiveBrief {
  id: string
  title: string
  status: 'draft' | 'scheduled' | 'live' | 'ended'
  stream_mode: 'self_hosted' | 'cloud_cdn' | 'wechat_channels' | null
  stream_online: boolean
  started_at: string | null
  scheduled_at: string | null
}

export interface MerchantRoleCapabilities {
  manage_products: boolean
  manage_live: boolean
  verify_pickup: boolean
  ship_orders: boolean
  view_orders: boolean
  review_after_sales: boolean
  view_buyer_pii: boolean
  view_analytics: boolean
  manage_staff: boolean
}

export interface MerchantMobileOverview {
  merchant_id: string
  business_name: string
  qualification_status: string
  role: string
  capabilities?: MerchantRoleCapabilities
  stores: MerchantStoreBrief[]
  kpis: {
    today_paid_orders: number
    today_gmv_yuan: string
    ready_to_ship: number
    pending_pickup: number
    after_sale_requested: number
    low_stock_products: number
    on_sale_products: number
    total_products: number
  }
  active_live_session?: MerchantActiveLiveBrief | null
}

export interface MerchantLiveProductBrief {
  id: string
  name: string
  unit: string
  price: string
  stock_quantity: number
  image_url?: string | null
  status?: string
}

export interface MerchantLiveSessionRow {
  id: string
  store_id: string
  store_name: string
  title: string
  description: string
  status: 'draft' | 'scheduled' | 'live' | 'ended'
  stream_mode: 'self_hosted' | 'cloud_cdn' | 'wechat_channels'
  stream_online?: boolean
  featured_product_id: string | null
  scheduled_at: string | null
  started_at: string | null
  ended_at: string | null
  products?: MerchantLiveProductBrief[]
  metrics?: {
    orders: number
    paid_orders: number
    gross_amount: string
    refund_amount: string
  }
}

export interface MerchantLiveStreamConfig {
  session_id: string
  stream_mode: 'self_hosted' | 'cloud_cdn' | 'wechat_channels'
  stream_key: string
  publish_token: string
  rtmp_server: string
  rtmp_stream_key: string
  rtmp_url: string
  whip_url: string
  hls_url: string | null
  playback_hls_url: string | null
  playback_flv_url: string | null
  stream_online: boolean
}

export interface MerchantLiveCouponItem {
  id: string
  title: string
  coupon_kind: string
  scope_type: string
  store_id: string | null
  minimum_cents: number
  discount_cents: number | null
  discount_bps: number | null
  max_discount_cents: number | null
  starts_at: string
  ends_at: string
}

export interface MerchantLiveCommentItem {
  id: string
  session_id: string
  user_id: string | null
  sender_role: 'consumer' | 'merchant' | 'system'
  sender_name: string
  content: string
  is_pinned: boolean
  created_at: string
}

export interface MerchantLiveRoomState {
  session_id: string
  title: string
  store_name: string
  status: 'draft' | 'scheduled' | 'live' | 'ended'
  online_count: number
  like_count: number
  featured_product_id: string | null
  featured_product: MerchantLiveProductBrief | null
  active_coupon: MerchantLiveCouponItem | null
  pinned_comment: MerchantLiveCommentItem | null
  comments: MerchantLiveCommentItem[]
  stream_config: MerchantLiveStreamConfig
  available_coupons: MerchantLiveCouponItem[]
  muted_user_ids: string[]
  metrics: {
    orders: number
    paid_orders: number
    gross_amount: string
    refund_amount: string
  }
}

export interface MerchantAfterSaleTicket {
  id: string
  merchant_order_id: string
  status:
    | 'requested'
    | 'awaiting_return'
    | 'return_in_transit'
    | 'return_received'
    | 'approved_pending_refund'
    | 'rejected'
  kind: 'refund_only' | 'return_refund'
  reason: string
  requested_amount: string
  points_return: number
  scope: 'items' | 'whole_order'
  items: Array<{
    order_item_id: string
    name: string
    unit: string
    quantity: number
    amount: string
  }>
  return_address: { recipient: string; phone: string; detail: string } | null
  return_waybill: { carrier: string; number: string } | null
  review_note: string | null
  reviewed_at: string | null
  created_at: string
  funds_settled: boolean
  refund: {
    status: string
    out_refund_no: string
    funds_settled: boolean
  } | null
}

export interface MerchantSpecItem {
  id: string
  product_id: string
  sku: string
  label: string
  unit: string
  price: string
  list_price: string | null
  stock_quantity: number
  sort_order: number
  is_default: boolean
  is_active: boolean
}

export interface MerchantProductItem {
  id: string
  store_id: string
  category_id: string
  sku: string
  name: string
  unit: string
  price: string
  list_price: string | null
  stock_quantity: number
  status: 'draft' | 'on_sale' | 'off_sale'
  review_status: 'unsubmitted' | 'pending' | 'approved' | 'rejected'
  review_note: string | null
  image_url: string | null
  origin: string | null
}

export interface MerchantOrderItemRow {
  id: string
  product_id: string
  spec_id?: string | null
  spec_label?: string | null
  sku?: string | null
  name: string
  image_url?: string | null
  quantity: number
  fulfillment_quantity?: number
  unit: string
  unit_price: string
  line_total: string
}

export interface MerchantOrderRow {
  id: string
  consumer_order_id: string
  store_id: string
  store_name: string
  status: string
  subtotal_amount: string
  delivery_fee: string
  charge_amount: string
  created_at: string
  shipping_carrier: string | null
  shipping_tracking: string | null
  fulfillment_mode?: 'delivery' | 'pickup'
  pickup_point_name?: string | null
  pickup_point_address?: string | null
  pickup_hours?: string | null
  pickup_code?: string | null
  pickup_verified_at?: string | null
  wallet_applied_cents?: number
  payment_method?: 'wechat' | 'wallet' | 'wallet_wechat' | null
  shipment_blocked?: boolean
  delivery_slot?: { id: string; starts_at: string; ends_at: string } | null
  recipient?: { name: string; phone: string; address: string; buyer_note?: string | null } | null
  items: MerchantOrderItemRow[]
}

export interface MerchantPage<T> {
  items: T[]
  total: number
  limit: number
  offset: number
  status_counts?: Record<string, number>
}

export class MerchantApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

export function merchantToken(): string {
  try {
    return String(uni.getStorageSync(MERCHANT_TOKEN_KEY) || '')
  } catch {
    return ''
  }
}

export function hasMerchantSession(): boolean {
  return !!merchantToken()
}

export function saveMerchantToken(accessToken: string) {
  uni.setStorageSync(MERCHANT_TOKEN_KEY, accessToken)
}

export function clearMerchantSession() {
  try {
    uni.removeStorageSync(MERCHANT_TOKEN_KEY)
  } catch {
    // ignore storage errors
  }
}

export function merchantRoleLabel(role?: string | null): string {
  if (role === 'host') return '直播场控'
  if (role === 'verifier') return '自提核销员'
  return '店铺主理人'
}

function extractMessage(status: number, payload: unknown): string {
  const data = payload as { detail?: unknown } | undefined
  const detail = data?.detail
  if (typeof detail === 'string' && detail.trim()) return detail
  if (Array.isArray(detail) && detail.length) {
    const first = detail[0] as { msg?: string } | undefined
    if (first?.msg) return first.msg
  }
  return `商家接口请求失败（HTTP ${status}）`
}

export function merchantRequest<T>(
  method: 'GET' | 'POST' | 'PUT' | 'DELETE',
  path: string,
  body?: unknown,
  authorized = true,
): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  const access = authorized ? merchantToken() : ''
  if (authorized) {
    if (!access) return Promise.reject(new MerchantApiError(401, '请先登录商家工作台'))
    headers.Authorization = 'Bearer ' + access
  }
  return new Promise((resolve, reject) => {
    uni.request({
      url: API_BASE + path,
      method,
      header: headers,
      data: body as Record<string, any> | undefined,
      timeout: 15000,
      success(res) {
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data as T)
        } else {
          if (authorized && res.statusCode === 401 && merchantToken() === access) {
            clearMerchantSession()
          }
          reject(new MerchantApiError(res.statusCode, extractMessage(res.statusCode, res.data)))
        }
      },
      fail(err) {
        reject(new Error(err.errMsg || '网络连接失败'))
      },
    })
  })
}

// --- Consumer -> Merchant portal status & binding ---

export function fetchMerchantPortalStatus(): Promise<MerchantPortalStatus> {
  if (!isConsumerLoggedIn()) {
    return Promise.resolve({
      linked: false,
      can_enter: false,
      merchant_id: null,
      business_name: null,
      status: null,
      qualification_status: null,
      role: null,
    })
  }
  return consumerRequest<MerchantPortalStatus>('GET', '/api/v1/consumer/merchant-portal/status')
}

export async function enterLinkedMerchantPortal(): Promise<MerchantSessionInfo> {
  const res = await consumerRequest<MerchantSessionInfo>('POST', '/api/v1/consumer/merchant-portal/enter')
  saveMerchantToken(res.access_token)
  return res
}

export async function bindAndEnterMerchantPortal(
  email: string,
  password: string,
  bindCurrentWechat = true,
): Promise<MerchantSessionInfo> {
  const res = await consumerRequest<MerchantSessionInfo>('POST', '/api/v1/consumer/merchant-portal/bind', {
    email: email.trim(),
    password,
    bind_current_wechat: bindCurrentWechat,
  })
  saveMerchantToken(res.access_token)
  return res
}

export async function loginMerchantDirect(email: string, password: string): Promise<MerchantSessionInfo> {
  const res = await merchantRequest<MerchantSessionInfo>(
    'POST',
    '/api/v1/merchant/auth/login',
    { email: email.trim(), password },
    false,
  )
  saveMerchantToken(res.access_token)
  return res
}

export async function unbindMerchantPortal(): Promise<void> {
  if (isConsumerLoggedIn()) {
    await consumerRequest<void>('DELETE', '/api/v1/consumer/merchant-portal/bind')
  }
  clearMerchantSession()
}

// --- Merchant Workbench APIs ---

export function fetchMerchantOverview() {
  return merchantRequest<MerchantMobileOverview>('GET', '/api/v1/merchant/mobile/overview')
}

export function fetchMerchantProducts(params: { status?: string; q?: string; limit?: number; offset?: number } = {}) {
  const parts: string[] = []
  if (params.status) parts.push('status=' + encodeURIComponent(params.status))
  if (params.q?.trim()) parts.push('q=' + encodeURIComponent(params.q.trim()))
  parts.push('limit=' + String(params.limit ?? 50))
  parts.push('offset=' + String(params.offset ?? 0))
  return merchantRequest<MerchantPage<MerchantProductItem>>('GET', '/api/v1/merchant/products?' + parts.join('&'))
}

export function fetchMerchantProductSpecs(productId: string) {
  return merchantRequest<MerchantSpecItem[]>('GET', `/api/v1/merchant/products/${encodeURIComponent(productId)}/specs`)
}

export function quickUpdateMerchantProduct(
  productId: string,
  payload: {
    price?: string
    list_price?: string
    stock_quantity?: number
    stock_delta?: number
    expected_stock_quantity?: number
    status?: 'on_sale' | 'off_sale'
    specs?: {
      spec_id: string
      price?: string
      stock_quantity?: number
      stock_delta?: number
      expected_stock_quantity?: number
      is_active?: boolean
    }[]
    reason?: string
  },
) {
  return merchantRequest<MerchantProductItem>(
    'POST',
    `/api/v1/merchant/products/${encodeURIComponent(productId)}/quick-update`,
    payload,
  )
}

export function uploadMerchantProductImage(productId: string, filePath: string): Promise<MerchantProductItem> {
  const access = merchantToken()
  if (!access) return Promise.reject(new MerchantApiError(401, '请先登录商家工作台'))
  return new Promise((resolve, reject) => {
    uni.uploadFile({
      url: API_BASE + `/api/v1/merchant/products/${encodeURIComponent(productId)}/image`,
      filePath,
      name: 'file',
      header: { Authorization: 'Bearer ' + access },
      success(res) {
        let parsed: unknown = null
        try {
          parsed = typeof res.data === 'string' ? JSON.parse(res.data) : res.data
        } catch {
          parsed = null
        }
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(parsed as MerchantProductItem)
        } else {
          reject(new MerchantApiError(res.statusCode, extractMessage(res.statusCode, parsed)))
        }
      },
      fail(err) {
        reject(new Error(err.errMsg || '图片上传失败'))
      },
    })
  })
}

export function fetchMerchantOrders(params: { status?: string; q?: string; limit?: number; offset?: number } = {}) {
  const parts: string[] = []
  if (params.status && params.status !== 'all') parts.push('status=' + encodeURIComponent(params.status))
  if (params.q?.trim()) parts.push('q=' + encodeURIComponent(params.q.trim()))
  parts.push('limit=' + String(params.limit ?? 30))
  parts.push('offset=' + String(params.offset ?? 0))
  return merchantRequest<MerchantPage<MerchantOrderRow>>('GET', '/api/v1/merchant/orders?' + parts.join('&'))
}

export interface MerchantPickupPreview {
  kind: 'order' | 'reservation'
  order_id?: string
  reservation_id?: string
  pickup_code: string
  status: string
  is_paid_online: boolean
  requires_offline_payment_confirm: boolean
  pickup_point_name: string
  recipient_name: string
  recipient_phone: string
  total_amount: string
  items_summary: string
  payment_notice: string
}

export function previewMerchantPickupCode(pickupCode: string) {
  return merchantRequest<MerchantPickupPreview>('POST', '/api/v1/merchant/pickup/preview-code', {
    pickup_code: pickupCode.trim().toUpperCase(),
  })
}

export function verifyMerchantPickupCode(pickupCode: string, confirmOfflinePayment = false) {
  return merchantRequest<{
    kind: string
    order_id?: string
    reservation_id?: string
    pickup_code: string
    pickup_point_name: string
    recipient_name: string
    recipient_phone?: string
    total_amount: string
    verified_at: string
    completed_store_count: number
    offline_payment_confirmed?: boolean
    payment_notice?: string
  }>('POST', '/api/v1/merchant/pickup/verify-code', {
    pickup_code: pickupCode.trim().toUpperCase(),
    confirm_offline_payment: confirmOfflinePayment,
  })
}

export function shipMerchantOrder(orderId: string, carrier: string, trackingNumber?: string) {
  const body: Record<string, string> = { carrier: carrier.trim() }
  if (trackingNumber?.trim()) body.tracking_number = trackingNumber.trim()
  return merchantRequest<MerchantOrderRow>(
    'POST',
    `/api/v1/merchant/orders/${encodeURIComponent(orderId)}/ship`,
    body,
  )
}

// --- Phase M2: Mobile Live Studio APIs ---

export function fetchMerchantLiveSessions(status?: string, limit = 20) {
  const parts = ['limit=' + String(limit)]
  if (status && status !== 'all') parts.push('status=' + encodeURIComponent(status))
  return merchantRequest<MerchantPage<MerchantLiveSessionRow>>(
    'GET',
    '/api/v1/merchant/live/sessions?' + parts.join('&'),
  )
}

export function fetchMerchantLiveSessionDetail(sessionId: string) {
  return merchantRequest<MerchantLiveSessionRow>(
    'GET',
    `/api/v1/merchant/live/sessions/${encodeURIComponent(sessionId)}`,
  )
}

export function createMerchantLiveSession(payload: {
  store_id: string
  title: string
  description?: string
  stream_mode?: 'self_hosted' | 'cloud_cdn' | 'wechat_channels'
  playback_hls_url?: string | null
  product_ids: string[]
  featured_product_id?: string | null
}) {
  return merchantRequest<MerchantLiveSessionRow>('POST', '/api/v1/merchant/live/sessions', payload)
}

export function updateMerchantLiveSession(
  sessionId: string,
  payload: {
    store_id: string
    title: string
    description?: string
    stream_mode?: 'self_hosted' | 'cloud_cdn' | 'wechat_channels'
    playback_hls_url?: string | null
    product_ids: string[]
    featured_product_id?: string | null
  },
) {
  return merchantRequest<MerchantLiveSessionRow>(
    'PUT',
    `/api/v1/merchant/live/sessions/${encodeURIComponent(sessionId)}`,
    payload,
  )
}

export function transitionMerchantLiveSession(
  sessionId: string,
  action: 'publish' | 'unpublish' | 'start' | 'end',
) {
  return merchantRequest<MerchantLiveSessionRow>(
    'POST',
    `/api/v1/merchant/live/sessions/${encodeURIComponent(sessionId)}/${action}`,
    {},
  )
}

export function fetchMerchantLiveRoomState(sessionId: string) {
  return merchantRequest<MerchantLiveRoomState>(
    'GET',
    `/api/v1/merchant/live/sessions/${encodeURIComponent(sessionId)}/room-state`,
  )
}

export function rotateMerchantStreamKey(sessionId: string) {
  return merchantRequest<MerchantLiveStreamConfig>(
    'POST',
    `/api/v1/merchant/live/sessions/${encodeURIComponent(sessionId)}/stream-key/rotate`,
    {},
  )
}

export function setMerchantFeaturedProduct(sessionId: string, productId: string | null) {
  return merchantRequest<{
    session_id: string
    featured_product_id: string | null
    product: MerchantLiveProductBrief | null
  }>(
    'POST',
    `/api/v1/merchant/live/sessions/${encodeURIComponent(sessionId)}/featured-product`,
    { product_id: productId },
  )
}

export function pushMerchantLiveCoupon(sessionId: string, couponId: string | null) {
  return merchantRequest<{
    session_id: string
    active_coupon: MerchantLiveCouponItem | null
  }>(
    'POST',
    `/api/v1/merchant/live/sessions/${encodeURIComponent(sessionId)}/push-coupon`,
    { coupon_id: couponId },
  )
}

export function postMerchantLiveComment(sessionId: string, content: string, isPinned = false) {
  return merchantRequest<MerchantLiveCommentItem>(
    'POST',
    `/api/v1/merchant/live/sessions/${encodeURIComponent(sessionId)}/comments`,
    { content: content.trim(), is_pinned: isPinned },
  )
}

export function deleteMerchantLiveComment(sessionId: string, commentId: string) {
  return merchantRequest<void>(
    'DELETE',
    `/api/v1/merchant/live/sessions/${encodeURIComponent(sessionId)}/comments/${encodeURIComponent(commentId)}`,
  )
}

export function muteMerchantLiveViewer(sessionId: string, userId: string) {
  return merchantRequest<void>(
    'POST',
    `/api/v1/merchant/live/sessions/${encodeURIComponent(sessionId)}/mutes/${encodeURIComponent(userId)}`,
    {},
  )
}

export function unmuteMerchantLiveViewer(sessionId: string, userId: string) {
  return merchantRequest<void>(
    'DELETE',
    `/api/v1/merchant/live/sessions/${encodeURIComponent(sessionId)}/mutes/${encodeURIComponent(userId)}`,
  )
}

// --- Phase M2: Mobile After-Sale Review APIs ---

export function fetchMerchantAfterSales(limit = 30, offset = 0, status: 'all' | 'open' = 'all') {
  return merchantRequest<MerchantPage<MerchantAfterSaleTicket>>(
    'GET',
    `/api/v1/merchant/after-sales?status=${status}&limit=${limit}&offset=${offset}`,
  )
}

export function reviewMerchantAfterSale(
  requestId: string,
  payload: {
    decision: 'approved' | 'rejected'
    note: string
    return_address?: { recipient: string; phone: string; detail: string } | null
  },
) {
  return merchantRequest<MerchantAfterSaleTicket>(
    'POST',
    `/api/v1/merchant/after-sales/${encodeURIComponent(requestId)}/review`,
    payload,
  )
}

export function merchantAfterSaleReturnAction(
  requestId: string,
  payload: {
    action: 'receive' | 'accept' | 'reject'
    note?: string
  },
) {
  return merchantRequest<MerchantAfterSaleTicket>(
    'POST',
    `/api/v1/merchant/after-sales/${encodeURIComponent(requestId)}/return-action`,
    payload,
  )
}

// --- Phase M3: Staff Sub-Roles, Alerts & Directed Onboarding ---

export interface MerchantStaffMember {
  id: string
  user_id: string
  nickname: string
  role: 'owner' | 'host' | 'verifier'
  label: string
  is_owner_account: boolean
  bound_at: string
}

export interface MerchantStaffInviteItem {
  id: string
  code: string
  role: 'host' | 'verifier'
  note: string
  expires_at: string
  created_at: string
}

export interface MerchantStaffOverview {
  merchant_id: string
  business_name: string
  staff: MerchantStaffMember[]
  invites: MerchantStaffInviteItem[]
}

export interface MerchantAlertPrefs {
  notify_new_order: boolean
  notify_pickup_order: boolean
  notify_after_sale: boolean
  notify_low_stock: boolean
  subscribe_quota: number
  wechat_templates: { new_order?: string | null; after_sale?: string | null }
  wechat_subscribe_ready: boolean
}

export interface ConsumerOnboardingDoc {
  id: string
  document_type: 'identity_proof' | 'agriculture_proof' | 'business_license'
  file_name?: string
  mime_type?: string
}

export interface ConsumerOnboardingApp {
  id: string
  entity_type: 'farmer' | 'individual' | 'company'
  legal_name: string
  contact_name: string
  contact_phone: string
  business_address: string
  status: 'draft' | 'submitted' | 'approved' | 'rejected'
  review_note: string | null
  submitted_at: string | null
  documents: ConsumerOnboardingDoc[]
}

export interface ConsumerOnboardingState {
  enabled: boolean
  invited?: boolean
  existing_merchant?: boolean
  qualification_status?: string
  merchant_status?: string
  store_id?: string | null
  store_status?: string | null
  applications: ConsumerOnboardingApp[]
}

export function fetchMerchantStaff() {
  return merchantRequest<MerchantStaffOverview>('GET', '/api/v1/merchant/mobile/staff')
}

export function createMerchantStaffInvite(role: 'host' | 'verifier', note = '', expiresHours = 24) {
  return merchantRequest<MerchantStaffInviteItem>('POST', '/api/v1/merchant/mobile/staff/invites', {
    role,
    note: note.trim(),
    expires_hours: expiresHours,
  })
}

export function revokeMerchantStaffInvite(inviteId: string) {
  return merchantRequest<void>('DELETE', `/api/v1/merchant/mobile/staff/invites/${encodeURIComponent(inviteId)}`)
}

export function updateMerchantStaffRole(bindingId: string, role: 'host' | 'verifier', label?: string) {
  const body: Record<string, string> = { role }
  if (label !== undefined) body.label = label
  return merchantRequest<{ id: string; role: string; label: string }>(
    'POST',
    `/api/v1/merchant/mobile/staff/${encodeURIComponent(bindingId)}/role`,
    body,
  )
}

export function removeMerchantStaffBinding(bindingId: string) {
  return merchantRequest<void>('DELETE', `/api/v1/merchant/mobile/staff/${encodeURIComponent(bindingId)}`)
}

export async function acceptMerchantStaffInvite(code: string): Promise<MerchantSessionInfo> {
  const res = await consumerRequest<MerchantSessionInfo>('POST', '/api/v1/consumer/merchant-portal/accept-staff-invite', {
    code: code.trim().toUpperCase(),
  })
  saveMerchantToken(res.access_token)
  return res
}

export function fetchMerchantAlerts() {
  return merchantRequest<MerchantAlertPrefs>('GET', '/api/v1/merchant/mobile/alerts')
}

export function updateMerchantAlerts(payload: {
  notify_new_order?: boolean
  notify_pickup_order?: boolean
  notify_after_sale?: boolean
  notify_low_stock?: boolean
  subscribe_granted_count?: number
}) {
  return merchantRequest<MerchantAlertPrefs>('POST', '/api/v1/merchant/mobile/alerts', payload)
}

export function fetchConsumerOnboardingState() {
  return consumerRequest<ConsumerOnboardingState>('GET', '/api/v1/consumer/merchant-onboarding')
}

export function unlockConsumerOnboardingInvite(code: string) {
  return consumerRequest<{
    unlocked: boolean
    merchant_id: string
    merchant_status: string
    qualification_status: string
    label: string
  }>('POST', '/api/v1/consumer/merchant-onboarding/unlock-invite', {
    code: code.trim().toUpperCase(),
  })
}

export function createConsumerOnboardingApp(payload: {
  entity_type: 'farmer' | 'individual' | 'company'
  legal_name: string
  contact_name: string
  contact_phone: string
  business_address: string
}) {
  return consumerRequest<ConsumerOnboardingApp>('POST', '/api/v1/consumer/merchant-onboarding', payload)
}

export function submitConsumerOnboardingApp(appId: string) {
  return consumerRequest<ConsumerOnboardingApp>(
    'POST',
    `/api/v1/consumer/merchant-onboarding/${encodeURIComponent(appId)}/submit`,
    {},
  )
}

export function deleteConsumerOnboardingDoc(appId: string, docId: string) {
  return consumerRequest<void>(
    'DELETE',
    `/api/v1/consumer/merchant-onboarding/${encodeURIComponent(appId)}/documents/${encodeURIComponent(docId)}`,
  )
}

export function uploadConsumerOnboardingDoc(
  appId: string,
  documentType: 'identity_proof' | 'agriculture_proof' | 'business_license',
  filePath: string,
): Promise<ConsumerOnboardingDoc> {
  const access = String(uni.getStorageSync('xianlinji:consumer-token:v1') || '')
  if (!access) return Promise.reject(new Error('请先登录消费者微信账号'))
  return new Promise((resolve, reject) => {
    uni.uploadFile({
      url: API_BASE + `/api/v1/consumer/merchant-onboarding/${encodeURIComponent(appId)}/documents`,
      filePath,
      name: 'file',
      formData: { document_type: documentType },
      header: { Authorization: 'Bearer ' + access },
      success(res) {
        let parsed: unknown = null
        try {
          parsed = typeof res.data === 'string' ? JSON.parse(res.data) : res.data
        } catch {
          parsed = null
        }
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(parsed as ConsumerOnboardingDoc)
        } else {
          reject(new Error(extractMessage(res.statusCode, parsed)))
        }
      },
      fail(err) {
        reject(new Error(err.errMsg || '证明材料上传失败'))
      },
    })
  })
}
