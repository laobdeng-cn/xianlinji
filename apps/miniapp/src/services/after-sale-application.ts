import { afterSalePreview, toRefundCase } from './after-sale-ui'
import { newRequestId, type AfterSaleRequest, type AfterSaleSelection, type ConsumerOrder, type StoreOrder } from './consumer'
import { detailPreviewId, makeDetailPreview } from './order-list-demo'

export type RefundScope = 'items' | 'whole_order'
export const minimumRefundReason = 8
export const maximumRefundReason = 500
const cents = (amount: string) => Math.round(Number(amount) * 100)

export function refundableLines(store: StoreOrder) {
  return store.items.filter(item => item.refundable_quantity > 0 && cents(item.unit_price) > 0)
}

export function refundDraft(store: StoreOrder | undefined, scope: RefundScope, quantities: Record<string, number>) {
  const empty = { items: [] as AfterSaleSelection[], pieces:0, goods:0, delivery:0, total:0, points:0 }
  if (!store) return empty
  if (scope === 'whole_order') {
    if (!store.after_sale_options.whole_order_available) return empty
    const goods = cents(store.subtotal_amount)
    const delivery = cents(store.delivery_fee)
    return { ...empty, pieces:store.items.reduce((sum,item) => sum + item.quantity, 0), goods, delivery, total:goods + delivery,
      points:store.points_discount || 0 }
  }
  if (!store.after_sale_options.items_available) return empty
  const draft = refundableLines(store).reduce((summary, item) => {
    const quantity = Math.max(0, Math.min(Math.floor(quantities[item.id] || 0), item.refundable_quantity))
    if (quantity) {
      summary.items.push({ order_item_id:item.id, quantity })
      summary.pieces += quantity
      const old = item.quantity - item.refundable_quantity
      const discount = item.points_discount || 0
      const points = Math.floor(discount * (old + quantity) / item.quantity) - Math.floor(discount * old / item.quantity)
      const coupon = item.coupon_discount || 0
      const couponShare = Math.floor(coupon * (old + quantity) / item.quantity) - Math.floor(coupon * old / item.quantity)
      summary.goods += cents(item.unit_price) * quantity - points - couponShare
      summary.points += points
    }
    return summary
  }, empty)
  return { ...draft, total:draft.goods }
}

export const demoApplicationOrderId = 'demo-refund-application'
export const demoApplicationShopId = 'demo-refund-shop'

export function applicationPreview(orderId: string): ReturnType<typeof makeDetailPreview> | undefined {
  if (!afterSalePreview) return undefined
  if (orderId === detailPreviewId) return makeDetailPreview()
  if (orderId !== demoApplicationOrderId) return undefined
  const { order, images } = makeDetailPreview()
  const first = order.stores[0]
  const berry = { ...first.items[0], quantity:2, refundable_quantity:2, shipped_quantity:2, line_total:'64.00' }
  const greens = { id:'demo-refund-greens', product_id:'demo-greens', name:'现摘小白菜', unit:'500g / 份',
    quantity:1, unit_price:'12.80', line_total:'12.80', refundable_quantity:1, shipped_quantity:1 }
  return {
    order:{ ...order, id:'DEMO-REFUND-ORDER', total_amount:'82.80', refund_amount:'0.00',
      stores:[{ ...first, id:demoApplicationShopId, subtotal_amount:'76.80', delivery_fee:'6.00', items:[berry,greens] }] },
    images:{ ...images, 'demo-greens':'/static/storefront/sample-bokchoy.jpg' },
  }
}

const sampleSubmissions = new Map<string, { routeId: string; order: ConsumerOrder; shop: StoreOrder; sale: AfterSaleRequest }>()

export function submitSampleRefund(routeId: string, order: ConsumerOrder, shop: StoreOrder, reason: string,
  scope: RefundScope, draft: ReturnType<typeof refundDraft>) {
  if (!applicationPreview(routeId)) throw new Error('售后演示未开启')
  const createdAt = new Date().toISOString()
  const id = 'DEMO-AS-' + newRequestId().slice(0, 8).toUpperCase()
  const items = scope === 'items' ? draft.items : []
  const sale: AfterSaleRequest = {
    id, merchant_order_id:shop.id, status:'requested', reason, scope,
    requested_amount:(draft.total / 100).toFixed(2), created_at:createdAt,
    items:items.map(selection => {
      const item = shop.items.find(row => row.id === selection.order_item_id)!
      return { ...selection, name:item.name, unit:item.unit, amount:(cents(item.unit_price) * selection.quantity / 100).toFixed(2) }
    }),
    review_note:null, reviewed_at:null, refund:null, funds_settled:false,
    notice:'这条演示申请留在当前预览会话。', events:[{ id, action:'requested', note:null, created_at:createdAt }],
  }
  sampleSubmissions.set(id, { routeId, order, shop, sale })
  return sale
}

export function sampleRefund(orderId: string, shopId: string, saleId: string) {
  if (!afterSalePreview) return undefined
  const record = sampleSubmissions.get(saleId)
  return record?.routeId === orderId && record.shop.id === shopId ? record : undefined
}

export function previewRefundStates() {
  const preview = applicationPreview(demoApplicationOrderId)
  if (!preview) return []
  const shop = preview.order.stores[0]
  const item = shop.items[0]
  const createdAt = '2026-11-26T10:21:00+08:00'
  const reviewedAt = '2026-11-26T10:35:00+08:00'
  const sample: AfterSaleRequest = {
    id:'AS-DEMO-11260002', merchant_order_id:shop.id, status:'requested', reason:'收到商品后发现包装破损。',
    scope:'items', requested_amount:item.unit_price, created_at:createdAt,
    items:[{ order_item_id:item.id, name:item.name, unit:item.unit, quantity:1, amount:item.unit_price }],
    review_note:null, reviewed_at:null, refund:null, funds_settled:false, notice:'',
    events:[{ id:'demo-submitted', action:'requested', note:null, created_at:createdAt }],
  }
  const approved: AfterSaleRequest = {
    ...sample, id:'AS-DEMO-11260003', status:'approved_pending_refund', reviewed_at:reviewedAt,
    events:[...sample.events, { id:'demo-approved', action:'approved_pending_refund', note:null, created_at:reviewedAt }],
    refund:{ id:'demo-payment', out_refund_no:'RF-DEMO-11260003', amount:item.unit_price, status:'processing',
      exception_code:null, requested_at:reviewedAt, verified_at:null, events:[], funds_settled:false },
  }
  const reviewNote = '凭现有信息无法核实商品破损情况，请联系平台客服补充说明。'
  const rejected: AfterSaleRequest = {
    ...sample, id:'AS-DEMO-11260004', status:'rejected', reviewed_at:reviewedAt, review_note:reviewNote,
    events:[...sample.events, { id:'demo-rejected', action:'rejected', note:reviewNote, created_at:reviewedAt }],
  }
  return [sample,approved,rejected].map(sale => toRefundCase(preview.order,shop,sale))
}
