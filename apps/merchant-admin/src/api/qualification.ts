import type { LiveComparePage } from './wechatShopLiveCompare'
import type { LiveProductPage } from './wechatShopLiveProducts'
import type { LiveShopDataStatus, ShopOperationsPage } from './wechatShopOperations'
import type { ShopAlertDecision, ShopAlertDetail, ShopAlertPage } from './wechatShopAlerts'
import type { AcceptanceRecord, ReadinessResult, TrialStore } from './wechatShopReadiness'
import type { PilotDecision, PilotWorkbench } from './wechatShopPilot'
import type { ShopReport } from './wechatShopLiveReport'
import { periodPath, type PeriodEvent, type PeriodDetail, type PeriodFlowDetail, type PeriodList, type PeriodRequest, type ShopPeriod } from './wechatShopPeriod'
import type { SettlementReviewPayload, SettlementBackfill, SettlementBackfillResult, SettlementDetail, SettlementPage, SettlementReviewEvent } from './wechatShopSettlement'
import type { BillFilter, BillReviewDecision, BillReviewEvent, TradeBillHistory, TradeBillImport, TradeBillReport } from './tradeBills'
import type { FundBill, FundBillHistory, FundFilter, FundReport, FundReviewEvent } from './fundBills'
import type {
  PayoutReconciliation, PayoutStatementRow, SandboxPayoutDecision, WithdrawalDecision,
  WithdrawalDetail, WithdrawalQueue, WithdrawalStatus,
} from './withdrawal'
import { liveQuery, type LiveDetail, type LivePage, type LiveStatus, type LiveSummary, type ReplayMetrics, type ReplayMetricsWindow } from './live'
import { pageQuery, type AffiliateLedger, type AffiliatePage, type AffiliateProfile, type AffiliateStatus } from './affiliate'
import type { ShippingReport, ShippingReportPage, ShippingReportStatus } from './shipping'
import { reactive } from 'vue'
import { ApiError, merchantSession, type QualificationStatus } from './merchant'
import type { Page } from './catalog'
import type { AfterSaleItem, AfterSaleRequest, MerchantProduct, ProductReviewEvent, ProductReviewStatus } from './merchant'

export interface RefundView {
  id:string;out_refund_no:string;amount:string
  status:'submitting'|'processing'|'succeeded'|'closed'|'abnormal'|'verification_required'
  exception_code:string|null;requested_at:string|null;verified_at:string|null;funds_settled:boolean
  wechat_accepted_at?: string | null
  events:{id:string;source:string;action:string;created_at:string}[]
}
export interface RefundQueueRow {
  request_id:string;merchant_order_id:string;store_name:string;requested_amount:string
  reviewed_at:string|null;refund:RefundView|null
  items: AfterSaleItem[]
}
export interface RefundQueue {items:RefundQueueRow[];total:number;limit:number;offset:number}
export interface RefundSubmit {refund:RefundView;note:string}

export interface PaymentAnomaly {
 id:string; status:string; total_amount:string; created_at:string
 payment_initiated:boolean; exception_code:string|null
 wechat_paid_at: string | null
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
export type FeedbackStatus = 'open' | 'replied' | 'closed'
export interface ConsumerFeedbackTicket {
  id: string
  user_id: string
  category: string
  content: string
  contact: string | null
  order_id: string | null
  status: FeedbackStatus
  platform_reply: string | null
  replied_at: string | null
  created_at: string
}
export interface MerchantActivationResult {
  merchant_id: string
  merchant_status: string
  store_id: string
  store_status: string
}
export interface SubscribeDispatchResult {
  processed: number
  sent: number
  retried?: number
  failed: number
  skipped_unconfigured: number
  unconfirmed?: number
}

const ADMIN_KEY = 'xianlinji.platform.access'
export const platformSession = reactive({ token: sessionStorage.getItem(ADMIN_KEY) || '', email: '' })
export function setPlatformToken(token: string) { sessionStorage.setItem(ADMIN_KEY, token); platformSession.token = token }
export function clearPlatformToken() { sessionStorage.removeItem(ADMIN_KEY); platformSession.token = ''; platformSession.email = '' }

export async function request<T>(path: string, scope: 'merchant' | 'platform', options: RequestInit = {}): Promise<T> {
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
  shopSettlements: (filters: URLSearchParams) => request<SettlementPage>('/wechat-shop/settlements?' + filters, 'platform'),
  backfillShopSettlements: (data: SettlementBackfill) =>
    request<SettlementBackfillResult>('/wechat-shop/settlements/backfill', 'platform', { method: 'POST', body: JSON.stringify(data) }),
  reviewShopSettlement: (id: string, data: SettlementReviewPayload) =>
    request<SettlementDetail>('/wechat-shop/settlements/' + encodeURIComponent(id) + '/review', 'platform', { method: 'POST', body: JSON.stringify(data) }),
  shopSettlementReviewHistory: (id: string, offset: number) =>
    request<{ items: SettlementReviewEvent[] }>('/wechat-shop/settlements/' + encodeURIComponent(id) + '/review?limit=10&offset=' + offset, 'platform'),
  shopSettlement: (id: string) => request<SettlementDetail>('/wechat-shop/settlements/' + encodeURIComponent(id), 'platform'),
  refreshShopSettlement: (id: string) =>
    request<SettlementDetail>('/wechat-shop/settlements/' + encodeURIComponent(id) + '/refresh', 'platform', { method: 'POST' }),
  shopFundPeriods: (filters: URLSearchParams) => request<PeriodList>('/wechat-shop/fund-periods?' + filters, 'platform'),
  queueShopFundPeriod: (data: PeriodRequest) =>
    request<ShopPeriod>('/wechat-shop/fund-periods', 'platform', { method: 'POST', body: JSON.stringify(data) }),
  shopFundPeriod: (id: string, filters: URLSearchParams) =>
    request<PeriodDetail>('/wechat-shop/fund-periods/' + encodeURIComponent(id) + '?' + filters, 'platform'),
  shopPeriodFlow: (id: string, flow: string) => request<PeriodFlowDetail>(periodPath(id, 'flow', flow), 'platform'),
  repairPeriodFlow: (id: string, flow: string) =>
    request<PeriodFlowDetail>(periodPath(id, 'repair', flow), 'platform', { method: 'POST' }),

  reviewPeriodFlow: (id: string, flow: string, data: SettlementReviewPayload) =>
    request<PeriodFlowDetail>(periodPath(id, 'review', flow), 'platform', { method: 'POST', body: JSON.stringify(data) }),
  periodFlowHistory: (id: string, flow: string, offset: number) =>
    request<{ items: PeriodEvent[] }>(periodPath(id, 'review', flow) + '&limit=10&offset=' + offset, 'platform'),
  shopTradeStores: () => request<ShopTradeStore[]>('/wechat-shop/stores', 'platform'),
  shopOperations: (filters: URLSearchParams) => request<ShopOperationsPage>('/wechat-shop/operations?' + filters, 'platform'),
  shopReadinessStores: () => request<TrialStore[]>('/wechat-shop/operations/readiness/stores', 'platform'),
  shopPilot: () => request<PilotWorkbench>('/wechat-shop/operations/pilot', 'platform'),
  decideShopPilot: (decision: PilotDecision) =>
    request<void>('/wechat-shop/operations/pilot', 'platform', { method: 'POST', body: JSON.stringify(decision) }),
  shopReadiness: (id: string, filters: URLSearchParams) =>
    request<ReadinessResult>('/wechat-shop/operations/readiness/' + encodeURIComponent(id) + '?' + filters, 'platform'),
  recordShopAcceptance: (id: string, filters: URLSearchParams, record: AcceptanceRecord) =>
    request<void>('/wechat-shop/operations/readiness/' + encodeURIComponent(id) + '/manual?' + filters, 'platform', {
      method: 'PUT', body: JSON.stringify(record),
    }),
  shopAlerts: (filters: URLSearchParams) => request<ShopAlertPage>('/wechat-shop/operations/alerts?' + filters, 'platform'),
  shopAlert: (id: string, filters = new URLSearchParams()) =>
    request<ShopAlertDetail>('/wechat-shop/operations/alerts/' + encodeURIComponent(id) + '?' + filters, 'platform'),
  actOnShopAlert: (id: string, decision: ShopAlertDecision) => request<ShopAlertDetail>(
    '/wechat-shop/operations/alerts/' + encodeURIComponent(id) + '/action', 'platform',
    { method: 'POST', body: JSON.stringify(decision) },
  ),
  shopLiveDataStatus: (id: string) =>
    request<LiveShopDataStatus>('/wechat-shop/operations/live/' + encodeURIComponent(id), 'platform'),
  shopTradeRecords: (kind: ShopTradeKind, filters: URLSearchParams) =>
    request<ShopTradePage>('/wechat-shop/records/' + kind + '?' + filters, 'platform'),
  shopTradeOrder: (id: string) => request<ShopOrderDetail>('/wechat-shop/orders/' + encodeURIComponent(id), 'platform'),
  fundBills: (limit: number, offset: number) =>
    request<FundBillHistory>(`/wechat-fund-bills?limit=${limit}&offset=${offset}`, 'platform'),
  importFundBill(date: string, merchant: string, file: File) {
    const body = new FormData()
    body.set('bill_date', date)
    body.set('merchant_no', merchant)
    body.set('account_type', 'BASIC')
    body.set('file', file)
    return request<{ bill: FundBill; duplicate: boolean }>('/wechat-fund-bills', 'platform', { method: 'POST', body })
  },
  fundBill: (id: string, outcome: FundFilter, limit: number, offset: number) =>
    request<FundReport>(`/wechat-fund-bills/${id}?outcome=${outcome}&limit=${limit}&offset=${offset}`, 'platform'),
  fundReviewHistory: (id: string, key: string, offset: number) =>
    request<{ items: FundReviewEvent[] }>(`/wechat-fund-bills/${id}/reviews/${encodeURIComponent(key)}?offset=${offset}`, 'platform'),
  recordFundReview: (id: string, key: string, body: BillReviewDecision) =>
    request<FundReviewEvent>(`/wechat-fund-bills/${id}/reviews/${encodeURIComponent(key)}`, 'platform',
      { method: 'POST', body: JSON.stringify(body) }),
  exportFundBill: (id: string, date: string) =>
    download(`/wechat-fund-bills/${id}/differences.csv`, 'platform', `微信资金差异-${date}.csv`),
  tradeBills: (limit: number, offset: number) =>
    request<TradeBillHistory>(`/wechat-trade-bills?limit=${limit}&offset=${offset}`, 'platform'),
  importTradeBill(date: string, file: File) {
    const body = new FormData()
    body.set('bill_date', date)
    body.set('file', file)
    return request<TradeBillImport>('/wechat-trade-bills', 'platform', { method: 'POST', body })
  },
  tradeBill: (id: string, outcome: BillFilter, limit: number, offset: number) =>
    request<TradeBillReport>(`/wechat-trade-bills/${encodeURIComponent(id)}?outcome=${outcome}&limit=${limit}&offset=${offset}`, 'platform'),
  tradeBillReviewHistory: (id: string, key: string, offset: number) =>
    request<{ items: BillReviewEvent[] }>(`/wechat-trade-bills/${encodeURIComponent(id)}/reviews/${encodeURIComponent(key)}?offset=${offset}`, 'platform'),
  recordTradeBillReview: (id: string, key: string, body: BillReviewDecision) =>
    request<BillReviewEvent>(`/wechat-trade-bills/${encodeURIComponent(id)}/reviews/${encodeURIComponent(key)}`, 'platform',
      { method: 'POST', body: JSON.stringify(body) }),
  exportTradeBill: (id: string, date: string) =>
    download(`/wechat-trade-bills/${encodeURIComponent(id)}/differences.csv`, 'platform', `微信交易差异-${date}.csv`),
  withdrawalQueue: (status: WithdrawalStatus, page: number) =>
    request<WithdrawalQueue>('/affiliate/withdrawals?status=' + status + '&' + pageQuery(page), 'platform'),
  withdrawalDetail: (id: string) => request<WithdrawalDetail>('/affiliate/withdrawals/' + encodeURIComponent(id), 'platform'),
  updateWithdrawal: (id: string, body: WithdrawalDecision) => request<WithdrawalDetail>(
    '/affiliate/withdrawals/' + encodeURIComponent(id) + '/action', 'platform',
    { method: 'POST', body: JSON.stringify(body) },
  ),
  sandboxPayout: (id: string, body: SandboxPayoutDecision) => request<WithdrawalDetail>(
    '/affiliate/withdrawals/' + encodeURIComponent(id) + '/payout', 'platform',
    { method: 'POST', body: JSON.stringify(body) },
  ),
  queryPayout: (id: string, attempt: string, wechat: boolean) => request<WithdrawalDetail & { query_outcome: string }>(
    '/affiliate/withdrawals/' + encodeURIComponent(id) + '/payout/' + encodeURIComponent(attempt) + (wechat ? '/wechat-query' : '/query'), 'platform',
    { method: 'POST' },
  ),
  reconcilePayout: (day: string, rows: PayoutStatementRow[], wechat: boolean) => request<PayoutReconciliation>(
    wechat ? '/affiliate/wechat-payout-reconciliation' : '/affiliate/payout-reconciliation', 'platform', { method: 'POST', body: JSON.stringify({ day, rows }) },
  ),
  shopLiveComparison: (filters: URLSearchParams) =>
    request<LiveComparePage>('/live/shop-comparison?' + filters, 'platform'),
  shopLiveProducts: (filters: URLSearchParams) =>
    request<LiveProductPage>('/live/shop-products?' + filters, 'platform'),
  shopLiveReport: (id: string, filters: URLSearchParams) =>
    request<ShopReport>('/live/sessions/' + encodeURIComponent(id) + '/wechat-shop-report?' + filters, 'platform'),
  liveSessions: (page: number, status: LiveStatus | '') =>
    request<LivePage<LiveSummary>>('/live/sessions?' + liveQuery(page, status ? { status } : {}), 'platform'),
  liveSessionDetail: (id: string) => request<LiveDetail>('/live/sessions/' + encodeURIComponent(id), 'platform'),
  liveReplayMetrics: (id: string, window: ReplayMetricsWindow) =>
    request<ReplayMetrics>(`/live/sessions/${encodeURIComponent(id)}/replay/metrics?window=${window}`, 'platform'),
  affiliateProfiles: (status: AffiliateStatus, page: number) =>
    request<AffiliatePage<AffiliateProfile>>('/affiliate/profiles?status=' + status + '&' + pageQuery(page), 'platform'),
  reviewAffiliate: (id: string, status: Exclude<AffiliateStatus, 'pending'>, note: string) =>
    request<Pick<AffiliateProfile, 'status' | 'review_note' | 'reviewed_at'>>(
      '/affiliate/profiles/' + encodeURIComponent(id), 'platform', { method: 'PUT', body: JSON.stringify({ status, note }) },
    ),
  affiliateLedger: (page: number) => request<AffiliateLedger>('/affiliate/ledger?' + pageQuery(page), 'platform'),
  shippingReports(status: ShippingReportStatus | '', limit: number, offset: number) {
    const params = new URLSearchParams({ limit: String(limit), offset: String(offset) })
    if (status) params.set('status', status)
    return request<ShippingReportPage>('/wechat-shipping?' + params, 'platform')
  },
  recheckShipping: (id: string) =>
    request<ShippingReport>(`/wechat-shipping/${id}/recheck`, 'platform', { method: 'POST' }),
  refundQueue: (offset = 0) => request<RefundQueue>(`/refunds?limit=25&offset=${offset}`,'platform'),
  refundDetail: (id:string) => request<AfterSaleRequest & {store_name:string}>('/refunds/'+encodeURIComponent(id),'platform'),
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
  activateMerchant: (merchantId: string, activateStore = false) =>
    request<MerchantActivationResult>(`/merchants/${encodeURIComponent(merchantId)}/activate?activate_store=${activateStore}`, 'platform', { method: 'POST' }),
  feedbackList: (status: FeedbackStatus | '' = '', offset = 0) => {
    const query = new URLSearchParams({ limit: '30', offset: String(offset) })
    if (status) query.set('status', status)
    return request<{ items: ConsumerFeedbackTicket[]; has_more: boolean }>('/feedback?' + query, 'platform')
  },
  replyFeedback: (ticketId: string, reply: string, status: 'replied' | 'closed' = 'replied') =>
    request<ConsumerFeedbackTicket>(`/feedback/${encodeURIComponent(ticketId)}/reply`, 'platform', {
      method: 'POST', body: JSON.stringify({ reply, status }),
    }),
  dispatchSubscribe: (limit = 50) =>
    request<SubscribeDispatchResult>(`/inbox/subscribe-dispatch?limit=${limit}`, 'platform', { method: 'POST' }),
  download: (id: string, doc: QualificationDocument) => download(`/verifications/${id}/documents/${doc.id}`, 'platform', doc.original_filename),
  products: (status: ProductReviewStatus | 'all') => request<Page<ProductQueueItem>>(`/products?status=${status}`, 'platform'),
  productDetail: (id: string) => request<ProductReviewDetail>(`/products/${id}`, 'platform'),
  productHistory: (id: string) => request<ProductReviewEvent[]>(`/products/${id}/events`, 'platform'),
  reviewProduct: (id: string, decision: 'approved' | 'rejected', note: string) => request<MerchantProduct>(`/products/${id}/review`, 'platform', { method: 'POST', body: JSON.stringify({ decision, note }) }),
  productImage: async (id: string, photoId?: string) => {
    const suffix = photoId ? '/gallery/' + encodeURIComponent(photoId) : '/image'
    const response = await fetch(`/api/v1/platform/products/${id}${suffix}`, { headers: { Authorization: `Bearer ${platformSession.token}` } })
    if (!response.ok) throw new ApiError(response.status, `图片读取失败（HTTP ${response.status}）`)
    return await response.blob()
  },
}
import type { ShopOrderDetail, ShopTradeKind, ShopTradePage, ShopTradeStore } from './wechatShopTrade'
