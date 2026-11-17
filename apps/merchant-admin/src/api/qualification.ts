import { reactive } from 'vue'
import { ApiError, merchantSession, type QualificationStatus } from './merchant'
import type { Page } from './catalog'
import type { MerchantProduct, ProductReviewEvent, ProductReviewStatus } from './merchant'

export interface RefundView {
  id:string;out_refund_no:string;amount:string
  status:'submitting'|'processing'|'succeeded'|'closed'|'abnormal'|'verification_required'
  exception_code:string|null;requested_at:string|null;verified_at:string|null;funds_settled:boolean
  events:{id:string;source:string;action:string;created_at:string}[]
}
export interface RefundQueueRow {
  request_id:string;merchant_order_id:string;store_name:string;requested_amount:string
  reviewed_at:string|null;refund:RefundView|null
}
export interface RefundQueue {items:RefundQueueRow[];total:number;limit:number;offset:number}
export interface RefundSubmit {refund:RefundView;note:string}

export interface PaymentAnomaly {
 id:string; status:string; total_amount:string; created_at:string
 payment_initiated:boolean; exception_code:string|null
}
export interface PaymentAnomalyList {
 items:PaymentAnomaly[];total:number
 unlinked_notifications:{id:string;event_id:string;reason:string|null;created_at:string}[]
 note:string
}
export interface PaymentAnomalyDetail extends PaymentAnomaly {
 investigations:{id:string;remote_state:string;result:string;created_at:string}[]
 notifications:{id:string;event_id:string;outcome:string;reason:string|null;created_at:string}[]
}
export interface PaymentRecheck {order_id:string;remote_state:string;result:string;warning:string}
export type EntityType = 'company' | 'sole_proprietor' | 'farmer'
export type ApplicationStatus = 'draft' | 'submitted' | 'approved' | 'rejected'
export type DocumentType = 'business_license' | 'agriculture_proof' | 'identity_proof'
export interface QualificationForm {
  entity_type: EntityType; legal_name: string; registration_number: string | null
  contact_name: string; contact_phone: string; business_address: string
}
export interface QualificationDocument {
  id: string; document_type: DocumentType; original_filename: string; size_bytes: number; mime_type: string
}
export interface QualificationApplication extends QualificationForm {
  id: string; merchant_id: string; status: ApplicationStatus; submitted_at: string | null
  reviewed_at: string | null; review_note: string | null; documents: QualificationDocument[]
}
export interface QualificationState { qualification_status: QualificationStatus; applications: QualificationApplication[] }
export interface QueueItem { id: string; merchant_id: string; business_name: string; legal_name: string; entity_type: EntityType; status: ApplicationStatus; submitted_at: string | null }
export interface ProductQueueItem { id: string; name: string; store_name: string; merchant_name: string; review_status: ProductReviewStatus; submitted_at: string | null }
export interface ProductReviewDetail { product: MerchantProduct; store_name: string; merchant_name: string; qualification_status: QualificationStatus }

const ADMIN_KEY = 'xianlinji.platform.access'
export const platformSession = reactive({ token: sessionStorage.getItem(ADMIN_KEY) || '', email: '' })
export function setPlatformToken(token: string) { sessionStorage.setItem(ADMIN_KEY, token); platformSession.token = token }
export function clearPlatformToken() { sessionStorage.removeItem(ADMIN_KEY); platformSession.token = ''; platformSession.email = '' }

async function request<T>(path: string, scope: 'merchant' | 'platform', options: RequestInit = {}): Promise<T> {
  const token = scope === 'merchant' ? merchantSession.token : platformSession.token
  const headers = new Headers(options.headers)
  headers.set('Accept', 'application/json')
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  if (token) headers.set('Authorization', `Bearer ${token}`)
  let response: Response
  try { response = await fetch(`/api/v1/${scope}${path}`, { ...options, headers }) }
  catch { throw new ApiError(0, '无法连接后端，请确认 FastAPI 正在 127.0.0.1:8000 运行。') }
  if (!response.ok) {
    const body = await response.json().catch(() => ({})) as { detail?: string | { msg?: string }[] }
    const message = typeof body.detail === 'string' ? body.detail : Array.isArray(body.detail)
      ? body.detail.map((item) => item.msg || '字段校验失败').join('；') : `请求失败（HTTP ${response.status}）`
    if (scope === 'platform' && response.status === 401 && platformSession.token) clearPlatformToken()
    throw new ApiError(response.status, message)
  }
  if (response.status === 204) return undefined as T
  return await response.json() as T
}

async function download(path: string, scope: 'merchant' | 'platform', filename: string) {
  const token = scope === 'merchant' ? merchantSession.token : platformSession.token
  const response = await fetch(`/api/v1/${scope}${path}`, { headers: { Authorization: `Bearer ${token}` } })
  if (!response.ok) throw new ApiError(response.status, `下载失败（HTTP ${response.status}）`)
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  try { const link = document.createElement('a'); link.href = url; link.download = filename; link.click() }
  finally { window.setTimeout(() => URL.revokeObjectURL(url), 3000) }
}

export const qualificationApi = {
  mine: () => request<QualificationState>('/qualification', 'merchant'),
  create: (data: QualificationForm) => request<QualificationApplication>('/qualification', 'merchant', { method: 'POST', body: JSON.stringify(data) }),
  upload: (id: string, type: DocumentType, file: File) => {
    const body = new FormData(); body.set('document_type', type); body.set('file', file)
    return request<QualificationDocument>(`/qualification/${id}/documents`, 'merchant', { method: 'POST', body })
  },
  removeDocument: (id: string, docId: string) => request<void>(`/qualification/${id}/documents/${docId}`, 'merchant', { method: 'DELETE' }),
  submit: (id: string) => request<QualificationApplication>(`/qualification/${id}/submit`, 'merchant', { method: 'POST' }),
  downloadOwn: (id: string, doc: QualificationDocument) => download(`/qualification/${id}/documents/${doc.id}`, 'merchant', doc.original_filename),
}

export const platformApi = {
  refundQueue: () => request<RefundQueue>('/refunds','platform'),
  refundDetail: (id:string) => request<{id:string;reason:string;refund:RefundView|null;funds_settled:boolean}>('/refunds/'+id,'platform'),
  submitRefund: (id:string) => request<RefundSubmit>('/refunds/'+id+'/submit','platform',{method:'POST'}),
  queryRefund: (id:string) => request<RefundView>('/refunds/'+id+'/recheck','platform',{method:'POST'}),
  paymentAnomalies:() => request<PaymentAnomalyList>('/payment-anomalies','platform'),
  paymentAnomalyDetail:(id:string) => request<PaymentAnomalyDetail>(`/payment-anomalies/${id}`,'platform'),
  paymentRecheck:(id:string) => request<PaymentRecheck>(`/payment-anomalies/${id}/recheck`,'platform',{method:'POST'}),
  login: (email: string, password: string) => request<{ access_token: string }>('/auth/login', 'platform', { method: 'POST', body: JSON.stringify({ email, password }) }),
  me: () => request<{ email: string; role: string }>('/me', 'platform'),
  queue: (status: ApplicationStatus | 'all') => request<Page<QueueItem>>(`/verifications?status=${status}`, 'platform'),
  detail: (id: string) => request<QualificationApplication>(`/verifications/${id}`, 'platform'),
  review: (id: string, decision: 'approved' | 'rejected', note: string) => request<QualificationApplication>(`/verifications/${id}/review`, 'platform', { method: 'POST', body: JSON.stringify({ decision, note }) }),
  download: (id: string, doc: QualificationDocument) => download(`/verifications/${id}/documents/${doc.id}`, 'platform', doc.original_filename),
  products: (status: ProductReviewStatus | 'all') => request<Page<ProductQueueItem>>(`/products?status=${status}`, 'platform'),
  productDetail: (id: string) => request<ProductReviewDetail>(`/products/${id}`, 'platform'),
  productHistory: (id: string) => request<ProductReviewEvent[]>(`/products/${id}/events`, 'platform'),
  reviewProduct: (id: string, decision: 'approved' | 'rejected', note: string) => request<MerchantProduct>(`/products/${id}/review`, 'platform', { method: 'POST', body: JSON.stringify({ decision, note }) }),
  productImage: async (id: string) => {
    const response = await fetch(`/api/v1/platform/products/${id}/image`, { headers: { Authorization: `Bearer ${platformSession.token}` } })
    if (!response.ok) throw new ApiError(response.status, `图片读取失败（HTTP ${response.status}）`)
    return await response.blob()
  },
}
