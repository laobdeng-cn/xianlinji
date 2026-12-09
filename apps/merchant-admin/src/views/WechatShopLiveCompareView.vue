<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { liveDate, liveStatusLabels } from '../api/live'
import { merchantApi, merchantSession } from '../api/merchant'
import { platformApi, platformSession } from '../api/qualification'
import { exportLiveComparison, liveCompareParams, type LiveComparePage, type LiveCompareScope } from '../api/wechatShopLiveCompare'
import { shopTradeCents, type ShopTradeStore } from '../api/wechatShopTrade'
import WechatShopLiveProducts from '../components/WechatShopLiveProducts.vue'

const props = defineProps<{ platform?: boolean }>()
const api = computed(() => props.platform ? platformApi : merchantApi)
const token = computed(() => props.platform ? platformSession.token : merchantSession.token)
const livePath = computed(() => props.platform ? '/platform-live' : '/live')
const reportName = computed(() => props.platform ? 'platform-live-shop-report' : 'live-shop-report')
const route = useRoute()
const showProducts = ref(route.query.view === 'products')
const day = new Intl.DateTimeFormat('en-CA', { year: 'numeric', month: '2-digit', day: '2-digit', timeZone: 'Asia/Shanghai' })
const now = Date.now()
const draft = ref<LiveCompareScope>({
  storeId: typeof route.query.store === 'string' ? route.query.store : '',
  startDay: day.format(new Date(now - 29 * 86400000)),
  endDay: day.format(new Date(now)),
})
const applied = ref<LiveCompareScope>({ ...draft.value })
const stores = ref<ShopTradeStore[]>([])
const result = ref<LiveComparePage | null>(null)
const page = ref(1)
const pageSize = 20
const pages = computed(() => Math.max(1, Math.ceil((result.value?.total ?? 0) / pageSize)))
const busy = ref(false)
const exporting = ref(false)
const error = ref('')
const notice = ref('')
const filtersDirty = computed(() => draft.value.storeId !== applied.value.storeId || draft.value.startDay !== applied.value.startDay
  || draft.value.endDay !== applied.value.endDay)
let version = 0

const percent = new Intl.NumberFormat('zh-CN', { style: 'percent', minimumFractionDigits: 2, maximumFractionDigits: 2 })

async function load(next = 1): Promise<void> {
  if (!token.value) return
  const current = ++version
  busy.value = true
  error.value = ''
  try {
    const params = liveCompareParams(applied.value)
    params.set('limit', String(pageSize))
    params.set('offset', String((next - 1) * pageSize))
    const found = await api.value.shopLiveComparison(params)
    if (current !== version) return
    const last = Math.max(1, Math.ceil(found.total / pageSize))
    if (next > last) {
      await load(last)
      return
    }
    result.value = found
    page.value = next
  } catch (reason) {
    if (current === version) error.value = reason instanceof Error ? reason.message : '读取场次对比失败'
  } finally {
    if (current === version) busy.value = false
  }
}

function apply() {
  applied.value = { ...draft.value }
  result.value = null
  notice.value = ''
  void load()
}

async function exportReport() {
  if (!token.value || exporting.value || !result.value?.total) return
  exporting.value = true
  error.value = notice.value = ''
  try {
    await exportLiveComparison(props.platform ? 'platform' : 'merchant', token.value, liveCompareParams(applied.value))
    notice.value = '已发起 Excel 下载'
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '导出场次报表失败'
  } finally {
    exporting.value = false
  }
}

onMounted(async () => {
  if (!token.value) return
  await Promise.all([
    load(),
    api.value.shopTradeStores().then(items => { stores.value = items }).catch(reason => {
      error.value = reason instanceof Error ? reason.message : '读取店铺列表失败'
    }),
  ])
})
</script>

<template>
  <div class="page-flow live-comparison">
    <header class="page-heading">
      <div>
        <RouterLink class="text-link" :to="livePath">‹ 返回直播场次</RouterLink>
        <h1>微信小店直播跨场次对比</h1>
        <p>按开播日期比较场次。出账金额按资金实际记账时间统计。</p>
      </div>
      <button v-if="token && !showProducts" class="primary-button" type="button" :disabled="busy || exporting || filtersDirty || !result?.total" @click="exportReport">
        {{ exporting ? '正在导出…' : '导出 Excel' }}
      </button>
    </header>

    <section v-if="platform && !token" class="panel padded">
      请先到 <RouterLink class="text-link" to="/platform-review">平台审核中心登录</RouterLink>
    </section>

    <template v-else>
      <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
      <p v-if="notice" class="download-notice" role="status">{{ notice }}</p>
      <section class="panel padded" aria-label="场次筛选">
        <form class="controls" @submit.prevent="apply">
          <label>店铺
            <select v-model="draft.storeId">
              <option value="">全部店铺</option>
              <option v-for="store in stores" :key="store.id" :value="store.id">{{ store.name }}</option>
            </select>
          </label>
          <label>开始日期<input v-model="draft.startDay" type="date" :max="draft.endDay || undefined" /></label>
          <label>结束日期<input v-model="draft.endDay" type="date" :min="draft.startDay || undefined" /></label>
          <button class="outline-button" type="submit" :disabled="busy || exporting">{{ showProducts ? '查询商品' : '查询场次' }}</button>
        </form>
      </section>

      <div class="compare-modes" role="group" aria-label="对比类型">
        <button class="outline-button" type="button" :aria-pressed="!showProducts" @click="showProducts = false">场次对比</button>
        <button class="outline-button" type="button" :aria-pressed="showProducts" @click="showProducts = true">商品与 SKU</button>
      </div>

      <WechatShopLiveProducts v-if="showProducts" :scope="applied" :platform="platform" :export-disabled="filtersDirty" />
      <section v-else class="panel results" aria-labelledby="compare-title">
        <header class="results-heading">
          <h2 id="compare-title">场次对比</h2>
          <span v-if="result" class="muted">{{ result.total }} 场已关联直播</span>
        </header>
        <p v-if="!result?.items.length" class="muted empty" role="status">
          {{ busy ? '正在读取场次…' : '暂无符合条件的已关联直播场次。' }}
        </p>
        <div v-else class="table-scroller" :aria-busy="busy">
          <table class="data-table compare-table">
            <thead><tr>
              <th scope="col">直播场次 / 店铺</th><th scope="col">已支付订单</th><th scope="col">实付成交额</th>
              <th scope="col">成功退款 / 退款率</th><th scope="col">订单实收净额</th>
              <th scope="col">费用净支出</th><th scope="col">结算与复核</th><th scope="col">操作</th>
            </tr></thead>
            <tbody>
              <tr v-for="row in result.items" :key="row.session_id">
                <td class="session-cell"><strong>{{ row.title }}</strong>
                  <small>{{ row.store_name }} · {{ liveStatusLabels[row.status] }}</small>
                  <small>{{ row.started_at ? liveDate(row.started_at) + ' 开播' : '开播时间待确认' }}</small>
                </td>
                <td>{{ row.summary.paid_orders }} 笔</td>
                <td><strong>{{ shopTradeCents(row.summary.paid_cents) }}</strong></td>
                <td>{{ shopTradeCents(row.summary.refund_cents) }}<small>{{ row.refund_rate === null ? '—' : percent.format(row.refund_rate) }}</small></td>
                <td>{{ shopTradeCents(row.receipt_cents) }}</td>
                <td class="fee-cell">
                  <span>达人佣金 {{ shopTradeCents(row.promoter_net_cents) }}</span>
                  <small>平台技术服务费 {{ shopTradeCents(row.platform_net_cents) }}</small>
                  <small>机构服务费 {{ shopTradeCents(row.supplier_net_cents) }}</small>
                </td>
                <td class="progress-cell">
                  <span v-if="row.summary.waiting" class="notice">{{ row.summary.waiting }} 笔待结算或出账</span>
                  <small v-if="row.summary.unchecked">{{ row.summary.unchecked }} 笔尚未核对</small>
                  <small v-if="row.summary.stale">{{ row.summary.stale }} 笔有新数据</small>
                  <small v-if="row.summary.open_order_reviews || row.summary.open_fund_reviews">
                    待复核 {{ row.summary.open_order_reviews }} 笔订单 / {{ row.summary.open_fund_reviews }} 笔流水
                  </small>
                  <small v-if="row.summary.unassigned_flows">未计入 {{ row.summary.unassigned_flows }} 笔流水</small>
                  <small v-if="row.summary.unknown_paid || row.summary.unknown_refunds">有单据金额缺失</small>
                  <span v-if="!row.summary.waiting && !row.summary.unchecked && !row.summary.stale
                    && !row.summary.open_order_reviews && !row.summary.open_fund_reviews && !row.summary.unassigned_flows
                    && !row.summary.unknown_paid && !row.summary.unknown_refunds" class="muted">—</span>
                </td>
                <td><RouterLink class="text-link" :to="{ name: reportName, params: { sessionId: row.session_id } }">单场复盘</RouterLink></td>
              </tr>
            </tbody>
          </table>
        </div>
        <footer v-if="pages > 1" class="pager">
          <button type="button" class="outline-button" :disabled="busy || page === 1" @click="load(page - 1)">上一页</button>
          <span>{{ page }} / {{ pages }}</span>
          <button type="button" class="outline-button" :disabled="busy || page >= pages" @click="load(page + 1)">下一页</button>
        </footer>
      </section>
    </template>
  </div>
</template>

<style scoped>
.results-heading { background:#f8f8fa; }
.compare-table td:nth-child(3n+2) { background:#f8f8fa; }
.compare-table tbody tr:nth-child(even) td:nth-child(3n+2) { background:#ececf1; }
.compare-table thead th { border-bottom:2px solid #f7d8dc; }
.controls { background:#fbfcf7; }

.padded { padding: 15px 18px; }
.controls, .results-heading, .pager { display: flex; align-items: end; flex-wrap: wrap; gap: 10px 14px; }
.controls label { display: grid; gap: 5px; font-size: 13px; color: var(--muted); }
.controls select, .controls input { min-height: 36px; font: inherit; border: 1px solid var(--border); border-radius: 8px; padding: 6px 9px; color: var(--ink); background: #fff; }
.compare-modes { display: flex; flex-wrap: wrap; gap: 8px; }
.compare-modes [aria-pressed="true"] { color: var(--accent); border-color: var(--accent); }
.results { overflow: hidden; }
.results-heading { padding: 14px 18px; justify-content: space-between; align-items: baseline; }
.results-heading h2 { margin: 0; font-size: 17px; }
.compare-table { min-width: 980px; margin: 0; font-variant-numeric: tabular-nums; }
.compare-table td, .compare-table th { padding: 10px 11px; }
.session-cell { min-width: 147px; word-break: break-all; }
.fee-cell { min-width: 147px; }
.progress-cell { min-width: 154px; }
.compare-table small { display: block; margin-top: 3px; color: var(--muted); font-size: 12px; }
.compare-table .text-link { white-space: nowrap; }
.muted { color: var(--muted); font-size: 13px; }
.notice { color: #795419; }
.empty, .pager { padding: 10px 18px; }
.pager { justify-content: end; align-items: center; }
.download-notice { margin: 0; color: var(--green); font-size: 13px; }
</style>
