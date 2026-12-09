<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { liveDate, wechatConnectionLabels } from '../api/live'
import { merchantApi } from '../api/merchant'
import { platformApi, platformSession } from '../api/qualification'
import { alertEventLabels, alertKindLabels, alertStatusLabels, alertSubjectLabels,
  type ShopAlert, type ShopAlertAction, type ShopAlertDetail, type ShopAlertPage } from '../api/wechatShopAlerts'
import { financeHealthErrors } from '../api/wechatShopOperations'
import { shopTradeError } from '../api/wechatShopTrade'

const props = defineProps<{ platform?: boolean }>()
const api = computed(() => props.platform ? platformApi : merchantApi)
const signedIn = computed(() => !props.platform || !!platformSession.token)
const root = computed(() => props.platform ? '/platform-wechat-shop' : '/wechat-shop')
const route = useRoute()
const store = computed(() => typeof route.query.store === 'string' ? route.query.store : '')
const operations = computed(() => ({ path: root.value + '-operations', query: { store: store.value || undefined } }))
const status = ref('active')
const kind = ref('')
const search = ref('')
const appliedSearch = ref('')
const list = ref<ShopAlertPage | null>(null)
const detail = ref<ShopAlertDetail | null>(null)
const dialog = ref<HTMLDialogElement | null>(null)
const note = ref('')
const busy = ref(false)
const loadingDetail = ref(false)
const acting = ref(false)
const error = ref('')
const detailError = ref('')
const page = ref(1)
const historyPage = ref(1)
const size = 20
const historySize = 10
const pages = computed(() => Math.max(1, Math.ceil((list.value?.total ?? 0) / size)))
const historyPages = computed(() => Math.max(1, Math.ceil((detail.value?.event_total ?? 0) / historySize)))
let listing = 0
let reading = 0

function title(row: ShopAlert) {
  const subject = alertSubjectLabels[row.subject]
  return subject ? subject + ' · ' + alertKindLabels[row.kind] : alertKindLabels[row.kind]
}

function reason(row: ShopAlert) {
  if (row.kind === 'worker') return '超过巡检等待时间，暂无该进程心跳。'
  if (row.kind === 'trade') return shopTradeError(row.reason)
  if (row.kind === 'period') return financeHealthErrors[row.reason] ?? '账期拉取持续失败，请查看账期详情。'
  return wechatConnectionLabels[row.reason as keyof typeof wechatConnectionLabels] ?? '请检查小店连接。'
}

function recovery(row: ShopAlert) {
  if (row.kind === 'trade') return '重新验证后，须等增量同步成功并超过故障时的进度。'
  if (row.kind === 'period') return '受影响的账期完整发布后，系统会标记恢复。'
  if (row.kind === 'worker') return '后台进程重新上报心跳后，系统会标记恢复。'
  return '重新验证小店连接成功后，系统会标记恢复。'
}

function target(row: ShopAlert) {
  if (row.kind === 'period') return { path: root.value + '-fund-periods', query: { store: row.store_id, period: row.period?.id } }
  if (row.kind === 'trade' || (row.kind === 'worker' && row.subject !== 'settlement')) {
    return { path: root.value + '-orders', query: { store: row.store_id, shop: row.shop_appid, kind: row.subject } }
  }
  if (row.kind === 'worker') return { path: root.value + '-settlement', query: { store: row.store_id } }
  return { path: root.value + '-operations', query: { store: row.store_id } }
}

function needsVerification(row: ShopAlert) {
  return row.kind === 'trade' && ['authorization_failed', 'permission_denied', 'ip_denied'].includes(row.reason)
}

async function load(next = 1): Promise<void> {
  if (!signedIn.value) return
  const turn = ++listing
  busy.value = true
  error.value = ''
  try {
    const filters = new URLSearchParams({ status: status.value, limit: String(size), offset: String((next - 1) * size) })
    if (store.value) filters.set('store_id', store.value)
    if (kind.value) filters.set('kind', kind.value)
    if (appliedSearch.value) filters.set('q', appliedSearch.value)
    const result = await api.value.shopAlerts(filters)
    if (turn !== listing) return
    const last = Math.max(1, Math.ceil(result.total / size))
    if (next > last) return await load(last)
    list.value = result
    page.value = next
  } catch (problem) {
    if (turn === listing) error.value = problem instanceof Error ? problem.message : '无法读取小店告警'
  } finally {
    if (turn === listing) busy.value = false
  }
}

async function open(id: string, number = 1) {
  const turn = ++reading
  loadingDetail.value = true
  detailError.value = ''
  await nextTick()
  if (!dialog.value?.open) {
    detail.value = null
    note.value = ''
    dialog.value?.showModal()
  }
  try {
    const params = new URLSearchParams({ limit: String(historySize), offset: String((number - 1) * historySize) })
    const result = await api.value.shopAlert(id, params)
    if (turn !== reading) return
    detail.value = result
    historyPage.value = number
  } catch (problem) {
    if (turn === reading) detailError.value = problem instanceof Error ? problem.message : '无法读取告警详情'
  } finally {
    if (turn === reading) loadingDetail.value = false
  }
}

async function act(action: ShopAlertAction) {
  const current = detail.value
  if (!props.platform || !current || acting.value) return
  acting.value = true
  detailError.value = ''
  try {
    detail.value = await platformApi.actOnShopAlert(current.id, {
      action, revision: current.revision, note: action === 'note' ? note.value.trim() : undefined,
    })
    await open(current.id)
    note.value = ''
    void load(page.value)
  } catch (problem) {
    detailError.value = problem instanceof Error ? problem.message : '暂时无法更新告警'
  } finally {
    acting.value = false
  }
}

function applySearch() { appliedSearch.value = search.value.trim(); void load() }

onMounted(() => { void load() })
watch([store, () => props.platform], () => { list.value = null; void load() })
</script>

<template>
  <div class="page-flow alert-page">
    <header class="page-heading">
      <div>
        <RouterLink class="text-link" :to="operations">‹ 返回试运营工作台</RouterLink>
        <h1>微信小店异常告警</h1>
        <p>跟踪门店异常、处理进度和系统确认的恢复记录。</p>
      </div>
      <button v-if="signedIn" type="button" class="outline-button" :disabled="busy" @click="load(page)">刷新告警</button>
    </header>
    <section v-if="!signedIn" class="panel empty">
      请先到 <RouterLink class="text-link" to="/platform-review">平台审核中心登录</RouterLink>
    </section>
    <template v-else>
      <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
      <p v-if="list" class="monitor" :class="{ warn: !list.monitor_at }" role="status">
        {{ list.monitor_at ? '告警巡检于 ' + liveDate(list.monitor_at) : '暂无告警巡检记录，列表可能尚未更新。' }}
      </p>
      <section class="panel alert-list" aria-label="微信小店告警列表" :aria-busy="busy">
        <div class="alert-queue-head"><h2>告警队列</h2><small v-if="list">共 {{ list.total }} 条</small></div>
        <form class="alert-filters" @submit.prevent="applySearch">
          <div class="alert-state-filter" aria-label="处理状态">
            <button type="button" :aria-pressed="status === 'all'" @click="status = 'all'; load()">全部</button>
            <button type="button" :aria-pressed="status === 'active'" @click="status = 'active'; load()">未恢复</button>
            <button type="button" :aria-pressed="status === 'recovered'" @click="status = 'recovered'; load()">已恢复</button>
            <button type="button" :aria-pressed="status === 'inactive'" @click="status = 'inactive'; load()">原连接已替换</button>
          </div>
          <label>告警类型
            <select v-model="kind" @change="load()">
              <option value="">全部类型</option><option v-for="(label, key) in alertKindLabels" :key="key" :value="key">{{ label }}</option>
            </select>
          </label>
          <label>店铺名称 <input v-model="search" type="search" maxlength="80" placeholder="输入店铺名称" /></label>
          <button type="submit" class="outline-button" :disabled="busy">查询</button>
          <RouterLink v-if="store" class="text-link" :to="{ path: route.path }">清除单店筛选</RouterLink>
        </form>
        <div v-if="list?.items.length" class="table-scroller">
          <table class="data-table alert-table">
            <thead><tr>
              <th scope="col">小店与异常</th><th scope="col">状态</th><th scope="col">首次发现</th>
              <th scope="col">最近异常</th><th scope="col">处理结果</th><th scope="col">操作</th>
            </tr></thead>
            <tbody>
              <tr v-for="row in list.items" :key="row.id">
                <td><strong>{{ title(row) }}</strong><small>{{ row.store_name }} · {{ reason(row) }}</small>
                  <small v-if="row.period_count">{{ row.period_count }} 个受影响账期</small>
                </td>
                <td><span class="state" :class="row.status">{{ alertStatusLabels[row.status] }}</span></td>
                <td>{{ liveDate(row.opened_at) }}</td>
                <td>{{ liveDate(row.last_failure_at) }}</td>
                <td><span v-if="row.ended_at">{{ liveDate(row.ended_at) }}</span>
                  <span v-else-if="row.owner">{{ row.owner }}</span>
                  <span v-else class="muted">—</span>
                </td>
                <td class="action-cell">
                  <button class="outline-button" type="button" @click="open(row.id)">查看告警</button>
                  <RouterLink class="text-link" :to="target(row)">{{ row.ended_at ? '查看来源' : '前往处理' }}</RouterLink>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="empty muted" role="status">{{ busy ? '正在读取告警…' : error ? '当前无法读取告警。' : '当前范围暂无告警。' }}</p>
        <footer v-if="pages > 1" class="pager">
          <button type="button" class="outline-button" :disabled="busy || page <= 1" @click="load(page - 1)">上一页</button>
          <span>{{ page }} / {{ pages }}</span>
          <button type="button" class="outline-button" :disabled="busy || page >= pages" @click="load(page + 1)">下一页</button>
        </footer>
      </section>
    </template>

    <dialog ref="dialog" class="alert-detail" aria-labelledby="alert-detail-heading"
      @cancel="acting && $event.preventDefault()" @close="++reading; detail = null">
      <header class="detail-heading">
        <div><h2 id="alert-detail-heading">{{ detail ? title(detail) : '告警详情' }}</h2>
          <small v-if="detail">{{ detail.store_name }} · {{ detail.shop_appid }}</small>
        </div>
        <button type="button" class="outline-button" :disabled="acting" @click="dialog?.close()">关闭</button>
      </header>
      <p v-if="detailError" class="alert-error" role="alert">{{ detailError }}</p>
      <p v-if="loadingDetail" class="muted" role="status">正在读取告警详情…</p>
      <template v-if="detail">
        <div class="evidence">
          <span class="state" :class="detail.status">{{ alertStatusLabels[detail.status] }}</span>
          <p>{{ reason(detail) }}</p>
          <p v-if="!detail.ended_at" class="muted">{{ recovery(detail) }}</p>
          <p v-else class="muted">结束于 {{ liveDate(detail.ended_at) }}</p>
          <div class="evidence-actions">
            <RouterLink v-if="!detail.ended_at && !platform && needsVerification(detail)" class="text-link"
              :to="{ path: root + '-operations', query: { store: detail.store_id } }" @click="dialog?.close()">验证小店连接</RouterLink>
            <RouterLink class="text-link" :to="target(detail)" @click="dialog?.close()">{{ detail.ended_at ? '查看来源' : '前往处理' }}</RouterLink>
          </div>
          <div v-if="detail.affected_periods.length" class="period-links">
            <RouterLink v-for="period in detail.affected_periods" :key="period.id" class="text-link"
              :to="{ path: root + '-fund-periods', query: { store: detail.store_id, period: period.id } }" @click="dialog?.close()">{{ period.day }}</RouterLink>
          </div>
        </div>
        <div v-if="platform" class="case-controls">
          <span v-if="detail.owner" class="muted">处理人 {{ detail.owner }}</span>
          <button v-if="detail.allowed_actions.includes('claim')" type="button" class="primary-button"
            :disabled="acting || loadingDetail" @click="act('claim')">领取告警</button>
          <button v-if="detail.allowed_actions.includes('release')" type="button" class="outline-button"
            :disabled="acting || loadingDetail" @click="act('release')">退回待领取</button>
          <button class="outline-button" type="button" :disabled="acting || loadingDetail" @click="open(detail.id, historyPage)">刷新详情</button>
          <form v-if="detail.allowed_actions.includes('note')" class="note-form" @submit.prevent="act('note')">
            <label>平台处理进展<textarea v-model="note" rows="3" maxlength="500" required placeholder="记录排查原因、处理动作或交接信息" /></label>
            <button type="submit" class="primary-button" :disabled="acting || loadingDetail || !note.trim()">保存进展</button>
          </form>
        </div>
        <h3>处理记录</h3>
        <ol class="history">
          <li v-for="event in detail.events" :key="event.revision">
            <strong>{{ alertEventLabels[event.action] }}</strong>
            <small>{{ liveDate(event.created_at) }}<template v-if="event.actor"> · {{ event.actor }}</template></small>
            <p v-if="event.note">{{ event.note }}</p>
          </li>
        </ol>
        <footer v-if="historyPages > 1" class="pager">
          <button type="button" class="outline-button" :disabled="loadingDetail || acting || historyPage <= 1" @click="open(detail.id, historyPage - 1)">上一页记录</button>
          <span>{{ historyPage }} / {{ historyPages }}</span>
          <button type="button" class="outline-button" :disabled="loadingDetail || acting || historyPage >= historyPages" @click="open(detail.id, historyPage + 1)">下一页记录</button>
        </footer>
      </template>
    </dialog>
  </div>
</template>

<style scoped>
.alert-queue-head { display:flex; align-items:center; justify-content:space-between; gap:10px; padding:14px 16px 0; }
.alert-queue-head h2 { margin:0; font-size:17px; }
.alert-queue-head small { color:var(--muted); }
.alert-state-filter { display:flex; flex:1 0 100%; gap:7px; flex-wrap:wrap; }
.alert-state-filter button { background:#fafafa; color:#dc2430; border:1px solid #ececf1; border-radius:8px; padding:6px 11px; }
.alert-state-filter button[aria-pressed=true] { background:#dc2430; color:#fff; border-color:#dc2430; }

.alert-list { overflow: hidden; }
.monitor { margin: 0; padding: 9px 13px; font-size: 12px; border-radius: 8px; background: var(--green-soft); color: var(--green); }
.monitor.warn { color: #805616; background: #fbf4e4; }
.alert-filters, .pager, .detail-heading, .case-controls, .period-links, .evidence-actions {
  display: flex; align-items: center; gap: 10px 14px; flex-wrap: wrap;
}
.alert-filters, .empty, .pager { padding: 14px 16px; margin: 0; }
.alert-filters label, .note-form label { display: grid; gap: 4px; font-size: 13px; color: var(--muted); }
.alert-filters { align-items: end; }
.alert-filters select, .alert-filters input, .note-form textarea {
  padding: 7px 9px; min-height: 33px; background: #fff; color: var(--ink); border: 1px solid var(--border); border-radius: 7px; font: inherit;
}
.alert-table { min-width: 830px; margin: 0; font-size: 13px; }
.alert-table td, .alert-table th { padding: 10px 12px; }
small { display: block; color: var(--muted); margin-top: 4px; font-size: 12px; }
.action-cell { white-space: nowrap; }
.action-cell .text-link { margin-left: 8px; }
.state { display: inline-block; width: fit-content; font-size: 12px; padding: 3px 7px; border-radius: 5px; white-space: nowrap; }
.state.open { background: #fbf0d9; color: #805616; }
.state.handling { background: #e8f2fa; color: #285877; }
.state.recovered { background: var(--green-soft); color: var(--green); }
.state.inactive { background: #f8f8fa; color: var(--muted); }
.pager { justify-content: flex-end; }
.alert-detail { width: min(640px, calc(100% - 24px)); max-height: calc(100% - 30px); color: var(--ink);
  overflow: auto; border: 1px solid var(--border); border-radius: 15px; padding: 18px; }
.alert-detail::backdrop { background: #1415198c; }
.detail-heading { justify-content: space-between; }
.detail-heading h2 { font-size: 19px; margin: 0; }
.evidence { margin: 12px 0; padding: 12px; border-radius: 8px; background: var(--background); }
.evidence p { margin: 5px 0; font-size: 13px; }
.period-links { margin-top: 7px; }
.note-form { flex-basis: 100%; display: grid; gap: 7px; }
.note-form button { justify-self: start; }
.history { list-style: none; padding: 0; margin: 0; }
.history li { padding: 8px 0; border-top: 1px solid var(--border); font-size: 13px; }
.history p { margin: 5px 0 0; white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
