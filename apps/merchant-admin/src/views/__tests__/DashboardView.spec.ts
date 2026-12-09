import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import DashboardView from '../DashboardView.vue'

const api = vi.hoisted(() => ({
  me: vi.fn(),
  orders: vi.fn(),
  products: vi.fn(),
}))

const state = vi.hoisted(() => ({
  session: null as null | { token: string; profile: unknown },
}))

vi.mock('../../api/merchant', async () => {
  const { reactive } = await import('vue')
  state.session = reactive({ token: 'merchant-test-token', profile: null })
  return {
    merchantApi: api,
    merchantSession: state.session,
    orderStatusLabel: (status: string) => ({
      awaiting_fulfillment: '待发货',
      pending_payment: '待支付',
      shipped: '配送中',
      completed: '已完成',
    }[status] ?? status),
  }
})

describe('DashboardView', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    if (state.session) state.session.profile = null
  })

  it('renders KPI highlights, qualification tag, and order thumbnails with fallback', async () => {
    api.me.mockResolvedValue({
      business_name: '青禾生态农场',
      qualification_status: 'approved',
      stores: [{ id: 's1', name: '青禾生态农场', status: 'active' }],
    })
    api.orders.mockResolvedValue({
      status_counts: { ready_to_ship: 4, after_sale_requested: 2, shipped: 7, pending_payment: 1 },
      items: [
        {
          id: 'order-with-img-1234',
          store_name: '青禾生态农场',
          status: 'awaiting_fulfillment',
          charge_amount: '68.00',
          created_at: '2026-12-07T02:15:00Z',
          items: [{ id: 'i1', product_id: 'p1', name: '有机红颜草莓', image_url: '/api/v1/products/p1/image', unit: '2盒', quantity: 1 }],
        },
        {
          id: 'order-no-img-5678',
          store_name: '青禾生态农场',
          status: 'pending_payment',
          charge_amount: '12.80',
          created_at: '2026-12-07T01:00:00Z',
          items: [{ id: 'i2', product_id: 'p2', name: '现摘小白菜', image_url: null, unit: '500g', quantity: 1 }],
        },
      ],
    })
    api.products.mockResolvedValue({ total: 12, items: [] })

    const wrapper = mount(DashboardView, { global: { stubs: { RouterLink: { template: '<a><slot /></a>' } } } })
    await flushPromises()

    expect(wrapper.text()).toContain('青禾生态农场')
    expect(wrapper.text()).toContain('资质已通过')
    expect(wrapper.get('.task-card--alert strong.is-highlight').text()).toBe('2')
    const img = wrapper.find('.order-preview img')
    expect(img.exists()).toBe(true)
    expect(img.attributes('src')).toBe('/api/v1/products/p1/image')
    expect(wrapper.text()).toContain('现摘小白菜')
    expect(wrapper.find('.alert-error').exists()).toBe(false)
    wrapper.unmount()
  })

  it('shows partial error alert while still rendering fulfilled sections', async () => {
    api.me.mockResolvedValue({
      business_name: '青禾生态农场',
      qualification_status: 'pending',
      stores: [],
    })
    api.orders.mockRejectedValue(new Error('network error'))
    api.products.mockResolvedValue({ total: 6, items: [] })

    const wrapper = mount(DashboardView, { global: { stubs: { RouterLink: { template: '<a><slot /></a>' } } } })
    await flushPromises()

    expect(wrapper.get('.alert-error').text()).toContain('部分经营数据暂时无法加载')
    expect(wrapper.text()).toContain('6')
    wrapper.unmount()
  })
})
