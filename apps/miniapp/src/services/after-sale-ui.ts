import { fetchAfterSales, type AfterSaleRequest, type ConsumerOrder, type ReturnAddress, type StoreOrder } from './consumer'

export const afterSalePreview = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'
export const returnDemoId = 'AS-DEMO-11260001'
export const returnDemoAddress = {
  name: '自戎贡耕售后中心（演示）',
  phone: '000-0000-0000',
  address: '四川省自贡市富顺县 · 自戎贡耕售后仓（仅供界面演示，请勿寄件）',
}
const trackingKey = 'xianlinji:after-sale-return-preview:v1'
export const returnCarriers = ['顺丰速运', '中通快递', '圆通速递', '韵达快递', '申通快递', '极兔速递', '京东快递', '邮政 EMS', '其他物流']

export interface ReturnTracking { carrier: string; number: string; savedAt: string }
export interface SaleProduct {
  id: string
  productId?: string
  name: string
  unit: string
  quantity: number
  unitPrice?: string
  image?: string
}
export interface SaleTimelineEntry {
  id: string
  title: string
  note?: string
  at?: string | null
  tone: 'complete' | 'active' | 'pending' | 'issue'
}
export type SalePhase = 'review' | 'refund' | 'refunded' | 'rejected' | 'closed' | 'return' | 'receive' | 'inspect'
export interface RefundCase {
  id: string
  orderId: string
  shopId: string
  shopName: string
  kind: 'refund' | 'return-refund' | 'return-demo'
  scope: 'whole_order' | 'items'
  products: SaleProduct[]
  status: string
  phase: SalePhase
  tone: 'done' | 'active' | 'issue'
  amount: string
  createdAt: string
  reason: string
  reviewNote?: string
  currentStep: number
  steps: { title: string; icon: string; detail?: string }[]
  history: SaleTimelineEntry[]
  tracking?: ReturnTracking
  returnAddress?: ReturnAddress
  payment?: AfterSaleRequest['refund']
}

export function caseUrl(orderId?: string, shopId?: string, saleId?: string) {
  const query = [orderId && 'order=' + encodeURIComponent(orderId), shopId && 'shop=' + encodeURIComponent(shopId),
    saleId && 'case=' + encodeURIComponent(saleId)].filter(Boolean).join('&')
  return '/pages/after-sale/index' + (query ? '?' + query : '')
}

export function afterSaleOrderUrl(orderId: string, shopId: string) {
  return '/pages/orders/detail?id=' + encodeURIComponent(orderId) + '&focus=after-sale&store=' + encodeURIComponent(shopId)
}

export function afterSaleApplyUrl(orderId: string, shopId: string) {
  return '/pages/after-sale/apply?order=' + encodeURIComponent(orderId) + '&shop=' + encodeURIComponent(shopId)
}

export function afterSaleResultUrl(orderId: string, shopId: string, saleId: string) {
  return '/pages/after-sale/result?order=' + encodeURIComponent(orderId) + '&shop=' + encodeURIComponent(shopId)
    + '&case=' + encodeURIComponent(saleId)
}

// An older bookmarked case may lie beyond the snapshot included in the order.
export async function findShopSale(shop: StoreOrder, saleId: string, isCurrent: () => boolean) {
  let offset = shop.after_sales.length
  const seen = new Set(shop.after_sales.map(sale => sale.id))
  while (!seen.has(saleId) && offset < shop.after_sale_count && isCurrent()) {
    const page = await fetchAfterSales(shop.id, offset)
    if (!isCurrent() || !page.items.length) break
    offset += page.items.length
    shop.after_sale_count = page.total
    for (const sale of page.items) {
      if (seen.has(sale.id)) continue
      shop.after_sales.push(sale)
      seen.add(sale.id)
    }
  }
  return shop.after_sales.find(sale => sale.id === saleId)
}

export function returnDemoUrl() { return '/pages/after-sale/return?demo=1' }
export function returnCaseUrl(sale: RefundCase) {
  return '/pages/after-sale/return?order=' + encodeURIComponent(sale.orderId)
    + '&shop=' + encodeURIComponent(sale.shopId) + '&case=' + encodeURIComponent(sale.id)
}

export function hasRefundOption(store: StoreOrder) {
  return store.after_sale_options.whole_order_available || store.after_sale_options.items_available
}

export function displaySaleTime(value?: string | null, short = false) {
  const date = new Date(value || '')
  if (!Number.isFinite(date.getTime())) return ''
  const pad = (part: number) => String(part).padStart(2, '0')
  return (short ? '' : date.getFullYear() + '-') + pad(date.getMonth() + 1) + '-' + pad(date.getDate())
    + ' ' + pad(date.getHours()) + ':' + pad(date.getMinutes())
}

const saleActions: Record<string, string> = {
  requested: '买家已提交退款申请',
  approved_pending_refund: '商家已通过审核',
  rejected: '商家审核未通过',
  awaiting_return: '商家同意退货，等待买家寄回',
  return_in_transit: '买家已提交寄回运单',
  return_received: '商家已签收，等待验货',
}
function saleStatus(sale: AfterSaleRequest) {
  if (sale.funds_settled) return '退款已完成'
  if (sale.status === 'rejected') return '审核未通过'
  if (sale.status === 'requested') return '待商家审核'
  if (sale.status === 'awaiting_return') return '待买家寄回'
  if (sale.status === 'return_in_transit') return '待商家签收'
  if (sale.status === 'return_received') return '商家已签收 · 待验货'
  switch (sale.refund?.status) {
    case 'closed': return '退款已关闭'
    case 'abnormal':
    case 'verification_required':
    case 'succeeded': return '退款结果核查中'
    case 'processing': return '退款处理中'
    case 'submitting': return '退款待提交'
    default: return '审核通过 · 待退款'
  }
}

export function toRefundCase(order: ConsumerOrder, shop: StoreOrder, sale: AfterSaleRequest): RefundCase {
  const itemById = new Map(shop.items.map(item => [item.id, item]))
  const products = sale.scope === 'whole_order' ? shop.items.map(item => ({
    id: item.id, productId: item.product_id, name: item.name, unit: item.unit, quantity: item.quantity, unitPrice: item.unit_price,
  })) : sale.items.map(item => ({
    id: item.order_item_id, productId: itemById.get(item.order_item_id)?.product_id, name: item.name,
    unit: item.unit, quantity: item.quantity, unitPrice: itemById.get(item.order_item_id)?.unit_price,
  }))
  const status = saleStatus(sale)
  let phase: SalePhase = 'review'
  if (sale.funds_settled) phase = 'refunded'
  else if (sale.status === 'rejected') phase = 'rejected'
  else if (sale.refund?.status === 'closed') phase = 'closed'
  else if (sale.status === 'awaiting_return') phase = 'return'
  else if (sale.status === 'return_in_transit') phase = 'receive'
  else if (sale.status === 'return_received') phase = 'inspect'
  else if (sale.status === 'approved_pending_refund') phase = 'refund'
  const issue = phase === 'rejected' || phase === 'closed'
  const history = sale.events.map<SaleTimelineEntry>(entry => ({
    id: entry.id, title: saleActions[entry.action] || '售后状态已更新',
    note: entry.action === 'requested' ? undefined : entry.note || undefined,
    at: entry.created_at, tone: entry.action === 'rejected' ? 'issue' : 'complete',
  })).reverse()
  if (sale.refund) history.unshift({
    id: sale.refund.id, title: status, at: sale.refund.verified_at || sale.refund.requested_at,
    tone: issue ? 'issue' : sale.funds_settled ? 'complete' : 'active',
  })
  const physical = sale.kind === 'return_refund'
  const refundStep = sale.funds_settled || sale.status === 'approved_pending_refund' || phase === 'closed'
  const returnStep = refundStep ? 4 : phase === 'receive' || phase === 'inspect' ? 3 : phase === 'return' ? 2 : 1
  return {
    id: sale.id, orderId: order.id, shopId: shop.id, shopName: shop.store_name, scope: sale.scope,
    kind: physical ? 'return-refund' : 'refund', products, status, phase, tone: issue ? 'issue' : sale.funds_settled ? 'done' : 'active',
    amount: sale.requested_amount, createdAt: sale.created_at, reason: sale.reason,
    currentStep: physical ? returnStep : refundStep ? 2 : 1,
    steps: [
      { title: '提交申请', icon: 'mine-orders', detail: displaySaleTime(sale.created_at, true) },
      { title: '商家审核', icon: 'shield', detail: displaySaleTime(sale.reviewed_at, true) || (phase === 'review' ? '待审核' : undefined) },
      ...(physical ? [{ title: '买家寄回', icon: 'truck' }, { title: '签收验货', icon: 'mine-package' }] : []),
      { title: '退款结果', icon: 'mine-refund', detail: sale.funds_settled ? displaySaleTime(sale.refund?.verified_at, true) : undefined },
    ],
    history, payment: sale.refund,
    returnAddress: sale.return_address || undefined,
    tracking: sale.return_waybill ? { ...sale.return_waybill,
      savedAt: sale.events.find(event => event.action === 'return_in_transit')?.created_at || '' } : undefined,
    reviewNote: sale.review_note?.trim() || undefined,
  }
}

export function readReturnTracking(): ReturnTracking | undefined {
  try {
    const row = uni.getStorageSync(trackingKey)
    if (row && typeof row.carrier === 'string' && typeof row.number === 'string' && typeof row.savedAt === 'string') return row
  } catch {
    // Preview is usable without local storage.
  }
}

export function cleanTrackingNumber(value: string) {
  return value.trim().replace(/\s/g, '').toUpperCase()
}

export function isTrackingNumber(value: string) {
  return /^[A-Z0-9-]{6,40}$/.test(value) && /[A-Z0-9]/.test(value)
}

export function saveReturnTracking(carrier: string, number: string): ReturnTracking {
  if (!afterSalePreview) throw new Error('退货寄回暂未开放')
  const name = carrier.trim()
  const code = cleanTrackingNumber(number)
  if (!name || name === '其他物流' || name.length > 40) throw new Error('请选择或填写实际物流公司')
  if (!isTrackingNumber(code)) throw new Error('请输入 6–40 位有效运单号')
  const tracking = { carrier: name, number: code, savedAt: new Date().toISOString() }
  uni.setStorageSync(trackingKey, tracking)
  return tracking
}

const demoCreated = '2026-11-26T10:21:00+08:00'
const demoApproved = '2026-11-26T10:35:00+08:00'

export function demoReturnCase(tracking?: ReturnTracking): RefundCase {
  const history: SaleTimelineEntry[] = [
    { id: 'approved', title: '商家审核通过，等待买家寄回商品', at: demoApproved, tone: 'complete' },
    { id: 'applied', title: '买家发起退货退款申请', at: demoCreated, tone: 'complete' },
  ]
  if (tracking) history.unshift({
    id: 'tracking', title: '买家已填写寄回运单', note: tracking.carrier + ' · ' + tracking.number,
    at: tracking.savedAt, tone: 'active',
  })
  return {
    id: returnDemoId, orderId: '', shopId: '', shopName: '青禾农场', kind: 'return-demo', scope: 'items',
    status: tracking ? '待商家签收' : '待买家寄回', phase: tracking ? 'receive' : 'return', tone: 'active', amount: '39.90',
    createdAt: demoCreated, reason: '商品不新鲜', currentStep: tracking ? 3 : 2, tracking,
    products: [{ id: 'demo-strawberry', name: '富顺生态草莓（奶油香甜 现摘现发）',
      unit: '1kg/盒', quantity: 1, unitPrice: '39.90', image: '/static/storefront/sample-strawberry.jpg' }],
    steps: [
      { title: '提交申请', icon: 'mine-orders', detail: displaySaleTime(demoCreated, true) },
      { title: '商家审核', icon: 'shield', detail: displaySaleTime(demoApproved, true) },
      { title: '买家寄回', icon: 'truck', detail: tracking ? '运单已填写' : '待填写运单' },
      { title: '商家签收', icon: 'mine-package', detail: '待签收' },
      { title: '退款完成', icon: 'mine-refund', detail: '待处理' },
    ],
    history,
  }
}
