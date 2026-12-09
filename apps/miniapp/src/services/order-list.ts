import { yuan } from './api'
import type { ConsumerOrder, StoreOrder } from './consumer'
import { logisticsStatus } from './order-logistics'
import { reviewableItems } from './reviews'

export const orderFilters = [
  { key: 'all', label: '全部' },
  { key: 'pending_payment', label: '待付款' },
  { key: 'awaiting_fulfillment', label: '待发货' },
  { key: 'shipped', label: '待收货' },
  { key: 'completed', label: '已完成' },
  { key: 'review', label: '待评价' },
  { key: 'after_sale', label: '退款/售后' },
] as const

export type OrderFilter = typeof orderFilters[number]['key']
export type OrderAction = 'detail' | 'cancel' | 'pay' | 'logistics' | 'receipt' | 'after-sale' | 'request-refund' | 'reorder' | 'review'
export type OrderButton = { action: OrderAction; label: string; style?: 'solid' | 'outline' }
export type OrderProduct = {
  id: string; productId: string; name: string; unit: string; amount: string; quantity: number
  photo?: string; origin?: string; tags?: string[]
}
export interface OrderListCard {
  id: string
  storeId?: string
  saleId?: string
  shop: string
  status: string
  tone: 'pending' | 'waiting' | 'shipping' | 'complete' | 'refund' | 'neutral'
  products: OrderProduct[]
  date: string
  amount: string
  refundAmount?: string
  refundSettled?: boolean
  banner?: { action: 'logistics' | 'after-sale'; title: string; body: string; at?: string }
  buttons: OrderButton[]
}

export interface OrderListGroup {
  id: string
  amount: string
  storeCount: number
  cards: OrderListCard[]
  primary: OrderListCard
  compact: boolean
  buttons: OrderButton[]
}

function hasAfterSale(store: StoreOrder): boolean {
  return !!(store.after_sale_count || store.after_sale || store.after_sales?.length)
}

function matchesState(order: ConsumerOrder, store: StoreOrder, key: OrderFilter, reviewed?: ReadonlySet<string>) {
  if (key === 'all') return true
  if (key === 'pending_payment') return order.status === key
  if (key === 'after_sale') return hasAfterSale(store)
  if (key === 'review') return reviewableItems(order, store).some(item => !item.review_submitted && !reviewed?.has(item.id))
  return order.status === 'paid' && store.status === key && !store.after_sale_options.fulfillment_skipped
}

function state(order: ConsumerOrder, store?: StoreOrder): Pick<OrderListCard, 'status' | 'tone'> {
  if (order.status === 'pending_payment') return { status: order.payment_pending_confirmation ? '支付结果待确认' : '待付款', tone: 'pending' }
  if (order.status === 'expired') return { status: '已超时', tone: 'neutral' }
  if (order.status === 'cancelled') return { status: '已取消', tone: 'neutral' }
  if (store?.after_sale_options.in_progress) return { status: '退款处理中', tone: 'refund' }
  if (store?.after_sale_options.fulfillment_skipped) return { status: '无需发货', tone: 'neutral' }
  if (store?.status === 'awaiting_fulfillment') return { status: '待发货', tone: 'waiting' }
  if (store?.status === 'shipped') return { status: '待收货', tone: 'shipping' }
  if (store?.status === 'completed') return { status: '已完成', tone: 'complete' }
  return { status: '已支付', tone: 'neutral' }
}

function refundBanner(store: StoreOrder): OrderListCard['banner'] {
  const sale = store.after_sale || store.after_sales?.[0]
  if (!sale) return undefined
  const at = sale.refund?.verified_at || sale.reviewed_at || sale.created_at
  const copy = sale.funds_settled ? ['退款完成', '微信已确认退款成功']
    : sale.status === 'requested' ? ['退款审核中', '等待商家审核']
    : sale.status === 'rejected' ? ['审核未通过', '可查看商家审核意见']
    : sale.refund?.status === 'closed' ? ['退款已关闭', '可查看退款详情']
    : sale.refund?.status === 'abnormal' || sale.refund?.status === 'verification_required' ? ['退款核查中', '平台正在核查退款状态']
    : sale.refund ? ['退款处理中', '可查看退款处理进度']
    : ['审核已通过', '等待处理退款']
  return { action: 'after-sale', title: copy[0], body: copy[1], at }
}

function logisticsBanner(order: ConsumerOrder, store: StoreOrder): OrderListCard['banner'] {
  if (store.status !== 'shipped') return undefined
  const latest = store.logistics?.[store.logistics.length - 1]
  const carrier = [store.shipping_carrier, store.shipping_tracking].filter(Boolean).join(' · ')
  return { action: 'logistics', title: logisticsStatus(order, store, latest).label,
    body: latest?.description || carrier || '商家已发货，可查看包裹详情', at: latest?.created_at || store.shipped_at || undefined }
}

const detailButton: OrderButton = { action: 'detail', label: '查看详情' }

function checkoutButtons(enabled: boolean): OrderButton[] {
  return [
    { action: 'cancel', label: '取消订单' },
    enabled ? { action: 'pay', label: '去付款', style: 'solid' } : detailButton,
  ]
}

function storeButtons(store: StoreOrder, key: OrderFilter, pendingReview: boolean): OrderButton[] {
  if (key === 'after_sale')
    return [{ action: 'after-sale', label: '查看售后进度', style: 'outline' }]
  if (store.status === 'shipped') return [
    { action: 'logistics', label: '查看物流' },
    { action: 'receipt', label: '确认收货', style: 'solid' },
  ]
  if (store.after_sale_options.in_progress) return [{ action: 'after-sale', label: '查看售后进度', style: 'outline' }]
  if (store.status === 'awaiting_fulfillment'
    && (store.after_sale_options.whole_order_available || store.after_sale_options.items_available))
    return [{ action: 'request-refund', label: '申请退款' }, { ...detailButton, style: 'outline' }]
  if (store.status === 'completed' && store.items.length)
    return [{ action: 'reorder', label: '再来一单' }, pendingReview
      ? { action: 'review', label: '去评价', style: 'solid' } : { ...detailButton, style: 'solid' }]
  return [detailButton]
}

export function orderGroup(id: string, amount: string, cards: OrderListCard[], storeCount = cards.length, checkout?: OrderButton[]): OrderListGroup {
  const shipping = cards.filter(card => card.tone === 'shipping')
  const byLatestLogistics = (a: OrderListCard, b: OrderListCard) =>
    (Date.parse(b.banner?.at || '') || 0) - (Date.parse(a.banner?.at || '') || 0)
  const primary = [...shipping].sort(byLatestLogistics)[0] || cards.find(card => card.tone === 'waiting')
    || cards.find(card => card.tone === 'refund') || cards[0]
  const oneStatus = cards.every(card => card.tone === primary.tone)
  const compact = oneStatus && (primary.tone === 'shipping' || primary.tone === 'complete')
    && cards.reduce((total, card) => total + card.products.length, 0) > 1
  const matchingButtons = cards.filter(card => card.tone === primary.tone).flatMap(card => card.buttons)
  const source = checkout || [...new Map([...primary.buttons, ...matchingButtons].map(button => [button.action, button])).values()]
  // Mixed-status orders keep the other store actions beside their corresponding products.
  const buttons = source.filter(button => button.action !== 'detail' || primary.tone === 'pending')
  return { id, amount, storeCount, cards, primary, compact, buttons }
}

export function makeOrderGroups(orders: ConsumerOrder[], key: OrderFilter, paymentEnabled: boolean, reviewed?: ReadonlySet<string>): OrderListGroup[] {
  return orders.flatMap(order => {
    const unpaid = order.status === 'pending_payment'
    const stores = order.stores.filter(store => matchesState(order, store, key, reviewed))
    const cards: OrderListCard[] = stores.map(store => {
      const pendingReview = reviewableItems(order, store).some(item => !item.review_submitted && !reviewed?.has(item.id))
      const currentSale = store.after_sale || store.after_sales?.[0]
      const sale = refundBanner(store)
      const shipment = logisticsBanner(order, store)
      const banner = key === 'after_sale' ? sale : shipment || sale
      const scopedCents = Math.round(Number(store.subtotal_amount) * 100) + Math.round(Number(store.delivery_fee || 0) * 100)
      return {
        id: store.id, storeId: store.store_id, shop: store.store_name, ...state(order, store),
        saleId: currentSale?.id,
        ...(shipment && key !== 'after_sale' && { status:'待收货', tone:'shipping' as const }),
        ...(key === 'after_sale' && sale && { status: currentSale?.status === 'requested' ? '退款处理中' : sale.title, tone:'refund' as const }),
        ...(key === 'review' && { status: '待评价', tone: 'complete' as const }),
        products: store.items.map(item => ({
          id: item.id, productId: item.product_id, name: item.name, unit: item.unit,
          amount: yuan(item.unit_price), quantity: item.quantity,
        })),
        date: order.created_at,
        amount: yuan(scopedCents / 100),
        refundAmount: currentSale ? yuan(currentSale.refund?.amount || currentSale.requested_amount) : undefined,
        refundSettled: currentSale?.funds_settled,
        banner,
        buttons: order.status === 'paid' ? storeButtons(store, key, pendingReview) : [],
      }
    })
    if (!order.stores.length && (key === 'all' || (key === 'pending_payment' && unpaid))) {
      cards.push({
        id: order.id, shop: '订单 ' + order.id.slice(0, 8), ...state(order), products: [],
        date: order.created_at, amount: yuan(order.total_amount),
        buttons: [],
      })
    }
    if (!cards.length) return []
    const checkout = unpaid ? (order.payment_pending_confirmation ? [detailButton] : checkoutButtons(paymentEnabled)) : undefined
    return [orderGroup(order.id, yuan(order.total_amount), cards, order.stores.length, checkout)]
  })
}
