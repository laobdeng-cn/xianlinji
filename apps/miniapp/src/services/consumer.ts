/** Phase 6 consumer API: isolated Bearer audience, private address and order routes. */
import { API_BASE } from './api'
import type { OrderFilter } from './order-list'

const TOKEN_KEY = 'xianlinji:consumer-token:v1'

export interface ConsumerProfile {
  id: string; nickname: string; gender?: string | null; birthday?: string | null
  region?: string | null; bio?: string | null; avatar_url?: string | null
}
export interface Address {
  id: string
  recipient_name: string
  recipient_phone: string
  province: string
  city: string
  district: string
  detail: string
  is_default: boolean
}
export type AddressForm = Omit<Address, 'id'>
export interface ProductBatchTrace { id: string; code: string; origin: string; growing: string; harvested_on: string | null }
export interface OrderItem {
  id: string
  points_discount?: number
  coupon_discount?: number
  trace_batches?: (ProductBatchTrace & { quantity: number })[]
  product_id: string
  spec_id?: string | null
  spec_label?: string | null
  name: string
  unit: string
  unit_price: string
  quantity: number
  line_total: string
  refundable_quantity: number
  review_submitted?: boolean
  shipped_quantity?: number | null
}
export interface LogisticsMilestone {
  id: string; event_type: string; description: string; created_at: string; source: string
}
export interface RefundView {
  id: string; out_refund_no: string; amount: string
  status: 'submitting'|'processing'|'succeeded'|'closed'|'abnormal'|'verification_required'
  exception_code: string | null
  requested_at: string | null; verified_at: string | null
  events: {id:string;source:string;action:string;created_at:string}[]
  funds_settled: boolean
}
export type AfterSaleKind = 'refund_only' | 'return_refund'
export interface ReturnAddress { recipient: string; phone: string; detail: string }
export interface AfterSaleRequest {
  id: string; merchant_order_id: string; status: 'requested'|'awaiting_return'|'return_in_transit'|'return_received'|'approved_pending_refund'|'rejected'
  kind?: AfterSaleKind; return_address?: ReturnAddress | null; return_waybill?: { carrier: string; number: string } | null
  return_tracking?: LogisticsMilestone[]
  reason: string; requested_amount: string; created_at: string
  points_return?: number
  scope: 'items' | 'whole_order'
  items: { order_item_id: string; name: string; unit: string; quantity: number; amount: string }[]
  review_note: string | null; reviewed_at: string | null
  refund: RefundView | null; funds_settled: boolean; notice: string
  events: {id: string;action:string;note:string|null;created_at:string}[]
}
export interface DeliveryWindow { id: string; starts_at: string; ends_at: string }
export type CheckoutDeliveryIssue = 'address_out_of_range' | 'slot_unavailable' | 'no_slots' | 'delivery_paused'
export interface PickupPointBrief {
  id: string
  name: string
  district: string
  address: string
  pickup_hours: string
  contact_name: string
  contact_phone: string
}
export interface StoreQuote {
  store_id: string; store_name: string; mode: 'local' | 'legacy' | 'express' | 'pickup'
  subtotal_amount: string; delivery_fee: string; slots: DeliveryWindow[]
  free_shipping_threshold?: string | null
  free_shipping_applied?: boolean
  points_discount?: number
  selected_slot_id: string | null
  delivery_issue?: CheckoutDeliveryIssue | null
  lines?: { product_id: string; spec_id?: string | null; spec_label?: string | null; name: string; unit_price: string }[]
}
export interface CheckoutQuote {
  stores: StoreQuote[]; goods_amount: string; delivery_amount: string | null; total_amount: string | null
  quote_token: string | null; expires_at: string | null
  points_limit?: number; points_applied?: number
  coupon_discount?: number; coupon_id?: string | null
  coupon_points_stackable?: boolean
  wallet_balance_cents?: number
  wallet_applied_cents?: number
  cash_payable_amount?: string | null
  fulfillment_mode?: 'delivery' | 'pickup'
  pickup_point?: PickupPointBrief | null
}
export interface CheckoutDraft {
  address_id?: string | null
  fulfillment_mode?: 'delivery' | 'pickup'
  pickup_point_id?: string | null
  pickup_contact_name?: string
  pickup_contact_phone?: string
  use_wallet?: boolean
  items: { product_id: string; spec_id?: string | null; quantity: number }[]
  delivery_slots?: Record<string, string>
  points_to_use?: number
  coupon_id?: string
}

export function deliveryWindowLabel(slot: DeliveryWindow): string {
  // Use Beijing local time independently of the device timezone.
  const local = (value: string) => new Date(new Date(value).getTime() + 8 * 60 * 60 * 1000)
    .toISOString().slice(5, 16).replace('T', ' ')
  const start = local(slot.starts_at)
  const end = local(slot.ends_at)
  return start + '–' + (start.slice(0, 5) === end.slice(0, 5) ? end.slice(6) : end)
}

export interface StoreOrder {
  id: string
  store_id: string
  store_name: string
  status: string
  subtotal_amount: string
  points_discount?: number
  coupon_discount?: number
  delivery_fee: string
  delivery_slot: DeliveryWindow | null
  shipping_carrier?: string | null
  shipping_tracking?: string | null
  shipped_at?: string | null
  completed_at?: string | null
  shipment_reminded_at?: string | null
  receipt_due_at?: string | null
  receipt_extended_at?: string | null
  logistics: LogisticsMilestone[]
  after_sale: AfterSaleRequest | null
  after_sales: AfterSaleRequest[]
  after_sale_count: number
  after_sale_options: { in_progress: boolean; whole_order_available: boolean; items_available: boolean; fulfillment_skipped: boolean }
  items: OrderItem[]
}
export interface ConsumerOrder {
  id: string
  status: 'pending_payment' | 'cancelled' | 'expired' | 'paid'
  total_amount: string
  points_applied?: number
  coupon_discount?: number
  wallet_applied_cents?: number
  cash_payable_amount?: string | null
  created_at: string
  expires_at: string
  paid_at?: string | null
  payment_method?: 'wechat' | 'wallet' | 'wallet_wechat' | null
  payment_pending_confirmation?: boolean
  payment_requires_review?: boolean
  refund_amount?: string | null
  fulfillment_mode?: 'delivery' | 'pickup'
  pickup_point_name?: string | null
  pickup_point_address?: string | null
  pickup_hours?: string | null
  pickup_code?: string | null
  pickup_verified_at?: string | null
  recipient_name: string
  recipient_phone: string
  address_text: string
  buyer_note: string | null
  stores: StoreOrder[]
}
export interface Page<T> { items: T[]; total: number; limit: number; offset: number }

export interface CheckoutProblem { code: string; store_id?: string; product_id?: string }

export function token() {
  try { return String(uni.getStorageSync(TOKEN_KEY) || '') } catch { return '' }
}
function clearSession() { uni.removeStorageSync(TOKEN_KEY) }
export function isLoggedIn() { return !!token() }

export class ConsumerApiError extends Error {
  constructor(public status: number, message: string, public code = '', public checkout?: CheckoutProblem) { super(message) }
}

export function policyConfirmationRequired(reason: unknown) {
  return reason instanceof ConsumerApiError && reason.code === 'consumer_policy_required'
}

let promptedToken = ''
function promptPolicyUpdate(access: string) {
  const route = getCurrentPages().slice(-1)[0]?.route
  if (promptedToken === access || route === 'pages/auth/login' || route === 'pages/checkout/index') return
  promptedToken = access
  uni.navigateTo({
    url:'/pages/auth/login?policy=1',
    fail: () => { promptedToken = '' },
  })
}

export function consumerResponseError(status: number, payload: unknown, access = '') {
  const data = payload as { detail?: unknown; checkout?: CheckoutProblem } | undefined
  const raw = data?.detail
  const problem = raw && typeof raw === 'object' ? raw as { code?: string; message?: string } : undefined
  const message = typeof raw === 'string' ? raw : problem?.message
  if (access && token() === access) {
    if (status === 401) clearSession()
    if (problem?.code === 'consumer_policy_required') promptPolicyUpdate(access)
  }
  const checkout = typeof data?.checkout?.code === 'string' ? data.checkout : undefined
  return new ConsumerApiError(status, message || '请求失败（HTTP ' + status + '）', problem?.code, checkout)
}

export async function request<T>(method: 'GET'|'POST'|'PUT'|'DELETE', path: string, body?: unknown, authorized = true,
  timeout = 12000, extraHeaders?: Record<string, string>): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type':'application/json', ...extraHeaders }
  const access = authorized ? token() : ''
  if (authorized) {
    if (!access) throw new Error('请先登录消费者账号')
    headers.Authorization = 'Bearer ' + access
  }
  return new Promise((resolve,reject)=>{
    uni.request({
      url: API_BASE + path, method, header: headers, data: body as Record<string, any> | undefined, timeout,
      success(res) {
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data as T)
        } else {
          reject(consumerResponseError(res.statusCode, res.data, access))
        }
      },
      fail(err) { reject(new Error(err.errMsg || '网络连接失败')) }
    })
  })
}
export async function logout() {
  const access = token()
  if (!access) return
  try {
    await request<void>('POST', '/api/v1/consumer/auth/logout')
  } catch (reason) {
    if (!(reason instanceof ConsumerApiError && reason.status === 401)) throw reason
  }
  if (token() === access) clearSession()
}

export type ConsumerPolicyKind = 'terms' | 'privacy'
export interface ConsumerPolicyDocument {
  kind: ConsumerPolicyKind
  version: string
  title: string
  body: string
  effective_at: string
}
export type ConsumerPolicyVersions = Partial<Record<ConsumerPolicyKind, string>>
export interface ConsumerPolicyStatus {
  documents: ConsumerPolicyDocument[]
  records: { kind: ConsumerPolicyKind; version: string; accepted_at: string }[]
  required: boolean
}
export function fetchConsumerPolicies() {
  return request<ConsumerPolicyDocument[]>('GET', '/api/v1/consumer/policies', undefined, false)
}
export function fetchConsumerPolicy(kind: ConsumerPolicyKind, version: string) {
  return request<ConsumerPolicyDocument>('GET', '/api/v1/consumer/policies/' + kind + '/' + encodeURIComponent(version), undefined, false)
}
export function fetchPolicyConsent() {
  return request<ConsumerPolicyStatus>('GET', '/api/v1/consumer/policies/consent')
}
export async function acceptConsumerPolicies(versions: ConsumerPolicyVersions) {
  const result = await request<ConsumerPolicyStatus>('POST', '/api/v1/consumer/policies/consent', { versions })
  if (!result.required) promptedToken = ''
  return result
}

type AuthResult = { access_token: string; expires_in: number }
function saveAuth(result: AuthResult) {
  uni.setStorageSync(TOKEN_KEY, result.access_token)
}
export function replaceAuthToken(accessToken: string) {
  uni.setStorageSync(TOKEN_KEY, accessToken)
}

export interface ConsumerPhoneStatus { enabled: boolean; phone: string | null; verified_at: string | null }
type PhoneChallenge = { challenge_id: string; expires_in: number; resend_after: number }
const authPhone = '/api/v1/consumer/auth/phone'
const myPhone = '/api/v1/consumer/me/phone'
export const validConsumerPhone = (value: string) => /^1[3-9][0-9]{9}$/.test(value)
export const consumerPhoneAvailable = () => request<{ enabled: boolean }>('GET', authPhone, undefined, false)
export const fetchConsumerPhone = () => request<ConsumerPhoneStatus>('GET', myPhone)
export const sendPhoneLoginCode = (phone: string) => request<PhoneChallenge>('POST', authPhone + '/code', { phone }, false)
export async function loginByPhone(phone: string, challenge_id: string, code: string) {
  saveAuth(await request<AuthResult>('POST', authPhone, { phone, challenge_id, code }, false))
}
export const sendCurrentPhoneCode = () => request<PhoneChallenge>('POST', myPhone + '/current/code')
export const verifyCurrentPhone = (challenge_id: string, code: string) =>
  request<void>('POST', myPhone + '/current/verify', { challenge_id, code })
export const sendPhoneBindCode = (phone: string, current_challenge_id?: string) =>
  request<PhoneChallenge>('POST', myPhone + '/new/code', { phone, current_challenge_id })
export async function bindConsumerPhone(phone: string, challenge_id: string, code: string, current_challenge_id?: string) {
  const access = token()
  const result = await request<AuthResult & ConsumerPhoneStatus>('POST', myPhone, { phone, challenge_id, code, current_challenge_id })
  if (token() !== access) throw new Error('账号已切换，请重新打开账号与安全')
  saveAuth(result)
  return result
}
export async function loginDeveloper(email: string, password: string) {
  if (!import.meta.env.DEV) throw new Error('仅本地开发可使用测试账号登录')
  const result = await request<AuthResult>('POST','/api/v1/consumer/auth/dev-login',{email,password},false)
  saveAuth(result)
}
export async function loginStorefrontTest(passcode?: string) {
  if (import.meta.env.VITE_STOREFRONT_PREVIEW !== '1' || import.meta.env.VITE_STOREFRONT_TEST_LOGIN !== '1') {
    throw new Error('当前版本未开放测试登录')
  }
  const headers: Record<string, string> = { 'X-Xianlinji-Storefront-Preview': '1' }
  if (passcode?.trim()) headers['X-Xianlinji-Preview-Passcode'] = passcode.trim()
  const result = await request<AuthResult>('POST', '/api/v1/consumer/auth/storefront-test', {}, false, 12000, headers)
  saveAuth(result)
}
export async function loginWechat() {
  // Only an actual WeChat mini-program (with an AppID and server AppSecret) can authenticate.
  // #ifdef MP-WEIXIN
  const code: string = await new Promise((resolve,reject)=>{
    uni.login({
      provider:'weixin',
      success(res) { if (res.code) resolve(res.code); else reject(new Error('未获取到微信登录凭证')) },
      fail(err) { reject(new Error(err.errMsg || '微信登录失败')) }
    })
  })
  const result = await request<AuthResult>('POST','/api/v1/consumer/auth/wechat',{code},false)
  saveAuth(result)
  // #endif
  // #ifndef MP-WEIXIN
  throw new Error('请在微信小程序内使用微信登录；浏览器可使用本机开发测试账号')
  // #endif
}
export function fetchMe() { return request<ConsumerProfile>('GET','/api/v1/consumer/me') }
export type ProfileDraft = { nickname: string; gender: string | null; birthday: string | null; region: string | null; bio: string | null }
export function updateConsumerProfile(body: ProfileDraft, avatar?: string) {
  if (!avatar) return request<ConsumerProfile>('PUT', '/api/v1/consumer/me', body)
  const access = token()
  if (!access) return Promise.reject(new Error('请先登录'))
  return new Promise<ConsumerProfile>((resolve,reject) => uni.uploadFile({
    url:API_BASE + '/api/v1/consumer/me/avatar', filePath:avatar, name:'avatar',
    header:{ Authorization:'Bearer ' + access }, formData:{ data:JSON.stringify(body) }, timeout:30000,
    success(result) {
      try {
        const data = JSON.parse(result.data)
        if (result.statusCode === 200) return resolve(data)
        reject(new Error(typeof data.detail === 'string' ? data.detail : '保存失败，请检查个人资料'))
      } catch { reject(new Error('头像保存失败，请重试')) }
    },
    fail: () => reject(new Error('上传头像失败，请检查网络再重试')),
  }))
}
export function downloadConsumerPhoto(path: string) {
  if (!path.startsWith('/api/v1/consumer/')) return Promise.reject(new Error('图片路径无效'))
  return new Promise<string>((resolve,reject) => uni.downloadFile({
    url:API_BASE + path, header:{ Authorization:'Bearer ' + token() },
    success: result => result.statusCode === 200 ? resolve(result.tempFilePath) : reject(new Error('图片不可查看')),
    fail:reject,
  }))
}
export function fetchPilotLiveDetail<T>(id: string) {
  return request<T>('GET', '/api/v1/live/sessions/' + encodeURIComponent(id) + '/pilot-preview')
}
export function fetchAddresses() { return request<Address[]>('GET','/api/v1/consumer/addresses') }
export function addAddress(body: AddressForm) { return request<Address>('POST','/api/v1/consumer/addresses',body) }
export function updateAddress(id: string, body: AddressForm) { return request<Address>('PUT','/api/v1/consumer/addresses/'+encodeURIComponent(id),body) }
export function deleteAddress(id: string) { return request<void>('DELETE','/api/v1/consumer/addresses/'+encodeURIComponent(id)) }
export function fetchCheckoutQuote(body: CheckoutDraft) {
  return request<CheckoutQuote>('POST', '/api/v1/consumer/checkout/quote?include_delivery_issues=true', body)
}
export function createOrder(body: CheckoutDraft & { client_request_id: string; buyer_note?: string; quote_token?: string; from_cart?: boolean; promotion_tokens?: Record<string, string>; live_tokens?: Record<string, string> }) {
  return request<ConsumerOrder>('POST','/api/v1/consumer/orders',body)
}
export function fetchOrders(limit = 20, offset = 0, keyword = '') {
  const search = keyword.trim()
  return request<Page<ConsumerOrder>>('GET','/api/v1/consumer/orders?limit=' + encodeURIComponent(String(limit))
    + '&offset=' + encodeURIComponent(String(offset)) + (search ? '&q=' + encodeURIComponent(search) : ''))
}
export interface OrderFeedPage {
  items: ConsumerOrder[]
  counts: Record<OrderFilter, number>
  next_before_order_id: string | null
}
// 仅订单列表使用 compact 模式（通过查询参数传递以兼容拒绝多余正文字段的既有后端，仅返回每店最新一条物流并省略售后/退货/退款历史事件）；订单详情仍通过 fetchOrder 请求完整记录。
export function fetchOrderFeed(body: {
  filter: OrderFilter; q: string; limit: number; before_order_id?: string; reviewed_item_ids: string[]
}) {
  return request<OrderFeedPage>('POST', '/api/v1/consumer/orders/feed?compact=true', body)
}
export function fetchOrderCounts() {
  return request<Record<'pending_payment' | 'shipped', number>>('GET', '/api/v1/consumer/orders/counts')
}
export function fetchOrder(id: string) { return request<ConsumerOrder>('GET','/api/v1/consumer/orders/'+encodeURIComponent(id)) }
export function cancelOrder(id: string) { return request<ConsumerOrder>('POST','/api/v1/consumer/orders/'+encodeURIComponent(id)+'/cancel') }

export interface PaymentParameters {
  timeStamp: string
  nonceStr: string
  package: string
  signType: 'RSA'
  paySign: string
}
export function paymentCapabilities() {
  return request<{ wechat_pay_enabled: boolean }>('GET','/api/v1/payments/capabilities', undefined, false)
}
export function prepareWechatPayment(id: string) {
  return request<PaymentParameters>('POST','/api/v1/consumer/orders/'+encodeURIComponent(id)+'/wechat-prepay')
}
export function refreshOrderPaymentStatus(id: string) {
  return request<{ order: ConsumerOrder; retry_after_seconds: number }>(
    'POST', '/api/v1/consumer/orders/' + encodeURIComponent(id) + '/payment-status/refresh', undefined, true, 25000,
  )
}
export type AfterSaleSelection = { order_item_id: string; quantity: number }
export function requestAfterSale(childId: string, reason: string, clientRequestId: string, items?: AfterSaleSelection[], kind: AfterSaleKind = 'refund_only') {
  return request<AfterSaleRequest>('POST','/api/v1/consumer/merchant-orders/'+encodeURIComponent(childId)+'/after-sale',{
    reason, client_request_id: clientRequestId, items, kind,
  })
}
function afterSaleCasePath(childId: string, caseId: string) {
  return '/api/v1/consumer/merchant-orders/' + encodeURIComponent(childId) + '/after-sale/' + encodeURIComponent(caseId)
}
export function fetchAfterSaleCase(childId: string, caseId: string) {
  return request<AfterSaleRequest>('GET', afterSaleCasePath(childId, caseId))
}
export function submitReturnWaybill(childId: string, caseId: string, carrier: string, number: string) {
  return request<AfterSaleRequest>('PUT', afterSaleCasePath(childId, caseId) + '/return-waybill', { carrier, number })
}
export function fetchReturnTracking(childId: string, caseId: string) {
  return request<{
    request_id: string
    return_waybill: { carrier: string; number: string } | null
    items: LogisticsMilestone[]
    tracking_type: 'carrier_verified' | 'waybill_reported_not_carrier_verified'
  }>('GET', afterSaleCasePath(childId, caseId) + '/return-tracking')
}
export function refreshReturnTracking(childId: string, caseId: string) {
  return request<{
    request_id: string
    return_waybill: { carrier: string; number: string } | null
    items: LogisticsMilestone[]
    tracking_type: 'carrier_verified' | 'waybill_reported_not_carrier_verified'
    refresh: 'manual' | 'recent' | 'unavailable' | 'updated'
  }>('POST', afterSaleCasePath(childId, caseId) + '/return-tracking/refresh')
}
export function fetchAfterSales(childId: string, offset: number) {
  return request<{ items: AfterSaleRequest[]; total: number }>(
    'GET','/api/v1/consumer/merchant-orders/'+encodeURIComponent(childId)+'/after-sale?offset='+offset,
  )
}
export function confirmDelivery(id: string) {
  return request<ConsumerOrder>('POST','/api/v1/consumer/merchant-orders/'+encodeURIComponent(id)+'/confirm-receipt')
}
export function refreshCarrierTracking(id: string) {
  return request<{ items: LogisticsMilestone[]; refresh: 'manual'|'recent'|'unavailable'|'updated' }>(
    'POST', '/api/v1/consumer/merchant-orders/' + encodeURIComponent(id) + '/logistics/refresh')
}
export function remindShipment(id: string) {
  return request<{ status: 'already_reminded'|'reminded'; reminded_at: string }>(
    'POST', '/api/v1/consumer/merchant-orders/' + encodeURIComponent(id) + '/remind-shipment')
}
export function extendDeliveryReceipt(id: string) {
  return request<{ receipt_due_at: string; receipt_extended_at: string }>(
    'POST', '/api/v1/consumer/merchant-orders/' + encodeURIComponent(id) + '/extend-receipt')
}
export function newRequestId() {
  // Request identifiers are deduplication keys, not authentication secrets.
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, c=>{
    const n = Math.floor(Math.random()*16)
    return (c === 'x' ? n : (n & 3) | 8).toString(16)
  })
}

export type PromotionStatus = 'not_applied' | 'pending' | 'approved' | 'rejected' | 'disabled'
export interface PromotionProfile { status: PromotionStatus; review_note?: string | null }
export interface PromotionProduct {
  product_id: string; name: string; store_name: string; price: string | number; rate_bps: number; ref: string | null
}
export interface CommissionEvent {
  id: string; kind: 'earned' | 'reversed'; amount: string; product_name: string; store_name: string; created_at: string
}
export interface CommissionPage {
  items: CommissionEvent[]; total: number; pending_amount: string
}
const AFFILIATE = '/api/v1/consumer/affiliate'
export function fetchPromotionProfile() { return request<PromotionProfile>('GET', AFFILIATE + '/profile') }
export function applyForPromotion() { return request<PromotionProfile>('POST', AFFILIATE + '/profile') }
export function fetchPromotionProducts(offset = 0) {
  return request<{ items: PromotionProduct[]; total: number }>('GET', AFFILIATE + '/products?limit=20&offset=' + offset)
}
export function createPromotionLink(productId: string) {
  return request<{ ref: string }>('POST', AFFILIATE + '/products/' + encodeURIComponent(productId) + '/link')
}
export function fetchCommissionLedger(offset = 0) {
  return request<CommissionPage>('GET', AFFILIATE + '/ledger?limit=20&offset=' + offset)
}
export function registerPromotionVisit(productId: string, ref: string) {
  return request<{ token: string | null; expires_at: string | null }>('POST', '/api/v1/affiliate/visit', {
    product_id: productId, ref,
  }, false, 2500)
}


export function registerLiveVisit(productId: string, sessionId: string) {
  return request<{ token: string | null; expires_at: string | null }>('POST', '/api/v1/live/visit', {
    product_id: productId, session_id: sessionId,
  }, false, 2500)
}

export type WithdrawalStatus = 'requested' | 'approved' | 'processing' | 'payout_pending' | 'paid' | 'rejected' | 'cancelled'
export interface CommissionBalance {
  pending_amount: string; held_amount: string; available_amount: string
  reserved_amount: string; paid_amount: string; shortfall_amount: string; settlement_days: number
}
export interface Withdrawal {
  id: string; amount: string; status: WithdrawalStatus; created_at: string
  payout_reference: string | null; paid_at: string | null; payout_mode?: 'sandbox' | 'wechat_transfer' | null
}
export interface WithdrawalDetail extends Withdrawal {
  events: { id: string; action: string; note: string | null; created_at: string }[]
}

export function fetchCommissionBalance() { return request<CommissionBalance>('GET', AFFILIATE + '/balance') }
export function fetchWithdrawals(offset = 0) {
  return request<{ items: Withdrawal[]; total: number }>('GET', AFFILIATE + '/withdrawals?limit=20&offset=' + offset)
}
export function applyWithdrawal(amount: string, client_request_id: string) {
  return request<Withdrawal>('POST', AFFILIATE + '/withdrawals', { amount, client_request_id })
}
export function fetchWithdrawal(id: string) {
  return request<WithdrawalDetail>('GET', AFFILIATE + '/withdrawals/' + encodeURIComponent(id))
}
export function cancelWithdrawal(id: string) {
  return request<Withdrawal>('POST', AFFILIATE + '/withdrawals/' + encodeURIComponent(id) + '/cancel')
}
