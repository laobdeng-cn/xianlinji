<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { liveDate, wechatConnectionLabels } from '../api/live'
import { merchantApi } from '../api/merchant'
import { platformApi, platformSession } from '../api/qualification'
import { financeHealthErrors, tradeHealthLabels, type ShopOperationsPage, type ShopOperationsRow } from '../api/wechatShopOperations'
import { shopTradeError, tradeKinds, type ShopTradeKind } from '../api/wechatShopTrade'

const props = defineProps<{ platform?: boolean }>()
const api = computed(() => props.platform ? platformApi : merchantApi)
const signedIn = computed(() => !props.platform || !!platformSession.token)
const shopPath = computed(() => props.platform ? '/platform-wechat-shop' : '/wechat-shop')
const livePath = computed(() => props.platform ? '/platform-live' : '/live')
const route = useRoute()
const router = useRouter()
const storeScope = computed(() => typeof route.query.store === 'string' ? route.query.store : '')
const alertsLink = computed(() => ({ path: shopPath.value + '-operations/alerts', query: { store: storeScope.value || undefined } }))
const readinessPath = computed(() => shopPath.value + '-operations/readiness')
const search = ref('')
const appliedSearch = ref('')
const onlyIssues = ref(false)
const data = ref<ShopOperationsPage | null>(null)
const page = ref(1)
const pageSize = 20
const pages = computed(() => Math.max(1, Math.ceil((data.value?.total ?? 0) / pageSize)))
const busy = ref(false)
const verifying = ref('')
const error = ref('')
const verification = ref('')
const workerNames = { orders: '订单后台', refunds: '售后后台', settlement: '资金后台' }
let generation = 0

async function load(next = 1): Promise<void> {
  if (!signedIn.value) return
  const id = ++generation
  const params = new URLSearchParams({ limit: String(pageSize), offset: String((next - 1) * pageSize) })
  if (storeScope.value) params.set('store_id', storeScope.value)
  if (onlyIssues.value) params.set('issues_only', 'true')
  if (appliedSearch.value) params.set('q', appliedSearch.value)
  busy.value = true
  error.value = ''
  try {
    const result = await api.value.shopOperations(params)
    if (generation !== id) return
    const last = Math.max(1, Math.ceil(result.total / pageSize))
    if (next > last) return await load(last)
    data.value = result
    page.value = next
  } catch (reason) {
    if (generation === id) error.value = reason instanceof Error ? reason.message : '无法读取试运营工作台'
  } finally {
    if (generation === id) busy.value = false
  }
}

function setFilter(issues: boolean) {
  onlyIssues.value = issues
  void load()
}

function applySearch() {
  appliedSearch.value = search.value.trim()
  void load()
}

async function verify(row: ShopOperationsRow) {
  if (props.platform || verifying.value || !row.connection.shop_appid) return
  verifying.value = row.id
  verification.value = error.value = ''
  try {
    const connection = await merchantApi.wechatShopConnection(row.id, 'PUT')
    await load(page.value)
    verification.value = row.name + ' · ' + wechatConnectionLabels[connection.status]
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '验证微信小店连接失败'
  } finally {
    verifying.value = ''
  }
}

function tradeLink(row: ShopOperationsRow, kind?: ShopTradeKind, attribution?: 'live_pending' | 'unknown_source') {
  return { path: shopPath.value + '-orders', query: { store: row.id, shop: row.data_appid || undefined, kind, attribution } }
}

function settlementLink(row: ShopOperationsRow) {
  return { path: shopPath.value + '-settlement', query: { store: row.id } }
}

function periodLink(row: ShopOperationsRow, failure?: boolean) {
  return { path: shopPath.value + '-fund-periods', query: { store: row.id, period: failure ? row.period.last_failure?.id : undefined } }
}

function stageTone(state: keyof typeof tradeHealthLabels) {
  if (state === 'ready') return 'good'
  if (['blocked', 'failed', 'worker_unseen', 'overdue'].includes(state)) return 'warn'
  return 'neutral'
}

onMounted(() => { void load() })
watch([storeScope, () => props.platform], () => {
  data.value = null
  void load()
})
</script>

<template>
  <div class="page-flow shop-operations">
    <header class="page-heading operations-hero">
      <div>
        <h1>微信小店试运营工作台</h1>
        <p>按店铺查看连接、同步、账期和直播归因，定位影响复盘的数据问题。</p>
      </div>
      <div v-if="signedIn" class="heading-actions">
        <button type="button" class="outline-button" :disabled="busy || !!verifying" @click="load(page)">
          {{ busy ? '正在读取…' : '刷新状态' }}
        </button>
      </div>
    </header>

    <section v-if="!signedIn" class="panel workspace-empty">
      请先到 <RouterLink class="text-link" to="/platform-review">平台审核中心登录</RouterLink>
    </section>
    <template v-else>
      <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
      <p v-if="verification" class="verification" role="status">{{ verification }}</p>

      <div v-if="data" class="overview" aria-label="店铺概况">
        <div class="panel overview-card"><span>范围内店铺</span><strong>{{ data.summary.stores }}<small> 家</small></strong></div>
        <div class="panel overview-card"><span>已连接</span><strong>{{ data.summary.connected }}<small> 家</small></strong></div>
        <div class="panel overview-card" :class="{ 'needs-attention': data.summary.attention }">
          <span>需关注</span><strong>{{ data.summary.attention }}<small> 家</small></strong>
        </div>
        <RouterLink class="panel overview-card alert-card" :class="{ 'needs-attention': data.summary.active_alerts }" :to="alertsLink">
          <span>未恢复告警</span><strong>{{ data.summary.active_alerts }}<small> 条</small></strong>
        </RouterLink>
      </div>

      <section v-if="data" class="panel worker-strip" aria-label="后台巡检">
        <div v-for="(label, key) in workerNames" :key="key" class="worker">
          <span>{{ label }}</span><small :class="{ 'worker-missing': !data.workers[key] }">
            {{ data.workers[key] ? '巡检于 ' + liveDate(data.workers[key]) : '暂无巡检记录' }}
          </small>
        </div>
        <span class="muted snapshot-time">读取于 {{ liveDate(data.as_of) }}</span>
      </section>

      <nav class="operations-links" aria-label="试运营快捷入口">
        <RouterLink :to="{ path: readinessPath, query: { store: storeScope || undefined } }"><strong>上线检查</strong><small>选择试点店铺和验收场次</small></RouterLink>
        <RouterLink :to="alertsLink"><strong>异常告警</strong><small>核对未恢复告警与处理进度</small></RouterLink>
        <RouterLink v-if="platform" to="/platform-wechat-shop-operations/pilot"><strong>首店灰度与值守</strong><small>核对灰度范围和场次入口</small></RouterLink>
      </nav>
      <section class="panel operations-panel" aria-labelledby="shop-operations-title" :aria-busy="busy">
        <header class="operations-heading">
          <h2 id="shop-operations-title">店铺巡检</h2>
          <div class="segments" role="group" aria-label="关注状态">
            <button type="button" class="outline-button" :aria-pressed="!onlyIssues" :disabled="busy || !!verifying" @click="setFilter(false)">全部店铺</button>
            <button type="button" class="outline-button" :aria-pressed="onlyIssues" :disabled="busy || !!verifying" @click="setFilter(true)">仅看需关注</button>
          </div>
        </header>
        <form class="operations-filters" @submit.prevent="applySearch">
          <label class="search-label">店铺名称
            <input v-model="search" type="search" maxlength="80" placeholder="输入店铺名称" />
          </label>
          <button type="submit" class="outline-button" :disabled="busy || !!verifying">查询</button>
          <RouterLink v-if="storeScope" class="text-link" :to="{ path: route.path }">清除单店筛选</RouterLink>
        </form>

        <div v-if="data?.items.length" class="table-scroller">
          <table class="data-table operations-table">
            <thead><tr>
              <th scope="col">店铺</th><th scope="col">小店连接</th><th scope="col">订单与售后同步</th>
              <th scope="col">账期与结算</th><th scope="col">直播归因</th>
            </tr></thead>
            <tbody>
              <tr v-for="row in data.items" :key="row.id">
                <th scope="row" class="store-cell">
                  <strong>{{ row.name }}</strong>
                  <small v-if="row.connection.shop_name">{{ row.connection.shop_name }}</small>
                  <code v-if="row.data_appid">{{ row.data_appid }}</code>
                  <span v-if="row.attention" class="indicator warn">需关注</span>
                  <RouterLink class="text-link block-link" :to="{ path: readinessPath, query: { store: row.id } }">检查本店</RouterLink>
                </th>
                <td>
                  <span class="indicator" :class="row.connection.status === 'connected' ? 'good'
                    : row.connection.status === 'not_configured' ? 'neutral' : 'warn'">
                    {{ wechatConnectionLabels[row.connection.status] }}
                  </span>
                  <small v-if="row.connection.checked_at">最近验证 {{ liveDate(row.connection.checked_at) }}</small>
                  <small v-if="row.connection.status === 'not_configured'">
                    {{ platform ? '等待服务端配置' : '联系平台配置接入' }}
                  </small>
                  <button v-else-if="!platform" class="outline-button inline-action" type="button" :disabled="!!verifying || busy" @click="verify(row)">
                    {{ verifying === row.id ? '正在验证…' : row.connection.status === 'connected' ? '重新验证' : '验证连接' }}
                  </button>
                  <small v-else-if="row.connection.status !== 'connected'">由店铺商家重新验证</small>
                </td>
                <td>
                  <div v-for="(label, kind) in tradeKinds" :key="kind" class="stream">
                    <RouterLink class="text-link" :to="tradeLink(row, kind)">{{ label }}</RouterLink>
                    <span class="indicator" :class="stageTone(row.trade[kind].state)">{{ tradeHealthLabels[row.trade[kind].state] }}</span>
                    <small v-if="row.trade[kind].last_success_at">上次成功 {{ liveDate(row.trade[kind].last_success_at) }}</small>
                    <small v-if="row.trade[kind].checkpoint">增量截至 {{ liveDate(row.trade[kind].checkpoint) }}</small>
                    <small v-if="row.trade[kind].error && row.trade[kind].state !== 'ready'" class="issue-text">{{ shopTradeError(row.trade[kind].error!) }}</small>
                    <small v-if="row.trade[kind].next_automatic_at && row.trade[kind].state === 'failed'">
                      预计重试 {{ liveDate(row.trade[kind].next_automatic_at) }}
                    </small>
                  </div>
                </td>
                <td>
                  <RouterLink class="text-link" :to="periodLink(row)">{{ row.period.latest_day ? '最近已出账期 ' + row.period.latest_day : '尚未导入账期' }}</RouterLink>
                  <small v-if="row.period.last_success_at">上次导入 {{ liveDate(row.period.last_success_at) }}</small>
                  <small v-if="row.period.pending">{{ row.period.pending }} 天待完成</small>
                  <RouterLink v-if="row.period.last_failure" class="text-link issue-text block-link" :to="periodLink(row, true)">
                    {{ row.period.failed }} 天拉取异常 · {{ financeHealthErrors[row.period.last_failure.error] ?? '请查看账期详情' }}
                  </RouterLink>
                  <RouterLink v-if="row.period.reviews" class="text-link block-link" :to="periodLink(row)">{{ row.period.reviews }} 笔待复核流水</RouterLink>
                  <div class="settlement">
                    <RouterLink class="text-link" :to="settlementLink(row)">订单结算</RouterLink>
                    <small v-if="row.settlement.pending">{{ row.settlement.pending }} 笔有调度任务</small>
                    <small v-if="row.settlement.last_success_at">上次核对 {{ liveDate(row.settlement.last_success_at) }}</small>
                    <small v-if="row.settlement.failed" class="issue-text">{{ row.settlement.failed }} 笔任务异常
                      <template v-if="row.settlement.errors?.length"> · {{ row.settlement.errors.map(code => financeHealthErrors[code] ?? '请查看结算详情').join('、') }}</template>
                    </small>
                  </div>
                </td>
                <td>
                  <template v-if="row.attribution.unlinked_session">
                    <RouterLink class="text-link issue-text" :to="{ path: livePath, query: { session: row.attribution.unlinked_session.id } }">
                      {{ row.attribution.unlinked_session.count }} 场未关联
                    </RouterLink>
                    <small>最近 {{ row.attribution.unlinked_session.title }}</small>
                  </template>
                  <RouterLink v-if="row.attribution.pending_live_orders" class="text-link block-link"
                    :to="tradeLink(row, 'orders', 'live_pending')">{{ row.attribution.pending_live_orders }} 笔直播订单待关联</RouterLink>
                  <RouterLink v-if="row.attribution.unknown_source_orders" class="text-link block-link"
                    :to="tradeLink(row, 'orders', 'unknown_source')">{{ row.attribution.unknown_source_orders }} 笔订单来源待核验</RouterLink>
                  <span v-if="!row.attribution.unlinked_session && !row.attribution.pending_live_orders && !row.attribution.unknown_source_orders" class="muted">
                    暂无已发现的待归因记录
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="workspace-empty muted" role="status">
          {{ busy ? '正在读取店铺状态…' : error ? '当前无法读取店铺状态。' : onlyIssues ? '当前范围暂无需关注的店铺。' : '当前范围暂无符合条件的店铺。' }}
        </p>
        <footer v-if="pages > 1" class="operations-pager">
          <button type="button" class="outline-button" :disabled="busy || page <= 1 || !!verifying" @click="load(page - 1)">上一页</button>
          <span>{{ page }} / {{ pages }}</span>
          <button type="button" class="outline-button" :disabled="busy || page >= pages || !!verifying" @click="load(page + 1)">下一页</button>
        </footer>
      </section>
    </template>
  </div>
</template>

<style scoped>
.operations-hero { padding:19px 17px; border-radius:14px; border:1px solid #ececf1; background:linear-gradient(110deg,#fafafa,#ececf1); }
.operations-links { display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:10px; }
.operations-links > a { display:grid; gap:5px; padding:13px 15px; border:1px solid #ececf1; border-radius:10px; background:#fafafa; color:#dc2430; }
.operations-links > a:hover { background:#f8f8fa; }
.operations-links small { color:var(--muted); }

.overview { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.heading-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.alert-card:hover { border-color: var(--brand); }
.overview-card { display: grid; gap: 10px; padding: 16px 18px; }
.overview-card span, .overview-card small { color: var(--muted); font-size: 13px; }
.overview-card strong { font-size: 27px; line-height: 1; font-variant-numeric: tabular-nums; }
.overview-card.needs-attention { background: #fcf7eb; border-color: #eadbbd; color: #805616; }
.worker-strip, .operations-heading, .operations-filters, .operations-pager, .segments {
  display: flex; align-items: center; flex-wrap: wrap; gap: 9px 14px;
}
.worker-strip { padding: 12px 18px; font-size: 12px; }
.worker { display: grid; gap: 3px; padding-right: 15px; border-right: 1px solid var(--border); }
.worker small { color: var(--muted); }
.worker .worker-missing, .issue-text { color: #805616; }
.snapshot-time { margin-left: auto; }
.operations-panel { overflow: hidden; }
.operations-heading, .operations-filters, .operations-pager { padding: 12px 17px; }
.operations-heading { justify-content: space-between; }
.operations-heading h2 { font-size: 17px; margin: 0; }
.operations-filters { border-top: 1px solid var(--border); }
.search-label { display: flex; align-items: center; gap: 7px; color: var(--muted); font-size: 13px; }
.search-label input { width: 155px; padding: 7px 8px; border: 1px solid var(--border); border-radius: 8px; color: var(--ink); }
.segments { gap: 5px; }
.segments [aria-pressed="true"] { border-color: var(--brand); color: var(--brand); background: var(--brand-soft); }
.operations-table { min-width: 850px; margin: 0; font-size: 13px; }
.operations-table th, .operations-table td { vertical-align: top; padding: 11px 10px; }
.operations-table tbody th { background: transparent; text-transform: none; letter-spacing: normal; text-align: left; }
.store-cell { width: 17%; }
.store-cell code { display: block; margin: 5px 0; font-size: 11px; font-weight: 400; overflow-wrap: anywhere; }
.operations-table small { display: block; margin: 4px 0 0; color: var(--muted); line-height: 1.35; }
.operations-table .issue-text { color: #805616; white-space: normal; }
.indicator { display: inline-flex; width: fit-content; border-radius: 5px; padding: 2px 5px; font-size: 11px; font-weight: 650; }
.indicator.good { background: #f8f8fa; color: #dc2430; }
.indicator.warn { background: #faf0da; color: #805616; }
.indicator.neutral { background: #f8f8fa; color: #666666; }
.stream { min-width: 172px; }
.stream > .text-link { margin-right: 5px; }
.stream + .stream, .settlement { margin-top: 7px; border-top: 1px solid var(--border); padding-top: 7px; }
.inline-action, .block-link { margin-top: 6px; }
.block-link { display: flex; width: fit-content; }
.workspace-empty { padding: 18px; margin: 0; }
.operations-pager { justify-content: flex-end; }
.verification { color: var(--success); margin: 0; }
@media (max-width: 600px) { .overview { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
</style>
