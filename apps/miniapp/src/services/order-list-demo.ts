import { orderGroup, type OrderFilter, type OrderListCard, type OrderListGroup, type OrderProduct } from './order-list'
import { reviewSampleTarget } from './review-examples'
import { DEMO_REVIEW_OWNER, reviewedIds } from './reviews'
import type { AfterSaleRequest, ConsumerOrder, OrderItem } from './consumer'

export const orderPreviewEnabled = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'
export const detailPreviewId = 'sample-3'

const strawberry: OrderProduct = {
  id: 'berry-1', productId: 'berry', name: '富顺生态草莓 现摘现发', unit: '500g/盒', amount: '39.90', quantity: 1,
  origin: '富顺', tags: ['产地直发', '新鲜采摘'], photo: '/static/storefront/sample-strawberry.jpg',
}
const greens: OrderProduct = {
  id: 'greens-1', productId: 'greens', name: '农家小白菜 新鲜直供', unit: '1斤', amount: '4.90', quantity: 2,
  origin: '富顺', tags: ['本地种植'], photo: '/static/storefront/sample-bokchoy.jpg',
}
const eggs: OrderProduct = {
  id: 'eggs-1', productId: 'eggs', name: '农家散养土鸡蛋 30枚', unit: '30枚/箱', amount: '34.90', quantity: 1,
  origin: '富顺', tags: ['散养土鸡'], photo: '/static/storefront/catalog-egg.png',
}

const cards: (OrderListCard & { filter: Exclude<OrderFilter, 'all'>; number: string })[] = [
  { id: 'sample-1', number: 'DEMO202611300001', shop: '山谷果园', status: '待付款', tone: 'pending',
    products: [{ ...strawberry, name:'山坡红颜草莓', unit:'500g/盒', origin:'重庆北碚', amount:'32.00', quantity:2 }],
    date: '2026-11-30T14:11:00+08:00', amount: '64.00', filter: 'pending_payment',
    buttons: [{ action: 'cancel', label: '取消订单' }, { action: 'pay', label: '去付款', style: 'solid' }] },
  { id: 'sample-2', number: 'DEMO202611250001', shop: '城郊绿源家庭农场', status: '待发货', tone: 'waiting',
    products: [greens], date: '2026-11-25T20:36:00+08:00', amount: '9.80', filter: 'awaiting_fulfillment',
    buttons: [{ action: 'after-sale', label: '申请退款' }, { action: 'detail', label: '查看详情', style: 'outline' }] },
  { id: detailPreviewId, number: 'DEMO202611290001', shop: '青禾农场', status: '待收货', tone: 'shipping',
    products: [{ ...eggs, name:'土鸡蛋（散养）', quantity:2 }],
    date: '2026-11-29T14:20:00+08:00', amount: '69.80', filter: 'shipped',
    banner: { action: 'logistics', title: '运输中', body: '包裹已从重庆分拨中心发出', at: '2026-11-29T18:45:00+08:00' },
    buttons: [{ action: 'logistics', label: '查看物流' }, { action: 'receipt', label: '确认收货', style: 'solid' }] },
  { id: reviewSampleTarget.orderId, number: reviewSampleTarget.orderNumber!, shop: reviewSampleTarget.storeName, status: '已完成', tone: 'complete',
    products: [{ ...strawberry, id: reviewSampleTarget.id, name: reviewSampleTarget.name }],
    date: reviewSampleTarget.orderedAt, amount: reviewSampleTarget.price, filter: 'completed',
    buttons: [{ action: 'reorder', label: '再来一单' }, { action: 'review', label: '去评价', style: 'solid' }] },
  { id: 'sample-5', number: 'DEMO202611280001', shop: '山谷果园', status: '退款处理中', tone: 'refund',
    products: [{ ...strawberry, id: 'berry-2', tags: [] }], date: '2026-11-28T20:17:00+08:00', amount: '39.90', refundAmount: '39.90', filter: 'after_sale',
    banner: { action: 'after-sale', title: '退款审核中', body: '等待商家审核' },
    buttons: [{ action: 'after-sale', label: '查看售后进度', style: 'outline' }] },
]

export function makeDetailPreview(): { order: ConsumerOrder; images: Record<string, string> } {
  const firstItem: OrderItem = { id:'berry-1',product_id:'berry',name:'山坡红颜草莓',unit:'500g / 份',quantity:1,unit_price:'32.00',line_total:'32.00',refundable_quantity:1,shipped_quantity:1 }
  const secondItem: OrderItem = { id:'eggs-1',product_id:'eggs',name:'土鸡蛋（散养）',unit:'30枚 / 箱',quantity:2,unit_price:'34.90',line_total:'69.80',refundable_quantity:0,shipped_quantity:2 }
  const stamp = (value: string) => '2026-11-29T' + value + ':00+08:00'
  const sale = (id: string, status: 'processing' | 'succeeded'): AfterSaleRequest => ({
    id,merchant_order_id:'demo-eggs',status:'approved_pending_refund',scope:'items',requested_amount:'34.90',
    reason:'部分商品在运输过程中破损，申请按数量退款。',created_at:stamp('17:35'),
    items:[{ order_item_id:secondItem.id,name:secondItem.name,unit:secondItem.unit,quantity:1,amount:'34.90' }],
    review_note:null,reviewed_at:stamp('18:05'),events:[],funds_settled:status === 'succeeded',notice:'此订单用于界面演示。',
    refund:{ id,out_refund_no:id,amount:'34.90',status,exception_code:null,requested_at:stamp('18:05'),verified_at:status === 'succeeded' ? stamp('18:20') : null,
      events:[],funds_settled:status === 'succeeded' },
  })
  const history = [sale('DEMO-REFUND-2','processing'),sale('DEMO-REFUND-1','succeeded')]
  return {
    images:{ berry:'/static/storefront/sample-strawberry-detail.jpg',eggs:'/static/storefront/catalog-egg.png' },
    order: {
      id:'DEMO202611290001',status:'paid',total_amount:'91.80',refund_amount:'34.90',created_at:stamp('14:20'),expires_at:stamp('14:50'),
      paid_at:stamp('14:21'),payment_method:'wechat',recipient_name:'模拟收货人',recipient_phone:'00000000000',
      address_text:'重庆市 渝北区 自戎贡耕示例小区 3 栋 1 单元',buyer_note:null,
      stores:[
        { id:'demo-berry',store_id:'demo-berry-shop',store_name:'山谷预发布果园',status:'shipped',subtotal_amount:'32.00',delivery_fee:'0.00',
          delivery_slot:null,shipping_carrier:'商家配送',shipping_tracking:null,shipped_at:stamp('16:30'),logistics:[],
          after_sale:null,after_sales:[],after_sale_count:0,after_sale_options:{ in_progress:false,items_available:true,whole_order_available:true,fulfillment_skipped:false },items:[firstItem] },
        { id:'demo-eggs',store_id:'demo-egg-shop',store_name:'青禾农场',status:'shipped',subtotal_amount:'69.80',delivery_fee:'0.00',
          delivery_slot:null,shipping_carrier:'中通快递',shipping_tracking:'DEMO731234567890',shipped_at:stamp('16:45'),
          logistics:[
            { id:'demo-shipped',event_type:'shipped',description:'商家已交付承运人',created_at:stamp('16:45'),source:'merchant_record' },
            { id:'demo-pickup',event_type:'picked_up',description:'【重庆市】包裹已到达重庆渝北区',created_at:stamp('17:20'),source:'merchant_record' },
            { id:'demo-transit',event_type:'in_transit',description:'【重庆市】包裹已从重庆分拨中心发出',created_at:stamp('18:45'),source:'merchant_record' },
          ],
          after_sale:history[0],after_sales:history,after_sale_count:history.length,
          after_sale_options:{ in_progress:true,items_available:false,whole_order_available:false,fulfillment_skipped:false },items:[secondItem] },
      ],
    },
  }
}

export function demoOrderGroups(filter: OrderFilter, keyword = '', completedReviews = reviewedIds(DEMO_REVIEW_OWNER)): OrderListGroup[] {
  const query = keyword.trim().toLowerCase()
  const reviewed = completedReviews.has(reviewSampleTarget.id)
  return [...cards].sort((a,b) => Date.parse(b.date) - Date.parse(a.date)).flatMap(card => {
    if (filter !== 'all' && card.filter !== filter && !(filter === 'review' && card.filter === 'completed' && !reviewed)) return []
    const shops: OrderListCard[] = card.filter === 'pending_payment' ? [
      { ...card, id:'sample-pending-berry' },
      { ...card, id:'sample-pending-greens', shop:'青禾农场', amount:'12.80',
        products:[{ ...greens, name:'现摘小白菜', unit:'500g', origin:'重庆渝北', amount:'12.80', quantity:1 }] },
    ] : card.id === detailPreviewId ? [
      { ...card, id:'demo-berry', shop:'山谷预发布果园', amount:'32.00',
        products:[{ ...strawberry, name:'山坡红颜草莓', amount:'32.00' }], banner:undefined },
      { ...card, id:'demo-eggs' },
    ] : card.filter === 'completed' ? [{
      ...card, status: filter === 'review' ? '待评价' : card.status,
      buttons: card.buttons.map(button => reviewed && button.action === 'review' ? { ...button, label: '查看评价' } : button),
    }] : [card]
    if (![card.number, ...shops.flatMap(shop => [shop.shop, ...shop.products.map(product => product.name)])]
      .some(value => value.toLowerCase().includes(query))) return []
    const amount = card.filter === 'pending_payment' ? '76.80' : card.id === detailPreviewId ? '91.80' : card.amount
    return [orderGroup(card.id, amount, shops, shops.length,
      card.filter === 'pending_payment' ? card.buttons : undefined)]
  })
}
