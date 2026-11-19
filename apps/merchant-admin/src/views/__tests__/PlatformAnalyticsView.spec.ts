import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import type { OperationsDiagnostics } from '../../api/analyticsDetail'
import PlatformAnalyticsView from '../PlatformAnalyticsView.vue'

const api = vi.hoisted(() => ({
  overview: vi.fn(),
  exportDaily: vi.fn(),
  stores: vi.fn(),
  insights: vi.fn(),
  download: vi.fn(),
}))

vi.mock('../../api/analytics', () => ({
  analyticsApi: { overview: api.overview, exportDaily: api.exportDaily },
}))
vi.mock('../../api/analyticsDetail', () => ({
  analyticsDetailApi: { stores: api.stores, insights: api.insights, download: api.download },
}))
vi.mock('../../api/qualification', () => ({
  platformSession: { token: 'platform-test-token', email: '' },
}))

const green = { id: 'store-green', name: '青禾农场', status: 'active' }
const hong = { id: 'store-hong', name: '宏运农场', status: 'active' }

function details(storeId: string | null) {
  return {
    scope: { id: storeId, name: storeId === green.id ? green.name : storeId === hong.id ? hong.name : '全平台', type: storeId ? 'store' : 'platform' },
    window: { start: '2026-10-19', end: '2026-11-17', timezone: 'Asia/Shanghai', generated_at: '2026-11-17T08:00:00Z' },
    conversion: { created_cohort: 3, cohort_paid_as_of_now: 0, rate_percent: '0.00', denominator: storeId ? '本店铺子订单' : '父订单', note: '创建队列' },
    cash_flow: { paid_orders: 0, verified_gmv: '0.00', verified_refunds: '0.00', net_verified_flow: '0.00', successful_refund_count: 0, average_paid_order_value: '0.00' },
    daily: [], stores: { items: [], limit: 30 }, products: { items: [], limit: 30 },
    inventory: { items: [], limit: 30, sellable_count: 0, threshold: 10, note: '实时库存' },
  }
}

const overview = {
  window: { start: '2026-10-19', end: '2026-11-17', generated_at: '2026-11-17T08:00:00Z', note: '运营数据' },
  summary: { verified_gmv: '0.00', paid_orders: 0, verified_refunds: '0.00', refund_success_count: 0, net_verified_flow: '0.00', created_orders: 3 },
  inventory: { low_stock_total: 1, threshold: 10, items: [], limit: 20 },
  catalog: { active_stores: 1, stores: 1, on_sale_approved: 4, products: 4 },
  lifecycle: {}, fulfillment: {}, after_sales: {}, refund_cases: {}, daily: [], top_stores: [], top_products: [],
}

async function page() {
  const wrapper = mount(PlatformAnalyticsView, { global: { stubs: { RouterLink: true } } })
  await flushPromises()
  return wrapper
}

function button(wrapper: Awaited<ReturnType<typeof page>>, text: string) {
  const found = wrapper.findAll('button').find((item) => item.text() === text)
  if (!found) throw new Error('Missing button: ' + text)
  return found
}

describe('Platform Analytics store scope', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    api.overview.mockResolvedValue(overview)
    api.stores.mockResolvedValue({ items: [green, hong], limit: 100 })
    api.insights.mockImplementation(async (filter: { store_id?: string }) => details(filter.store_id ?? null))
    api.download.mockResolvedValue(undefined)
  })

  it('keeps an active store in the dropdown when a subsequent search omits it', async () => {
    const wrapper = await page()
    const select = wrapper.get('select[aria-label="选择店铺分析范围"]')
    await select.setValue(green.id)
    await flushPromises()

    api.stores.mockResolvedValueOnce({ items: [hong], limit: 100 })
    await wrapper.get('input[placeholder="店铺名称"]').setValue('宏运')
    await button(wrapper, '搜索').trigger('click')
    await flushPromises()

    expect((select.element as HTMLSelectElement).value).toBe(green.id)
    expect(select.text()).toContain('青禾农场')
    expect(select.text()).toContain('宏运农场')
    expect(wrapper.get('.deep-panel .mini-tag').text()).toBe('青禾农场')
    await button(wrapper, '店铺经营 CSV').trigger('click')
    await flushPromises()
    expect(api.download).toHaveBeenLastCalledWith('stores', expect.objectContaining({ store_id: green.id }))

    // An empty search must also preserve the selected scope; only explicit
    // selection of "全平台" may remove store_id from requests.
    api.stores.mockResolvedValueOnce({ items: [], limit: 100 })
    await wrapper.get('input[placeholder="店铺名称"]').setValue('不存在的店铺')
    await button(wrapper, '搜索').trigger('click')
    await flushPromises()
    expect((select.element as HTMLSelectElement).value).toBe(green.id)
    expect(select.text()).toContain('青禾农场')
    await select.setValue('')
    await flushPromises()
    await button(wrapper, '当前库存风险 CSV').trigger('click')
    await flushPromises()
    expect(api.download).toHaveBeenLastCalledWith('inventory', expect.not.objectContaining({ store_id: expect.anything() }))
    wrapper.unmount()
  })

  it('blocks exports during scope changes and when date filters differ from the displayed report', async () => {
    const wrapper = await page()
    let release!: (data: ReturnType<typeof details>) => void
    const pending = new Promise<ReturnType<typeof details>>((resolve) => { release = resolve })
    api.insights.mockReturnValueOnce(pending)

    await wrapper.get('select[aria-label="选择店铺分析范围"]').setValue(green.id)
    expect(wrapper.find('.deep-kpis').exists()).toBe(false)
    expect(button(wrapper, '店铺经营 CSV').attributes('disabled')).toBeDefined()
    release(details(green.id))
    await flushPromises()
    expect(wrapper.get('.deep-panel .mini-tag').text()).toBe('青禾农场')
    expect(button(wrapper, '店铺经营 CSV').attributes('disabled')).toBeUndefined()

    await wrapper.findAll('input[type="date"]')[0]!.setValue('2026-10-20')
    expect(button(wrapper, '店铺经营 CSV').attributes('disabled')).toBeDefined()
    await button(wrapper, '更新数据').trigger('click')
    await flushPromises()
    expect(button(wrapper, '店铺经营 CSV').attributes('disabled')).toBeUndefined()
    await button(wrapper, '商品销售 CSV').trigger('click')
    await flushPromises()
    expect(api.download).toHaveBeenLastCalledWith('products', expect.objectContaining({
      store_id: green.id, start: '2026-10-20',
    }))
    wrapper.unmount()
  })

  it('ignores an outdated search response arriving after the newest search', async () => {
    const wrapper = await page()
    let resolveOld!: (data: { items: typeof green[]; limit: number }) => void
    api.stores.mockImplementationOnce(() => new Promise((resolve) => { resolveOld = resolve }))
    await wrapper.get('input[placeholder="店铺名称"]').setValue('青禾')
    await button(wrapper, '搜索').trigger('click')

    api.stores.mockResolvedValueOnce({ items: [hong], limit: 100 })
    await wrapper.get('input[placeholder="店铺名称"]').setValue('宏运')
    // Enter triggers another search even while the previous one is running.
    await wrapper.get('input[placeholder="店铺名称"]').trigger('keyup.enter')
    await flushPromises()
    resolveOld({ items: [green], limit: 100 })
    await flushPromises()
    expect(wrapper.get('select[aria-label="选择店铺分析范围"]').text()).toContain('宏运农场')
    expect(wrapper.get('select[aria-label="选择店铺分析范围"]').text()).not.toContain('青禾农场')
    wrapper.unmount()
  })

  it('exports the displayed overview range and ignores late overview responses', async () => {
    const wrapper = await page()
    await wrapper.findAll('input[type="date"]')[0]!.setValue('2026-10-20')
    expect(button(wrapper, '导出每日 CSV').attributes('disabled')).toBeDefined()

    let finishOld!: (value: typeof overview) => void
    api.overview.mockImplementationOnce(() => new Promise(resolve => { finishOld = resolve }))
    await button(wrapper, '近 7 天').trigger('click')
    const newest = { ...overview, window: { ...overview.window, note: '最新总览' } }
    api.overview.mockResolvedValueOnce(newest)
    await button(wrapper, '近 90 天').trigger('click')
    await flushPromises()
    finishOld({ ...overview, window: { ...overview.window, note: '旧的总览' } })
    await flushPromises()
    expect(wrapper.get('.financial-note').text()).toContain('最新总览')
    const filters = api.overview.mock.lastCall?.[0]
    await button(wrapper, '导出每日 CSV').trigger('click')
    expect(api.exportDaily).toHaveBeenCalledExactlyOnceWith(filters)
    wrapper.unmount()
  })

  it('uses the diagnostic store filter even when that store is missing from the search results', async () => {
    const diagnostics: OperationsDiagnostics = {
      items: [{
        code: 'out_of_stock', priority: 'high', count: 1,
        examples: [{ id: 'product-1', name: '白菜', store_id: green.id,
          store_name: green.name, store_status: green.status, value: 0 }],
      }],
      example_limit: 5,
      mature_order_hours: 48,
      fulfillment_grace_hours: 48,
      conversion: { created: 3, paid: 0, minimum_orders: 10, threshold_percent: 30, rate_percent: '0.00' },
      zero_sales: { elapsed_days: 7, minimum_days: 14 },
    }
    api.stores.mockResolvedValue({ items: [hong], limit: 100 })
    api.insights.mockImplementation(async (filter: { store_id?: string }) => ({
      ...details(filter.store_id ?? null), diagnostics,
    }))
    const wrapper = await page()
    expect(wrapper.get('.operations-diagnostics').text()).toContain('支付转化暂未诊断')
    expect(wrapper.get('.operations-diagnostics').text()).toContain('在售商品已售罄')
    await wrapper.get(`button[aria-label="筛选 ${green.name}"]`).trigger('click')
    await flushPromises()
    expect(api.insights).toHaveBeenLastCalledWith(expect.objectContaining({ store_id: green.id }))
    expect(wrapper.get('.deep-panel .mini-tag').text()).toBe(green.name)
    expect(wrapper.get('select[aria-label="选择店铺分析范围"]').text()).toContain(green.name)
    expect(wrapper.find(`button[aria-label="筛选 ${green.name}"]`).exists()).toBe(false)
    await wrapper.findAll('input[type="date"]')[0]!.setValue('2026-10-20')
    expect(wrapper.find('.operations-diagnostics').exists()).toBe(false)
    wrapper.unmount()
  })
})
