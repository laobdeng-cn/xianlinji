import { ConsumerApiError, type ConsumerOrder, type LogisticsMilestone, type StoreOrder } from './consumer'

export function orderLinkUnavailable(reason: unknown) {
  return reason instanceof ConsumerApiError && [403, 404, 422].includes(reason.status)
}

export function returnToOrderList() {
  const open = () => uni.redirectTo({ url:'/pages/orders/index' })
  if (getCurrentPages().slice(-2, -1)[0]?.route === 'pages/orders/index') uni.navigateBack({ fail:open })
  else open()
}

export function orderLogisticsUrl(orderId: string, storeOrderId?: string) {
  return '/pages/orders/logistics?id=' + encodeURIComponent(orderId)
    + (storeOrderId ? '&store=' + encodeURIComponent(storeOrderId) : '')
}

const milestoneLabels: Record<string, string> = {
  shipped: '已发货',
  picked_up: '已揽收',
  in_transit: '运输中',
  out_for_delivery: '派送中',
  delivery_attempted: '配送未完成',
  delivered: '承运商已签收',
  received: '已确认收货',
  auto_received: '系统已确认收货',
}

function timestamp(value?: string | null) {
  const parsed = value ? Date.parse(value) : NaN
  return Number.isFinite(parsed) ? parsed : Number.NEGATIVE_INFINITY
}

export function logisticsTimeline(store: StoreOrder): LogisticsMilestone[] {
  // The API supplies oldest first, including a stable order for equal timestamps.
  return [...(store.logistics || [])].reverse()
    .sort((a, b) => timestamp(b.created_at) - timestamp(a.created_at))
}

export function milestoneLabel(event: LogisticsMilestone) {
  return milestoneLabels[event.event_type] || '物流更新'
}

export function hasShipment(store: StoreOrder) {
  return store.status === 'shipped' || store.status === 'completed'
}

export function chooseLogisticsStore(stores: StoreOrder[], requestedId = ''): StoreOrder | undefined {
  const requested = stores.find(store => store.id === requestedId)
  if (requested) return requested
  const shipments = stores.filter(hasShipment).map(store => ({
    store,
    updatedAt: Math.max(timestamp(store.completed_at), timestamp(store.shipped_at),
      ...(store.logistics || []).map(event => timestamp(event.created_at))),
  }))
  return shipments.sort((a, b) => b.updatedAt - a.updatedAt)[0]?.store || stores[0]
}

export function logisticsStatus(order: ConsumerOrder, store: StoreOrder, latest?: LogisticsMilestone) {
  if (order.status === 'cancelled' || store.status === 'cancelled') return { label: '订单已取消', note: '订单已关闭。', tone: 'quiet' }
  if (order.status === 'expired' || store.status === 'expired') return { label: '订单已超时', note: '付款超时，订单已关闭。', tone: 'quiet' }
  if (order.status === 'pending_payment') return { label: '待付款', note: '付款后由商家安排发货。', tone: 'quiet' }
  if (store.after_sale_options.fulfillment_skipped) return { label: '无需发货', note: '该店铺订单的商品均已退款。', tone: 'quiet' }
  if (store.status === 'completed') return { label: '已确认收货', note: '可以在下方查看此前的配送记录。', tone: 'green' }
  if (!hasShipment(store)) return { label: '待发货', note: '商家发货后，这里会更新配送进度。', tone: 'quiet' }
  return {
    label: latest ? milestoneLabels[latest.event_type] || '已发货' : '已发货',
    note: latest?.description || '等待商家更新配送进度。',
    tone: latest?.event_type === 'delivery_attempted' ? 'attention' : 'green',
  }
}

export function parcelProducts(store: StoreOrder) {
  const shipped = hasShipment(store)
  return store.items.flatMap(item => {
    const shippedQuantity = shipped ? item.shipped_quantity : null
    if (shippedQuantity === 0) return []
    return [{ item, quantity: shippedQuantity ?? item.quantity, recorded: shippedQuantity != null }]
  })
}

export function logisticsTime(value: string, short = false) {
  const parsed = timestamp(value)
  if (!Number.isFinite(parsed)) return '时间待更新'
  const beijing = new Date(parsed + 8 * 60 * 60 * 1000).toISOString().slice(0, 16).replace('T', ' ')
  return short ? beijing.slice(5) : beijing
}
