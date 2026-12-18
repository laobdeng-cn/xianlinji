<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { liveDate, liveStatusLabels } from '../api/live'
import { merchantApi } from '../api/merchant'
import { platformApi, platformSession } from '../api/qualification'
import { periodCaseLabels, periodKinds, periodOutcomes } from '../api/wechatShopPeriod'
import { settlementLabels, settlementReviewLabels } from '../api/wechatShopSettlement'
import { shopTradeCents } from '../api/wechatShopTrade'
import type { LiveShopDataStatus } from '../api/wechatShopOperations'
import LiveShopDataNotice from '../components/LiveShopDataNotice.vue'
import WechatShopLiveProducts from '../components/WechatShopLiveProducts.vue'
import type { ShopReport, ShopReportFlow, ShopReportOrderFilter, ShopReportTab } from '../api/wechatShopLiveReport'

const props = defineProps<{ platform?: boolean }>()
const route = useRoute()
const api = computed(() => props.platform ? platformApi : merchantApi)
const root = computed(() => props.platform ? '/platform-wechat-shop' : '/wechat-shop')
const livePath = computed(() => props.platform ? '/platform-live' : '/live')
const operationsPath = computed(() => props.platform ? '/platform-wechat-shop-operations' : '/wechat-shop-operations')
const sessionId = computed(() => String(route.params.sessionId ?? ''))
const showProducts = computed(() => route.query.view === 'products')
const report = ref<ShopReport | null>(null)
const dataStatus = ref<LiveShopDataStatus | null>(null)
const statusBusy = ref(false)
const statusUnavailable = ref(false)
const tab = ref<ShopReportTab>('orders')
const orderFilter = ref<ShopReportOrderFilter>('all')
const kind = ref<number | null>(null)
const direction = ref<1 | 2 | null>(null)
const page = ref(1)
const pageSize = 20
const busy = ref(false)
const linesReady = ref(false)
const error = ref('')
const S = computed(() => report.value?.summary)
const pages = computed(() => Math.max(1, Math.ceil((report.value?.total ?? 0) / pageSize)))
let version = 0
let statusVersion = 0

const tabs: Record<ShopReportTab, string> = {
  orders: '直播订单', refunds: '成功退款', funds: '已归属流水',
  unassigned: '未计入款项', fund_reviews: '待复核流水',
}
const filters: Record<ShopReportOrderFilter, string> = {
  all: '全部直播订单', paid: '已支付订单', waiting: '待结算或出账', unchecked: '尚未核对', stale: '有新数据', review: '待复核订单',
}
const issueLabels = {
  ...periodOutcomes, pending_link: '等待重新确认归属', statement_missing: '账期缺少此流水',
  ambiguous_flow: '存在多条归属证据', unsupported_type: '账期资金类型已变更',
}
const money = (cents: number | null) => shopTradeCents(cents)
const fundLabel = (value: number | null) => value === null ? '—' : periodKinds[value] ?? '其他资金'

function fundAmount(group: number, method: 'credit' | 'debit' | 'income' | 'expense') {
  const records = (S.value?.funds ?? []).filter(row => row.kind === group)
  if (!records.length) return null
  const credit = records.find(row => row.direction === 1)?.cents ?? 0
  const debit = records.find(row => row.direction === 2)?.cents ?? 0
  if (method === 'credit') return credit
  if (method === 'debit') return debit
  return method === 'income' ? credit - debit : debit - credit
}

const finance = computed(() => [
  { label: '订单实收净额', group: 1, direction: null, cents: fundAmount(1, 'income') },
  { label: '资金退款净支出', group: 3, direction: null, cents: fundAmount(3, 'expense') },
  { label: '达人佣金扣款', group: 10, direction: 2 as const, cents: fundAmount(10, 'debit') },
  { label: '达人佣金冲回', group: 10, direction: 1 as const, cents: fundAmount(10, 'credit') },
  { label: '平台技术服务费净支出', group: 11, direction: null, cents: fundAmount(11, 'expense') },
  { label: '机构服务费净支出', group: 12, direction: null, cents: fundAmount(12, 'expense') },
])

async function load(next = 1): Promise<void> {
  if (props.platform && !platformSession.token) return
  const current = ++version
  busy.value = true
  error.value = ''
  try {
    const params = new URLSearchParams({
      tab: tab.value, order_filter: orderFilter.value, limit: String(pageSize), offset: String((next - 1) * pageSize),
    })
    if (kind.value !== null) params.set('kind', String(kind.value))
    if (direction.value !== null) params.set('direction', String(direction.value))
    const data = await api.value.shopLiveReport(sessionId.value, params)
    if (current !== version) return
    const last = Math.max(1, Math.ceil(data.total / pageSize))
    if (next > last) {
      await load(last)
      return
    }
    report.value = data
    page.value = next
    linesReady.value = true
  } catch (reason) {
    if (current === version) error.value = reason instanceof Error ? reason.message : '暂时无法读取直播复盘'
  } finally {
    if (current === version) busy.value = false
  }
}

function show(next: ShopReportTab, filter: ShopReportOrderFilter = 'all', fund: number | null = null, side: 1 | 2 | null = null) {
  linesReady.value = false
  tab.value = next
  orderFilter.value = filter
  kind.value = fund
  direction.value = side
  void load()
}

function orderLink(order: string, snapshot: string, refund?: string) {
  return { path: root.value + '-orders', query: {
    order: refund || order, store: report.value?.session.store_id, live: sessionId.value,
    detail: refund ? undefined : snapshot, kind: refund ? 'refunds' : undefined,
  } }
}

function settlementLink(order: string, snapshot: string, flow?: string) {
  return { path: root.value + '-settlement', query: {
    order, store: report.value?.session.store_id, live: sessionId.value, detail: snapshot, flow,
  } }
}

function flowLink(row: ShopReportFlow) {
  if (row.period_id) return { path: root.value + '-fund-periods', query: {
    store: report.value?.session.store_id, period: row.period_id, flow: row.source === 'statement' ? row.flow_id : undefined,
  } }
  return row.order_id && row.order_snapshot_id ? settlementLink(row.order_id, row.order_snapshot_id, row.flow_id) : null
}

async function refresh(next = 1) {
  if (props.platform && !platformSession.token) return
  const current = ++statusVersion
  statusBusy.value = true
  statusUnavailable.value = false
  try {
    const status = await api.value.shopLiveDataStatus(sessionId.value)
    if (current !== statusVersion) return
    dataStatus.value = status
    if (!status.bound) {
      ++version
      busy.value = false
      report.value = null
      error.value = ''
    }
  } catch {
    if (current === statusVersion) {
      dataStatus.value = null
      statusUnavailable.value = true
    }
  } finally {
    if (current === statusVersion) statusBusy.value = false
  }
  if (current === statusVersion && dataStatus.value?.bound !== false) await load(next)
}

watch([sessionId, () => props.platform], () => {
  ++version
  busy.value = false
  report.value = dataStatus.value = null
  error.value = ''
  linesReady.value = false
  tab.value = 'orders'
  orderFilter.value = 'all'
  kind.value = direction.value = null
  void refresh()
}, { immediate: true })
</script>

<template>
  <div class="page-flow shop-live-report">
    <header class="page-heading">
      <div>
        <RouterLink class="text-link" :to="{ path: livePath, query: { session: sessionId } }">‹ 返回直播场次</RouterLink>
        <h1>微信小店直播经营复盘</h1>
        <p v-if="report">{{ report.session.title }} · {{ report.session.store_name }} · {{ liveStatusLabels[report.session.status] }}
          <template v-if="report.session.started_at"> · {{ liveDate(report.session.started_at) }} 开播</template>
        </p>
        <p v-else-if="dataStatus">{{ dataStatus.title }}</p>
      </div>
      <div v-if="!platform || platformSession.token" class="compare-actions">
        <RouterLink class="text-link" :to="{ path: livePath + '/shop-comparison', query: { store: report?.session.store_id } }">跨场次对比</RouterLink>
        <RouterLink class="text-link" :to="{ path: operationsPath, query: { store: dataStatus?.store_id ?? report?.session.store_id } }">小店试运营</RouterLink>
        <RouterLink v-if="report" class="outline-button" :to="{ path: route.path, query: showProducts ? {} : { view: 'products' } }">
          {{ showProducts ? '经营与结算' : '商品与 SKU 复盘' }}
        </RouterLink>
        <button class="outline-button" type="button" :disabled="busy || statusBusy" @click="refresh(page)">刷新状态</button>
      </div>
    </header>

    <section v-if="platform && !platformSession.token" class="panel padded">
      请先到 <RouterLink class="text-link" to="/platform-review">平台审核中心登录</RouterLink>
    </section>
    <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
    <p v-if="statusUnavailable && report" class="muted" role="status">暂时无法读取同步进度，报表仍显示已保存的数据。</p>
    <LiveShopDataNotice v-if="dataStatus" :status="dataStatus" :platform="platform" :session-id="sessionId" />
    <section v-if="(busy || statusBusy) && !report" class="panel padded muted" role="status">正在读取直播报表…</section>

    <WechatShopLiveProducts v-if="report && showProducts" :session-id="sessionId" :platform="platform" />
    <template v-else-if="report && S">
      <section class="panel padded session-summary" aria-labelledby="trade-report-title">
        <div class="card-header"><h2 id="trade-report-title">经营成交</h2><small>按已同步且已归因的小店原单统计</small></div>
        <div class="trade-grid">
          <button type="button" class="metric" @click="show('orders', 'paid')"><span>已支付订单</span><strong>{{ S.paid_orders }} / {{ S.orders }} 笔</strong></button>
          <button type="button" class="metric" @click="show('orders', 'paid')"><span>实付成交额</span><strong>{{ money(S.paid_cents) }}</strong></button>
          <button type="button" class="metric" @click="show('refunds')"><span>成功退款 · {{ S.refunds }} 笔</span><strong>{{ money(S.refund_cents) }}</strong></button>
        </div>
        <p v-if="S.unknown_paid || S.unknown_refunds" class="muted amount-note">
          <template v-if="S.unknown_paid">{{ S.unknown_paid }} 笔支付订单金额待补齐</template>
          <template v-if="S.unknown_paid && S.unknown_refunds"> · </template>
          <template v-if="S.unknown_refunds">{{ S.unknown_refunds }} 笔退款金额待补齐</template>
        </p>
      </section>

      <section class="panel padded" aria-labelledby="booked-report-title">
        <div class="card-header"><h2 id="booked-report-title">已出账资金</h2><small>以资金记账时间为准 · {{ S.booked_flows }} 笔已归属</small></div>
        <div class="fund-grid">
          <button v-for="card in finance" :key="card.label" type="button" class="metric"
            @click="show('funds', 'all', card.group, card.direction)">
            <span>{{ card.label }}</span><strong>{{ money(card.cents) }}</strong>
          </button>
        </div>
        <div class="followup">
          <button type="button" class="text-link" @click="show('orders', 'waiting')">待结算或出账 {{ S.waiting }} 笔订单</button>
          <button type="button" class="text-link" @click="show('orders', 'unchecked')">尚未核对 {{ S.unchecked }} 笔订单</button>
          <button v-if="S.stale" type="button" class="text-link" @click="show('orders', 'stale')">有新数据 {{ S.stale }} 笔订单</button>
          <button type="button" class="text-link" @click="show('orders', 'review')">待复核 {{ S.open_order_reviews }} 笔订单</button>
          <button type="button" class="text-link" @click="show('fund_reviews')">待复核 {{ S.open_fund_reviews }} 笔流水</button>
          <button type="button" class="text-link" @click="show('unassigned')">未计入 {{ S.unassigned_flows }} 笔流水</button>
        </div>
      </section>

      <section class="panel detail-panel" aria-labelledby="live-report-lines" :aria-busy="busy">
        <header class="lines-header">
          <h2 id="live-report-lines">报表明细</h2>
          <div class="tabs" role="group" aria-label="明细类型">
            <button v-for="(label, value) in tabs" :key="value" type="button" class="outline-button"
              :aria-pressed="tab === value" @click="show(value)">{{ label }}</button>
          </div>
          <div class="line-filter">
            <span>{{ tab === 'orders' ? filters[orderFilter] : tabs[tab] }}<template v-if="kind !== null"> · {{ fundLabel(kind) }}</template>
              <template v-if="direction"> · {{ direction === 1 ? '收入' : '支出' }}</template>
              <template v-if="linesReady && !busy"> · {{ report.total }} 条</template></span>
            <button v-if="orderFilter !== 'all' || kind !== null || direction !== null" type="button" class="text-link" @click="show(tab)">清除筛选</button>
            <RouterLink v-if="tab === 'unassigned'" class="text-link" :to="{ path: root + '-fund-periods', query: { store: report.session.store_id } }">查看店铺账期</RouterLink>
          </div>
        </header>
        <p v-if="busy || !linesReady || !report.items.length" class="empty muted">
          {{ busy ? '正在读取明细…' : linesReady ? '暂无符合条件的明细。' : '明细读取失败，可刷新报表重试。' }}
        </p>
        <div v-else class="table-scroller">
          <table class="data-table report-table">
            <thead>
              <tr v-if="tab === 'orders'"><th>微信小店订单</th><th>支付状态 / 时间</th><th>买家实付</th><th>成功退款</th><th>结算状态</th><th>操作</th></tr>
              <tr v-else-if="tab === 'refunds'"><th>售后单号</th><th>关联订单</th><th>已退款金额</th><th>售后状态 / 更新时间</th><th>操作</th></tr>
              <tr v-else><th>资金流水</th><th>记账日 / 时间</th><th>资金类型 / 方向</th><th>金额</th><th>关联订单 / 核对结果</th><th>操作</th></tr>
            </thead>
            <tbody>
              <template v-for="row in report.items" :key="'flow_id' in row ? row.flow_id : 'refund_id' in row ? row.refund_snapshot_id : row.order_snapshot_id">
                <tr v-if="'flow_id' in row && tab !== 'orders' && tab !== 'refunds'">
                  <td><code>{{ row.flow_id }}</code><small>{{ row.source === 'statement' ? '整日账期' : '逐单结算快照' }}</small></td>
                  <td>{{ row.booked_day ?? '记账日待确认' }}<small v-if="row.booked_at">{{ liveDate(row.booked_at) }}</small></td>
                  <td>{{ fundLabel(row.kind) }}<small>{{ row.direction === 1 ? '收入' : row.direction === 2 ? '支出' : '—' }}</small></td>
                  <td>{{ money(row.cents) }}</td>
                  <td><code>{{ row.order_id ?? '—' }}</code>
                    <small v-if="row.issue" class="notice">{{ issueLabels[row.issue] }}</small>
                    <small v-if="row.review_status">{{ periodCaseLabels[row.review_status] }}</small>
                  </td>
                  <td><RouterLink v-if="flowLink(row)" :to="flowLink(row)!" class="text-link">
                    {{ row.source === 'statement' ? '查看资金流水' : row.period_id ? '查看账期' : '查看逐单结算' }}
                  </RouterLink></td>
                </tr>
                <tr v-else-if="'refund_id' in row && tab === 'refunds'">
                  <td><code>{{ row.refund_id }}</code></td><td><code>{{ row.order_id }}</code></td>
                  <td>{{ money(row.amount_cents) }}</td>
                  <td>{{ row.status === 'MERCHANT_RETURN_SUCCESS' ? '退货退款完成' : '退款完成' }}<small>{{ liveDate(row.wechat_updated_at) }}</small></td>
                  <td><RouterLink :to="orderLink(row.order_id, row.order_snapshot_id, row.refund_id)" class="text-link">查看售后</RouterLink></td>
                </tr>
                <tr v-else-if="'cash_paid' in row && tab === 'orders'">
                  <td><code>{{ row.order_id }}</code></td>
                  <td>{{ row.cash_paid ? '已支付' : '待支付或实付未核实' }}<small v-if="row.paid_at">{{ liveDate(row.paid_at) }}</small></td>
                  <td>{{ money(row.cash_paid ? row.order_amount_cents : null) }}</td><td>{{ money(row.refund_cents) }}</td>
                  <td>{{ row.cash_paid ? settlementLabels[row.settlement_status] : '—' }}
                    <small v-if="row.settlement_day">结算日 {{ row.settlement_day }}</small>
                    <small v-if="row.stale" class="notice">有新数据待核对</small>
                    <small v-if="row.review_status !== 'none'">{{ settlementReviewLabels[row.review_status] }}</small>
                  </td>
                  <td class="row-links">
                    <RouterLink :to="orderLink(row.order_id, row.order_snapshot_id)" class="text-link">查看原单</RouterLink>
                    <RouterLink v-if="row.cash_paid" :to="settlementLink(row.order_id, row.order_snapshot_id)" class="text-link">结算详情</RouterLink>
                  </td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>
        <footer v-if="linesReady && pages > 1" class="pager">
          <button type="button" class="outline-button" :disabled="busy || page <= 1" @click="load(page - 1)">上一页</button>
          <span>{{ page }} / {{ pages }}</span>
          <button type="button" class="outline-button" :disabled="busy || page >= pages" @click="load(page + 1)">下一页</button>
        </footer>
      </section>
    </template>
  </div>
</template>

<style scoped>
.session-summary { background:linear-gradient(120deg,#dc2430,#dc2430); color:#fff7e8; }
.session-summary .card-header small { color:#ececf1; }
.session-summary .metric { background:#ffffff18; color:#fff; border-color:#ffffff38; }
.session-summary .metric span { color:#ececf1; }
.session-summary .metric:hover { border-color:#f7c6ca; }

.compare-actions { display:flex; align-items:center; flex-wrap:wrap; gap:12px; }
.padded { padding: 15px 18px; }
.card-header, .line-filter, .pager { display: flex; align-items: baseline; justify-content: space-between; gap: 8px 12px; flex-wrap: wrap; }
.card-header { margin-bottom: 11px; }
h2 { font-size: 17px; margin: 0; }
small, .muted { color: var(--muted); font-size: 13px; }
.trade-grid, .fund-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
.metric { display: grid; gap: 4px; text-align: left; background: #f8f8fa; color: var(--ink); border: 1px solid transparent; border-radius: 8px; padding: 9px 12px; cursor: pointer; }
.metric:hover, .metric:focus-visible { border-color: #f7c6ca; }
.metric span { color: var(--muted); font-size: 13px; }
.metric strong { font-size: 19px; overflow-wrap: anywhere; }
.amount-note, .followup { margin: 9px 0 0; }
.followup, .tabs { display: flex; gap: 6px 12px; flex-wrap: wrap; }
.text-link { width: fit-content; }
.detail-panel { overflow: hidden; }
.lines-header { padding: 13px 18px 10px; }
.tabs { margin: 9px 0; }
.tabs [aria-pressed="true"] { color: var(--brand); background: var(--brand-soft); border-color: var(--brand-border); }
.line-filter { color: var(--muted); font-size: 13px; justify-content: start; }
.report-table { min-width: 730px; margin: 0; }
.report-table small, .row-links a { display: block; margin-top: 4px; }
.notice { color: #775318; }
.empty { padding: 12px 18px; }
.pager { justify-content: end; padding: 10px 18px; }
@media (max-width: 650px) { .trade-grid, .fund-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
</style>
