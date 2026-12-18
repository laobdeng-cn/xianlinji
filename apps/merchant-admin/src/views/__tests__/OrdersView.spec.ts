import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { reactive } from 'vue'
import OrdersView from '../OrdersView.vue'

const api = vi.hoisted(() => ({
  orders: vi.fn(),
  shipOrder: vi.fn(),
}))

const routerPush = vi.hoisted(() => vi.fn())
const mockRoute = reactive({
  path: '/orders',
  fullPath: '/orders?q=XLJ2026',
  query: { q: 'XLJ2026' } as Record<string, string>,
})

vi.mock('vue-router', () => ({
  RouterLink: { template: '<a><slot /></a>' },
  useRoute: () => mockRoute,
  useRouter: () => ({ push: routerPush }),
}))

vi.mock('../../api/merchant', () => ({
  merchantApi: api,
  orderStatuses: {
    pending_payment: '待支付',
    awaiting_fulfillment: '待发货',
    shipped: '配送中',
    completed: '已完成',
    cancelled: '已取消',
  },
  orderStatusLabel: (status: string) => ({
    pending_payment: '待支付',
    awaiting_fulfillment: '待发货',
    shipped: '配送中',
    completed: '已完成',
    cancelled: '已取消',
  }[status] ?? status),
  deliveryWindowLabel: () => '今日 16:00-18:00',
}))

describe('OrdersView', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    mockRoute.path = '/orders'
    mockRoute.query = { q: 'XLJ2026' }
    mockRoute.fullPath = '/orders?q=XLJ2026'
  })

  it('passes route ?q= search query to merchantApi.orders and renders product rows', async () => {
    api.orders.mockResolvedValue({
      total: 1,
      status_counts: {
        all: 1,
        ready_to_ship: 1,
        after_sale_requested: 0,
        pending_payment: 0,
        awaiting_fulfillment: 1,
        shipped: 0,
        completed: 0,
        cancelled: 0,
      },
      items: [
        {
          id: 'XLJ202612120001',
          store_name: '青禾生态农场',
          status: 'awaiting_fulfillment',
          charge_amount: '68.00',
          created_at: '2026-12-12T04:15:00Z',
          shipment_blocked: false,
          delivery_slot: null,
          shipping_carrier: null,
          shipping_tracking: null,
          wechat_shipping_enabled: false,
          wechat_shipping: null,
          after_sale: null,
          live_sources: [],
          items: [
            {
              product_id: 'p1',
              name: '有机红颜草莓',
              image_url: '/api/v1/products/p1/image',
              unit: '2盒',
              quantity: 1,
              fulfillment_quantity: 1,
            },
          ],
        },
      ],
    })

    const wrapper = mount(OrdersView)
    await flushPromises()

    expect(api.orders).toHaveBeenCalledWith(expect.objectContaining({
      q: 'XLJ2026',
      limit: 12,
      offset: 0,
    }))
    expect(wrapper.text()).toContain('有机红颜草莓')
    expect(wrapper.text()).toContain('¥68.00')
    expect(wrapper.text()).toContain('录入发货')
    expect(wrapper.get('.order-line-thumb img').attributes('src')).toBe('/api/v1/products/p1/image')
    wrapper.unmount()
  })

  it('shows shimmer skeleton rows while loading', async () => {
    let resolveLoad!: (value: unknown) => void
    api.orders.mockReturnValue(new Promise((resolve) => { resolveLoad = resolve }))

    const wrapper = mount(OrdersView)
    await flushPromises()

    expect(wrapper.findAll('.skeleton-row').length).toBeGreaterThanOrEqual(3)

    resolveLoad({
      total: 0,
      status_counts: { all: 0, ready_to_ship: 0, after_sale_requested: 0 },
      items: [],
    })
    await flushPromises()
    expect(wrapper.find('.skeleton-row').exists()).toBe(false)
    expect(wrapper.text()).toContain('暂无符合筛选条件的订单')
    wrapper.unmount()
  })
})
