<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { platformApi, platformSession } from '../api/qualification'
import type { FundBill, FundBillHistory, FundFilter, FundReport, FundReviewEvent, FundRow } from '../api/fundBills'
import type { BillReviewAction } from '../api/tradeBills'
import { money } from '../api/catalog'
import AppIcon from '../components/AppIcon.vue'

const yesterday = new Date(Date.now() - 16 * 60 * 60 * 1000).toISOString().slice(0, 10)
const billDate = ref(yesterday)
const merchant = ref('')
const file = ref<File | null>(null)
const input = ref<HTMLInputElement | null>(null)
const history = ref<FundBillHistory | null>(null)
const selected = ref<FundBill | null>(null)
const report = ref<FundReport | null>(null)
const historyPage = ref(1)
const page = ref(1)
const filter = ref<FundFilter>('attention')
const historyLimit = 8
const pageLimit = 15
const busy = ref(false)
const exporting = ref(false)
const error = ref('')
const message = ref('')
const dialog = ref<HTMLDialogElement | null>(null)
const row = ref<FundRow | null>(null)
const note = ref('')
const events = ref<FundReviewEvent[]>([])
const reviewError = ref('')
const reviewBusy = ref(false)
const auditLoading = ref(false)
let auditRequest = 0

const filters: { value: FundFilter; name: string }[] = [
  { value: 'attention', name: '待核查' }, { value: 'all', name: '全部' }, { value: 'missing', name: '缺失流水' },
  { value: 'discrepancy', name: '存在差异' }, { value: 'pending', name: '待确认' }, { value: 'matched', name: '已匹配' },
  { value: 'other', name: '其他流水' }, { value: 'reviewed', name: '有处理记录' },
]
const labels = { payment: '收款', refund: '退款', balance: '余额衔接', other: '其他流水' }
const outcomes = { matched: '已匹配', discrepancy: '存在差异', pending: '待确认', other: '仅核对余额' }
const reviewStatus = { none: '无需处置', unhandled: '未处理', reviewing: '核查中', reopened: '证据有变化，待复核',
  resolved: '已核对关闭', accepted: '差异已确认' }
const actions = { start: '保存核查记录', close: '匹配后关闭', accept: '确认差异并结案', reopen: '重新开启' }
const metrics = computed(() => report.value ? [
  { label: '期初余额', value: amount(report.value.totals.opening_cents) },
  { label: '当日收入', value: amount(report.value.totals.income_cents) },
  { label: '当日支出', value: amount(report.value.totals.expense_cents) },
  { label: '期末余额', value: amount(report.value.totals.closing_cents) },
  { label: '手续费扣除', value: amount(report.value.totals.fee_debits_cents) },
  { label: '手续费退还', value: amount(report.value.totals.fee_credits_cents) },
] : [])
const historyMax = computed(() => Math.max(1, Math.ceil((history.value?.total ?? 0) / historyLimit)))
const pageMax = computed(() => Math.max(1, Math.ceil((report.value?.total ?? 0) / pageLimit)))

function amount(cents: number | null) {
  return cents === null ? '—' : money(cents / 100)
}
function time(iso: string) {
  return new Date(iso).toLocaleString('zh-CN', { hour12: false, timeZone: 'Asia/Shanghai' })
}
function errorMessage(reason: unknown) {
  return reason instanceof Error ? reason.message : '操作失败，请稍后再试'
}
async function run(task: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try { await task() } catch (reason) { error.value = errorMessage(reason) }
  finally { busy.value = false }
}
async function loadReport(next = 1) {
  if (!selected.value) return
  const bill = selected.value
  let reply = await platformApi.fundBill(bill.id, filter.value, pageLimit, (next - 1) * pageLimit)
  const last = Math.max(1, Math.ceil(reply.total / pageLimit))
  if (next > last) {
    next = last
    reply = await platformApi.fundBill(bill.id, filter.value, pageLimit, (next - 1) * pageLimit)
  }
  report.value = reply
  page.value = next
}
async function chooseBill(bill: FundBill) {
  selected.value = bill
  report.value = null
  filter.value = 'attention'
  await loadReport()
}
async function loadHistory(next = 1) {
  history.value = await platformApi.fundBills(historyLimit, (next - 1) * historyLimit)
  historyPage.value = next
  const first = history.value.items[0]
  if (!selected.value && first) {
    await chooseBill(first)
  }
}
function chooseFile(event: Event) {
  file.value = (event.target as HTMLInputElement).files?.[0] ?? null
}
async function submit() {
  const statement = file.value
  if (!statement || !merchant.value.trim() || !billDate.value) return
  await run(async () => {
    message.value = ''
    const result = await platformApi.importFundBill(billDate.value, merchant.value.trim(), statement)
    message.value = result.duplicate ? '已载入同一份资金账单。' : '资金账单已导入。'
    file.value = null
    if (input.value) input.value.value = ''
    await chooseBill(result.bill)
    await loadHistory()
  })
}
async function download() {
  if (!selected.value || exporting.value) return
  exporting.value = true
  error.value = ''
  try { await platformApi.exportFundBill(selected.value.id, selected.value.bill_date) }
  catch (reason) { error.value = errorMessage(reason) }
  finally { exporting.value = false }
}
async function loadAudit(offset = 0) {
  const selectedRow = row.value
  const bill = selected.value
  if (!selectedRow || !bill || (offset > 0 && auditLoading.value)) return
  const request = ++auditRequest
  auditLoading.value = true
  try {
    const reply = await platformApi.fundReviewHistory(bill.id, selectedRow.record_key, offset)
    if (request === auditRequest && row.value === selectedRow) events.value.push(...reply.items)
  } catch (reason) {
    if (request === auditRequest && row.value === selectedRow) reviewError.value = errorMessage(reason)
  } finally {
    if (request === auditRequest) auditLoading.value = false
  }
}
async function open(item: FundRow) {
  row.value = item
  note.value = ''
  events.value = []
  reviewError.value = ''
  await nextTick()
  dialog.value?.showModal()
  if (item.review.revision) await loadAudit()
}
async function save(action: BillReviewAction) {
  const item = row.value
  const bill = selected.value
  if (!item || !bill || reviewBusy.value || note.value.trim().length < 5) return
  reviewBusy.value = true
  reviewError.value = ''
  try {
    await platformApi.recordFundReview(bill.id, item.record_key, {
      action, note: note.value.trim(), revision: item.review.revision, evidence_hash: item.review.evidence_hash,
    })
    dialog.value?.close()
    message.value = '核查记录已保存。'
    await run(() => loadReport(page.value))
  } catch (reason) { reviewError.value = errorMessage(reason) }
  finally { reviewBusy.value = false }
}
onMounted(() => {
  if (platformSession.token) void run(() => loadHistory())
})
</script>

<template>
  <main class="page-flow fund-page">
    <header class="page-heading">
      <div><h1>资金账单对账</h1><p>核对微信支付基本账户的收支、手续费和结余。</p></div>
      <RouterLink class="outline-button" to="/platform-trade-bills">查看交易账单</RouterLink>
    </header>
    <div v-if="!platformSession.token" class="panel state-placeholder">
      请先在 <RouterLink class="text-link" to="/platform-review">平台审核中心</RouterLink> 登录。
    </div>
    <template v-else>
      <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
      <p v-if="message" class="success-notice" role="status">{{ message }}</p>
      <section class="panel fund-import">
        <h2>导入基本账户资金明细</h2>
        <p>请在微信商户平台选择基本账户，导出单日资金明细 CSV。当前商户号 {{ history?.merchant_no || '待配置' }}。</p>
        <form v-if="history?.configured" class="import-form" @submit.prevent="submit">
          <label class="form-field">记账日<input v-model="billDate" type="date" :max="yesterday" :disabled="busy" required /></label>
          <label class="form-field">来源商户号<input v-model="merchant" type="text" inputmode="numeric" maxlength="10" :disabled="busy" required /></label>
          <label class="form-field">资金明细文件<input ref="input" type="file" accept=".csv,text/csv" :disabled="busy" required @change="chooseFile" /></label>
          <button type="submit" class="primary-button" :disabled="busy || !file || !merchant.trim()">导入并核对</button>
        </form>
        <p v-else-if="history">请在服务端配置商户号和小程序 AppID。</p>
        <p v-else-if="busy">正在读取账户配置…</p>
        <button v-else type="button" class="outline-button" @click="run(() => loadHistory())">重新加载</button>
      </section>

      <div v-if="history?.configured" class="fund-layout">
        <section class="panel imports" aria-label="资金账单导入记录">
          <header class="panel-header"><h2>导入记录</h2><span>{{ history.total }} 份</span></header>
          <p v-if="!history.items.length" class="state-placeholder">暂无资金账单。</p>
          <button v-for="bill in history.items" :key="bill.id" type="button" class="bill-entry"
            :aria-pressed="bill.id === selected?.id" :disabled="busy" @click="run(() => chooseBill(bill))">
            <strong>{{ bill.bill_date }}</strong><span>{{ bill.totals.count }} 笔</span><small>{{ time(bill.created_at) }} 导入</small>
          </button>
          <div v-if="historyMax > 1" class="pager">
            <button type="button" class="outline-button" :disabled="busy || historyPage <= 1" @click="run(() => loadHistory(historyPage - 1))">上一页</button>
            <span>{{ historyPage }} / {{ historyMax }}</span>
            <button type="button" class="outline-button" :disabled="busy || historyPage >= historyMax" @click="run(() => loadHistory(historyPage + 1))">下一页</button>
          </div>
        </section>

        <section class="panel report" aria-label="基本账户核对结果" :aria-busy="busy">
          <header class="panel-header report-head">
            <div><h2>{{ selected ? selected.bill_date + ' 核对结果' : '核对结果' }}</h2>
              <p v-if="report">基本账户 · {{ report.totals.count }} 笔流水</p>
            </div>
            <div v-if="selected" class="toolbar">
              <button type="button" class="outline-button" :disabled="busy" @click="run(() => loadReport(page))"><AppIcon name="refresh" :size="14" />重新核对</button>
              <button type="button" class="outline-button" :disabled="busy || exporting || !report" @click="download">导出差异 CSV</button>
            </div>
          </header>
          <div v-if="!report" class="state-placeholder">{{ busy ? '正在核对…' : '请导入或选择资金账单。' }}</div>
          <template v-else>
            <dl class="totals" aria-label="资金账户汇总">
              <div v-for="item in metrics" :key="item.label"><dt>{{ item.label }}</dt><dd>{{ item.value }}</dd></div>
            </dl>
            <div class="report-summary">
              <span>已匹配 {{ report.totals.matched }}</span><span>存在差异 {{ report.totals.discrepancy }}</span>
              <span>待确认 {{ report.totals.pending }}</span><span>缺失流水 {{ report.totals.missing }}</span>
            </div>
            <p class="scope">
              核对范围 {{ report.totals.from_date }} 至 {{ report.bill.bill_date }}，已导入 {{ report.totals.trade_days.length }} 天交易账单。
              <template v-if="report.totals.continuity === 'verified'">与上一日结余衔接一致。</template>
              <template v-else-if="report.totals.continuity === 'discrepancy'">上一日结余与本账单期初不一致。</template>
              <template v-else>导入上一日资金账单后可核对跨日结余。</template>
            </p>
            <p v-if="!report.is_current" class="scope">已有同日新版资金账单。请切换到最新版本登记处置。</p>
            <div class="controls">
              <label class="form-field">核对状态
                <select v-model="filter" :disabled="busy" @change="run(() => loadReport())">
                  <option v-for="item in filters" :key="item.value" :value="item.value">{{ item.name }}</option>
                </select>
              </label>
              <span>{{ report.total }} 条</span>
            </div>
            <div class="table-scroller">
              <table class="data-table">
                <thead><tr><th>业务</th><th>应结 / 已记账</th><th>应计 / 实记手续费</th><th>核对结果</th><th>操作</th></tr></thead>
                <tbody>
                  <tr v-if="!report.items.length"><td colspan="5" class="table-empty">当前筛选没有记录。</td></tr>
                  <tr v-for="item in report.items" :key="item.record_key">
                    <td><strong>{{ labels[item.kind] }}</strong><small v-if="item.business_id"><code>{{ item.business_id }}</code></small></td>
                    <td><strong>{{ amount(item.expected_principal) }}</strong><small>实记 {{ amount(item.posted_principal) }}</small></td>
                    <td><strong>{{ amount(item.expected_fee) }}</strong><small>{{ item.fee_treatment ? '手续费未单列' : '实记 ' + amount(item.posted_fee) }}</small></td>
                    <td>
                      <span :class="['workflow-status', item.outcome === 'matched' ? 'approved' : item.outcome === 'discrepancy' ? 'abnormal' : 'pending']">
                        {{ item.missing ? '缺失流水' : outcomes[item.outcome] }}
                      </span>
                      <small v-if="item.issues.length">{{ item.issues[0] }}</small>
                      <small v-if="item.review.revision">{{ reviewStatus[item.review.status] }}</small>
                    </td>
                    <td><button type="button" class="text-link detail-link" :disabled="busy" @click="open(item)">
                      {{ item.review.status === 'unhandled' ? '登记核查' : '查看详情' }}
                    </button></td>
                  </tr>
                </tbody>
              </table>
            </div>
            <footer v-if="pageMax > 1" class="pager">
              <button type="button" class="outline-button" :disabled="busy || page <= 1" @click="run(() => loadReport(page - 1))">上一页</button>
              <span>{{ page }} / {{ pageMax }}</span>
              <button type="button" class="outline-button" :disabled="busy || page >= pageMax" @click="run(() => loadReport(page + 1))">下一页</button>
            </footer>
            <details class="file-audit"><summary>导入审计信息</summary>
              <p>文件 SHA-256 <code>{{ report.bill.file_sha256 }}</code></p>
              <p>导入账号编号 <code>{{ report.bill.imported_by }}</code></p>
            </details>
          </template>
        </section>
      </div>
    </template>

    <dialog ref="dialog" class="fund-dialog" aria-labelledby="record-title" @close="row = null"
      @cancel="reviewBusy && $event.preventDefault()">
      <template v-if="row">
        <header class="report-head">
          <div><h2 id="record-title">{{ labels[row.kind] }}核查</h2><p>{{ outcomes[row.outcome] }} · {{ reviewStatus[row.review.status] }}</p></div>
          <button class="outline-button" type="button" :disabled="reviewBusy" @click="dialog?.close()">关闭窗口</button>
        </header>
        <dl class="identifiers">
          <div v-if="row.business_id"><dt>微信业务单号</dt><dd>{{ row.business_id }}</dd></div>
          <div v-if="row.trade_number"><dt>商户订单号</dt><dd>{{ row.trade_number }}</dd></div>
          <div v-if="row.refund_number"><dt>商户退款单号</dt><dd>{{ row.refund_number }}</dd></div>
          <div v-if="row.trade_time"><dt>交易账单时间</dt><dd>{{ row.trade_time }}</dd></div>
        </dl>
        <ul v-if="row.issues.length" class="issues"><li v-for="issue in row.issues" :key="issue">{{ issue }}</li></ul>
        <h3>资金流水</h3>
        <p v-if="!row.movements.length" class="scope">当前未关联资金流水。</p>
        <ul v-else class="fund-events">
          <li v-for="posting in row.movements" :key="posting.flow_id + posting.booked_at">
            <strong>{{ posting.business_type }} · {{ posting.direction }} {{ amount(posting.cents) }}</strong>
            <small>{{ posting.booked_at }} · 结余 {{ amount(posting.balance_cents) }}</small><small>流水号 {{ posting.flow_id }}</small>
          </li>
        </ul>
        <p v-if="reviewError" class="alert-error" role="alert">{{ reviewError }}</p>
        <section v-if="report?.is_current && row.review.actions.length" class="review-form">
          <label class="form-field">核查说明<textarea v-model="note" rows="3" maxlength="500" :disabled="reviewBusy" /></label>
          <p v-if="row.review.actions.includes('accept')" class="scope">确认差异后结案，原差异仍保留在统计和 CSV 中。</p>
          <div class="toolbar">
            <button v-for="action in row.review.actions" :key="action" type="button"
              :class="action === 'start' ? 'primary-button' : 'outline-button'" :disabled="reviewBusy || note.trim().length < 5"
              @click="save(action)">{{ actions[action] }}</button>
          </div>
        </section>
        <h3>处理记录</h3>
        <p v-if="!events.length" class="scope">{{ auditLoading ? '正在读取…' : '暂无核查记录。' }}</p>
        <ol class="fund-events">
          <li v-for="event in events" :key="event.revision">
            <strong>{{ actions[event.action] }} · {{ event.actor_name }}</strong>
            <small>{{ time(event.created_at) }} · {{ outcomes[event.outcome] }}</small><p>{{ event.note }}</p>
          </li>
        </ol>
        <button v-if="events.length < row.review.revision" type="button" class="outline-button" :disabled="auditLoading"
          @click="loadAudit(events.length)">查看更多处理记录</button>
      </template>
    </dialog>
  </main>
</template>

<style scoped>

.fund-page .totals { padding:10px; border-radius:9px; background:#f8f8fa; gap:8px; }
.fund-page .totals > div { background:#fffefa; border:1px solid #ececf1; padding:10px 11px; border-radius:7px; }
.fund-page .report-summary { border-radius:7px; background:#fff2f3; }
.fund-page .report-head { background:#fafafa; }

.fund-page{padding:30px;color:var(--ink)}
.fund-page h2{margin:0;font-size:16px}
.fund-import{padding:18px}
.fund-import p,.report-head p,.scope{font-size:13px;color:var(--muted);line-height:1.55}
.import-form,.toolbar,.pager{display:flex;gap:10px;flex-wrap:wrap;align-items:end}
.import-form label{min-width:130px}
.fund-layout{display:grid;grid-template-columns:minmax(190px,.29fr) minmax(0,1fr);gap:14px;align-items:start}
.fund-layout .panel-header{padding:14px;border-bottom:1px solid var(--border)}
.bill-entry{width:calc(100% - 20px);margin:8px 10px 0;padding:10px;border:1px solid var(--border);border-radius:8px;background:#fff;color:var(--ink);text-align:left;display:grid;grid-template-columns:1fr auto;gap:3px;cursor:pointer}
.bill-entry[aria-pressed="true"]{background:#f8f8fa;border-color:#f7c6ca}
.bill-entry small{grid-column:1/-1;color:var(--muted)}
.imports{padding-bottom:10px}
.report-head,.controls{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
.report-head p{margin:5px 0 0}
.totals{display:grid;grid-template-columns:repeat(auto-fit,minmax(100px,1fr));gap:8px;margin:0;padding:13px}
.totals>div{padding:10px;border-radius:8px;background:#f8f8fa}
.totals dt{font-size:12px;color:var(--muted)}
.totals dd{margin:5px 0 0;font-weight:700;overflow-wrap:anywhere}
.report-summary{display:flex;gap:12px;flex-wrap:wrap;padding:0 14px;font-size:13px}
.report>.scope,.controls,.pager,.file-audit{padding:8px 14px}
.pager{align-items:center}
.controls label{min-width:145px}
.table-scroller{overflow:auto}
.data-table{min-width:670px}
.data-table small,.fund-events small{display:block;margin-top:4px;color:var(--muted);overflow-wrap:anywhere}
.data-table code{overflow-wrap:anywhere}
.detail-link{border:0;background:transparent;cursor:pointer;white-space:nowrap;padding:0}
.file-audit{font-size:12px;color:var(--muted);overflow-wrap:anywhere}
.fund-dialog{width:min(630px,calc(100% - 30px));max-height:calc(100% - 30px);overflow:auto;padding:20px;border-radius:14px;border:1px solid var(--border);color:var(--ink)}
.fund-dialog::backdrop{background:#1415198c}
.fund-dialog h3{font-size:14px;margin:14px 0 6px}
.identifiers{font-size:13px}
.identifiers>div{display:grid;grid-template-columns:112px minmax(0,1fr);gap:10px;margin:6px 0}
.identifiers dd{margin:0;overflow-wrap:anywhere}
.issues,.fund-events{padding:0;list-style:none}
.issues{font-size:13px}
.fund-events li{padding:8px 0;border-top:1px solid var(--border);overflow-wrap:anywhere}
.fund-events li p{white-space:pre-wrap;margin:4px 0 0}
.review-form{margin-top:12px}
.review-form .toolbar{margin-top:8px}
@media(max-width:920px){.fund-layout{grid-template-columns:1fr}.fund-page{padding:18px}}
</style>
