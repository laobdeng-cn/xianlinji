<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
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
function bar(value: string) { return Math.max(Number(value) > 0 ? 3 : 0, Math.round(Number(value) / maxMoney.value * 146)) }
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
      <div>
        <div class="platform-nav">
          <RouterLink to="/platform-review">平台审核中心</RouterLink>
          <RouterLink to="/platform-refunds">退款工作台</RouterLink>
          <RouterLink to="/platform-payments">支付异常核查</RouterLink>
        </div>
        <div class="eyebrow">PLATFORM INTELLIGENCE · PHASE 7</div>
        <h1>平台运营与数据分析</h1>
        <p>真实经营数据 · 北京时间统计 · 验证支付与退款分离核算</p>
      </div>
      <span class="read-only">只读运营报表</span>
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
        <label>开始日期 <input v-model="start" type="date" @change="selectedPreset=0" /></label>
        <label>结束日期 <input v-model="end" type="date" @change="selectedPreset=0" /></label>
        <label>库存预警 ≤ <input v-model.number="threshold" type="number" min="0" max="100" step="1" /></label>
        <button type="button" class="primary" :disabled="loading" @click="refresh">{{loading?'刷新中…':'更新数据'}}</button>
        <button type="button" :disabled="downloading || !canExportOverview" @click="exportCsv">{{downloading?'导出中…':'导出每日 CSV'}}</button>
      </section>

      <p v-if="error" class="error" role="alert">{{error}}</p>
      <p v-if="report && !loading && !canExportOverview" class="hint">更新数据后可导出当前筛选范围的全平台每日 CSV。</p>
      <div v-if="loading && !report" class="empty-message">正在统计订单、库存和售后数据…</div>
      <template v-if="report">
        <div class="report-meta">
          <span><strong>{{report.window.start}}</strong> — <strong>{{report.window.end}}</strong> · Asia/Shanghai</span>
          <span>数据读取时间 {{new Date(report.window.generated_at).toLocaleString('zh-CN',{hour12:false})}}</span>
        </div>
        <section class="metric-grid" aria-label="运营核心指标">
          <article class="metric accent">
            <span>可信成交额 GMV</span><strong>{{currency(report.summary.verified_gmv)}}</strong>
            <small>只统计已验证支付且 paid_at 落在所选时间段的订单</small>
          </article>
          <article class="metric">
            <span>可信支付订单</span><strong>{{report.summary.paid_orders}}</strong>
            <small>统计窗口内支付确认的父订单，不重复计算多商家子单</small>
          </article>
          <article class="metric">
            <span>已验证退款额</span><strong>{{currency(report.summary.verified_refunds)}}</strong>
            <small>{{report.summary.refund_success_count}} 笔微信确认 SUCCESS</small>
          </article>
          <article class="metric">
            <span>净验证资金流（非利润）</span>
            <strong :class="{negative:Number(report.summary.net_verified_flow)<0}">{{currency(report.summary.net_verified_flow)}}</strong>
            <small>本窗口 GMV 减本窗口成功退款，可能跨原订单周期</small>
          </article>
          <article class="metric">
            <span>新建订单</span><strong>{{report.summary.created_orders}}</strong>
            <small>按下单时间，不代表已经收款</small>
          </article>
          <article class="metric">
            <span>低库存预警</span><strong :class="{negative:report.inventory.low_stock_total>0}">{{report.inventory.low_stock_total}}</strong>
            <small>当前公开在售商品中库存 ≤ {{report.inventory.threshold}}</small>
          </article>
        </section>

        <div class="financial-note"><span aria-hidden="true">ⓘ</span>{{report.window.note}} 本页面不会展示敏感消费者信息。</div>

        <section class="panel deep-panel">
          <div class="panel-title">
            <div><span class="eyebrow">PHASE 7.1 · ACTIONABLE INTELLIGENCE</span>
              <h2>店铺经营深度分析</h2>
              <p>以下数据可按店铺筛选；上方总览仍为全平台，避免混淆统计范围。</p>
            </div>
            <span class="mini-tag">{{deepReport?.scope.name||selectedStoreChoice?.name||'全平台'}}</span>
          </div>
          <div class="deep-tools">
            <label>分析范围
              <select v-model="selectedStore" aria-label="选择店铺分析范围" :disabled="exportBusy!==null" @change="onStoreChanged">
                <option value="">全平台</option>
                <option v-for="choice in visibleStoreChoices" :key="choice.id" :value="choice.id">{{choice.name}} ({{choice.status}})</option>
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

        <section class="panel chart-panel">
          <div class="panel-title"><div><span class="eyebrow">TRANSACTION TREND</span><h2>每日成交与退款趋势</h2></div><div class="legend"><span><i class="bar-key sale-key" />可信成交额</span><span><i class="bar-key refund-key" />已验证退款</span></div></div>
          <div class="chart-scroll">
            <div class="chart-bars" :style="{minWidth:Math.max(620,daily.length*24)+'px'}">
              <div v-for="(item,index) in daily" :key="item.date" class="day-column"
                :title="`${item.date} · 订单 ${item.paid_orders} · 成交 ${currency(item.gmv)} · 退款 ${currency(item.refunds)}`">
                <div class="day-bars">
                  <span class="value-bar sale-bar" :style="{height:bar(item.gmv)+'px'}" />
                  <span class="value-bar refund-bar" :style="{height:bar(item.refunds)+'px'}" />
                </div>
                <small v-if="index===0||index===daily.length-1||index%Math.max(1,Math.floor(daily.length/6))===0">{{item.date.slice(5)}}</small>
                <small v-else>&nbsp;</small>
              </div>
            </div>
          </div>
          <p class="hint">图表按自然日归档，悬停柱形可查看金额。数据为真实数据库聚合，未支付订单不计入成交。</p>
        </section>

        <div class="insight-grid">
          <section class="panel">
            <div class="panel-title"><div><span class="eyebrow">ORDERS</span><h2>订单状态</h2></div><span class="mini-tag">按创建时间</span></div>
            <div v-for="item in lifecycle" :key="item.key" class="status-row"><span>{{item.label}}</span><strong>{{item.value}}</strong></div>
          </section>
          <section class="panel">
            <div class="panel-title"><div><span class="eyebrow">FULFILLMENT</span><h2>履约进度</h2></div><span class="mini-tag">按确认支付时间</span></div>
            <div v-for="item in fulfillment" :key="item.key" class="status-row"><span>{{item.label}}</span><strong>{{item.value}}</strong></div>
          </section>
          <section class="panel">
            <div class="panel-title"><div><span class="eyebrow">AFTER SALES</span><h2>售后申请</h2></div><span class="mini-tag">按申请时间</span></div>
            <div v-for="item in afterSales" :key="item.key" class="status-row"><span>{{item.label}}</span><strong>{{item.value}}</strong></div>
          </section>
          <section class="panel">
            <div class="panel-title"><div><span class="eyebrow">REFUND CASES</span><h2>退款处理</h2></div><span class="mini-tag">按建单时间</span></div>
            <div v-for="item in refunds" :key="item.key" class="status-row"><span>{{item.label}}</span><strong>{{item.value}}</strong></div>
          </section>
        </div>

        <div class="table-grid">
          <section class="panel">
            <div class="panel-title"><div><span class="eyebrow">STORE PERFORMANCE</span><h2>店铺成交排行</h2></div><span class="mini-tag">前 8</span></div>
            <div class="table-scroll"><table><thead><tr><th>店铺</th><th>付款子订单</th><th>成交额</th></tr></thead>
              <tbody><tr v-for="(row,i) in report.top_stores" :key="row.id"><td><span class="rank">{{i+1}}</span>{{row.name}}</td><td>{{row.paid_orders}}</td><td class="amount">{{currency(row.gmv)}}</td></tr>
              <tr v-if="!report.top_stores.length"><td colspan="3" class="empty">所选日期尚无已支付店铺订单</td></tr></tbody>
            </table></div>
          </section>
          <section class="panel">
            <div class="panel-title"><div><span class="eyebrow">PRODUCT PERFORMANCE</span><h2>商品销售排行</h2></div><span class="mini-tag">前 8</span></div>
            <div class="table-scroll"><table><thead><tr><th>商品</th><th>销量（件）</th><th>成交额</th></tr></thead>
              <tbody><tr v-for="(row,i) in report.top_products" :key="row.id"><td><span class="rank">{{i+1}}</span>{{row.name}}</td><td>{{row.units}}</td><td class="amount">{{currency(row.gmv)}}</td></tr>
              <tr v-if="!report.top_products.length"><td colspan="3" class="empty">所选日期尚无已支付商品记录</td></tr></tbody>
            </table></div>
          </section>
        </div>

        <section class="panel inventory-panel">
          <div class="panel-title"><div><span class="eyebrow">INVENTORY RISK</span><h2>低库存商品预警</h2><p>当前公开在售商品的库存快照，不随日期筛选改变。</p></div>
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
.analytics-page{min-height:100vh;background:#f5f8f4;padding:42px clamp(20px,5vw,82px) 64px;color:#214b34}
.page-header,.panel-title,.filters,.report-meta,.footer-note{display:flex;justify-content:space-between;align-items:center;gap:16px}
.platform-nav{display:flex;gap:20px;margin-bottom:28px;font-size:13px;flex-wrap:wrap}
a{color:#198251;text-decoration:none;font-weight:650}
.eyebrow{letter-spacing:.2em;font-size:11px;font-weight:800;color:#58a66b}
h1{font-size:32px;letter-spacing:-.04em;margin:13px 0 8px}h2{font-size:19px;margin:5px 0 0}
.page-header p,.hint,.footer-note,.panel-title p{font-size:12px;color:#809b89;line-height:1.7}
.read-only,.mini-tag{background:#e9f3e9;border-radius:20px;padding:8px 13px;color:#468457;font-size:12px;white-space:nowrap}
.filters{background:#fff;padding:17px 18px;border:1px solid #e2ede4;border-radius:15px;justify-content:flex-start;flex-wrap:wrap;margin:27px 0 13px}
.filters label{display:flex;gap:7px;align-items:center;font-size:12px;color:#65796a}
input{font:inherit;padding:9px 10px;border:1px solid #d7e6db;border-radius:9px;max-width:155px;color:#225038;background:#fafdfa}
input[type=number]{max-width:66px}
button{font:inherit;cursor:pointer;border-radius:10px;padding:10px 15px;border:1px solid #d9e7dd;color:#346c4b;background:white;font-size:12px;font-weight:700}
button:disabled{opacity:.55;cursor:not-allowed}
.primary,.preset-group button.active{background:#117a47;border-color:#117a47;color:white}
.preset-group{display:flex;gap:5px}
.report-meta{color:#73907c;font-size:12px;margin:15px 2px 19px;flex-wrap:wrap}
.metric-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:15px}
.metric{background:white;border:1px solid #e2ebe3;border-radius:16px;padding:22px;display:flex;flex-direction:column;gap:11px;min-height:135px}
.metric.accent{background:linear-gradient(140deg,#0e673c,#1c9355);color:#fff;border:0}
.metric span{font-size:12px;color:#788d7a}.metric.accent span,.metric.accent small{color:#cce6d3}
.metric strong{font-size:30px;font-variant-numeric:tabular-nums;letter-spacing:-.04em}
.metric small{font-size:11px;line-height:1.6;color:#93a599}.metric strong.negative{color:#c16b2e}
.financial-note{background:#fff3e2;color:#906c30;border-radius:12px;font-size:12px;padding:16px 20px;margin:18px 0 22px;line-height:1.75}
.financial-note span{font-size:16px;margin-right:10px}
.panel{background:white;border:1px solid #e1ebe3;border-radius:17px;padding:24px;min-width:0}
.panel-title{margin-bottom:18px;align-items:flex-start}
.legend{display:flex;align-items:center;gap:18px;color:#799182;font-size:12px;flex-wrap:wrap}
.bar-key{display:inline-block;width:9px;height:9px;border-radius:3px;margin-right:7px}
.sale-key{background:#218b54}.refund-key{background:#edb564}
.chart-scroll{width:100%;overflow-x:auto}
.chart-bars{display:flex;align-items:end;height:192px;padding:10px 2px 2px;border-bottom:1px solid #e5ece5;gap:3px}
.day-column{flex:1;min-width:18px;display:flex;flex-direction:column;align-items:center;justify-content:end;height:100%;cursor:help}
.day-bars{height:146px;display:flex;gap:2px;align-items:flex-end}
.value-bar{display:block;width:7px;border-radius:3px 3px 0 0}
.sale-bar{background:#218b54}.refund-bar{background:#e2b663}
.day-column small{font-size:10px;color:#92a395;margin-top:10px;white-space:nowrap}
.chart-panel .hint{margin:15px 0 0}
.insight-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:15px;margin:18px 0}
.status-row{display:flex;align-items:center;justify-content:space-between;padding:12px 0;border-bottom:1px solid #edf2ed;font-size:13px;color:#67816f}
.status-row strong{font-size:18px;font-variant-numeric:tabular-nums;color:#214d35}
.table-grid{display:grid;grid-template-columns:1fr 1fr;gap:15px;margin-bottom:18px}
.table-scroll{overflow:auto}
table{width:100%;border-collapse:collapse;min-width:390px;text-align:left}
th{background:#f6f9f5;color:#899c8b;font-size:11px;font-weight:600;padding:12px}
td{padding:14px 12px;border-bottom:1px solid #eff3ef;font-size:12px;color:#486b55}
.amount{color:#178048;font-weight:800;font-variant-numeric:tabular-nums}
.rank{display:inline-flex;border-radius:8px;background:#edf5eb;width:24px;height:24px;align-items:center;justify-content:center;color:#358153;margin-right:8px}
.empty{text-align:center;padding:30px;color:#a0afa2}
.inventory-panel{margin-bottom:22px}.warning-pill{color:#a57227;background:#fff3df;border-radius:14px;padding:9px 13px;font-size:12px;font-weight:700}
.stock-tag{display:inline-block;color:#a16c2b;background:#fff1dd;padding:7px 11px;border-radius:8px}
.auth-note,.empty-message{padding:35px;border:1px solid #dce8de;background:white;border-radius:14px;color:#799081}
.error{color:#a73526;background:#fff2ee;border-radius:12px;padding:13px;font-size:13px}
.footer-note{flex-wrap:wrap}
@media(max-width:1100px){.metric-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.insight-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:680px){.analytics-page{padding:22px 12px}.metric-grid,.insight-grid,.table-grid{grid-template-columns:1fr}.metric strong{font-size:25px}.page-header{align-items:start}.read-only{display:none}.filters{gap:10px}.platform-nav{gap:10px}}

.deep-panel{margin-bottom:22px}
.deep-tools,.export-tools{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:14px 0}
.deep-tools{border-top:1px solid #e8efe9}
.deep-tools label{font-size:12px;color:#627e6d;display:flex;gap:9px;align-items:center}
.deep-tools select{max-width:250px;min-width:160px;padding:10px;border-radius:10px;border:1px solid #cbdccc;background:#fff;color:#235538;font-size:12px}
.deep-tools input{min-width:145px}
.export-tools{background:#f5f9f5;border-radius:11px;padding:10px 14px;margin-bottom:14px}
.export-tools span{color:#61836a;font-size:12px;margin-right:5px}
.export-tools button{font-size:11px;padding:9px 12px}
.deep-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:15px 0}
.deep-kpis>div{border:1px solid #e2ece5;border-radius:12px;padding:16px;display:flex;flex-direction:column;gap:10px;background:#fbfdfb;min-width:0}
.deep-kpis span{font-size:12px;color:#6b896f}
.deep-kpis strong{font-size:23px;color:#17693e;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.deep-kpis small{color:#8da190;font-size:11px;line-height:1.55}
.cohort-note{padding:0 5px}
.insight-pair{display:grid;grid-template-columns:1fr 1fr;gap:18px;padding:10px 0}
.insight-pair>section,.deep-risk{border:1px solid #e5ece6;border-radius:14px;padding:17px;min-width:0}
.insight-pair h3,.deep-risk h3{margin:4px 0 15px;font-size:16px;color:#214d35}
.muted-line{display:block;font-size:10px;color:#95a599;margin-top:5px}
.deep-risk{margin:16px 0}
.risk-pill{font-size:11px;white-space:nowrap;padding:5px 9px;border-radius:8px;background:#e6f4e8;color:#187748}
.risk-pill.out_of_stock,.risk-pill.low_stock{background:#fff0da;color:#a16f2a}
.risk-pill.no_paid_sales{background:#eff0f0;color:#697d76}
@media(max-width:1100px){.deep-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}.insight-pair{grid-template-columns:1fr}}
@media(max-width:650px){.deep-kpis{grid-template-columns:1fr}.deep-tools select{max-width:100%}}

</style>
