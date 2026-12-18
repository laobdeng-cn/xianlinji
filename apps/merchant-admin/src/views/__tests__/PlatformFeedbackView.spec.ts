import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import PlatformFeedbackView from '../PlatformFeedbackView.vue'

const api = vi.hoisted(() => ({
  feedbackList: vi.fn(),
  replyFeedback: vi.fn(),
  dispatchSubscribe: vi.fn(),
}))

vi.mock('../../api/qualification', () => ({
  platformApi: api,
  platformSession: { token: 'platform-test-token', email: 'platform@example.test' },
}))

describe('PlatformFeedbackView', () => {
  const sampleTicket = {
    id: 'ticket-1',
    user_id: 'user-1',
    category: 'delivery' as const,
    content: '预约时段配送迟到了半小时',
    contact: '13800001234',
    order_id: 'order-1',
    status: 'open' as const,
    platform_reply: null,
    replied_at: null,
    created_at: '2026-12-07T02:00:00Z',
  }

  beforeEach(() => {
    vi.resetAllMocks()
    api.feedbackList.mockResolvedValue({ items: [sampleTicket], has_more: false })
  })

  it('validates reply length, replies to a ticket, and dispatches subscribe queue', async () => {
    api.replyFeedback.mockResolvedValue({
      ...sampleTicket,
      status: 'replied',
      platform_reply: '已核实并为您补发优惠券，抱歉久等。',
      replied_at: '2026-12-07T03:00:00Z',
    })
    api.dispatchSubscribe.mockResolvedValue({
      processed: 3, sent: 2, retried: 1, failed: 0, skipped_unconfigured: 0,
    })

    const wrapper = mount(PlatformFeedbackView)
    await flushPromises()

    expect(wrapper.text()).toContain('预约时段配送迟到了半小时')
    const replyBtn = wrapper.findAll('button').find(b => b.text() === '保存回复并通知')!
    await replyBtn.trigger('click')
    expect(wrapper.get('.alert-error').text()).toContain('至少 2 个字')
    expect(api.replyFeedback).not.toHaveBeenCalled()

    await wrapper.find('textarea').setValue('已核实并为您补发优惠券，抱歉久等。')
    await replyBtn.trigger('click')
    await flushPromises()
    expect(api.replyFeedback).toHaveBeenCalledWith('ticket-1', '已核实并为您补发优惠券，抱歉久等。', 'replied')
    expect(wrapper.get('.success-notice').text()).toContain('已回复工单')

    const dispatchBtn = wrapper.findAll('button').find(b => b.text() === '立即派发微信订阅队列')!
    await dispatchBtn.trigger('click')
    await flushPromises()
    expect(api.dispatchSubscribe).toHaveBeenCalledWith(50)
    expect(wrapper.get('.success-notice').text()).toContain('处理 3 条，成功 2，待重试 1')
    wrapper.unmount()
  })

  it('shows unconfirmed count and warns not to resend when unconfirmed is non-zero', async () => {
    api.dispatchSubscribe.mockResolvedValue({
      processed: 5, sent: 2, retried: 1, failed: 0, skipped_unconfigured: 0, unconfirmed: 2,
    })

    const wrapper = mount(PlatformFeedbackView)
    await flushPromises()

    const dispatchBtn = wrapper.findAll('button').find(b => b.text() === '立即派发微信订阅队列')!
    await dispatchBtn.trigger('click')
    await flushPromises()

    const text = wrapper.get('.success-notice').text()
    expect(text).toContain('处理 5 条，成功 2，待重试 1，失败 0，未配置跳过 0，待核查 2。')
    expect(text).toContain('不要重复发送')
    wrapper.unmount()
  })

  it('defaults unconfirmed count to 0 without resend warning for legacy responses', async () => {
    api.dispatchSubscribe.mockResolvedValue({
      processed: 3, sent: 2, retried: 1, failed: 0, skipped_unconfigured: 0,
    })

    const wrapper = mount(PlatformFeedbackView)
    await flushPromises()

    const dispatchBtn = wrapper.findAll('button').find(b => b.text() === '立即派发微信订阅队列')!
    await dispatchBtn.trigger('click')
    await flushPromises()

    const text = wrapper.get('.success-notice').text()
    expect(text).toContain('处理 3 条，成功 2，待重试 1，失败 0，未配置跳过 0，待核查 0。')
    expect(text).not.toContain('不要重复发送')
    wrapper.unmount()
  })
})
