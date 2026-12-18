import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import PlatformWithdrawalsView from '../PlatformWithdrawalsView.vue'

const api = vi.hoisted(() => ({
  withdrawalQueue: vi.fn(),
  withdrawalDetail: vi.fn(),
  updateWithdrawal: vi.fn(),
  sandboxPayout: vi.fn(),
  queryPayout: vi.fn(),
}))

vi.mock('../../api/qualification', () => ({
  platformApi: api,
  platformSession: { token: 'platform-test-token', email: 'reviewer@xianlinji.test' },
}))

const sampleRow = {
  id: 'wd-1001',
  promoter_id: 'prom-1',
  nickname: '邻里团长小张',
  amount: '128.50',
  status: 'processing' as const,
  created_at: '2026-12-12T02:00:00Z',
  payout_mode: null,
}

const sampleDetail = {
  id: 'wd-1001',
  amount: '128.50',
  status: 'processing' as const,
  revision: 3,
  payout_mode: null,
  payout_reference: null,
  paid_at: null,
  balance: {
    available_amount: '200.00',
    held_amount: '0.00',
    reserved_amount: '128.50',
    paid_amount: '500.00',
    shortfall_amount: '0.00',
  },
  payout_attempts: [],
  payout_evidence: [],
  events: [],
}

describe('PlatformWithdrawalsView', () => {
  const originalShowModal = HTMLDialogElement.prototype.showModal
  const originalClose = HTMLDialogElement.prototype.close
  const originalScrollIntoView = Element.prototype.scrollIntoView

  beforeEach(() => {
    vi.resetAllMocks()
    HTMLDialogElement.prototype.showModal = function showModal() {
      this.setAttribute('open', '')
    }
    HTMLDialogElement.prototype.close = function close() {
      this.removeAttribute('open')
    }
    Element.prototype.scrollIntoView = vi.fn()
    api.withdrawalQueue.mockResolvedValue({
      total: 1,
      manual_payout_enabled: true,
      sandbox_payout_enabled: false,
      sandbox_channel_ready: false,
      wechat_payout_verify_enabled: false,
      items: [sampleRow],
    })
    api.withdrawalDetail.mockResolvedValue(sampleDetail)
  })

  afterEach(() => {
    HTMLDialogElement.prototype.showModal = originalShowModal
    HTMLDialogElement.prototype.close = originalClose
    Element.prototype.scrollIntoView = originalScrollIntoView
  })

  it('requires ActionConfirmDialog confirmation before submitting record_paid', async () => {
    api.updateWithdrawal.mockResolvedValue({
      ...sampleDetail,
      status: 'paid',
      revision: 4,
      payout_reference: 'BANK202612120001',
      paid_at: '2026-12-12T03:00:00Z',
    })

    const wrapper = mount(PlatformWithdrawalsView, {
      global: { stubs: { RouterLink: { template: '<a><slot /></a>' } } },
    })
    await flushPromises()

    expect(wrapper.text()).toContain('邻里团长小张')
    const detailBtn = wrapper.findAll('table button').find(btn => btn.text() === '查看详情')!
    await detailBtn.trigger('click')
    await flushPromises()

    await wrapper.get('.action-form input').setValue('BANK202612120001')
    await wrapper.get('.action-form textarea').setValue('已核对银行回单金额与户名')
    await wrapper.get('.action-form').trigger('submit')
    await flushPromises()

    // Must not submit before confirming in ActionConfirmDialog
    expect(api.updateWithdrawal).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('确认登记外部打款凭证')

    const dialogEl = wrapper.get('dialog').element as HTMLDialogElement
    const confirmBtn = wrapper.findAll('dialog button').find(btn => btn.text() === '确定登记')!
    expect(confirmBtn.attributes('value')).toBe('confirm')
    dialogEl.returnValue = 'confirm'
    dialogEl.dispatchEvent(new Event('close'))
    await flushPromises()

    expect(api.updateWithdrawal).toHaveBeenCalledWith('wd-1001', {
      expected_revision: 3,
      note: '已核对银行回单金额与户名',
      action: 'record_paid',
      payout_reference: 'BANK202612120001',
    })
    expect(wrapper.text()).toContain('操作已保存')
    wrapper.unmount()
  })
})
