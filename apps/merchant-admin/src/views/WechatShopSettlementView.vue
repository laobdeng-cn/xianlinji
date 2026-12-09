<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { liveDate } from '../api/live'
import { merchantApi } from '../api/merchant'
import { platformApi, platformSession } from '../api/qualification'
import { shopTradeCents, type ShopTradeStore } from '../api/wechatShopTrade'
import {
  settlementCheckLabels, settlementCheckStatuses, settlementFlowLabels, settlementIssueLabels, settlementLabels, settlementReviewLabels,
  type SettlementDetail, type SettlementPage, type SettlementStatus,
} from '../api/wechatShopSettlement'
import WechatShopSettlementReview from '../components/WechatShopSettlementReview.vue'

const props = defineProps<{ platform?: boolean }>()
const route = useRoute()
const api = computed(() => props.platform ? platformApi : merchantApi)
const ordersPath = computed(() => props.platform ? '/platform-wechat-shop-orders' : '/wechat-shop-orders')
const live = computed(() => typeof route.query.live === 'string' ? route.query.live : '')
const stores = ref<ShopTradeStore[]>([])
const storeId = ref(typeof route.query.store === 'string' ? route.query.store : '')
const orderId = ref(typeof route.query.order === 'string' ? route.query.order : '')
const appliedOrderId = ref(orderId.value)
const status = ref<SettlementStatus | 'differences' | 'open_reviews' | ''>('')
const dateBasis = ref<'paid' | 'settled'>('paid')
const startDay = ref('')
const endDay = ref('')
const period = ref({ basis: 'paid', start: '', end: '' })
const backfillStart = ref('')
const backfillEnd = ref('')
const queueing = ref(false)
const queuedMessage = ref('')
const result = ref<SettlementPage | null>(null)
const detail = ref<SettlementDetail | null>(null)
const dialog = ref<HTMLDialogElement | null>(null)
const loading = ref(false)
const fetchingDetail = ref(false)
const refreshing = ref(false)
const reviewing = ref(false)
const error = ref('')
const detailError = ref('')
const page = ref(1)
const pageSize = 20
const pages = computed(() => Math.max(1, Math.ceil((result.value?.total ?? 0) / pageSize)))
const commissionKinds = [10, 11, 12]
const fees = computed(() => commissionKinds.map(kind => {
  const entries = detail.value?.evidence?.flows.filter(flow => flow.kind === kind) ?? []
  const outgoing = entries.filter(flow => flow.direction === 2).reduce((sum, row) => sum + row.cents, 0)
  const incoming = entries.filter(flow => flow.direction === 1).reduce((sum, row) => sum + row.cents, 0)
  return { kind, outgoing, incoming }
}))
const orderStates: Record<number, string> = { 1: '待结算', 2: '无需结算', 60: '已结算', 100: '部分结算' }
const jobLabels = { running: '自动核对中', queued: '等待后台核对', retrying: '等待重试', scheduled: '已安排核对' }
const jobErrors: Record<string, string> = {
  authorization: '检查小店资金权限或服务器 IP 白名单', rate_limited: '微信暂时限制请求频率',
  source_changed: '订单或售后已更新', provider_unavailable: '暂时无法读取微信账目',
}
let listVersion = 0

const money = (value: number | null | undefined) => shopTradeCents(value ?? null)
const message = (reason: unknown) => reason instanceof Error ? reason.message : '暂时无法读取微信小店结算数据'
const tone = (value: SettlementStatus) => {
  if (value === 'matched') return 'good'
  if (value === 'amount_mismatch' || value === 'missing_funds' || value === 'missing_order_flow') return 'bad'
  if (value === 'incomplete' || value === 'pending_settlement' || value === 'partial_settlement' || value === 'awaiting_statement') return 'wait'
  return ''
}

async function load(next = 1): Promise<void> {
  const version = ++listVersion
  loading.value = true
  error.value = ''
  try {
    const params = new URLSearchParams({ limit: String(pageSize), offset: String((next - 1) * pageSize) })
    if (storeId.value) params.set('store_id', storeId.value)
    if (appliedOrderId.value) params.set('q', appliedOrderId.value)
    if (live.value) params.set('live_session_id', live.value)
    if (period.value.start) params.set('start_day', period.value.start)
    if (period.value.end) params.set('end_day', period.value.end)
    if (period.value.basis !== 'paid') params.set('date_basis', period.value.basis)
    if (status.value === 'differences' || status.value === 'open_reviews') params.set('triage', status.value)
    else if (status.value) params.set('status', status.value)
    const response = await api.value.shopSettlements(params)
    if (version === listVersion) {
      const lastPage = Math.max(1, Math.ceil(response.total / pageSize))
      if (next > lastPage) {
        await load(lastPage)
        return
      }
      result.value = response
      page.value = next
    }
  } catch (reason) {
    if (version === listVersion) error.value = message(reason)
  } finally {
    if (version === listVersion) loading.value = false
  }
}

function search() {
  appliedOrderId.value = orderId.value.trim()
  period.value = { basis: dateBasis.value, start: startDay.value, end: endDay.value }
  void load()
}

async function backfill() {
  queueing.value = true
  queuedMessage.value = ''
  error.value = ''
  try {
    const stats = await api.value.backfillShopSettlements({
      store_id: storeId.value, start_day: backfillStart.value, end_day: backfillEnd.value,
    })
    queuedMessage.value = `找到 ${stats.eligible} 笔订单，本次排入 ${stats.queued} 笔。`
    dateBasis.value = 'paid'
    startDay.value = backfillStart.value
    endDay.value = backfillEnd.value
    orderId.value = ''
    search()
  } catch (reason) {
    error.value = message(reason)
  } finally {
    queueing.value = false
  }
}

function updateDetail(fresh: SettlementDetail) {
  detail.value = fresh
  void load(page.value)
}

async function openDetail(id: string) {
  fetchingDetail.value = true
  error.value = detailError.value = ''
  try {
    detail.value = await api.value.shopSettlement(id)
    await nextTick()
    dialog.value?.showModal()
    if (route.query.flow) dialog.value?.querySelector('.linked-flow')?.scrollIntoView({ block: 'center' })
  } catch (reason) {
    error.value = message(reason)
  } finally {
    fetchingDetail.value = false
  }
}

async function pull() {
  if (!detail.value || refreshing.value) return
  refreshing.value = true
  detailError.value = ''
  try {
    const id = detail.value.id
    const fresh = await api.value.refreshShopSettlement(id)
    if (detail.value?.id === id) detail.value = fresh
    await load(page.value)
  } catch (reason) {
    detailError.value = message(reason)
  } finally {
    refreshing.value = false
  }
}

watch([storeId, status, live], () => { void load() })
onMounted(async () => {
  if (props.platform && !platformSession.token) return
  await Promise.all([
    load(),
    api.value.shopTradeStores().then(rows => { stores.value = rows }).catch(reason => { error.value = message(reason) }),
  ])
  const requested = result.value?.items.find(row => row.id === route.query.detail)
  if (requested) await openDetail(requested.id)
})
</script>

<template>
  <div class="page-flow settlement-page">
    <header class="page-heading">
      <div><h1>微信小店结算与佣金对账</h1><p>按已同步的微信小店原单核对结算金额、退款和佣金流水。</p></div>
      <div v-if="!platform || platformSession.token" class="controls">
        <RouterLink class="text-link" :to="{ path: platform ? '/platform-wechat-shop-fund-periods' : '/wechat-shop-fund-periods', query: { store: storeId || undefined } }">账期汇总与漏单核查</RouterLink>
        <button class="outline-button" type="button" :disabled="loading" @click="load(page)">刷新列表</button>
      </div>
    </header>
    <section v-if="platform && !platformSession.token" class="panel filter-panel">
      请先到 <RouterLink to="/platform-review" class="text-link">平台审核中心登录</RouterLink>
    </section>
    <template v-else>
      <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
      <section class="panel filter-panel" aria-label="对账筛选">
        <div v-if="result?.live_filter" class="live-filter">
          <span>直播场次 · {{ result.live_filter.title }}</span>
          <RouterLink class="text-link" :to="{ query: { store: storeId || undefined } }">查看全部场次</RouterLink>
        </div>
        <form class="controls" @submit.prevent="search">
          <label>店铺<select v-model="storeId"><option value="">全部店铺</option>
            <option v-for="store in stores" :key="store.id" :value="store.id">{{ store.name }}</option>
          </select></label>
          <label>对账状态<select v-model="status"><option value="">全部状态</option>
            <option value="differences">仅看差异和缺项</option>
            <option value="open_reviews">待处理复核</option>
            <option v-for="(label, value) in settlementLabels" :key="value" :value="value">{{ label }}</option>
          </select></label>
          <label>日期口径<select v-model="dateBasis"><option value="paid">支付日期</option><option value="settled">微信结算日</option></select></label>
          <label>起始日期<input v-model="startDay" type="date" /></label>
          <label>结束日期<input v-model="endDay" type="date" :min="startDay || undefined" /></label>
          <label>微信小店订单号<input v-model="orderId" type="search" placeholder="输入完整订单号" maxlength="64" /></label>
          <button type="submit" class="primary-button" :disabled="loading">查询</button>
        </form>
        <details class="backfill">
          <summary>按支付日期补跑</summary>
          <p v-if="!storeId" class="muted">先在上方选择需要补跑的店铺。</p>
          <form v-else class="controls" @submit.prevent="backfill">
            <label>补跑起始支付日期<input v-model="backfillStart" type="date" required /></label>
            <label>补跑结束支付日期<input v-model="backfillEnd" type="date" :min="backfillStart || undefined" required /></label>
            <button class="outline-button" type="submit" :disabled="queueing">{{ queueing ? '正在排队…' : '加入对账队列' }}</button>
          </form>
          <p v-if="queuedMessage" class="muted" role="status">{{ queuedMessage }}</p>
        </details>
      </section>
      <section v-if="result" class="panel summary-panel" aria-label="对账汇总">
        <dl class="settlement-metrics">
          <div><dt>已对平</dt><dd>{{ result.summary.matched }}</dd></div>
          <div><dt>待结算或出账</dt><dd>{{ result.summary.waiting }}</dd></div>
          <div><dt>待处理复核</dt><dd>{{ result.summary.open_reviews }}</dd></div>
          <div><dt>到期对账任务</dt><dd>{{ result.summary.due }}</dd></div>
        </dl>
        <p class="muted">{{ result.worker_heartbeat ? '后台任务最近运行 ' + liveDate(result.worker_heartbeat) : '后台任务暂无运行记录' }}
          <template v-if="result.summary.retrying"> · {{ result.summary.retrying }} 笔待重试</template></p>
      </section>
      <section class="panel list-panel" aria-labelledby="settlement-list-title">
        <header class="list-heading"><h2 id="settlement-list-title">对账订单</h2><span v-if="result">{{ result.total }} 笔订单</span></header>
        <div class="table-scroller" :aria-busy="loading">
          <table class="data-table settlement-table">
            <thead><tr><th>微信小店订单</th><th>支付时间</th><th>买家实付</th><th>已同步退款</th><th>微信结算金额</th><th>对账状态</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-if="loading && !result"><td colspan="7">正在读取订单…</td></tr>
              <tr v-else-if="!result?.items.length"><td colspan="7" class="muted">暂无符合条件的已支付订单。</td></tr>
              <tr v-for="row in result?.items" :key="row.id">
                <td><strong>{{ row.store_name }}</strong><small><code>{{ row.order_id }}</code></small></td>
                <td>{{ liveDate(row.paid_at) }}<small v-if="row.settlement_day">结算日 {{ row.settlement_day }}</small></td><td>{{ money(row.order_amount_cents) }}</td>
                <td>{{ money(row.synced_refund_cents) }}</td><td>{{ money(row.amounts.mch_settle_amount) }}</td>
                <td><span class="status-pill" :class="tone(row.status)">{{ settlementLabels[row.status] }}</span>
                  <small v-if="row.stale" class="notice">数据已更新，待复核</small>
                  <small v-else-if="row.checked_at">{{ liveDate(row.checked_at) }}</small>
                  <small v-if="row.review_status !== 'none'">{{ settlementReviewLabels[row.review_status] }}</small>
                  <small v-if="row.job && row.job.phase !== 'scheduled'" :class="{ notice: row.job.phase === 'retrying' }">{{ jobLabels[row.job.phase] }}</small>
                </td>
                <td><button class="outline-button" type="button" :disabled="fetchingDetail" @click="openDetail(row.id)">核对详情</button></td>
              </tr>
            </tbody>
          </table>
        </div>
        <footer v-if="pages > 1" class="pager">
          <button type="button" class="outline-button" :disabled="loading || page <= 1" @click="load(page - 1)">上一页</button>
          <span>{{ page }} / {{ pages }}</span>
          <button type="button" class="outline-button" :disabled="loading || page >= pages" @click="load(page + 1)">下一页</button>
        </footer>
      </section>
    </template>
    <dialog v-if="detail" ref="dialog" aria-labelledby="shop-settlement-detail" class="settlement-dialog"
      @close="detail = null" @cancel="(refreshing || reviewing) && $event.preventDefault()">
      <header class="detail-heading">
        <div><h2 id="shop-settlement-detail">结算核对详情</h2><p>{{ detail.store_name }} · <code>{{ detail.order_id }}</code></p></div>
        <button type="button" class="outline-button" :disabled="refreshing || reviewing" @click="dialog?.close()">关闭</button>
      </header>
      <div class="detail-actions">
        <span class="status-pill" :class="tone(detail.status)" aria-live="polite">{{ settlementLabels[detail.status] }}</span>
        <RouterLink class="text-link" :to="{ path: ordersPath, query: { order: detail.order_id, store: detail.store_id, detail: detail.id } }">查看小店原单</RouterLink>
        <button type="button" class="primary-button pull" :disabled="refreshing || reviewing" @click="pull">
          {{ refreshing ? '读取微信账单中…' : '拉取并核对' }}
        </button>
      </div>
      <p v-if="detailError" class="alert-error" role="alert">{{ detailError }}</p>
      <p v-if="detail.stale" class="notice">本地订单或退款已有更新，请重新拉取核对。</p>
      <p v-if="detail.job" class="muted">{{ jobLabels[detail.job.phase] }} · {{ liveDate(detail.job.due_at) }}
        <template v-if="detail.job.error"> · {{ jobErrors[detail.job.error] }}</template></p>
      <WechatShopSettlementReview v-if="platform && detail.review" :detail="detail" :busy="refreshing"
        @updated="updateDetail" @submitting="reviewing = $event" />
      <p v-if="!detail.evidence" class="muted">这笔订单还没有核对记录。点击「拉取并核对」读取微信小店账目。</p>
      <template v-else>
        <p class="muted">核对时间 {{ liveDate(detail.checked_at) }} · 资金流水覆盖至 {{ liveDate(detail.evidence.published_through) }} 前</p>
        <p v-if="detail.status === 'awaiting_statement'" class="notice">微信小店当日资金流水于次日 16:00 出账。</p>
        <ul v-if="detail.evidence.issues.length" class="issues">
          <li v-for="issue in detail.evidence.issues" :key="issue">{{ settlementIssueLabels[issue] }}<template v-if="issue === 'unassigned_flows'"> 共 {{ detail.evidence.skipped_flows }} 笔。</template></li>
        </ul>
        <div v-if="detail.evidence.order_state !== undefined">
          <h3>微信订单结算</h3>
          <dl class="settlement-metrics">
            <div><dt>结算进度</dt><dd>{{ orderStates[detail.evidence.order_state] ?? '待核实' }}</dd></div>
            <div><dt>{{ detail.evidence.order_state === 60 ? '结算金额' : '微信预计结算金额' }}</dt><dd>{{ money(detail.amounts.mch_settle_amount) }}</dd></div>
            <div><dt>结算前退款</dt><dd>{{ money(detail.amounts.refund_before_settlement) }}</dd></div>
            <div><dt>结算后退款</dt><dd>{{ money(detail.amounts.after_buyer_refund_amount) }}</dd></div>
          </dl>
          <p v-if="detail.evidence.settled_at" class="muted">{{ detail.evidence.order_state === 60 ? '结算时间' : '预计结算时间' }} {{ liveDate(detail.evidence.settled_at) }}<template v-if="detail.amounts.original_platform_commission_amount != null"> · 原平台技术服务费 {{ money(detail.amounts.original_platform_commission_amount) }}</template></p>
        </div>
        <template v-if="detail.evidence.checks.length">
          <h3>逐项核对</h3>
          <div class="table-scroller">
            <table class="data-table evidence-table"><thead><tr><th>核对项</th><th>订单结算明细</th><th>资金流水或本地同步</th><th>结果</th></tr></thead>
              <tbody><tr v-for="check in detail.evidence.checks" :key="check.key">
                <td>{{ settlementCheckLabels[check.key] }}</td><td>{{ money(check.expected_cents) }}</td>
                <td>{{ money(check.actual_cents) }}</td><td><span :class="{ notice: check.status === 'pending', 'check-bad': check.status === 'mismatch' || check.status === 'missing' }">{{ settlementCheckStatuses[check.status] }}</span></td>
              </tr></tbody>
            </table>
          </div>
        </template>
        <h3>佣金与服务费流水</h3>
        <div v-if="detail.evidence.flows.length" class="table-scroller">
          <table class="data-table evidence-table"><thead><tr><th>费用项目</th><th>扣款</th><th>入账冲回</th><th>净支出</th></tr></thead>
            <tbody><tr v-for="fee in fees" :key="fee.kind">
              <td>{{ settlementFlowLabels[fee.kind] }}</td><td>{{ money(fee.outgoing) }}</td>
              <td>{{ money(fee.incoming) }}</td><td>{{ money(fee.outgoing - fee.incoming) }}</td>
            </tr></tbody>
          </table>
        </div>
        <p v-else class="muted">当前快照没有可归属的已出账流水。</p>
        <details v-if="detail.evidence.flows.length" class="flow-details" :open="route.query.flow ? true : undefined">
          <summary>查看资金流水明细（{{ detail.evidence.flows.length }} 笔）</summary>
          <div class="table-scroller">
            <table class="data-table evidence-table"><thead><tr><th>流水号</th><th>记账时间</th><th>类型</th><th>方向</th><th>金额</th></tr></thead>
              <tbody><tr v-for="flow in detail.evidence.flows" :key="flow.id" :class="{ 'linked-flow': flow.id === route.query.flow }">
                <td><code>{{ flow.id }}</code><small v-if="flow.refund_ids.length">售后 {{ flow.refund_ids.join('、') }}</small></td>
                <td>{{ liveDate(flow.booked_at) }}</td><td>{{ settlementFlowLabels[flow.kind] ?? '其他（' + flow.kind + '）' }}</td>
                <td>{{ flow.direction === 1 ? '收入' : '支出' }}</td><td>{{ money(flow.cents) }}</td>
              </tr></tbody>
            </table>
          </div>
        </details>
      </template>
    </dialog>
  </div>
</template>

<style scoped>

.summary-panel { background:linear-gradient(105deg,#f8f8fa,#fafafa); }
.summary-panel .settlement-metrics > div { border:1px solid #ececf1; padding:11px; border-radius:9px; background:#fffefa; }
.list-panel .list-heading { background:#f8f8fa; }
.settlement-table thead th { background:#f8f8fa; }
.settlement-table tbody td:nth-child(3),.settlement-table tbody td:nth-child(4),.settlement-table tbody td:nth-child(5) { font-variant-numeric:tabular-nums; }

.filter-panel { padding: 16px 18px; }
.backfill { margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--border); }
.backfill summary { cursor: pointer; color: var(--green); font-size: 14px; font-weight: 600; }
.backfill form { margin-top: 8px; }
.summary-panel { padding: 10px 18px 4px; }
.controls, .live-filter, .pager, .detail-actions { display: flex; align-items: center; gap: 10px 14px; flex-wrap: wrap; }
.controls { align-items: end; }
.controls label { display: grid; gap: 5px; color: var(--muted); font-size: 13px; }
.controls input, .controls select { min-height: 37px; padding: 6px 9px; border: 1px solid var(--border); border-radius: 8px; background: #fff; color: var(--ink); font: inherit; }
.live-filter { justify-content: space-between; margin-bottom: 14px; padding: 9px 11px; border-radius: 8px; background: #f8f8fa; }
.list-panel { overflow: hidden; }
.list-heading { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; padding: 15px 18px; }
.list-heading h2, .detail-heading h2 { margin: 0; font-size: 19px; }
.list-heading span, .muted, .detail-heading p { color: var(--muted); font-size: 13px; }
.settlement-table { min-width: 845px; margin: 0; }
.evidence-table { min-width: 480px; margin: 0; }
small { display: block; margin-top: 4px; color: var(--muted); }
.pager { justify-content: end; padding: 12px 18px; font-size: 13px; }
.status-pill { display: inline-block; padding: 4px 9px; border-radius: 20px; background: #eef1ed; color: #666666; font-size: 13px; white-space: nowrap; }
.status-pill.good { background: #f8f8fa; color: #dc2430; }
.status-pill.bad { background: #fbe9e5; color: #933e2f; }
.status-pill.wait { background: #fbf1db; color: #775318; }
.notice { color: #775318; }
.check-bad { color: #933e2f; }
.settlement-dialog { width: min(822px, calc(100% - 24px)); max-height: calc(100% - 28px); overflow: auto; border: 1px solid var(--border); border-radius: 14px; padding: 20px; color: var(--ink); }
.settlement-dialog::backdrop { background: #1415198c; }
.detail-heading { display: flex; justify-content: space-between; gap: 12px; align-items: start; }
.detail-heading p { margin: 4px 0 14px; overflow-wrap: anywhere; }
.detail-actions { border-top: 1px solid var(--border); padding-top: 12px; }
.detail-actions .pull { margin-left: auto; }
.settlement-dialog h3 { margin: 18px 0 8px; font-size: 16px; }
.settlement-metrics { display: grid; grid-template-columns: repeat(4, minmax(0,1fr)); gap: 8px; margin: 0; }
.settlement-metrics div { padding: 9px; background: #f3f7f2; border-radius: 8px; }
.settlement-metrics dt { color: var(--muted); font-size: 12px; }
.settlement-metrics dd { margin: 4px 0 0; font-weight: 700; }
.issues { padding-left: 20px; color: #775318; font-size: 13px; }
.flow-details { margin-top: 14px; }
.flow-details summary { cursor: pointer; font-weight: 600; margin-bottom: 8px; }
.flow-details .linked-flow { background: #f8f8fa; }
@media (max-width: 620px) { .settlement-metrics { grid-template-columns: repeat(2,minmax(0,1fr)); } }
</style>
