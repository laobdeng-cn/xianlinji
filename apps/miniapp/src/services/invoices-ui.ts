import { downloadConsumerPhoto, request } from './consumer'

export const invoicePreview = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'
export const invoiceHome = '/pages/invoices/index'
export const invoiceRecords = '/pages/invoices/records'
export const invoiceTitles = '/pages/invoices/titles'
export const invoiceApply = '/pages/invoices/apply'
const recordKey = 'xianlinji:invoice-preview-records:v1'
const titleKey = 'xianlinji:invoice-preview-titles:v1'

export type InvoiceStatus = 'pending' | 'issued' | 'failed' | 'cancelled'
export type InvoiceType = 'ordinary' | 'special'
export interface InvoiceTitle {
  kind: 'person' | 'company'
  name: string
  taxId: string
}
export interface InvoiceOrder {
  id: string
  parentId?: string
  number: string
  name: string
  quantity: number
  amount: string
  unit?: string
  image?: string
}
export interface InvoiceDraft {
  order: InvoiceOrder
  type: InvoiceType
  title: InvoiceTitle
  content: 'items' | 'category'
  delivery: 'email' | 'miniapp'
  email: string
}
export interface InvoiceRecord extends InvoiceDraft {
  id: string
  status: InvoiceStatus
  submittedAt: string
  issuedAt?: string
  invoiceNumber?: string
  failure?: string
}

export const invoiceStates = {
  pending:{ label:'开票中', subtitle:'申请已收到，等待商家处理。', icon:'live-hall-clock' },
  issued:{ label:'已开票', subtitle:'可在下方查看发票信息和下载电子发票。', icon:'inbox-check' },
  failed:{ label:'开票失败', subtitle:'可核对原因后重新提交申请。', icon:'settings-info' },
  cancelled:{ label:'已取消', subtitle:'本次开票申请已结束。', icon:'settings-info' },
} as const

export type SavedInvoiceTitle = InvoiceTitle & { id: string }
const api = '/api/v1/consumer/invoices'
export function readAccountInvoiceTitles() { return request<SavedInvoiceTitle[]>('GET',api + '/titles') }
export function saveAccountInvoiceTitle(title: InvoiceTitle, id?: string) {
  return request<SavedInvoiceTitle>(id ? 'PUT' : 'POST', api + '/titles' + (id ? '/' + encodeURIComponent(id) : ''), title)
}
export function deleteAccountInvoiceTitle(id: string) { return request<void>('DELETE',api + '/titles/' + encodeURIComponent(id)) }
export function readAccountInvoices(offset = 0, orderId?: string) {
  return request<{ items: InvoiceRecord[]; has_more: boolean }>('GET', api + '?offset=' + offset
    + (orderId ? '&order_id=' + encodeURIComponent(orderId) : ''))
}
export function readAccountInvoice(id: string) { return request<InvoiceRecord>('GET',api + '/' + encodeURIComponent(id)) }
export function readInvoiceOrders(orderId?: string, offset = 0) {
  return request<{ items: InvoiceOrder[]; has_more: boolean; next_offset: number }>('GET',api + '/eligible?offset=' + offset
    + (orderId ? '&order_id=' + encodeURIComponent(orderId) : ''))
}
export function submitAccountInvoice(draft: InvoiceDraft, requestId: string) {
  return request<InvoiceRecord>('POST',api,{ merchant_order_id:draft.order.id, request_id:requestId,
    type:draft.type,title:draft.title,content:draft.content })
}
export function downloadInvoicePdf(id: string) { return downloadConsumerPhoto(api + '/' + encodeURIComponent(id) + '/pdf') }

export const invoiceTypes: Record<InvoiceType,string> = {
  ordinary:'增值税电子普通发票', special:'增值税电子专用发票',
}
export const invoiceContents = { items:'商品明细', category:'商品类别' } as const
export const blankInvoiceTitle = (): InvoiceTitle => ({ kind:'person',name:'',taxId:'' })
export const sampleInvoiceOrders: InvoiceOrder[] = [
  { id:'demo-berry',number:'DEMO202611300001',name:'富顺生态草莓（奶油香甜 现摘现发）',quantity:2,amount:'79.80',unit:'500g/盒',image:'/static/storefront/sample-strawberry.jpg' },
  { id:'demo-pear',number:'DEMO202611290002',name:'山谷脆梨',quantity:3,amount:'65.70',unit:'1kg/袋',image:'/static/storefront/sample-pear.jpg' },
]
const sampleRecord = (id:string, status:InvoiceStatus, number:string, name:string, amount:string, at:string): InvoiceRecord => ({
  id,status,order:{ ...sampleInvoiceOrders[0],id:'example-order-' + id,number,amount },
  type:status === 'pending' ? 'special' : 'ordinary',
  title:status === 'pending' ? { kind:'company',name,taxId:'DEMO00000000000001' } : { kind:'person',name,taxId:'' },
  content:'items',delivery:status === 'issued' ? 'email' : 'miniapp',email:status === 'issued' ? 'invoice@example.com' : '',
  submittedAt:at, ...(status === 'issued' ? { issuedAt:'2026-11-29T14:36:00+08:00',invoiceNumber:'DEMO-20261129-001' } : {}),
  ...(status === 'failed' ? { failure:'示例原因：发票抬头资料未通过校验，请核对后重新提交。' } : {}),
})
const samples = [
  sampleRecord('example-issued','issued','DEMO202611290013','演示消费者','128.50','2026-11-29T14:32:00+08:00'),
  sampleRecord('example-pending','pending','DEMO202611280021','自戎贡耕示例农场','1280.00','2026-11-28T10:18:00+08:00'),
  sampleRecord('example-failed','failed','DEMO202611260018','开票演示用户','69.90','2026-11-26T16:05:00+08:00'),
  sampleRecord('example-cancelled','cancelled','DEMO202611250008','演示消费者','89.90','2026-11-25T09:42:00+08:00'),
]

export function applyInvoiceUrl(retry = '') {
  return invoiceApply + (retry ? '?retry=' + encodeURIComponent(retry) : '')
}
export function invoiceDetailUrl(id:string, submitted = false) {
  return '/pages/invoices/detail?id=' + encodeURIComponent(id) + (submitted ? '&submitted=1' : '')
}
export function invoiceTime(value?:string) {
  if (!value) return '—'
  const time = Date.parse(value)
  return Number.isFinite(time) ? new Date(time + 8 * 60 * 60 * 1000).toISOString().slice(0,16).replace('T',' ') : '—'
}
function localItems<T>(key:string):T[] {
  if (!invoicePreview) return []
  try {
    const saved:unknown = uni.getStorageSync(key)
    return Array.isArray(saved) ? saved : []
  } catch {
    return []
  }
}
export function readInvoiceRecords() {
  return invoicePreview ? [...localItems<InvoiceRecord>(recordKey),...samples] : []
}
export function readInvoiceTitles() {
  return localItems<InvoiceTitle & { id:string }>(titleKey)
}
export function validateInvoiceTitle(value:InvoiceTitle):InvoiceTitle {
  const name = value.name.trim()
  const taxId = value.taxId.trim().toUpperCase()
  if (!name || name.length > 80) throw new Error('请填写发票抬头，最多 80 字')
  if (value.kind === 'company' && !/^[A-Z0-9]{15,20}$/.test(taxId)) throw new Error('请输入有效的示例纳税人识别号')
  return { kind:value.kind,name,taxId:value.kind === 'company' ? taxId : '' }
}
export function saveInvoiceTitle(value:InvoiceTitle,id:string) {
  if (!invoicePreview) throw new Error('开票抬头暂未开放')
  const title = validateInvoiceTitle(value)
  const current = readInvoiceTitles()
  const duplicate = current.find(item => item.kind === title.kind && item.name === title.name && item.taxId === title.taxId && item.id !== id)
  if (duplicate) throw new Error('这个抬头已保存')
  uni.setStorageSync(titleKey,[{ ...title,id },...current.filter(item => item.id !== id)].slice(0,12))
}
export function deleteInvoiceTitle(id:string) {
  if (invoicePreview) uni.setStorageSync(titleKey,readInvoiceTitles().filter(item => item.id !== id))
}
export function submitInvoice(draft:InvoiceDraft,id:string) {
  if (!invoicePreview) throw new Error('当前暂未开放在线开票')
  if (!draft.order.id || !Number.isFinite(Number(draft.order.amount)) || Number(draft.order.amount) <= 0) throw new Error('请选择可开票订单')
  const title = validateInvoiceTitle(draft.title)
  if (draft.type === 'special' && title.kind !== 'company') throw new Error('专用发票请选择企业抬头')
  const email = draft.delivery === 'email' ? draft.email.trim() : ''
  if (draft.delivery === 'email' && (email.length > 120 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email))) throw new Error('请填写有效的接收邮箱')
  const existing = readInvoiceRecords()
  if (existing.some(row => row.order.id === draft.order.id && (row.status === 'pending' || row.status === 'issued'))) {
    throw new Error('该订单已有申请，可在开票记录查看')
  }
  const record: InvoiceRecord = { ...draft,title,email,id,status:'pending',submittedAt:new Date().toISOString() }
  uni.setStorageSync(recordKey,[record,...localItems<InvoiceRecord>(recordKey)])
  return record
}
