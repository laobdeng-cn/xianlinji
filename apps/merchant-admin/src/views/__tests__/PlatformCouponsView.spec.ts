import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import PlatformCouponsView from '../PlatformCouponsView.vue'

const mocks = vi.hoisted(() => ({
  request: vi.fn(),
  categories: vi.fn(),
  stores: vi.fn(),
}))

vi.mock('../../api/qualification', () => ({
  request: mocks.request,
}))

vi.mock('../../api/catalog', () => ({
  catalogApi: {
    categories: mocks.categories,
    stores: mocks.stores,
  },
}))

describe('PlatformCouponsView', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    mocks.categories.mockResolvedValue([{ id: 'cat-1', name: '时令果蔬' }])
    mocks.stores.mockResolvedValue({ items: [{ id: 'store-1', name: '青禾农场' }] })
    mocks.request.mockResolvedValue({
      items: [
        {
          id: 'c1',
          title: '生鲜85折',
          coupon_kind: 'discount',
          scope_type: 'category',
          store_id: null,
          store_name: null,
          category_id: 'cat-1',
          category_name: '时令果蔬',
          minimum_cents: 6000,
          discount_cents: 0,
          discount_bps: 8500,
          max_discount_cents: 2000,
          new_user_only: false,
          starts_at: '2026-12-07T00:00:00+08:00',
          ends_at: '2026-12-31T23:59:00+08:00',
          remaining: 88,
        },
      ],
      has_more: false,
    })
  })

  it('renders discount benefit text and filters campaigns by coupon_kind', async () => {
    const wrapper = mount(PlatformCouponsView)
    await flushPromises()

    expect(wrapper.text()).toContain('生鲜85折')
    expect(wrapper.text()).toContain('满 ¥60.00 享 8.5 折（最高减 ¥20.00）')
    expect(wrapper.text()).toContain('品类：时令果蔬')

    const discountChip = wrapper.findAll('.kind-filters button').find(b => b.text() === '折扣券')!
    await discountChip.trigger('click')
    await flushPromises()

    expect(mocks.request).toHaveBeenLastCalledWith('/coupon-campaigns?offset=0&kind=discount', 'platform')
    wrapper.unmount()
  })
})
