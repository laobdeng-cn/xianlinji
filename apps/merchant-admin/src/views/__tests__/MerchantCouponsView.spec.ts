import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import MerchantCouponsView from '../MerchantCouponsView.vue'

const api = vi.hoisted(() => ({
  me: vi.fn(),
  coupons: vi.fn(),
  createCoupon: vi.fn(),
}))

const session = vi.hoisted(() => ({
  token: 'merchant-test-token',
  profile: {
    business_name: '青禾预发布农场',
    stores: [{ id: 'store-1', name: '青禾预发布农场', status: 'active' }],
  },
}))

vi.mock('../../api/merchant', () => ({
  merchantApi: api,
  merchantSession: session,
}))

describe('MerchantCouponsView', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    api.coupons.mockResolvedValue({ items: [], has_more: false })
  })

  it('validates invalid reduction amounts and submits discount shop coupons cleanly', async () => {
    api.createCoupon.mockResolvedValue({
      id: 'camp-1',
      title: '青禾会员88折',
      coupon_kind: 'shop',
      scope_type: 'store',
      store_id: 'store-1',
      store_name: '青禾预发布农场',
      minimum_cents: 5000,
      discount_cents: 0,
      discount_bps: 8800,
      max_discount_cents: 1500,
      new_user_only: false,
      starts_at: '2026-12-08T00:00:00+08:00',
      ends_at: '2026-12-20T23:59:00+08:00',
      remaining: 50,
    })

    const wrapper = mount(MerchantCouponsView)
    await flushPromises()

    // Switch to discount mode and submit a valid discount shop coupon.
    const selects = wrapper.findAll('select')
    await selects[1]!.setValue('discount')
    await wrapper.find('input[placeholder*="满89减15"]').setValue('青禾会员88折')
    await wrapper.find('input[placeholder="如 89"]').setValue('50')
    await wrapper.find('input[placeholder="如 8.8"]').setValue('8.8')
    await wrapper.find('input[placeholder="如 30"]').setValue('15')
    const dtInputs = wrapper.findAll('input[type="datetime-local"]')
    await dtInputs[0]!.setValue('2026-12-08T00:00')
    await dtInputs[1]!.setValue('2026-12-20T23:59')

    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(api.createCoupon).toHaveBeenCalledTimes(1)
    expect(api.createCoupon.mock.calls[0]![0]).toMatchObject({
      store_id: 'store-1',
      title: '青禾会员88折',
      minimum_cents: 5000,
      discount_cents: 0,
      discount_bps: 8800,
      max_discount_cents: 1500,
    })
    expect(wrapper.get('.success-notice').text()).toContain('青禾会员88折')
    wrapper.unmount()
  })
})
