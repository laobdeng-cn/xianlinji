<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import OperationsDiagnostics from '../components/OperationsDiagnostics.vue'
import { analyticsApi, type AnalyticsDaily, type AnalyticsQuery, type AnalyticsResponse } from '../api/analytics'
import { platformSession } from '../api/qualification'
import {
  analyticsDetailApi, type DetailFilters, type InsightsResponse,
  type ReportKind, type StoreChoice,
} from '../api/analyticsDetail'

function cnToday(): string {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  }).formatToParts(new Date())
  const get = (key: string) => parts.find(part => part.type === key)?.value || ''
  return `${get('year')}-${get('month')}-${get('day')}`
}
function offset(date: string, days: number): string {
  const stamp = new Date(date + 'T00:00:00Z')
  stamp.setUTCDate(stamp.getUTCDate() + days)
  return stamp.toISOString().slice(0, 10)
}
const today = cnToday()
const start = ref(offset(today, -29))
const end = ref(today)
const threshold = ref(10)
const selectedPreset = ref(30)
const loading = ref(false)
const downloading = ref(false)
const error = ref('')
const report = ref<AnalyticsResponse | null>(null)
const range = (): AnalyticsQuery => ({ start: start.value, end: end.value, low_stock_threshold: threshold.value })
const overviewFilters = ref<AnalyticsQuery | null>(null)
function sameRange(loaded: AnalyticsQuery, current: AnalyticsQuery) {
  return loaded.start === current.start && loaded.end === current.end &&
    loaded.low_stock_threshold === current.low_stock_threshold
}
const canExportOverview = computed(() => !!report.value && !loading.value &&
  !!overviewFilters.value && sameRange(overviewFilters.value, range()))
let overviewSequence = 0

async function refresh() {
  if (!platformSession.token) return
  const sequence = ++overviewSequence
  const filters = range()
  overviewFilters.value = null
  // A changed date/threshold must not leave an old scoped report exportable.
  deepSequence++
  deepReport.value = null
  loadedDetailFilters.value = null
  deepLoading.value = true
  loading.value = true
  error.value = ''
  try {
    const result = await analyticsApi.overview(filters)
    if (sequence === overviewSequence) {
      report.value = result
      overviewFilters.value = filters
    }
  } catch (reason) {
    if (sequence === overviewSequence)
      error.value = reason instanceof Error ? reason.message : '运营数据获取失败'
  } finally {
    if (sequence === overviewSequence) {
      loading.value = false
      void loadDetails()
    }
  }
}
function preset(days: number) {
  selectedPreset.value = days
  end.value = cnToday()
  start.value = offset(end.value, 1 - days)
  void refresh()
}
async function exportCsv() {
  if (!canExportOverview.value || downloading.value || !overviewFilters.value) return
  const filters = overviewFilters.value
  downloading.value = true
  error.value = ''
  try { await analyticsApi.exportDaily(filters) }
  catch (reason) { error.value = reason instanceof Error ? reason.message : '导出失败' }
  finally { downloading.value = false }
}
const currency = (value: string | number) => '¥' + Number(value).toLocaleString('zh-CN', {minimumFractionDigits: 2,maximumFractionDigits: 2})
const maxMoney = computed(() => Math.max(1, ...(report.value?.daily || []).map(d => Math.max(Number(d.gmv), Number(d.refunds)))))
function bar(value: string) { return Math.max(Number(value) > 0 ? 4 : 0, Math.round(Number(value) / maxMoney.value * 146)) }
function sharePercent(value: number, items: { value: number }[]) {
  const total = items.reduce((sum, item) => sum + item.value, 0)
  return total > 0 ? Math.round((value / total) * 100) : 0
}
function rankClass(index: number) {
  if (index === 0) return 'rank rank--gold'
  if (index === 1) return 'rank rank--silver'
  if (index === 2) return 'rank rank--bronze'
  return 'rank'
}
const statusLabels: Record<string, string> = {
  pending_payment: '待支付', expired: '已超时', cancelled: '已取消', paid: '已支付',
  awaiting_fulfillment: '待发货', shipped: '配送中', completed: '已完成',
  requested: '待审核', approved_pending_refund: '已同意 · 待真实退款', rejected: '已驳回',
  submitting: '退款申请中', processing: '退款处理中', succeeded: '微信确认成功',
  closed: '退款已关闭', abnormal: '退款异常', verification_required: '结果待核查',
}
const lifecycle = computed(() => Object.entries(report.value?.lifecycle || {}).map(([key,value]) => ({key,label:statusLabels[key]||key,value})))
const fulfillment = computed(() => Object.entries(report.value?.fulfillment || {}).map(([key,value]) => ({key,label:statusLabels[key]||key,value})))
const afterSales = computed(() => Object.entries(report.value?.after_sales || {}).map(([key,value]) => ({key,label:statusLabels[key]||key,value})))
const refunds = computed(() => Object.entries(report.value?.refund_cases || {}).map(([key,value]) => ({key,label:statusLabels[key]||key,value})))
const daily = computed<AnalyticsDaily[]>(() => report.value?.daily || [])
const viewedDate = ref('')
const trendDay = computed(() => daily.value.find(item => item.date === viewedDate.value) ?? daily.value[daily.value.length - 1])
const hasTrend = computed(() => daily.value.some(item => Number(item.gmv) > 0 || Number(item.refunds) > 0))
const deepReport = ref<InsightsResponse | null>(null)
const storeChoices = ref<StoreChoice[]>([])
const selectedStore = ref('')
// Search results are only candidate options; keep the active scope visible even
// when it is excluded from a new search result (and therefore not in the list).
const selectedStoreChoice = ref<StoreChoice | null>(null)
const visibleStoreChoices = computed(() => {
  const selected = selectedStoreChoice.value
  return selected && !storeChoices.value.some((item) => item.id === selected.id)
    ? [selected, ...storeChoices.value]
    : storeChoices.value
})
const storeQuery = ref('')
const storeSearchLoading = ref(false)
const deepError = ref('')
const deepLoading = ref(false)
const exportBusy = ref<ReportKind | null>(null)
const reportKinds:ReportKind[] = ['daily','stores','products','inventory']
const exportLabels:Record<ReportKind,string> = {
  daily:'每日资金流',stores:'店铺经营',products:'商品销售',inventory:'当前库存风险',
}
const riskLabels:Record<string,string> = {
  out_of_stock:'已售罄',low_stock:'低库存',
  no_paid_sales:'窗口内无可信已付销量',not_sellable:'当前不可售',normal:'正常',
}
const scopedFilters = ():DetailFilters => ({
  ...range(),
  ...(selectedStore.value ? {store_id:selectedStore.value} : {}),
})
const loadedDetailFilters = ref<DetailFilters | null>(null)
const canExportDetails = computed(() => {
  if (!deepReport.value || !loadedDetailFilters.value || deepLoading.value) return false
  const current = scopedFilters()
  const loaded = loadedDetailFilters.value
  return sameRange(loaded, current) &&
    (loaded.store_id ?? '') === (current.store_id ?? '') &&
    deepReport.value.scope.id === (current.store_id ?? null)
})
let deepSequence=0
async function loadDetails(){
  if(!platformSession.token)return
  const token=++deepSequence
  const filters=scopedFilters()
  deepReport.value=null
  loadedDetailFilters.value=null
  deepLoading.value=true
  deepError.value=''
  try{
    const result=await analyticsDetailApi.insights(filters)
    if(token===deepSequence){
      deepReport.value=result
      loadedDetailFilters.value=filters
    }
  }catch(e){
    if(token===deepSequence){
      deepError.value=e instanceof Error?e.message:'经营分析加载失败'
    }
  }finally{
    if(token===deepSequence)deepLoading.value=false
  }
}
function onStoreChanged(){
  selectedStoreChoice.value =
    visibleStoreChoices.value.find((item) => item.id === selectedStore.value) ?? null
  void loadDetails()
}
function selectDiagnosticStore(store: StoreChoice) {
  if (exportBusy.value !== null) return
  selectedStoreChoice.value = store
  selectedStore.value = store.id
  void loadDetails()
}
let storeSearchSequence=0
async function searchStores(){
  if(!platformSession.token)return
  const token=++storeSearchSequence
  storeSearchLoading.value=true
  try{
    const choices=(await analyticsDetailApi.stores(storeQuery.value)).items
    if(token!==storeSearchSequence)return
    storeChoices.value=choices
    const selected=choices.find((item) => item.id === selectedStore.value)
    if(selected)selectedStoreChoice.value=selected
  }catch(e){
    if(token===storeSearchSequence)
      deepError.value=e instanceof Error?e.message:'店铺列表加载失败'
  }finally{
    if(token===storeSearchSequence)storeSearchLoading.value=false
  }
}
async function downloadDetail(kind:ReportKind){
  // Never export a different store from the one whose report is on screen.
  if(!canExportDetails.value || exportBusy.value !== null)return
  const filters=scopedFilters()
  exportBusy.value=kind
  deepError.value=''
  try{
    await analyticsDetailApi.download(kind,filters)
  }catch(e){
    deepError.value=e instanceof Error?e.message:'报表导出失败'
  }finally{exportBusy.value=null}
}
onMounted(()=>{
  void refresh()
  void searchStores()
})
</script>

<template>
  <main class="analytics-page">
    <header class="page-header">
      <div class="header-title-group">
        <h1>平台运营总览</h1>
        <p>查看全站成交、退款、店铺经营与库存风险</p>
      </div>
      <nav v-if="platformSession.token" class="overview-actions" aria-label="平台常用操作">
        <RouterLink class="outline-button pill-action" to="/platform-review"><AppIcon name="shield" :size="15" />平台审核</RouterLink>
        <RouterLink class="primary-button pill-action" to="/platform-storefront"><AppIcon name="bolt" :size="15" />上线自检</RouterLink>
      </nav>
    </header>

    <div v-if="!platformSession.token" class="auth-note">
      当前未登录平台审核员账户。请先在 <RouterLink to="/platform-review">平台审核中心</RouterLink> 登录，商家或消费者账号不能查看平台全站统计。
    </div>

    <template v-else>
      <section class="filters">
        <div class="preset-group">
          <button v-for="days in [7,30,90]" :key="days" type="button"
            :class="{active:selectedPreset===days}" @click="preset(days)">近 {{days}} 天</button>
        </div>
        <div class="date-range-group">
          <label aria-label="开始日期"><input v-model="start" type="date" @change="selectedPreset=0" /></label>
          <span class="range-sep">—</span>
          <label aria-label="结束日期"><input v-model="end" type="date" @change="selectedPreset=0" /></label>
        </div>
        <label class="threshold-field">库存预警 ≤ <input v-model.number="threshold" type="number" min="0" max="100" step="1" /></label>
        <div class="filter-actions">
          <button type="button" class="primary" :disabled="loading" @click="refresh">{{loading?'刷新中…':'更新数据'}}</button>
          <button type="button" :disabled="downloading || !canExportOverview" @click="exportCsv">{{downloading?'导出中…':'导出每日 CSV'}}</button>
        </div>
      </section>

      <p v-if="error" class="error" role="alert">{{error}}</p>
      <p v-if="report && !loading && !canExportOverview" class="hint">更新数据后可导出当前筛选范围的全平台每日 CSV。</p>
      <div v-if="loading && !report" class="panel" style="padding: 18px;" role="status" aria-label="正在统计订单、库存和售后数据">
        <div class="skeleton-stack">
          <div class="skeleton-row" style="height: 72px; width: 100%" />
          <div class="skeleton-row" style="height: 180px; width: 100%" />
          <div class="skeleton-row" style="height: 96px; width: 92%" />
        </div>
      </div>
      <template v-if="report">
        <div class="report-meta">
          <span><strong>{{report.window.start}}</strong> — <strong>{{report.window.end}}</strong> · 北京时间</span>
          <span>数据读取时间 {{new Date(report.window.generated_at).toLocaleString('zh-CN',{hour12:false})}}</span>
        </div>
        <section class="metric-grid" aria-label="运营核心指标">
          <article class="metric accent">
            <div class="metric-heading"><span>已确认成交额</span><AppIcon name="chart" :size="18" /></div>
            <strong>{{currency(report.summary.verified_gmv)}}</strong>
            <small>按支付确认时间统计</small>
          </article>
          <article class="metric">
            <div class="metric-heading"><span>已支付订单</span><AppIcon name="bag" :size="18" /></div>
            <strong>{{report.summary.paid_orders}}<em> 笔</em></strong>
            <small>按主订单去重</small>
          </article>
          <article class="metric">
            <div class="metric-heading"><span>已确认退款额</span><AppIcon name="refresh" :size="18" /></div>
            <strong>{{currency(report.summary.verified_refunds)}}</strong>
            <small>{{report.summary.refund_success_count}} 笔微信确认退款</small>
          </article>
          <article class="metric">
            <div class="metric-heading"><span>净验证资金流</span><AppIcon name="wallet" :size="18" /></div>
            <strong :class="{negative:Number(report.summary.net_verified_flow)<0}">{{currency(report.summary.net_verified_flow)}}</strong>
            <small>当期确认成交额减确认退款额</small>
          </article>
          <article class="metric">
            <div class="metric-heading"><span>新建订单</span><AppIcon name="plus" :size="18" /></div>
            <strong>{{report.summary.created_orders}}<em> 笔</em></strong>
            <small>按订单创建时间统计</small>
          </article>
          <article class="metric" :class="{ 'metric--warn': report.inventory.low_stock_total > 0 }">
            <div class="metric-heading"><span>低库存预警</span><AppIcon name="warning" :size="18" /></div>
            <strong :class="{ negative: report.inventory.low_stock_total > 0 }">{{report.inventory.low_stock_total}}<em> 件</em></strong>
            <small>在售商品库存 ≤ {{report.inventory.threshold}}</small>
          </article>
        </section>

        <div class="overview-grid">
          <section class="panel chart-panel">
          <div class="panel-title"><div><h2>每日成交与退款趋势</h2></div><div v-if="hasTrend" class="legend"><span><i class="bar-key sale-key" />已确认成交</span><span><i class="bar-key refund-key" />已确认退款</span></div></div>
          <div v-if="hasTrend" class="chart-scroll">
            <div class="chart-bars" :style="{minWidth:Math.max(380,daily.length*17)+'px'}">
              <div v-for="(item,index) in daily" :key="item.date" class="day-column"
                :class="{ 'day-column--selected': trendDay?.date === item.date }"
                :title="`${item.date} · 订单 ${item.paid_orders} · 成交 ${currency(item.gmv)} · 退款 ${currency(item.refunds)}`"
                @click="viewedDate = item.date">
                <div class="day-bars">
                  <span class="value-bar sale-bar" :style="{height:bar(item.gmv)+'px'}" />
                  <span class="value-bar refund-bar" :style="{height:bar(item.refunds)+'px'}" />
                </div>
                <small v-if="index===0||index===daily.length-1||index%Math.max(1,Math.floor(daily.length/6))===0">{{item.date.slice(5)}}</small>
                <small v-else>&nbsp;</small>
              </div>
            </div>
          </div>
          <div v-else class="chart-empty"><AppIcon name="chart" :size="23" /><span>所选日期暂无已确认成交或退款</span></div>
          <div v-if="trendDay" class="chart-detail">
            <label>每日明细
              <select :value="trendDay.date" @change="viewedDate = ($event.target as HTMLSelectElement).value">
                <option v-for="item in daily" :key="item.date" :value="item.date">{{ item.date }}</option>
              </select>
            </label>
            <dl>
              <div><dt>成交</dt><dd>{{ currency(trendDay.gmv) }}</dd></div>
              <div><dt>退款</dt><dd>{{ currency(trendDay.refunds) }}</dd></div>
              <div><dt>已支付</dt><dd>{{ trendDay.paid_orders }} 笔</dd></div>
            </dl>
          </div>
        </section>
          <section class="panel catalog-overview">
            <div class="panel-title"><h2>经营概况</h2><AppIcon name="store" :size="20" /></div>
            <dl class="catalog-list">
              <div><dt><AppIcon name="store" :size="17" />活跃店铺</dt><dd>{{ report.catalog.active_stores }}<small> / {{ report.catalog.stores }}</small></dd></div>
              <div><dt><AppIcon name="package" :size="17" />已审核在售</dt><dd>{{ report.catalog.on_sale_approved }}<small> / {{ report.catalog.products }}</small></dd></div>
              <div><dt><AppIcon name="truck" :size="17" />待发货子订单</dt><dd>{{ report.fulfillment.awaiting_fulfillment }}</dd></div>
            </dl>
          </section>
        </div>

        <div class="table-grid">
          <section class="panel">
            <div class="panel-title"><div><h2>店铺成交排行</h2></div><span class="mini-tag">前 8</span></div>
            <div class="table-scroll"><table><thead><tr><th>店铺</th><th>付款子订单</th><th>成交额</th></tr></thead>
              <tbody><tr v-for="(row,i) in report.top_stores" :key="row.id"><td><span :class="rankClass(i)">{{i+1}}</span>{{row.name}}</td><td>{{row.paid_orders}} 笔</td><td class="amount">{{currency(row.gmv)}}</td></tr>
              <tr v-if="!report.top_stores.length"><td colspan="3" class="empty">所选日期尚无已支付店铺订单</td></tr></tbody>
            </table></div>
          </section>
          <section class="panel">
            <div class="panel-title"><div><h2>商品销售排行</h2></div><span class="mini-tag">前 8</span></div>
            <div class="table-scroll"><table><thead><tr><th>商品</th><th>销量（件）</th><th>成交额</th></tr></thead>
              <tbody><tr v-for="(row,i) in report.top_products" :key="row.id"><td><span :class="rankClass(i)">{{i+1}}</span>{{row.name}}</td><td>{{row.units}} 件</td><td class="amount">{{currency(row.gmv)}}</td></tr>
              <tr v-if="!report.top_products.length"><td colspan="3" class="empty">所选日期尚无已支付商品记录</td></tr></tbody>
            </table></div>
          </section>
        </div>

        <div class="financial-note"><span aria-hidden="true">ⓘ</span>{{report.window.note}} 本页面不会展示敏感消费者信息。</div>

        <section class="panel deep-panel">
          <div class="panel-title">
            <div>
              <h2>店铺经营深度分析</h2>
              <p>以下数据可按店铺筛选；上方总览仍为全平台，避免混淆统计范围。</p>
            </div>
            <span class="mini-tag">{{deepReport?.scope.name||selectedStoreChoice?.name||'全平台'}}</span>
          </div>
          <div class="deep-tools">
            <label>分析范围
              <select v-model="selectedStore" aria-label="选择店铺分析范围" :disabled="exportBusy!==null" @change="onStoreChanged">
                <option value="">全平台</option>
                <option v-for="choice in visibleStoreChoices" :key="choice.id" :value="choice.id">{{choice.name}} ({{choice.status==='active'?'营业中':choice.status==='draft'?'草稿':'已停用'}})</option>
              </select>
            </label>
            <label>查找店铺 <input v-model="storeQuery" type="search" placeholder="店铺名称" @keyup.enter="searchStores" /></label>
            <button type="button" :disabled="storeSearchLoading" @click="searchStores">{{storeSearchLoading?'搜索中…':'搜索'}}</button>
            <button type="button" :disabled="deepLoading" class="primary" @click="loadDetails">{{deepLoading?'更新中…':'刷新深度分析'}}</button>
          </div>
          <div class="export-tools">
            <span>导出分析数据：</span>
            <button v-for="kind in reportKinds" :key="kind"
              :disabled="exportBusy!==null||!canExportDetails" type="button" @click="downloadDetail(kind)">
              {{exportBusy===kind?'导出中…':exportLabels[kind]+' CSV'}}
            </button>
          </div>
          <p v-if="deepError" role="alert" class="error">{{deepError}}</p>
          <p v-if="deepReport && !canExportDetails" class="hint">筛选条件已改变，请刷新深度分析以更新诊断和导出范围。</p>
          <p v-if="deepLoading&&!deepReport" class="empty-message">正在加载独立经营指标…</p>
          <template v-if="deepReport">
            <div class="deep-kpis">
              <div><span>创建队列支付转化率</span><strong>{{deepReport.conversion.rate_percent===null?'—':deepReport.conversion.rate_percent+'%'}}</strong><small>{{deepReport.conversion.cohort_paid_as_of_now}} / {{deepReport.conversion.created_cohort}} {{deepReport.conversion.denominator}}</small></div>
              <div><span>窗口可信支付额</span><strong>{{currency(deepReport.cash_flow.verified_gmv)}}</strong><small>{{deepReport.cash_flow.paid_orders}} 笔已付{{deepReport.conversion.denominator}}</small></div>
              <div><span>客单价 / 子单均额</span><strong>{{currency(deepReport.cash_flow.average_paid_order_value)}}</strong><small>本窗口已确认支付金额 ÷ 已付单数</small></div>
              <div><span>窗口净验证资金流</span><strong>{{currency(deepReport.cash_flow.net_verified_flow)}}</strong><small>已成功退款 {{currency(deepReport.cash_flow.verified_refunds)}}，非利润</small></div>
            </div>
            <p class="hint cohort-note">{{deepReport.conversion.note}}</p>
            <OperationsDiagnostics v-if="canExportDetails && deepReport.diagnostics"
              :report="deepReport.diagnostics" :threshold="deepReport.inventory.threshold"
              :platform-scope="deepReport.scope.type === 'platform'" :busy="exportBusy !== null"
              @select-store="selectDiagnosticStore" />
            <div class="insight-pair">
              <section>
                <h3>店铺经营报表</h3>
                <div class="table-scroll"><table>
                  <thead><tr><th>店铺</th><th>队列转化率</th><th>可信付款子单</th><th>成交额</th><th>成功退款</th></tr></thead>
                  <tbody>
                    <tr v-for="row in deepReport.stores.items" :key="row.id">
                      <td>{{row.name}}</td><td>{{row.cohort_conversion_percent===null?'—':row.cohort_conversion_percent+'%'}}</td>
                      <td>{{row.paid_suborders}}</td><td class="amount">{{currency(row.verified_gmv)}}</td>
                      <td>{{currency(row.verified_refunds)}}</td>
                    </tr>
                    <tr v-if="!deepReport.stores.items.length"><td colspan="5" class="empty">暂无店铺经营记录</td></tr>
                  </tbody></table></div>
              </section>
              <section>
                <h3>商品销售表现</h3>
                <div class="table-scroll"><table>
                  <thead><tr><th>商品 / 店铺</th><th>可信销量</th><th>销售额</th><th>当前库存</th></tr></thead>
                  <tbody>
                    <tr v-for="row in deepReport.products.items" :key="row.id">
                      <td>{{row.name}}<small class="muted-line">{{row.store_name}}</small></td>
                      <td>{{row.paid_units}}</td><td class="amount">{{currency(row.verified_gmv)}}</td>
                      <td>{{row.stock}}</td>
                    </tr>
                    <tr v-if="!deepReport.products.items.length"><td colspan="4" class="empty">暂无商品数据</td></tr>
                  </tbody></table></div>
              </section>
            </div>
            <div class="deep-risk">
              <div class="panel-title">
                <div><h3>补货风险与静态覆盖天数</h3>
                  <p>当前在售 {{deepReport.inventory.sellable_count}} 件商品，仅展示库存最低的前 {{deepReport.inventory.limit}} 件</p>
                </div>
              </div>
              <div class="table-scroll"><table>
                <thead><tr><th>店铺 / 商品</th><th>库存</th><th>窗口已付销量</th><th>日均已付销量</th><th>库存覆盖估算</th><th>关注事项</th></tr></thead>
                <tbody>
                  <tr v-for="row in deepReport.inventory.items" :key="row.id">
                    <td>{{row.name}}<small class="muted-line">{{row.store_name}} · {{row.sku}}</small></td>
                    <td>{{row.stock}}</td><td>{{row.paid_units}}</td><td>{{row.avg_daily_paid_units}}</td>
                    <td>{{row.estimated_stock_cover_days===null?'无销量数据':row.estimated_stock_cover_days+' 天'}}</td>
                    <td><span :class="['risk-pill',row.risk]">{{riskLabels[row.risk]||row.risk}}</span></td>
                  </tr>
                  <tr v-if="!deepReport.inventory.items.length"><td colspan="6" class="empty">当前没有可售商品，无从计算库存覆盖估算</td></tr>
                </tbody>
              </table></div>
              <p class="hint">{{deepReport.inventory.note}} 不含未来需求、损耗、采购周期，不能直接作为补货订单依据。</p>
            </div>
            <p class="hint">当前表格为性能考虑仅显示前 {{deepReport.products.limit}} 项；CSV 导出最多 5000 行，超过需按店铺缩小范围。CSV 不保存列宽，在 WPS 中可自动调整日期列宽度。</p>
          </template>
        </section>

        <div class="insight-grid">
          <section class="panel">
            <div class="panel-title"><div><h2>订单状态</h2></div><span class="mini-tag">按创建时间</span></div>
            <div v-for="item in lifecycle" :key="item.key" class="status-row">
              <div class="status-row-top"><span :class="['workflow-status', item.key]">{{item.label}}</span><strong>{{item.value}}</strong></div>
              <div class="status-bar"><i :class="item.key" :style="{ width: sharePercent(item.value, lifecycle) + '%' }" /></div>
            </div>
          </section>
          <section class="panel">
            <div class="panel-title"><div><h2>履约进度</h2></div><span class="mini-tag">按确认支付时间</span></div>
            <div v-for="item in fulfillment" :key="item.key" class="status-row">
              <div class="status-row-top"><span :class="['workflow-status', item.key]">{{item.label}}</span><strong>{{item.value}}</strong></div>
              <div class="status-bar"><i :class="item.key" :style="{ width: sharePercent(item.value, fulfillment) + '%' }" /></div>
            </div>
          </section>
          <section class="panel">
            <div class="panel-title"><div><h2>售后申请</h2></div><span class="mini-tag">按申请时间</span></div>
            <div v-for="item in afterSales" :key="item.key" class="status-row">
              <div class="status-row-top"><span :class="['workflow-status', item.key]">{{item.label}}</span><strong>{{item.value}}</strong></div>
              <div class="status-bar"><i :class="item.key" :style="{ width: sharePercent(item.value, afterSales) + '%' }" /></div>
            </div>
          </section>
          <section class="panel">
            <div class="panel-title"><div><h2>退款处理</h2></div><span class="mini-tag">按建单时间</span></div>
            <div v-for="item in refunds" :key="item.key" class="status-row">
              <div class="status-row-top"><span :class="['workflow-status', item.key]">{{item.label}}</span><strong>{{item.value}}</strong></div>
              <div class="status-bar"><i :class="item.key" :style="{ width: sharePercent(item.value, refunds) + '%' }" /></div>
            </div>
          </section>
        </div>

        <section class="panel inventory-panel">
          <div class="panel-title"><div><h2>低库存商品预警</h2><p>当前公开在售商品的库存快照，不随日期筛选改变。</p></div>
            <span class="warning-pill">{{report.inventory.low_stock_total}} 个商品</span></div>
          <div class="table-scroll"><table><thead><tr><th>店铺</th><th>商品</th><th>SKU</th><th>剩余库存</th></tr></thead>
          <tbody>
            <tr v-for="row in report.inventory.items" :key="row.id"><td>{{row.store_name}}</td><td>{{row.name}}</td><td>{{row.sku}}</td><td><span class="stock-tag">{{row.stock}} 件</span></td></tr>
            <tr v-if="!report.inventory.items.length"><td colspan="4" class="empty">当前没有达到预警阈值的在售商品</td></tr>
          </tbody></table></div>
          <p v-if="report.inventory.low_stock_total>report.inventory.items.length" class="hint">仅展示库存最低的前 {{report.inventory.limit}} 个，共 {{report.inventory.low_stock_total}} 个需要关注。</p>
        </section>

        <footer class="footer-note">
          <span>平台资产：{{report.catalog.active_stores}} / {{report.catalog.stores}} 活跃店铺 · {{report.catalog.on_sale_approved}} / {{report.catalog.products}} 已审核在售商品</span>
          <span>运营分析不是支付平台财务总账；如需资金结算请结合微信官方账单。</span>
        </footer>
      </template>
    </template>
  </main>
</template>

<style scoped>
.analytics-page { min-height: 100vh; background: #f5f5f7; padding: 32px clamp(20px, 4vw, 64px) 56px; color: #1a1a1a; }
.page-header, .panel-title, .filters, .report-meta, .footer-note, .overview-actions { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.page-header { margin-bottom: 16px; }
.header-title-group { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 14px; }
.overview-actions { justify-content: flex-end; flex-wrap: wrap; gap: 10px; }
.pill-action { border-radius: 999px !important; padding-inline: 16px !important; }
.overview-actions .primary-button { color: #ffffff; }
a { color: #dc2430; text-decoration: none; font-weight: 650; }
h1 { font-size: clamp(22px, 2.2vw, 26px); color: #1a1a1a; font-weight: 800; letter-spacing: -0.025em; margin: 0; }
h2 { font-size: 16px; font-weight: 750; color: #1a1a1a; margin: 0; }
.page-header p, .hint, .footer-note, .panel-title p { font-size: 12px; color: #666666; line-height: 1.65; margin: 0; }
.panel-title p { margin-top: 4px; }
.mini-tag { background: #fff2f3; border-radius: 999px; padding: 4px 11px; color: #dc2430; font-size: 12px; font-weight: 700; white-space: nowrap; }

/* Filter toolbar matching approved Platform mockup (fits cleanly on 1 row at 1440px) */
.filters {
  background: #ffffff;
  padding: 10px 14px;
  border: 1px solid #ececf1;
  border-radius: 14px;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
  justify-content: flex-start;
  flex-wrap: wrap;
  gap: 8px 10px;
  margin: 10px 0 8px;
}
.date-range-group { display: inline-flex; align-items: center; gap: 6px; padding: 0 6px; border: 1px solid #e2e3ea; border-radius: 10px; background: #ffffff; height: 34px; }
.date-range-group label { gap: 0; }
.date-range-group input[type=date] { border: 0; padding: 4px 2px; width: 112px; background: transparent; font-size: 12px; }
.date-range-group input[type=date]:focus { box-shadow: none; }
.range-sep { color: #b0b3bf; font-size: 12px; }
.filters label { display: flex; gap: 6px; align-items: center; font-size: 12px; color: #666666; white-space: nowrap; }
.threshold-field { padding-left: 4px; border-left: 1px solid #ececf1; }
.filters input[type=number] { width: 48px; height: 34px; padding: 4px 6px; text-align: center; }
.filter-actions { display: inline-flex; align-items: center; gap: 8px; margin-left: auto; }
.filters button { padding: 7px 13px; white-space: nowrap; }
input { font: inherit; padding: 7px 10px; border: 1px solid #e2e3ea; border-radius: 9px; max-width: 160px; color: #1a1a1a; background: #ffffff; font-size: 12px; }
input:focus { outline: none; border-color: #dc2430; box-shadow: 0 0 0 3px rgba(220, 36, 48, 0.08); }
button { font: inherit; cursor: pointer; border-radius: 10px; padding: 7px 13px; border: 1px solid #e2e3ea; color: #33333b; background: #ffffff; font-size: 12px; font-weight: 650; transition: all 0.15s ease; }
button:hover:not(:disabled) { border-color: #f7c6ca; color: #dc2430; background: #fff2f3; }
button:disabled { opacity: 0.5; cursor: not-allowed; }
.primary { background: linear-gradient(100deg, #eb323f 0%, #d41c2b 100%); border-color: #d41c2b; color: #ffffff; border-radius: 999px; box-shadow: 0 4px 12px rgba(220, 36, 48, 0.2); }
.primary:hover:not(:disabled) { filter: brightness(0.95); color: #ffffff; background: linear-gradient(100deg, #eb323f 0%, #d41c2b 100%); }
.preset-group { display: inline-flex; gap: 3px; padding: 3px; background: #f5f5f7; border-radius: 999px; border: 1px solid #ececf1; }
.preset-group button { border: 0; background: transparent; color: #666666; border-radius: 999px; padding: 5px 11px; }
.preset-group button:hover:not(.active) { color: #1a1a1a; background: rgba(0, 0, 0, 0.04); }
.preset-group button.active { background: linear-gradient(100deg, #eb323f 0%, #d41c2b 100%); color: #ffffff; box-shadow: 0 2px 8px rgba(220, 36, 48, 0.25); }

.report-meta { color: #8c8c8c; font-size: 12px; margin: 6px 2px 10px; flex-wrap: wrap; }
.report-meta strong { color: #1a1a1a; font-variant-numeric: tabular-nums; }

/* KPI cards with crimson top accent on GMV and soft amber tint on Low Stock */
.metric-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.metric {
  background: #ffffff;
  border: 1px solid #ececf1;
  border-radius: 14px;
  padding: 14px 18px;
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-height: 96px;
  min-width: 0;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
}
.metric.accent {
  background: linear-gradient(180deg, #fff5f6 0%, #ffffff 78%);
  border-color: #f7c6ca;
  border-top: 3px solid #dc2430;
}
.metric--warn {
  background: linear-gradient(180deg, #fffaf0 0%, #ffffff 85%);
  border-color: #fde4b2;
}
.metric-heading { display: flex; align-items: center; justify-content: flex-start; gap: 9px; }
.metric-heading svg {
  order: -1;
  width: 30px;
  height: 30px;
  padding: 6px;
  box-sizing: border-box;
  flex: none;
  border-radius: 50%;
  background: #fff2f3;
  color: #dc2430;
}
.metric--warn .metric-heading svg { background: #fef0d5; color: #d97706; }
.metric-heading span { font-size: 12px; font-weight: 600; color: #666666; }
.metric strong { font-size: clamp(20px, 2vw, 26px); font-weight: 800; color: #1a1a1a; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; letter-spacing: -0.025em; line-height: 1.15; }
.metric.accent strong { color: #dc2430; }
.metric strong.negative { color: #dc2430; }
.metric small { font-size: 12px; line-height: 1.45; color: #8c8c8c; }
.metric em { font-size: 13px; font-weight: 650; font-style: normal; color: #666666; }

.financial-note { background: #fff9eb; border: 1px solid #fde8b8; color: #92540d; border-radius: 12px; font-size: 12px; padding: 13px 18px; margin: 18px 0 20px; line-height: 1.7; }
.financial-note span { font-size: 15px; margin-right: 8px; }
.panel { background: #ffffff; border: 1px solid #ececf1; border-radius: 16px; padding: 20px; min-width: 0; box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04); }
.panel-title { margin-bottom: 16px; align-items: center; }

.overview-grid { display: grid; grid-template-columns: minmax(0, 2.35fr) minmax(240px, 1fr); gap: 16px; margin-top: 16px; align-items: stretch; }
.overview-grid .panel-title h2 { margin: 0; font-size: 16px; }
.catalog-overview .panel-title > svg { color: #dc2430; }
.catalog-list { margin: 0; }
.catalog-list > div { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 15px 0; border-top: 1px solid #f2f2f6; }
.catalog-list > div:first-child { border-top: 0; padding-top: 6px; }
.catalog-list dt { display: flex; align-items: center; gap: 8px; color: #4a4a55; font-size: 13px; font-weight: 550; }
.catalog-list dt svg { color: #dc2430; flex: none; }
.catalog-list dd { margin: 0; font-weight: 800; font-size: 20px; color: #1a1a1a; font-variant-numeric: tabular-nums; }
.catalog-list dd small { font-weight: 500; color: #8c8c8c; font-size: 12px; }

/* Crimson & amber trend chart */
.legend { display: flex; align-items: center; gap: 16px; color: #666666; font-size: 12px; flex-wrap: wrap; }
.bar-key { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 6px; vertical-align: -1px; }
.sale-key { background: #dc2430; }
.refund-key { background: #f59e0b; }
.chart-scroll { width: 100%; overflow-x: auto; }
.chart-bars {
  display: flex;
  align-items: end;
  height: 196px;
  padding: 10px 8px 2px;
  border-bottom: 1px solid #ececf1;
  gap: 4px;
  background: repeating-linear-gradient(to top, #f0f0f5 0 1px, transparent 1px 40px) 0 0 / 100% 156px no-repeat;
}
.day-column { flex: 1; min-width: 18px; display: flex; flex-direction: column; align-items: center; justify-content: end; height: 100%; cursor: pointer; border-radius: 6px 6px 0 0; transition: background 0.14s ease; }
.day-column--selected, .day-column:hover { background: #fff2f3; }
.day-bars { height: 146px; display: flex; gap: 3px; align-items: flex-end; }
.value-bar { display: block; width: 8px; border-radius: 4px 4px 0 0; }
.sale-bar { background: linear-gradient(180deg, #eb323f 0%, #c81b27 100%); }
.refund-bar { background: #f59e0b; }
.day-column small { font-size: 10px; color: #8c8c8c; margin-top: 10px; white-space: nowrap; font-variant-numeric: tabular-nums; }
.chart-empty { display: grid; place-content: center; justify-items: center; gap: 10px; min-height: 164px; background: #fafafa; border: 1px dashed #e2e3ea; border-radius: 12px; color: #8c8c8c; font-size: 13px; }
.chart-detail { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; padding-top: 14px; }
.chart-detail :is(label, dl, dl div) { margin: 0; display: flex; align-items: center; gap: 7px; color: #666666; font-size: 12px; }
.chart-detail dl { gap: 16px; flex-wrap: wrap; }
.chart-detail dd { margin: 0; color: #1a1a1a; font-weight: 750; font-variant-numeric: tabular-nums; }
.chart-detail select,
.deep-tools select {
  color: #1a1a1a;
  background: #ffffff;
  border: 1px solid #e2e3ea;
  border-radius: 9px;
  padding: 6px 10px;
  font: inherit;
  font-size: 12px;
  line-height: 20px;
  cursor: pointer;
}

/* Fulfillment & distribution cards with proportional progress bars */
.insight-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px; margin: 18px 0; }
.status-row { padding: 10px 0; border-bottom: 1px solid #f2f2f6; }
.status-row:last-child { border-bottom: 0; padding-bottom: 2px; }
.status-row-top { display: flex; align-items: center; justify-content: space-between; margin-bottom: 7px; }
.status-row-top strong { font-size: 16px; font-weight: 750; font-variant-numeric: tabular-nums; color: #1a1a1a; }
.status-bar { height: 6px; border-radius: 999px; background: #f1f2f6; overflow: hidden; }
.status-bar i { display: block; height: 100%; border-radius: 999px; background: #94a3b8; transition: width 0.25s ease; }
.status-bar i.completed, .status-bar i.succeeded, .status-bar i.paid { background: #16a34a; }
.status-bar i.shipped, .status-bar i.processing, .status-bar i.approved_pending_refund { background: #3b82f6; }
.status-bar i.awaiting_fulfillment, .status-bar i.pending_payment, .status-bar i.requested { background: #f59e0b; }
.status-bar i.rejected, .status-bar i.abnormal, .status-bar i.verification_required, .status-bar i.closed { background: #dc2430; }

/* Top tables with gold/silver/bronze rank medals */
.table-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin: 16px 0 18px; }
.table-scroll { overflow: auto; border-radius: 10px; }
table { width: 100%; border-collapse: collapse; min-width: 340px; text-align: left; font-variant-numeric: tabular-nums; }
th { background: #f8f8fa; color: #666666; font-size: 12px; font-weight: 650; padding: 12px 14px; border-bottom: 1px solid #f0f0f4; }
td { padding: 13px 14px; border-bottom: 1px solid #f2f2f6; font-size: 13px; color: #2b2b33; }
tbody tr:hover { background: #fafafa; }
tbody tr:last-child td { border-bottom: 0; }
.amount { color: #1a1a1a; font-weight: 800; font-variant-numeric: tabular-nums; }
.rank { display: inline-flex; border-radius: 50%; background: #f1f2f6; width: 24px; height: 24px; align-items: center; justify-content: center; color: #666666; font-size: 12px; font-weight: 800; margin-right: 10px; }
.rank--gold { background: #fef3c7; color: #b45309; }
.rank--silver { background: #f1f5f9; color: #475569; }
.rank--bronze { background: #ffedd5; color: #c2410c; }
.empty { text-align: center; padding: 30px; color: #8c8c8c; }

.inventory-panel { margin-bottom: 20px; }
.warning-pill { color: #b45309; background: #fff6e5; border: 1px solid #fde4b2; border-radius: 999px; padding: 5px 12px; font-size: 12px; font-weight: 700; }
.stock-tag { display: inline-block; color: #b45309; background: #fff6e5; padding: 4px 10px; border-radius: 999px; font-weight: 700; font-size: 12px; }
.auth-note, .empty-message { padding: 34px; border: 1px solid #ececf1; background: #ffffff; border-radius: 16px; color: #666666; font-size: 13px; }
.error { color: #b91c1c; background: #fff2f3; border: 1px solid #f7c6ca; border-radius: 12px; padding: 12px 16px; font-size: 13px; }
.footer-note { flex-wrap: wrap; padding-top: 4px; }

@media (max-width: 1100px) {
  .metric-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .insight-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 780px) { .overview-grid { grid-template-columns: 1fr; } }
@media (max-width: 680px) {
  .analytics-page { padding: 18px 12px; }
  .metric-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .insight-grid, .table-grid { grid-template-columns: 1fr; }
  .metric strong { font-size: 22px; }
  .page-header { align-items: start; flex-direction: column; gap: 8px; }
  .filters { gap: 8px; }
}

/* Deep analytics section */
.deep-panel { margin-bottom: 20px; }
.deep-tools, .export-tools { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 14px 0; }
.deep-tools { border-top: 1px solid #f0f0f4; }
.deep-tools label { font-size: 12px; color: #666666; display: flex; gap: 8px; align-items: center; }
.deep-tools select { max-width: 250px; min-width: 160px; height: 34px; }
.deep-tools input { min-width: 145px; }
.export-tools { background: #f8f8fa; border: 1px solid #f0f0f4; border-radius: 12px; padding: 10px 14px; margin-bottom: 14px; }
.export-tools span { color: #666666; font-size: 12px; margin-right: 4px; font-weight: 600; }
.export-tools button { font-size: 12px; padding: 7px 12px; }
.deep-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 16px 0; }
.deep-kpis > div { border: 1px solid #ececf1; border-radius: 14px; padding: 16px; display: flex; flex-direction: column; gap: 8px; background: #fafafa; min-width: 0; }
.deep-kpis span { font-size: 12px; color: #666666; font-weight: 600; }
.deep-kpis strong { font-size: 22px; color: #1a1a1a; font-weight: 800; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.deep-kpis small { color: #8c8c8c; font-size: 11px; line-height: 1.5; }
.cohort-note { padding: 0 4px; }
.insight-pair { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; padding: 12px 0; }
.insight-pair > section, .deep-risk { border: 1px solid #ececf1; border-radius: 14px; padding: 18px; min-width: 0; background: #ffffff; }
.insight-pair h3, .deep-risk h3 { margin: 0 0 14px; font-size: 15px; font-weight: 750; color: #1a1a1a; }
.muted-line { display: block; font-size: 11px; color: #8c8c8c; margin-top: 3px; }
.deep-risk { margin: 16px 0; }
.risk-pill { font-size: 11px; font-weight: 700; white-space: nowrap; padding: 4px 10px; border-radius: 999px; background: #ebf9f1; color: #15803d; }
.risk-pill.out_of_stock { background: #fff2f3; color: #dc2430; }
.risk-pill.low_stock { background: #fff6e5; color: #b45309; }
.risk-pill.no_paid_sales, .risk-pill.not_sellable { background: #f1f2f5; color: #666666; }

@media (max-width: 1100px) { .deep-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); } .insight-pair { grid-template-columns: 1fr; } }
@media (max-width: 650px) { .deep-kpis { grid-template-columns: 1fr; } .deep-tools select { max-width: 100%; } }
</style>
