<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { liveDate } from '../api/live'
import { merchantApi } from '../api/merchant'
import { platformApi, platformSession } from '../api/qualification'
import { shopTradeCents, type ShopTradeStore } from '../api/wechatShopTrade'
import {
  periodCaseLabels, periodKinds, periodOutcomes, periodPhases, type PeriodDetail, type PeriodEvent,
  type PeriodFlowDetail, type PeriodList, type PeriodTriage,
} from '../api/wechatShopPeriod'
import type { SettlementReviewAction } from '../api/wechatShopSettlement'

const props = defineProps<{ platform?: boolean }>()
const route = useRoute()
const api = computed(() => props.platform ? platformApi : merchantApi)
const root = computed(() => props.platform ? '/platform-wechat-shop' : '/wechat-shop')
const stores = ref<ShopTradeStore[]>([])
const storeId = ref(typeof route.query.store === 'string' ? route.query.store : '')
const requestedDay = typeof route.query.day === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(route.query.day) ? route.query.day : ''
const fromDay = ref(requestedDay)
const toDay = ref(requestedDay)
const list = ref<PeriodList | null>(null)
const selected = ref('')
const detail = ref<PeriodDetail | null>(null)
const selection = ref<PeriodFlowDetail | null>(null)
const triage = ref<PeriodTriage>('all')
const listPage = ref(1)
const flowPage = ref(1)
const size = 20
const loading = ref(false)
const busy = ref(false)
const acting = ref(false)
const historyBusy = ref(false)
const error = ref('')
const detailError = ref('')
const message = ref('')
const note = ref('')
const older = ref<PeriodEvent[]>([])
const dialog = ref<HTMLDialogElement | null>(null)
let listRequest = 0
let detailRequest = 0
let timer: number | undefined

const format = new Intl.DateTimeFormat('en-CA', { year: 'numeric', month: '2-digit', day: '2-digit', timeZone: 'Asia/Shanghai' })
const clock = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', hourCycle: 'h23', timeZone: 'Asia/Shanghai' })
const now = new Date()
const latestDay = format.format(new Date(now.getTime() - (Number(clock.format(now)) >= 16 ? 1 : 2) * 86400000))
const pullDay = ref(requestedDay && requestedDay <= latestDay ? requestedDay : latestDay)
const options: Record<PeriodTriage, string> = {
  all: '全部流水', missing: '待补同步', differences: '当前差异', open: '待处理复核', history: '所有复核记录',
}
const eventLabels = {
  detected: '发现差异', claim: '领取复核', note: '记录核查', close: '关闭差异',
  reopen: '重新待核', recheck: '等待核对', resolved: '自动复核完成',
}
const errors: Record<string, string> = {
  authorization: '请核对小店资金接口授权', rate_limited: '微信暂时限制请求频率', page_limit: '当日流水超出读取上限',
  source_changed: '小店连接已更新', provider_unavailable: '暂时无法完整读取微信流水',
}
const money = (value: number | null) => shopTradeCents(value)
const kindLabel = (value: number | null) => value === null ? '—' : periodKinds[value] ?? `其他（${value}）`
const explain = (reason: unknown) => reason instanceof Error ? reason.message : '暂时无法读取账期'
const totalRows = computed(() => {
  const groups = new Map<number, { kind: number; credit: number; debit: number; count: number }>()
  for (const item of detail.value?.summary?.totals ?? []) {
    const row = groups.get(item.kind) ?? { kind: item.kind, credit: 0, debit: 0, count: 0 }
    if (item.direction === 1) row.credit += item.cents
    else row.debit += item.cents
    row.count += item.count
    groups.set(item.kind, row)
  }
  return Array.from(groups.values())
})
const history = computed(() => [...(selection.value?.audit?.history ?? []), ...older.value])

async function loadDetail(page = 1): Promise<void> {
  if (!selected.value) return
  const id = selected.value
  const version = ++detailRequest
  const query = new URLSearchParams({ triage: triage.value, limit: String(size), offset: String((page - 1) * size) })
  try {
    const result = await api.value.shopFundPeriod(id, query)
    if (version !== detailRequest || selected.value !== id) return
    const last = Math.max(1, Math.ceil(result.total / size))
    if (page > last) {
      await loadDetail(last)
      return
    }
    detail.value = result
    flowPage.value = page
  } catch (reason) {
    if (version === detailRequest) error.value = explain(reason)
  }
}

async function loadPeriods(page = 1, preferred = selected.value) {
  const version = ++listRequest
  loading.value = true
  error.value = ''
  try {
    const params = new URLSearchParams({ limit: String(size), offset: String((page - 1) * size) })
    if (storeId.value) params.set('store_id', storeId.value)
    if (fromDay.value) params.set('from_day', fromDay.value)
    if (toDay.value) params.set('to_day', toDay.value)
    const data = await api.value.shopFundPeriods(params)
    if (version !== listRequest) return
    list.value = data
    listPage.value = page
    const id = data.items.some(item => item.id === preferred) ? preferred : data.items[0]?.id ?? ''
    if (selected.value !== id) detail.value = null
    selected.value = id
    if (id) await loadDetail(flowPage.value)
  } catch (reason) {
    if (version === listRequest) error.value = explain(reason)
  } finally {
    if (version === listRequest) loading.value = false
  }
}

async function choose(id: string) {
  selected.value = id
  detail.value = null
  flowPage.value = 1
  await loadDetail()
}

async function queue(restart = false, existing = false) {
  if (busy.value) return
  const active = detail.value
  const store = existing ? active?.store_id : storeId.value
  const day = existing ? active?.day : pullDay.value
  if (!store || !day) return
  busy.value = true
  message.value = error.value = ''
  try {
    const period = await api.value.queueShopFundPeriod({ store_id: store, day, restart })
    message.value = period.phase === 'published' ? '已找到该账期的完整流水。' : '账期任务已入队，可在此查看进度。'
    if (!existing) {
      fromDay.value = toDay.value = day
      await loadPeriods(1, period.id)
    } else {
      await loadPeriods(listPage.value, period.id)
    }
  } catch (reason) {
    error.value = explain(reason)
  } finally {
    busy.value = false
  }
}

async function openFlow(key: string) {
  if (!selected.value || acting.value) return
  acting.value = true
  error.value = detailError.value = note.value = ''
  older.value = []
  try {
    selection.value = await api.value.shopPeriodFlow(selected.value, key)
    await nextTick()
    dialog.value?.showModal()
  } catch (reason) {
    error.value = explain(reason)
  } finally {
    acting.value = false
  }
}

async function flowAction(action: SettlementReviewAction | 'repair') {
  const row = selection.value
  if (acting.value || !row) return
  const oldAudit = row.audit
  if (action !== 'repair' && !oldAudit) return
  acting.value = true
  detailError.value = ''
  try {
    selection.value = action === 'repair'
      ? await api.value.repairPeriodFlow(selected.value, row.flow_id)
      : await platformApi.reviewPeriodFlow(selected.value, row.flow_id, {
        action, revision: oldAudit!.revision, evidence_hash: oldAudit!.evidence_hash, note: note.value.trim(),
      })
    older.value = []
    note.value = ''
    await loadDetail(flowPage.value)
  } catch (reason) {
    detailError.value = explain(reason)
  } finally {
    acting.value = false
  }
}

async function moreHistory() {
  if (!selection.value || historyBusy.value) return
  historyBusy.value = true
  detailError.value = ''
  try {
    const result = await platformApi.periodFlowHistory(selected.value, selection.value.flow_id, history.value.length)
    older.value = [...older.value, ...result.items]
  } catch (reason) {
    detailError.value = explain(reason)
  } finally {
    historyBusy.value = false
  }
}

onMounted(async () => {
  if (props.platform && !platformSession.token) return
  try {
    stores.value = await api.value.shopTradeStores()
    if (!storeId.value && stores.value.length === 1) storeId.value = stores.value[0]?.id ?? ''
    const requested = typeof route.query.period === 'string' ? route.query.period : ''
    if (requested) await choose(requested)
    if (detail.value?.id === requested) {
      storeId.value = detail.value.store_id
      fromDay.value = toDay.value = detail.value.day
      await loadPeriods(1, requested)
      if (selected.value === requested && typeof route.query.flow === 'string') await openFlow(route.query.flow)
    } else {
      await loadPeriods()
    }
    timer = window.setInterval(() => {
      if (!selection.value && !busy.value && !loading.value && detail.value &&
        (detail.value.phase !== 'published' || detail.value.summary?.pending)) void loadPeriods(listPage.value)
    }, 7000)
  } catch (reason) {
    error.value = explain(reason)
  }
})
onBeforeUnmount(() => { if (timer !== undefined) window.clearInterval(timer) })
</script>

<template>
  <div class="page-flow period-page">
    <header class="page-heading">
      <div><h1>微信小店账期汇总</h1><p>按记账日核对出账流水，反查订单与售后缺项。</p></div>
      <div class="controls" v-if="!platform || platformSession.token">
        <RouterLink :to="{ path: root + '-settlement', query: { store: storeId || undefined } }" class="text-link">逐单结算对账</RouterLink>
        <button class="outline-button" type="button" :disabled="loading" @click="loadPeriods(listPage)">刷新账期</button>
      </div>
    </header>
    <section v-if="platform && !platformSession.token" class="panel padded">
      请先到 <RouterLink to="/platform-review" class="text-link">平台审核中心登录</RouterLink>
    </section>
    <template v-else>
      <p v-if="error" role="alert" class="alert-error">{{ error }}</p>
      <section class="panel padded" aria-label="选择店铺和账期">
        <form class="controls" @submit.prevent="loadPeriods(1)">
          <label>店铺<select v-model="storeId">
            <option value="">全部店铺</option>
            <option v-for="store in stores" :key="store.id" :value="store.id">{{ store.name }}</option>
          </select></label>
          <label>起始账期<input v-model="fromDay" type="date" /></label>
          <label>结束账期<input v-model="toDay" type="date" :min="fromDay || undefined" /></label>
          <button class="outline-button" type="submit" :disabled="loading">查询账期</button>
        </form>
        <form class="controls pull-form" @submit.prevent="queue()">
          <label>拉取记账日<input v-model="pullDay" type="date" :max="latestDay" required /></label>
          <button class="primary-button" type="submit" :disabled="busy || !storeId || !pullDay">拉取当日流水</button>
          <span v-if="!storeId" class="muted">拉取前请选择店铺。</span>
          <span v-if="message" role="status">{{ message }}</span>
        </form>
      </section>
      <div class="period-grid">
        <aside class="panel padded period-list" aria-label="账期列表">
          <h2>账期列表</h2>
          <p v-if="!list?.items.length" class="muted">暂无账期记录。</p>
          <button v-for="period in list?.items" :key="period.id" type="button" class="period-link"
            :aria-current="period.id === selected ? 'true' : undefined" @click="choose(period.id)">
            <strong>{{ period.day }}</strong>
            <span>{{ period.store_name }} · {{ periodPhases[period.phase] }}</span>
          </button>
          <div v-if="(list?.total ?? 0) > size" class="controls pager">
            <button type="button" class="outline-button" :disabled="listPage === 1" @click="loadPeriods(listPage - 1)">上一页</button>
            <button type="button" class="outline-button" :disabled="listPage * size >= (list?.total ?? 0)" @click="loadPeriods(listPage + 1)">下一页</button>
          </div>
        </aside>
        <div v-if="detail" class="period-content">
          <section class="panel padded period-overview">
            <header class="detail-header">
              <div><h2>{{ detail.day }} 账期</h2><p>{{ detail.store_name }} · {{ periodPhases[detail.phase] }}
                <template v-if="detail.phase !== 'published'"> · 待拉第 {{ detail.next_page }} 页</template>
              </p></div>
              <button v-if="detail.phase === 'published' || detail.error" class="outline-button" type="button" :disabled="busy"
                @click="queue(detail.phase === 'published' || detail.error === 'page_limit', true)">{{ detail.phase === 'published' || detail.error === 'page_limit' ? '重新拉取整日' : '继续拉取' }}</button>
            </header>
            <p v-if="detail.error" class="notice">{{ errors[detail.error] ?? detail.error }}<template v-if="detail.due_at"> · 下次重试 {{ liveDate(detail.due_at) }}</template></p>
            <p v-if="detail.published_at && detail.phase !== 'published'" class="muted">当前展示上次完整流水，拉完后更新。</p>
            <p v-if="!detail.summary" class="muted">整日流水拉取完成后展示账期汇总。<template v-if="!list?.worker_heartbeat"> 后台同步任务暂无运行记录。</template></p>
            <template v-else>
              <dl class="period-metrics">
                <div><dt>资金流水</dt><dd>{{ detail.summary.flows }}</dd></div>
                <div><dt>已对平</dt><dd>{{ detail.summary.matched }}</dd></div>
                <div><dt>待补同步</dt><dd>{{ detail.summary.missing }}</dd></div>
                <div><dt>待处理复核</dt><dd>{{ detail.summary.open }}</dd></div>
              </dl>
              <p v-if="detail.summary.pending || detail.summary.excluded" class="muted">
                <template v-if="detail.summary.pending">{{ detail.summary.pending }} 笔等待核对</template>
                <template v-if="detail.summary.pending && detail.summary.excluded"> · </template>
                <template v-if="detail.summary.excluded">{{ detail.summary.excluded }} 笔因详情缺失或记账日异常未计入金额</template>
              </p>
              <div v-if="totalRows.length" class="table-scroller">
                <table class="data-table"><thead><tr><th>资金类型</th><th>资金收入</th><th>资金支出</th><th>流水笔数</th></tr></thead>
                  <tbody><tr v-for="row in totalRows" :key="row.kind">
                    <td>{{ kindLabel(row.kind) }}</td><td>{{ money(row.credit) }}</td><td>{{ money(row.debit) }}</td><td>{{ row.count }}</td>
                  </tr></tbody>
                </table>
              </div>
            </template>
          </section>
          <section v-if="detail.summary" class="panel padded">
            <header class="detail-header">
              <div><h2>流水与差异</h2><p>{{ detail.total }} 笔</p></div>
              <label class="controls">核查范围<select v-model="triage" @change="loadDetail()">
                <option v-for="(label, value) in options" :key="value" :value="value">{{ label }}</option>
              </select></label>
            </header>
            <div class="table-scroller">
              <table class="data-table flows"><thead><tr><th>流水号 / 记账时间</th><th>类型 / 金额</th><th>关联单据</th><th>核对结果</th><th>操作</th></tr></thead>
                <tbody>
                  <tr v-if="!detail.items.length"><td colspan="5" class="muted">暂无符合条件的流水。</td></tr>
                  <tr v-for="flow in detail.items" :key="flow.flow_id">
                    <td><code>{{ flow.flow_id }}</code><small>{{ liveDate(flow.booked_at) }}</small></td>
                    <td>{{ kindLabel(flow.kind) }}<small>{{ flow.direction === 1 ? '收入 ' : flow.direction === 2 ? '支出 ' : '' }}{{ money(flow.cents) }}</small></td>
                    <td><code>{{ flow.order_id || flow.order_refs.join('、') || '—' }}</code>
                      <small v-if="flow.refund_refs.length">售后 {{ flow.refund_refs.join('、') }}</small></td>
                    <td>{{ periodOutcomes[flow.outcome] }}<small v-if="flow.case_status">{{ periodCaseLabels[flow.case_status] }}</small></td>
                    <td><button type="button" class="outline-button" :disabled="acting" @click="openFlow(flow.flow_id)">查看详情</button></td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div v-if="detail.total > size" class="controls pager">
              <button type="button" class="outline-button" :disabled="flowPage === 1" @click="loadDetail(flowPage - 1)">上一页</button>
              <button type="button" class="outline-button" :disabled="flowPage * size >= detail.total" @click="loadDetail(flowPage + 1)">下一页</button>
            </div>
          </section>
        </div>
      </div>
    </template>
    <dialog v-if="selection" ref="dialog" class="period-dialog" aria-labelledby="period-flow-title"
      @close="selection = null" @cancel="acting && $event.preventDefault()">
      <header class="detail-header">
        <div><h2 id="period-flow-title">资金流水详情</h2><p><code>{{ selection.flow_id }}</code> · {{ detail?.day }}</p></div>
        <button type="button" class="outline-button" :disabled="acting" @click="dialog?.close()">关闭</button>
      </header>
      <p v-if="detailError" class="alert-error" role="alert">{{ detailError }}</p>
      <dl class="period-metrics">
        <div><dt>核对结果</dt><dd>{{ periodOutcomes[selection.outcome] }}</dd></div>
        <div><dt>资金类型</dt><dd>{{ kindLabel(selection.kind) }}</dd></div>
        <div><dt>记账时间</dt><dd>{{ liveDate(selection.booked_at) }}</dd></div>
        <div><dt>{{ selection.direction === 2 ? '支出金额' : '收入金额' }}</dt><dd>{{ money(selection.cents) }}</dd></div>
      </dl>
      <p>关联订单 {{ selection.order_id || selection.order_refs.join('、') || '—' }}</p>
      <p v-if="selection.refund_refs.length">关联售后 {{ selection.refund_refs.join('、') }}</p>
      <div class="controls">
        <RouterLink v-if="selection.order_snapshot_id" class="text-link"
          :to="{ path: root + '-orders', query: { order: selection.order_id, store: detail?.store_id, detail: selection.order_snapshot_id } }">查看小店原单</RouterLink>
        <RouterLink v-if="selection.order_snapshot_id" class="text-link"
          :to="{ path: root + '-settlement', query: { order: selection.order_id, store: detail?.store_id } }">查看逐单对账</RouterLink>
        <button v-if="selection.can_repair" type="button" class="primary-button" :disabled="acting" @click="flowAction('repair')">
          {{ acting ? '正在读取…' : '补同步缺失单据' }}
        </button>
      </div>
      <section v-if="platform && selection.audit" class="review-box" aria-label="账期差异复核">
        <header class="detail-header"><h3>账期差异复核</h3><span v-if="selection.case_status">
          {{ periodCaseLabels[selection.case_status] }}<template v-if="selection.audit.owner"> · {{ selection.audit.owner }}</template>
        </span></header>
        <button v-if="selection.audit.actions.includes('claim')" class="outline-button" type="button" :disabled="acting" @click="flowAction('claim')">领取复核</button>
        <div v-if="selection.audit.actions.includes('note')" class="review-form">
          <label for="period-review-note">核查记录或关闭原因</label>
          <textarea id="period-review-note" v-model="note" maxlength="500" rows="2" />
          <div class="controls">
            <button type="button" class="outline-button" :disabled="acting || !note.trim()" @click="flowAction('note')">保存记录</button>
            <button v-if="selection.audit.actions.includes('close')" class="primary-button" type="button" :disabled="acting || !note.trim()" @click="flowAction('close')">关闭差异</button>
          </div>
        </div>
        <details v-if="history.length"><summary>查看复核记录（{{ selection.audit.revision }} 条）</summary>
          <ol><li v-for="event in history" :key="event.revision">
            <strong>{{ eventLabels[event.action] }}</strong><small>{{ liveDate(event.created_at) }} · {{ event.actor_name ?? '系统' }} · {{ periodOutcomes[event.outcome] }}</small>
            <p v-if="event.note">{{ event.note }}</p>
          </li></ol>
          <button v-if="history.length < selection.audit.revision" type="button" class="outline-button" :disabled="historyBusy" @click="moreHistory">更早记录</button>
        </details>
      </section>
    </dialog>
  </div>
</template>

<style scoped>

.period-overview { background:linear-gradient(105deg,#fafafa,#fff); }
.period-overview .period-metrics div { background:#fffef6; border:1px solid #ececf1; border-radius:9px; }
.period-list .period-link { margin-top:6px; border:1px solid #ececf1; border-radius:7px; }
.period-list .period-link[aria-current=true] { color:#dc2430; background:#ececf1; border-color:#f7d8dc; }

.padded { padding: 15px 17px; }
.controls, .detail-header { display: flex; gap: 10px 14px; flex-wrap: wrap; align-items: center; }
.controls label, .review-form { display: grid; gap: 5px; font-size: 13px; }
.controls label { color: var(--muted); }
.controls:has(label) { align-items: end; }
.controls input, .controls select, textarea { min-height: 36px; padding: 6px 9px; border: 1px solid var(--border); border-radius: 7px; background: #fff; color: var(--ink); font: inherit; }
.pull-form { padding-top: 12px; margin-top: 12px; border-top: 1px solid var(--border); }
.period-grid { display: grid; grid-template-columns: minmax(188px, 235px) minmax(0, 1fr); gap: 14px; align-items: start; }
.period-content { display: grid; gap: 14px; }
.period-list { display: grid; gap: 8px; }
.period-link { display: grid; gap: 3px; color: var(--ink); border: 1px solid var(--border); padding: 8px; background: #fff; border-radius: 7px; text-align: left; cursor: pointer; }
.period-link[aria-current] { background: #f8f8fa; border-color: #f7c6ca; }
.muted, small, .period-link span, .detail-header p { color: var(--muted); font-size: 13px; }
small { display: block; }
h2 { font-size: 17px; margin: 0; }
h3 { font-size: 15px; margin: 0; }
.detail-header { justify-content: space-between; margin-bottom: 10px; }
.detail-header p { margin: 3px 0 0; }
.period-metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin: 0 0 8px; }
.period-metrics div { background: #f8f8fa; border-radius: 7px; padding: 8px 10px; }
.period-metrics dt { font-size: 12px; color: var(--muted); }
.period-metrics dd { margin: 4px 0 0; font-weight: 650; }
.flows { min-width: 680px; }
.flows code, .flows small { overflow-wrap: anywhere; max-width: 240px; }
.pager { justify-content: end; margin-top: 9px; }
.period-dialog { width: min(800px, calc(100% - 24px)); max-height: calc(100% - 28px); overflow: auto; border: 1px solid var(--border); border-radius: 14px; padding: 18px; color: var(--ink); }
.period-dialog::backdrop { background: #1415198c; }
.notice { color: #775318; }
.review-box { margin-top: 13px; padding: 12px; background: #f6f9f5; border: 1px solid var(--border); border-radius: 8px; }
.review-box details { margin-top: 9px; }
.review-box summary { cursor: pointer; }
.review-box ol { list-style: none; padding: 0; }
.review-box li { padding: 7px 0; border-top: 1px solid var(--border); }
.review-box li p { margin: 3px 0; white-space: pre-wrap; overflow-wrap: anywhere; }
@media (max-width: 790px) { .period-grid { grid-template-columns: 1fr; } .period-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
</style>
