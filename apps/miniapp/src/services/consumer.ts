/** Phase 6 consumer API: isolated Bearer audience, private address and order routes. */
import { API_BASE } from './api'

const TOKEN_KEY = 'xianlinji:consumer-token:v1'

export interface ConsumerProfile { id: string; nickname: string }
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
export interface OrderItem {
  id: string
  product_id: string
  name: string
  unit: string
  unit_price: string
  quantity: number
  line_total: string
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
export interface AfterSaleRequest {
  id: string; merchant_order_id: string; status: 'requested'|'approved_pending_refund'|'rejected'
  reason: string; requested_amount: string; created_at: string
  review_note: string | null; reviewed_at: string | null
  refund: RefundView | null; funds_settled: boolean; notice: string
  events: {id: string;action:string;note:string|null;created_at:string}[]
}
export interface StoreOrder {
  id: string
  store_id: string
  store_name: string
  status: string
  subtotal_amount: string
  shipping_carrier?: string | null
  shipping_tracking?: string | null
  shipped_at?: string | null
  completed_at?: string | null
  logistics: LogisticsMilestone[]
  after_sale: AfterSaleRequest | null
  items: OrderItem[]
}
export interface ConsumerOrder {
  id: string
  status: 'pending_payment' | 'cancelled' | 'expired' | 'paid'
  total_amount: string
  created_at: string
  expires_at: string
  recipient_name: string
  recipient_phone: string
  address_text: string
  buyer_note: string | null
  stores: StoreOrder[]
}
export interface Page<T> { items: T[]; total: number; limit: number; offset: number }

export function token() {
  try { return String(uni.getStorageSync(TOKEN_KEY) || '') } catch { return '' }
}
export function logout() { uni.removeStorageSync(TOKEN_KEY) }
export function isLoggedIn() { return !!token() }

async function request<T>(method: 'GET'|'POST'|'PUT'|'DELETE', path: string, body?: unknown, authorized = true): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type':'application/json' }
  if (authorized) {
    const access = token()
    if (!access) throw new Error('请先登录消费者账号')
    headers.Authorization = 'Bearer ' + access
  }
  return new Promise((resolve,reject)=>{
    uni.request({
      url: API_BASE + path, method, header: headers, data: body as Record<string, any> | undefined, timeout: 12000,
      success(res) {
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data as T)
        } else {
          const data = res.data as {detail?: unknown}|undefined
          const detail = typeof data?.detail === 'string' ? data.detail : ''
          if (res.statusCode === 401 && authorized) logout()
          reject(new Error(detail || '请求失败（HTTP ' + res.statusCode + '）'))
        }
      },
      fail(err) { reject(new Error(err.errMsg || '网络连接失败')) }
    })
  })
}
type AuthResult = { access_token: string; expires_in: number }
function saveAuth(result: AuthResult) {
  uni.setStorageSync(TOKEN_KEY, result.access_token)
}
export async function loginDeveloper(email: string, password: string) {
  const result = await request<AuthResult>('POST','/api/v1/consumer/auth/dev-login',{email,password},false)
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
export function fetchAddresses() { return request<Address[]>('GET','/api/v1/consumer/addresses') }
export function addAddress(body: AddressForm) { return request<Address>('POST','/api/v1/consumer/addresses',body) }
export function updateAddress(id: string, body: AddressForm) { return request<Address>('PUT','/api/v1/consumer/addresses/'+encodeURIComponent(id),body) }
export function deleteAddress(id: string) { return request<void>('DELETE','/api/v1/consumer/addresses/'+encodeURIComponent(id)) }
export function createOrder(body: { client_request_id:string; address_id:string; items:{product_id:string;quantity:number}[];buyer_note?:string }) {
  return request<ConsumerOrder>('POST','/api/v1/consumer/orders',body)
}
export function fetchOrders(limit = 20, offset = 0) {
  return request<Page<ConsumerOrder>>('GET','/api/v1/consumer/orders?limit=' + encodeURIComponent(String(limit)) + '&offset=' + encodeURIComponent(String(offset)))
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
export function requestAfterSale(childId: string, reason: string) {
  return request<AfterSaleRequest>('POST','/api/v1/consumer/merchant-orders/'+encodeURIComponent(childId)+'/after-sale',{reason})
}
export function confirmDelivery(id: string) {
  return request<ConsumerOrder>('POST','/api/v1/consumer/merchant-orders/'+encodeURIComponent(id)+'/confirm-receipt')
}
export function newRequestId() {
  // Request identifiers are deduplication keys, not authentication secrets.
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, c=>{
    const n = Math.floor(Math.random()*16)
    return (c === 'x' ? n : (n & 3) | 8).toString(16)
  })
}
