<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { money } from '../api/catalog'
import { platformApi, platformSession } from '../api/qualification'
import type { BillFilter, BillReviewAction, BillReviewEvent, TradeBill, TradeBillHistory, TradeBillReport, TradeBillRow } from '../api/tradeBills'
import AppIcon from '../components/AppIcon.vue'

const historyLimit = 8
const rowLimit = 15
const yesterday = new Date(Date.now() - 16 * 60 * 60 * 1000).toISOString().slice(0, 10)
const billDate = ref(yesterday)
const file = ref<File | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
const history = ref<TradeBillHistory | null>(null)
const historyPage = ref(1)
const rowPage = ref(1)
const selected = ref<TradeBill | null>(null)
const report = ref<TradeBillReport | null>(null)
const filter = ref<BillFilter>('attention')
const loading = ref(false)
const historyLoading = ref(false)
const importing = ref(false)
const exporting = ref(false)
const error = ref('')
const notice = ref('')
const reviewDialog = ref<HTMLDialogElement | null>(null)
const selectedReview = ref<TradeBillRow | null>(null)
const reviewEvents = ref<BillReviewEvent[]>([])
const reviewNote = ref('')
const reviewError = ref('')
const loadingReview = ref(false)
const savingReview = ref(false)
let reportRequest = 0
let reviewHistoryRequest = 0

const filters = [
  { key: 'attention', label: '待核查' },
  { key: 'missing', label: '账单漏单' },
  { key: 'reviewed', label: '有处理记录' },
  { key: 'all', label: '全部明细' },
  { key: 'discrepancy', label: '存在差异' },
  { key: 'pending', label: '待确认' },
  { key: 'matched', label: '已匹配' },
] as const
const kindLabels = { SUCCESS: '支付', REFUND: '退款', REVOKED: '撤销' }
const outcomeLabels = { matched: '已匹配', pending: '待确认', discrepancy: '存在差异' }
const sourceLabels = { bill: '账单查本地', local: '本地查账单', history: '历史差异' }
const reviewLabels = {
  none: '无需处理', unhandled: '未处理', reviewing: '核查中',
  reopened: '证据有变化，待复核', resolved: '已核对关闭', accepted: '差异已确认',
}
const actionLabels: Record<BillReviewAction, string> = {
  start: '保存核查记录', close: '匹配后关闭', accept: '确认差异并结案', reopen: '重新开启',
}
const statusLabels: Record<string, string> = {
  paid: '已支付', pending_payment: '待支付', cancelled: '已取消', expired: '已超时',
  submitting: '提交中', processing: '处理中', succeeded: '退款成功', closed: '已关闭',
  abnormal: '异常', verification_required: '待核查',
  SUCCESS: '成功', PROCESSING: '处理中', FAIL: '失败', CHANGE: '异常',
}
const historyMax = computed(() => Math.max(1, Math.ceil((history.value?.total ?? 0) / historyLimit)))
const rowMax = computed(() => Math.max(1, Math.ceil((report.value?.total ?? 0) / rowLimit)))

function formatTime(iso: string) {
  return new Date(iso).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })
}

async function loadHistory(page = 1) {
  if (!platformSession.token || historyLoading.value) return
  historyLoading.value = true
  error.value = ''
  try {
    history.value = await platformApi.tradeBills(historyLimit, (page - 1) * historyLimit)
    historyPage.value = page
    const first = history.value.items[0]
    if (!selected.value && first) await choose(first)
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '导入记录加载失败'
  } finally {
    historyLoading.value = false
  }
}

async function loadReport(page = 1) {
  if (!selected.value) return
  const id = selected.value.id
  const request = ++reportRequest
  loading.value = true
  error.value = ''
  try {
    const result = await platformApi.tradeBill(id, filter.value, rowLimit, (page - 1) * rowLimit)
    if (request !== reportRequest) return
    const last = Math.max(1, Math.ceil(result.total / rowLimit))
    if (page > last) return await loadReport(last)
    report.value = result
    rowPage.value = page
  } catch (reason) {
    if (request === reportRequest) {
      report.value = null
      error.value = reason instanceof Error ? reason.message : '账单核对失败'
    }
  } finally {
    if (request === reportRequest) loading.value = false
  }
}

async function choose(bill: TradeBill) {
  selected.value = bill
  report.value = null
  filter.value = 'attention'
  await loadReport()
}

function chooseFile(event: Event) {
  file.value = (event.target as HTMLInputElement).files?.[0] ?? null
}

async function submit() {
  if (!file.value || !billDate.value || importing.value) return
  if (file.value.size > 8 * 1024 * 1024) {
    error.value = '账单文件不能超过 8 MB'
    return
  }
  importing.value = true
  error.value = ''
  notice.value = ''
  try {
    const data = await platformApi.importTradeBill(billDate.value, file.value)
    notice.value = data.duplicate ? '已载入同一份账单的导入记录。' : '账单导入完成。'
    file.value = null
    if (fileInput.value) fileInput.value.value = ''
    await choose(data.bill)
    if (report.value) await loadHistory()
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '账单导入失败'
  } finally {
    importing.value = false
  }
}

async function exportReport() {
  if (!selected.value || exporting.value) return
  exporting.value = true
  error.value = ''
  try {
    await platformApi.exportTradeBill(selected.value.id, selected.value.bill_date)
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '差异导出失败'
  } finally {
    exporting.value = false
  }
}

async function loadReviewHistory(offset = 0) {
  const row = selectedReview.value
  const bill = selected.value
  if (!row || !bill || (offset > 0 && loadingReview.value)) return
  const request = ++reviewHistoryRequest
  loadingReview.value = true
  try {
    const reply = await platformApi.tradeBillReviewHistory(bill.id, row.record_key, offset)
    if (request === reviewHistoryRequest && selectedReview.value === row) reviewEvents.value.push(...reply.items)
  } catch (reason) {
    if (request === reviewHistoryRequest && selectedReview.value === row) {
      reviewError.value = reason instanceof Error ? reason.message : '核查记录加载失败'
    }
  } finally {
    if (request === reviewHistoryRequest) loadingReview.value = false
  }
}

async function openReview(row: TradeBillRow) {
  selectedReview.value = row
  reviewNote.value = ''
  reviewError.value = ''
  reviewEvents.value = []
  await nextTick()
  reviewDialog.value?.showModal()
  await loadReviewHistory()
}

async function saveReview(action: BillReviewAction) {
  const row = selectedReview.value
  const bill = selected.value
  if (!row || !bill || savingReview.value || reviewNote.value.trim().length < 5) return
  savingReview.value = true
  reviewError.value = ''
  try {
    await platformApi.recordTradeBillReview(bill.id, row.record_key, {
      action, note: reviewNote.value.trim(), revision: row.review.revision, evidence_hash: row.review.evidence_hash,
    })
    reviewDialog.value?.close()
    notice.value = '核查记录已保存。'
    await loadReport(rowPage.value)
  } catch (reason) {
    reviewError.value = reason instanceof Error ? reason.message : '核查记录保存失败'
  } finally {
    savingReview.value = false
  }
}

onMounted(() => void loadHistory())
</script>

<template>
  <main class="page-flow bill-page">
    <header class="page-heading">
      <div><h1>交易账单对账</h1><p>双向核对微信交易账单与本地付款、退款。</p></div>
      <div v-if="platformSession.token" class="report-actions">
        <RouterLink class="outline-button" to="/platform-payments">查看支付异常</RouterLink>
        <RouterLink class="outline-button" to="/platform-fund-bills">查看资金账单</RouterLink>
      </div>
    </header>

    <div v-if="!platformSession.token" class="panel state-placeholder">
      请先在 <RouterLink class="text-link" to="/platform-review">平台审核中心</RouterLink> 登录。
    </div>
    <template v-else>
      <p v-if="error" role="alert" class="alert-error">{{ error }}</p>
      <p v-if="notice" role="status" class="success-notice">{{ notice }}</p>
      <section v-if="history" class="panel bill-import">
        <div><h2>导入微信交易账单</h2><p>选择北京时间账单日和微信支付 ALL 类型 CSV。文件上限 8 MB，最多 10,000 行。</p></div>
        <form v-if="history.configured" class="import-form" @submit.prevent="submit">
          <label class="form-field">账单日<input v-model="billDate" type="date" :max="yesterday" :disabled="importing" required /></label>
          <label class="form-field">交易账单文件<input ref="fileInput" type="file" accept=".csv,text/csv" :disabled="importing" @change="chooseFile" required /></label>
          <button type="submit" class="primary-button" :disabled="!file || !billDate || importing || historyLoading">
            {{ importing ? '正在导入…' : '导入并核对' }}
          </button>
        </form>
        <p v-else class="configuration">请在服务端配置 WECHAT_PAY_MCHID 和 WECHAT_APPID 后刷新。</p>
      </section>

      <div v-if="history?.configured" class="bill-layout">
        <section class="panel bill-history" aria-label="账单导入记录">
          <header class="panel-header"><h2>账单文件</h2><span>{{ history.total }} 份</span></header>
          <p v-if="!history.items.length" class="state-placeholder">暂无导入记录。</p>
          <button v-for="bill in history.items" :key="bill.id" class="bill-entry" type="button"
            :aria-pressed="selected?.id === bill.id" :disabled="importing" @click="choose(bill)">
            <strong>{{ bill.bill_date }}</strong><span>{{ bill.line_count }} 行</span>
            <small>导入于 {{ formatTime(bill.created_at) }}</small>
          </button>
          <div v-if="historyMax > 1" class="table-footer">
            <button class="outline-button" type="button" :disabled="historyLoading || importing || historyPage <= 1" @click="loadHistory(historyPage - 1)">上一页</button>
            <span>{{ historyPage }} / {{ historyMax }}</span>
            <button class="outline-button" type="button" :disabled="historyLoading || importing || historyPage >= historyMax" @click="loadHistory(historyPage + 1)">下一页</button>
          </div>
        </section>

        <section class="panel bill-report" aria-label="核对结果" :aria-busy="loading">
          <header class="panel-header report-header">
            <div><h2>{{ selected ? selected.bill_date + ' 核对结果' : '核对结果' }}</h2>
              <p v-if="report">核对时间 {{ formatTime(report.checked_at) }}<span v-if="selected?.ignored_count"> · 已排除 {{ selected.ignored_count }} 行其他应用或支付类型</span></p>
            </div>
            <div v-if="selected" class="report-actions">
              <button type="button" class="outline-button" :disabled="loading || importing" @click="loadReport(rowPage)"><AppIcon name="refresh" :size="14" />重新核对</button>
              <button type="button" class="outline-button" :disabled="!report || loading || exporting || importing" @click="exportReport">{{ exporting ? '正在导出…' : '导出差异 CSV' }}</button>
            </div>
          </header>
          <div v-if="!report" class="state-placeholder">{{ loading ? '正在核对…' : selected ? '暂未取得核对结果' : '请导入或选择一份账单。' }}</div>
          <template v-else>
            <dl class="bill-metrics" aria-label="交易账单汇总">
              <div><dt>账单支付金额</dt><dd>¥{{ report.summary.payment_amount }}</dd></div>
              <div><dt>账单申请退款金额</dt><dd>¥{{ report.summary.refund_requested_amount }}</dd></div>
              <div><dt>已匹配</dt><dd>{{ report.summary.matched }}</dd></div>
              <div><dt>存在差异</dt><dd>{{ report.summary.discrepancy }}</dd></div>
              <div><dt>待确认</dt><dd>{{ report.summary.pending }}</dd></div>
              <div><dt>账单漏单</dt><dd>{{ report.missing }}</dd></div>
            </dl>
            <p v-if="!report.is_current" class="bill-scope">当天已有更新的导入记录。请切换到最新版本登记处置。</p>
            <p v-else-if="report.local_pending" class="bill-scope">{{ report.local_pending }} 笔本地记录缺少微信侧时间或账号信息，待查单确认。</p>
            <div class="result-controls">
              <label class="form-field">核对状态
                <select v-model="filter" :disabled="loading || importing" @change="loadReport()">
                  <option v-for="option in filters" :key="option.key" :value="option.key">{{ option.label }}</option>
                </select>
              </label>
              <span>{{ report.total }} 行</span>
            </div>
            <div class="table-scroller">
              <table class="data-table">
                <thead><tr><th>账单明细</th><th>关联单号</th><th>账单 / 本地金额</th><th>核对结果</th></tr></thead>
                <tbody>
                  <tr v-if="!report.items.length"><td colspan="4" class="table-empty">当前筛选没有记录。</td></tr>
                  <tr v-for="row in report.items" :key="row.record_key">
                    <td><strong>{{ kindLabels[row.kind] }} · {{ row.line ? '第 ' + row.line + ' 行' : sourceLabels[row.source] }}</strong>
                      <small>{{ row.trade_time }}</small>
                      <small v-if="row.source === 'local'">{{ row.wechat_time ? '微信交易时间' : '本地参考时间' }}</small>
                    </td>
                    <td><code>{{ row.trade_number }}</code>
                      <details><summary>查看微信和退款单号</summary>
                        <small>微信订单号 <code>{{ row.transaction_id }}</code></small>
                        <small v-if="row.refund_number">商户退款号 <code>{{ row.refund_number }}</code></small>
                        <small v-if="row.refund_id">微信退款号 <code>{{ row.refund_id }}</code></small>
                      </details>
                    </td>
                    <td><strong>{{ row.cents === null ? '—' : money(row.cents / 100) }}</strong><small>本地 {{ row.local_cents === null ? '—' : money(row.local_cents / 100) }}</small></td>
                    <td><span :class="['workflow-status', { approved: row.outcome === 'matched', pending: row.outcome === 'pending', abnormal: row.outcome === 'discrepancy' }]">{{ row.missing ? '账单漏单' : outcomeLabels[row.outcome] }}</span>
                      <small v-if="row.refund_state || row.local_status">
                        <template v-if="row.refund_state">账单 {{ statusLabels[row.refund_state] || row.refund_state }} · </template>
                        本地 {{ row.local_status ? statusLabels[row.local_status] || row.local_status : '—' }}
                      </small>
                      <small v-for="issue in row.issues" :key="issue">{{ issue }}</small>
                      <button v-if="row.review.status !== 'none'" type="button" class="text-link review-link" :disabled="loading" @click="openReview(row)">
                        {{ reviewLabels[row.review.status] }} · {{ row.review.revision ? '查看处理记录' : '登记核查' }}
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <footer v-if="rowMax > 1" class="table-footer">
              <span>第 {{ rowPage }} / {{ rowMax }} 页</span>
              <div class="report-actions">
                <button class="outline-button" type="button" :disabled="loading || rowPage <= 1" @click="loadReport(rowPage - 1)">上一页</button>
                <button class="outline-button" type="button" :disabled="loading || rowPage >= rowMax" @click="loadReport(rowPage + 1)">下一页</button>
              </div>
            </footer>
            <details class="bill-audit">
              <summary>导入审计信息</summary>
              <p>文件 SHA-256 <code>{{ report.bill.file_sha256 }}</code></p>
              <p>导入账号编号 <code>{{ report.bill.imported_by }}</code></p>
            </details>
          </template>
        </section>
      </div>
      <p v-else-if="historyLoading" class="panel state-placeholder">正在读取对账配置…</p>
    </template>

    <dialog ref="reviewDialog" class="bill-review-dialog" aria-labelledby="bill-review-heading"
      @close="selectedReview = null" @cancel="savingReview && $event.preventDefault()">
      <template v-if="selectedReview">
        <header><div><h2 id="bill-review-heading">差异核查</h2><p>{{ selected?.bill_date }} · {{ reviewLabels[selectedReview.review.status] }}</p></div>
          <button class="outline-button" type="button" :disabled="savingReview" @click="reviewDialog?.close()">关闭窗口</button>
        </header>
        <p v-for="issue in selectedReview.issues" :key="issue" class="review-issue">{{ issue }}</p>
        <div class="review-links">
          <RouterLink v-if="selectedReview.local_order_id" class="text-link"
            :to="{ path: '/platform-payments', query: { order: selectedReview.local_order_id } }">查看本地支付单</RouterLink>
          <RouterLink v-if="selectedReview.local_refund_case_id" class="text-link"
            :to="{ path: '/platform-refunds', query: { case: selectedReview.local_refund_case_id } }">查看本地退款单</RouterLink>
        </div>
        <p v-if="reviewError" role="alert" class="alert-error">{{ reviewError }}</p>
        <section v-if="report?.is_current && selectedReview.review.actions.length">
          <label class="form-field">核查说明
            <textarea v-model="reviewNote" rows="3" maxlength="500" placeholder="填写核查结果或依据（至少 5 字）" :disabled="savingReview" />
          </label>
          <p v-if="selectedReview.review.actions.includes('accept')" class="review-issue">确认差异后结案，原差异仍会保留在报表中。</p>
          <div class="review-links">
            <button v-for="action in selectedReview.review.actions" :key="action" type="button"
              :class="action === 'start' ? 'primary-button' : 'outline-button'"
              :disabled="savingReview || reviewNote.trim().length < 5" @click="saveReview(action)">{{ actionLabels[action] }}</button>
          </div>
        </section>
        <h3>处理记录</h3>
        <p v-if="!reviewEvents.length" class="review-issue">{{ loadingReview ? '正在加载…' : '暂无核查记录。' }}</p>
        <ol class="review-history">
          <li v-for="event in reviewEvents" :key="event.revision">
            <strong>{{ actionLabels[event.action] }} · {{ event.actor_name || '平台审核员' }}</strong>
            <small>{{ formatTime(event.created_at) }} · {{ outcomeLabels[event.outcome] }}</small>
            <p>{{ event.note }}</p>
          </li>
        </ol>
        <button v-if="reviewEvents.length < selectedReview.review.revision" class="outline-button" type="button"
          :disabled="loadingReview" @click="loadReviewHistory(reviewEvents.length)">查看更多处理记录</button>
      </template>
    </dialog>
  </main>
</template>

<style scoped>

.bill-page .bill-metrics { padding:10px; background:#f8f8fa; border-radius:9px; gap:8px; }
.bill-page .bill-metrics > div { padding:10px 11px; background:#fafafa; border-radius:7px; }
.bill-page .bill-metrics dd { color:#dc2430; }
.bill-page .report-header { background:#fafafa; }
.bill-page .bill-entry[aria-pressed=true] { border-color:#f7c6ca; background:#f8f8fa; }

.review-link { appearance:none; background:none; border:0; padding:8px 0 0; text-align:left; cursor:pointer; }
.bill-review-dialog { width:min(590px, calc(100% - 32px)); max-height:calc(100% - 32px); padding:22px;
  border:1px solid var(--border); border-radius:16px; color:var(--ink); overflow:auto; }
.bill-review-dialog::backdrop { background:rgba(19,38,26,.48); }
.bill-review-dialog header { display:flex; justify-content:space-between; align-items:start; gap:10px; }
.bill-review-dialog h2 { margin:0; font-size:21px; }
.bill-review-dialog header p,.review-issue,.review-history small { color:var(--muted); font-size:13px; }
.review-links { display:flex; flex-wrap:wrap; gap:12px; margin:14px 0; }
.review-history { list-style:none; margin:0; padding:0; }
.review-history li { padding:10px 0; border-top:1px solid var(--border); }
.review-history small { display:block; margin-top:5px; }
.review-history p { white-space:pre-wrap; overflow-wrap:anywhere; margin:6px 0; }
.bill-page { min-width:0; }
.bill-page h2 { margin:0; font-size:17px; }
.bill-page p { line-height:1.6; }
.bill-import { padding:18px; }
.bill-import p,.report-header p,.bill-scope { color:var(--muted); font-size:13px; margin:7px 0 0; }
.import-form { display:flex; flex-wrap:wrap; gap:12px; margin-top:14px; align-items:end; }
.import-form input[type=file] { max-width:100%; }
.import-form .primary-button { min-height:40px; }
.configuration { background:#f8eddb; color:#794c20!important; padding:10px 12px; border-radius:9px; }
.bill-layout { display:grid; grid-template-columns:minmax(192px,.65fr) minmax(0,2.35fr); gap:14px; align-items:start; }
.bill-history,.bill-report { min-width:0; }
.bill-history { padding-bottom:10px; }
.bill-history .panel-header,.bill-report .panel-header { padding:15px; border-bottom:1px solid var(--border); }
.bill-history .panel-header span { color:var(--muted); font-size:12px; }
.bill-entry { display:grid; grid-template-columns:1fr auto; gap:7px; width:calc(100% - 20px); margin:8px 10px 0; padding:11px; text-align:left; border:1px solid var(--border); border-radius:10px; background:#fff; color:var(--ink); }
.bill-entry[aria-pressed=true] { background:#f8f8fa; border-color:#d8dae3; }
.bill-entry span,.bill-entry small { color:var(--muted); font-size:12px; }.bill-entry small { grid-column:1/-1; }
.report-header,.report-actions { display:flex; align-items:center; flex-wrap:wrap; gap:8px; }
.bill-metrics { display:grid; grid-template-columns:repeat(auto-fit,minmax(105px,1fr)); padding:13px 15px; gap:7px; margin:0; }
.bill-metrics>div { padding:10px 8px; border-radius:9px; background:#f8f8fa; min-width:0; }
.bill-metrics dt { color:#666666; font-size:11px; }.bill-metrics dd { font-weight:800; font-size:16px; margin:6px 0 0; overflow-wrap:anywhere; }
.bill-scope { margin:0 15px 12px; }
.result-controls { display:flex; justify-content:space-between; align-items:end; margin:0 15px 12px; color:var(--muted); font-size:12px; }
.result-controls label { max-width:160px; width:100%; }
.bill-report table { min-width:545px; }
.bill-report td { vertical-align:top; }
.bill-report td small { display:block; margin-top:5px; color:#666666; font-size:11px; }
.bill-report code { overflow-wrap:anywhere; font-size:11px; }
.bill-report details { margin-top:6px; color:#dc2430; font-size:11px; }
.bill-report summary { cursor:pointer; }
.bill-report .bill-audit { margin:0; padding:11px 15px; border-top:1px solid var(--border); }
.bill-audit p { margin:5px 0; }
@media(max-width:940px) { .bill-layout { grid-template-columns:minmax(0,1fr); } }
@media(max-width:640px) { .bill-metrics { grid-template-columns:repeat(2,minmax(0,1fr)); } }
</style>
