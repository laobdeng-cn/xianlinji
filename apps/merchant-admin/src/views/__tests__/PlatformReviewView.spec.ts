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
  merchantInvites: vi.fn(),
  createMerchantInvite: vi.fn(),
  disableMerchantInvite: vi.fn(),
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

it('issues and disables directed merchant onboarding invite codes in the invites tab', async () => {
  const existingInvite = {
    id: 'inv-1',
    code: 'MCH-AA11BB',
    label: '宜宾高县合作社',
    is_active: true,
    max_uses: 3,
    used_count: 1,
    expires_at: '2027-01-19T00:00:00Z',
    created_at: '2026-12-19T08:00:00Z',
  }
  const createdInvite = {
    id: 'inv-2',
    code: 'MCH-CC22DD',
    label: '宜宾屏山茶园基地',
    is_active: true,
    max_uses: 2,
    used_count: 0,
    expires_at: '2027-01-18T00:00:00Z',
    created_at: '2026-12-19T09:00:00Z',
  }
  api.me.mockResolvedValue({ email: 'review@example.test' })
  api.queue.mockResolvedValue({ items: [] })
  api.merchantInvites
    .mockResolvedValueOnce({ items: [existingInvite] })
    .mockResolvedValueOnce({ items: [createdInvite, existingInvite] })
    .mockResolvedValueOnce({ items: [{ ...createdInvite, is_active: false }, existingInvite] })
  api.createMerchantInvite.mockResolvedValue(createdInvite)
  api.disableMerchantInvite.mockResolvedValue({ id: 'inv-2', is_active: false })

  const wrapper = mount(PlatformReviewView, { global: { stubs: { RouterLink: true } } })
  await flushPromises()

  const dialogEl = wrapper.get('dialog.confirm-dialog').element as HTMLDialogElement
  dialogEl.showModal = vi.fn(() => {
    dialogEl.returnValue = 'confirm'
    dialogEl.dispatchEvent(new Event('close'))
  })

  const inviteTab = wrapper.findAll('.review-tabs button').find(button => button.text().includes('定向入驻码'))!
  await inviteTab.trigger('click')
  await flushPromises()

  expect(api.merchantInvites).toHaveBeenCalledWith(50)
  expect(wrapper.text()).toContain('MCH-AA11BB')
  expect(wrapper.text()).toContain('生效中')

  await wrapper.get('.invite-issue-panel input[type="text"]').setValue('宜宾屏山茶园基地')
  const numberInputs = wrapper.findAll('.invite-issue-panel input[type="number"]')
  await numberInputs[0]!.setValue('2')
  await numberInputs[1]!.setValue('30')
  await wrapper.get('.invite-issue-panel form').trigger('submit.prevent')
  await flushPromises()

  expect(api.createMerchantInvite).toHaveBeenCalledWith({
    label: '宜宾屏山茶园基地',
    max_uses: 2,
    expires_days: 30,
  })
  expect(wrapper.text()).toContain('MCH-CC22DD')

  const disableBtn = wrapper.findAll('.invite-table button').find(btn => btn.text() === '停用')!
  await disableBtn.trigger('click')
  await flushPromises()

  expect(dialogEl.showModal).toHaveBeenCalledTimes(1)
  expect(api.disableMerchantInvite).toHaveBeenCalledWith('inv-2')
  expect(wrapper.text()).toContain('已停用')
  wrapper.unmount()
})
