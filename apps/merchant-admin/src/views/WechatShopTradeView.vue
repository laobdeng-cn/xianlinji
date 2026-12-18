<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { liveDate, wechatConnectionLabels } from '../api/live'
import { merchantApi } from '../api/merchant'
import { platformApi, platformSession } from '../api/qualification'
import {
  shopAttributionLabel, shopAttributionLabels, shopSyncDate, shopTradeCents, shopTradeError, shopTradeStatus, syncLabels, tradeKinds,
  type PullShopTrade, type ShopAttributionStatus, type ShopOrderDetail, type ShopTradeKind, type ShopTradePage, type ShopTradeStore,
} from '../api/wechatShopTrade'
import WechatShopOrderDetail from '../components/WechatShopOrderDetail.vue'

const props = defineProps<{ platform?: boolean }>()
const route = useRoute()
const router = useRouter()
const api = computed(() => props.platform ? platformApi : merchantApi)
const liveSession = computed(() => typeof route.query.live === 'string' ? route.query.live : '')
const kind = ref<ShopTradeKind>(route.query.kind === 'refunds' ? 'refunds' : 'orders')
const shopStores = ref<ShopTradeStore[]>([])
const storeId = ref('')
const selectedStore = computed(() => shopStores.value.find(store => store.id === storeId.value))
const progress = computed(() => selectedStore.value?.sync[kind.value])
const workerHeartbeat = computed(() => selectedStore.value?.worker_heartbeats[kind.value] ?? null)
const onlyFailed = ref(false)
const visibleStores = computed(() => shopStores.value.filter(store => (!storeId.value || store.id === storeId.value)
  && (!onlyFailed.value || Object.values(store.sync).some(state => state.phase === 'failed'))))
const query = ref(typeof route.query.order === 'string' ? route.query.order : '')
const appliedQuery = ref(query.value)
const unmatched = ref(false)
const attribution = ref<ShopAttributionStatus | 'live_pending' | 'unknown_source' | ''>(
  route.query.attribution === 'live_pending' || route.query.attribution === 'unknown_source' ? route.query.attribution : '',
)
const sourceAppid = computed(() => route.query.store === storeId.value && typeof route.query.shop === 'string' ? route.query.shop : '')
const items = ref<ShopTradePage | null>(null)
const page = ref(1)
const pageSize = 20
const pages = computed(() => Math.max(1, Math.ceil((items.value?.total ?? 0) / pageSize)))
const loading = ref(false)
const syncing = ref(false)
const loadingDetail = ref(false)
const initialized = ref(false)
const error = ref('')
const detail = ref<ShopOrderDetail | null>(null)
const syncMessage = ref('')
const startTime = ref('')
const endTime = ref('')
let requestVersion = 0
let disposed = false

function fail(reason: unknown) {
  error.value = reason instanceof Error ? reason.message : '暂时无法读取微信小店记录'
}

async function load(next = 1) {
  const version = ++requestVersion
  loading.value = true
  error.value = ''
  try {
    const filters = new URLSearchParams({ limit: String(pageSize), offset: String((next - 1) * pageSize) })
    if (storeId.value) filters.set('store_id', storeId.value)
    if (sourceAppid.value) filters.set('shop_appid', sourceAppid.value)
    if (unmatched.value) filters.set('unmatched', 'true')
    if (appliedQuery.value) filters.set('q', appliedQuery.value)
    if (liveSession.value) filters.set('live_session_id', liveSession.value)
    if (attribution.value && !liveSession.value) filters.set('attribution', attribution.value)
    const result = await api.value.shopTradeRecords(kind.value, filters)
    if (version === requestVersion) {
      items.value = result
      page.value = next
    }
  } catch (reason) {
    if (version === requestVersion) fail(reason)
  } finally {
    if (version === requestVersion) loading.value = false
  }
}

async function refresh() {
  try {
    shopStores.value = await api.value.shopTradeStores()
    if (!initialized.value) {
      const requested = shopStores.value.find(store => store.id === route.query.store)
      storeId.value = requested?.id ?? (props.platform || liveSession.value ? '' : shopStores.value[0]?.id ?? '')
    }
    initialized.value = true
    await load()
  } catch (reason) {
    fail(reason)
  }
}

function changeKind(next: ShopTradeKind) {
  if (kind.value === next) return
  kind.value = next
  items.value = null
  syncMessage.value = ''
  void load()
}

function search() {
  appliedQuery.value = query.value
  void load()
}

function clearLiveFilter() {
  const queryParams = { ...route.query }
  delete queryParams.live
  void router.replace({ query: queryParams })
}

async function pull(manual = false) {
  const store = selectedStore.value
  if (!store || syncing.value) return
  const stream = kind.value
  const payload: PullShopTrade = { kind: stream }
  if (manual) {
    const start = new Date(startTime.value + '+08:00')
    const end = new Date(endTime.value + '+08:00')
    if (!Number.isFinite(start.getTime()) || !Number.isFinite(end.getTime()) || start >= end) {
      error.value = '请选择有效的补拉起止时间。'
      return
    }
    payload.start_at = start.toISOString()
    payload.end_at = end.toISOString()
  }
  syncing.value = true
  syncMessage.value = ''
  error.value = ''
  try {
    let state = await merchantApi.syncShopTrade(store.id, payload)
    store.sync[stream] = state
    // The server stores the page and checkpoint after every batch.
    for (let batch = 1; batch < 20 && state.phase === 'pending' && !disposed; batch++) {
      state = await merchantApi.syncShopTrade(store.id, { kind: stream })
      store.sync[stream] = state
    }
    if (!disposed) {
      syncMessage.value = state.phase === 'idle' ? '本轮同步完成。'
        : state.phase === 'pending' ? '进度已保存，可继续同步剩余记录。' : ''
      await load()
    }
  } catch (reason) {
    fail(reason)
  } finally {
    syncing.value = false
  }
}

async function cancel() {
  const store = selectedStore.value
  if (!store || syncing.value) return
  syncing.value = true
  error.value = ''
  syncMessage.value = ''
  try {
    store.sync[kind.value] = await merchantApi.cancelShopTrade(store.id, kind.value)
    syncMessage.value = '已结束本轮任务。'
    await load()
  } catch (reason) {
    fail(reason)
  } finally {
    syncing.value = false
  }
}

async function openDetail(id: string) {
  loadingDetail.value = true
  error.value = ''
  try {
    detail.value = await api.value.shopTradeOrder(id)
  } catch (reason) {
    fail(reason)
  } finally {
    loadingDetail.value = false
  }
}

function viewRelatedRefunds() {
  if (!detail.value) return
  storeId.value = detail.value.store_id
  query.value = appliedQuery.value = detail.value.order_id
  unmatched.value = false
  detail.value = null
  changeKind('refunds')
}

onMounted(async () => {
  if (props.platform && !platformSession.token) return
  await refresh()
  const requested = route.query.detail
  const found = items.value?.items.find(row => row.id === requested && !('refund_id' in row))
  if (found && !disposed) await openDetail(found.id)
})
onBeforeUnmount(() => { disposed = true })
watch(liveSession, () => { if (initialized.value) void load() })
</script>

<template>
  <div class="page-flow shop-trade">
    <header class="page-heading">
      <div><h1>微信小店订单</h1><p>查看微信小店订单、退款和商品匹配结果。</p></div>
      <button v-if="!platform || platformSession.token" class="outline-button" type="button" :disabled="loading || syncing" @click="refresh">刷新</button>
    </header>

    <section v-if="platform && !platformSession.token" class="panel state-placeholder">
      请先到 <RouterLink to="/platform-review" class="text-link">平台审核中心登录</RouterLink>
    </section>

    <template v-else>
      <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
      <section class="panel controls-panel">
        <div class="controls">
          <div class="trade-tabs" aria-label="单据类型">
            <button v-for="(label, key) in tradeKinds" :key="key" type="button" class="outline-button"
              :aria-pressed="kind === key" :disabled="syncing" @click="changeKind(key)">{{ label }}</button>
          </div>
          <label>自戎贡耕店铺
            <select v-model="storeId" :disabled="syncing" @change="load()">
              <option value="">全部店铺</option>
              <option v-for="store in shopStores" :key="store.id" :value="store.id">{{ store.name }}</option>
            </select>
          </label>
        </div>
        <section v-if="!platform" class="sync-area" aria-label="小店同步">
          <p v-if="!selectedStore" class="muted">选择一家店铺即可同步单据。</p>
          <p v-else-if="selectedStore.connection.status !== 'connected'" class="warning">
            {{ wechatConnectionLabels[selectedStore.connection.status] }}。请到 <RouterLink to="/live" class="text-link">直播带货</RouterLink> 验证小店连接。
          </p>
          <template v-else-if="progress">
            <div class="status-row">
              <strong>{{ progress.authorization_blocked ? '等待重新验证授权' : syncLabels[progress.phase] }}</strong>
              <span>已同步至 {{ shopSyncDate(progress.checkpoint) }}</span>
              <span>上次成功 {{ shopSyncDate(progress.last_success_at) }}</span>
              <span v-if="progress.processed">本轮读取 {{ progress.processed }} 条</span>
            </div>
            <p v-if="progress.error" class="warning" role="alert">{{ shopTradeError(progress.error) }}</p>
            <p v-if="progress.authorization_blocked" class="warning">
              自动同步已暂停。到 <RouterLink to="/live" class="text-link">直播带货</RouterLink> 重新验证微信小店连接后即可续跑。
            </p>
            <p class="muted">
              {{ workerHeartbeat ? '后台巡检 ' + shopSyncDate(workerHeartbeat) : '暂无后台巡检记录' }}
              <template v-if="progress.last_automatic_at"> · 上次自动执行 {{ shopSyncDate(progress.last_automatic_at) }}</template>
              <template v-if="workerHeartbeat && progress.next_automatic_at && !progress.authorization_blocked && progress.phase !== 'running'">
                · {{ progress.error ? '下次重试' : '下次自动同步' }} {{ shopSyncDate(progress.next_automatic_at) }}
              </template>
            </p>
            <p v-if="progress.run_start && progress.run_end" class="muted">
              {{ progress.manual ? '补拉范围' : '同步范围' }} {{ liveDate(progress.run_start) }} 至 {{ liveDate(progress.run_end) }}
            </p>
            <div class="controls">
              <button class="primary-button" type="button" :disabled="syncing || progress.phase === 'running'" @click="pull()">
                {{ syncing ? '正在同步…' : progress.phase === 'failed' ? '重试同步' : progress.run_end ? '继续同步' : '增量同步' }}
              </button>
              <button v-if="progress.run_end" class="outline-button" type="button" :disabled="syncing || progress.phase === 'running'" @click="cancel">
                结束本轮
              </button>
            </div>
            <details v-if="!progress.run_end" class="backfill">
              <summary>按时间补拉</summary>
              <form class="controls" @submit.prevent="pull(true)">
                <label>更新开始（北京时间） <input v-model="startTime" type="datetime-local" required /></label>
                <label>更新结束（北京时间） <input v-model="endTime" type="datetime-local" required /></label>
                <button class="outline-button" :disabled="syncing">补拉单据</button>
              </form>
            </details>
            <p v-if="syncMessage" class="notice" role="status">{{ syncMessage }}</p>
          </template>
        </section>

        <details v-else class="sync-area" open>
          <summary>店铺同步状态</summary>
          <label class="inline-check"><input v-model="onlyFailed" type="checkbox" /> 只看同步失败</label>
          <div class="table-scroller">
            <table class="data-table">
              <thead><tr><th>自戎贡耕店铺</th><th>小店连接</th><th>订单同步</th><th>售后同步</th></tr></thead>
              <tbody>
                <tr v-for="store in visibleStores" :key="store.id">
                  <td><strong>{{ store.name }}</strong><small><code>{{ store.connection.shop_appid || '—' }}</code></small></td>
                  <td>{{ wechatConnectionLabels[store.connection.status] }}</td>
                  <td v-for="(state, stream) in store.sync" :key="stream">
                    <span :class="{ warning: state.phase === 'failed' }">
                      {{ state.authorization_blocked ? '等待重新验证授权' : syncLabels[state.phase] }}
                    </span>
                    <small v-if="state.error" class="warning">{{ shopTradeError(state.error) }}</small>
                    <small v-if="state.checkpoint">已同步至 {{ shopSyncDate(state.checkpoint) }}</small>
                    <small v-if="state.last_success_at">上次成功 {{ shopSyncDate(state.last_success_at) }}</small>
                    <small> {{ store.worker_heartbeats[stream] ? '后台巡检 ' + shopSyncDate(store.worker_heartbeats[stream]) : '暂无后台巡检记录' }}</small>
                    <small v-if="store.worker_heartbeats[stream] && state.next_automatic_at && !state.authorization_blocked && state.phase !== 'running'">
                      {{ state.error ? '下次重试' : '下次自动同步' }} {{ shopSyncDate(state.next_automatic_at) }}
                    </small>
                  </td>
                </tr>
                <tr v-if="!visibleStores.length"><td colspan="4" class="muted">暂无符合条件的店铺。</td></tr>
              </tbody>
            </table>
          </div>
        </details>
      </section>

      <section class="panel records-panel">
        <header class="record-heading"><h2>{{ kind === 'orders' ? '小店订单列表' : '小店售后列表' }}</h2><span v-if="items">{{ items.total }} 条</span></header>
        <form class="controls filters" @submit.prevent="search">
          <label>{{ kind === 'orders' ? '小店订单号' : '售后单号或订单号' }}
            <input v-model.trim="query" type="search" maxlength="64" placeholder="输入完整单号" />
          </label>
          <button class="outline-button" :disabled="loading">查询</button>
          <label class="inline-check"><input v-model="unmatched" type="checkbox" @change="load()" /> 只看待匹配</label>
          <label v-if="!liveSession">直播来源
            <select v-model="attribution" @change="load()">
              <option value="">全部来源</option>
              <option value="live_pending">直播订单待关联</option>
              <option value="unknown_source">订单来源待核验</option>
              <option v-for="(label, key) in shopAttributionLabels" :key="key" :value="key">{{ label }}</option>
            </select>
          </label>
          <button v-else type="button" class="outline-button" @click="clearLiveFilter" aria-label="清除场次筛选">
            {{ items?.live_filter?.title || '当前直播场次' }} ×
          </button>
        </form>
        <p v-if="sourceAppid" class="muted app-scope">小店 AppID {{ sourceAppid }}</p>
        <div class="table-scroller">
          <table class="data-table records-table">
            <thead><tr>
              <th>{{ kind === 'orders' ? '小店订单号' : '售后单号' }}</th><th>自戎贡耕店铺</th>
              <th>{{ kind === 'orders' ? '订单金额' : '退款金额' }}</th><th>单据状态</th><th>商品匹配</th>
              <th>直播来源</th><th>小店更新时间</th><th v-if="kind === 'orders'">操作</th>
            </tr></thead>
            <tbody>
              <tr v-if="loading && !items"><td :colspan="kind === 'orders' ? 8 : 7" class="muted">正在读取…</td></tr>
              <tr v-else-if="!items?.items.length"><td :colspan="kind === 'orders' ? 8 : 7" class="muted">暂无符合条件的记录。</td></tr>
              <template v-else v-for="row in items.items" :key="row.id">
                <tr v-if="'refund_id' in row">
                  <td><code>{{ row.refund_id }}</code><small>原订单 {{ row.order_id }}</small></td>
                  <td>{{ row.store_name }}<small><code>{{ row.shop_appid }}</code></small></td>
                  <td>{{ shopTradeCents(row.amount_cents) }}</td><td><span class="document-state">{{ shopTradeStatus(row) }}</span></td>
                  <td><template v-if="row.product_id">
                    <span :class="{ warning: !row.local_product_id }">{{ row.local_product_id ? '已匹配' : '待匹配' }}</span>
                    <small>{{ row.product_id }}<template v-if="row.sku_id"> / {{ row.sku_id }}</template>
                      <template v-if="row.quantity !== null"> × {{ row.quantity }}</template></small>
                  </template><span v-else>—</span></td>
                  <td>{{ row.attribution.session_title || shopAttributionLabel(row.attribution) }}</td>
                  <td>{{ liveDate(row.wechat_updated_at) }}</td>
                </tr>
                <tr v-else>
                  <td><code>{{ row.order_id }}</code></td>
                  <td>{{ row.store_name }}<small><code>{{ row.shop_appid }}</code></small></td>
                  <td>{{ shopTradeCents(row.order_amount_cents) }}</td><td><span class="document-state">{{ shopTradeStatus(row) }}</span></td>
                  <td><span v-if="row.unmatched_items" class="warning">{{ row.unmatched_items }} 项待匹配</span>
                    <span v-else>{{ row.item_count ? '已匹配' : '—' }}</span></td>
                  <td>{{ row.attribution.session_title || shopAttributionLabel(row.attribution) }}</td>
                  <td>{{ liveDate(row.wechat_updated_at) }}</td>
                  <td><button type="button" class="outline-button" :disabled="loadingDetail" @click="openDetail(row.id)">详情</button></td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>
        <footer v-if="pages > 1" class="controls pager">
          <button type="button" class="outline-button" :disabled="loading || page <= 1" @click="load(page - 1)">上一页</button>
          <span>{{ page }} / {{ pages }}</span>
          <button type="button" class="outline-button" :disabled="loading || page >= pages" @click="load(page + 1)">下一页</button>
        </footer>
      </section>

      <WechatShopOrderDetail v-if="detail" :detail="detail" @close="detail = null" @view-refunds="viewRelatedRefunds" />
    </template>
  </div>
</template>

<style scoped>

.record-heading { display:flex; align-items:center; justify-content:space-between; gap:10px; padding:13px 16px; border-bottom:1px solid var(--border); background:#f8f8fa; }
.record-heading h2 { margin:0; font-size:17px; }
.record-heading span { color:var(--muted); font-size:12px; }
.document-state { display:inline-flex; padding:4px 7px; border-radius:6px; color:#dc2430; background:#f8f8fa; }
.records-panel .records-table th { background:#f8f8fa; }

.controls-panel { padding:15px 17px; }
.controls,.status-row,.trade-tabs { display:flex; flex-wrap:wrap; gap:9px 13px; align-items:end; }
.controls label { display:grid; font-size:13px; gap:5px; }
.controls .inline-check,.inline-check { display:inline-flex; align-items:center; gap:5px; min-height:36px; font-size:13px; }
.controls input:not([type="checkbox"]),select { color:var(--ink); font:inherit; padding:7px 9px; border:1px solid var(--border); border-radius:8px; background:#fff; }
.trade-tabs button[aria-pressed="true"] { color:var(--brand); border-color:var(--brand); background:var(--brand-soft); }
.sync-area { border-top:1px solid var(--border); margin-top:13px; padding-top:12px; }
.status-row { font-size:13px; }
.status-row span,.muted,small { color:var(--muted); }
.warning { color:var(--warning); }
.notice { color:var(--success); }
.sync-area p,summary { font-size:13px; }
.backfill { margin-top:10px; }
.backfill form { margin-top:10px; }
.filters,.pager { padding:10px 15px; }
.app-scope { margin: 0 15px 9px; font-size: 12px; }
.pager { justify-content:flex-end; }
small { display:block; margin-top:3px; }
code { overflow-wrap:anywhere; }
.records-table { min-width:880px; }
</style>
