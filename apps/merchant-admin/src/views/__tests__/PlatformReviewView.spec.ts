import { flushPromises, mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import PlatformReviewView from '../PlatformReviewView.vue'

const api = vi.hoisted(() => ({
  me: vi.fn(),
  queue: vi.fn(),
  products: vi.fn(),
  productDetail: vi.fn(),
  productHistory: vi.fn(),
  productImage: vi.fn(),
}))

vi.mock('../../api/qualification', () => ({
  platformApi: api,
  platformSession: { token: 'test-token', email: '' },
  clearPlatformToken: vi.fn(),
  setPlatformToken: vi.fn(),
}))

it('keeps the most recently selected product when an earlier response arrives late', async () => {
  const first = { id: 'first', name: '早市鲜蔬', review_status: 'pending', merchant_name: '青禾农场', store_name: '青禾农场' }
  const second = { ...first, id: 'second', name: '周末果篮' }
  const detail = (candidate: typeof first) => ({
    product: { ...candidate, has_image: false, price: '16.00', unit: '篮' },
    store_name: candidate.store_name,
    merchant_name: candidate.merchant_name,
    qualification_status: 'approved',
  })
  let finishFirst = () => {}
  const pendingFirst = new Promise(resolve => { finishFirst = () => resolve(detail(first)) })
  api.me.mockResolvedValue({ email: 'review@example.test' })
  api.queue.mockResolvedValue({ items: [] })
  api.products.mockResolvedValue({ items: [first, second] })
  api.productHistory.mockResolvedValue([])
  api.productDetail.mockImplementation((id: string) =>
    id === first.id ? pendingFirst : Promise.resolve(detail(second)),
  )

  const wrapper = mount(PlatformReviewView, { global: { stubs: { RouterLink: true } } })
  await flushPromises()
  const productTab = wrapper.findAll('.review-tabs button').find(button => button.text() === '商品上架')!
  await productTab.trigger('click')
  await flushPromises()

  const [firstRow, secondRow] = wrapper.findAll('.review-list-item')
  await firstRow!.trigger('click')
  expect(wrapper.get('.review-detail').text()).toContain('正在读取商品资料')
  await secondRow!.trigger('click')
  await flushPromises()
  finishFirst()
  await flushPromises()

  expect(wrapper.get('.review-detail-heading h2').text()).toBe(second.name)
  expect(wrapper.get('.review-list-item--selected').text()).toContain(second.name)
  wrapper.unmount()
})
