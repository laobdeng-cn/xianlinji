<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { platformApi, platformSession } from '../api/qualification'
import { affiliatePageSize } from '../api/affiliate'
import PayoutReconciliationPanel from '../components/PayoutReconciliationPanel.vue'
import ActionConfirmDialog from '../components/ActionConfirmDialog.vue'
import { pushToast } from '../utils/toast'
import {
  actionLabels, attemptLabels, evidenceOutcomeLabels, isSandboxAction, withdrawalLabel, withdrawalLabels, type PayoutAction, type WithdrawalDetail, type WithdrawalQueue,
  type WithdrawalRow, type WithdrawalStatus,
} from '../api/withdrawal'

const filter = ref<WithdrawalStatus>('requested')
const page = ref(1)
const queue = ref<WithdrawalQueue | null>(null)
const pages = computed(() => Math.max(1, Math.ceil((queue.value?.total ?? 0) / affiliatePageSize)))
const selected = ref<WithdrawalRow | null>(null)
const detail = ref<WithdrawalDetail | null>(null)
const panel = ref<HTMLElement | null>(null)
const confirmDialog = ref<InstanceType<typeof ActionConfirmDialog> | null>(null)
const action = ref<PayoutAction | ''>('')
const note = ref('')
const reference = ref('')
const busy = ref(false)
const error = ref('')
const notice = ref('')
const formatter = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Shanghai' })
const activeAttempt = computed(() => detail.value?.payout_attempts?.find(attempt => attempt.status === 'processing' || attempt.status === 'unknown'))
let payoutSignature = ''
let payoutRequestId = ''

const actions = computed<PayoutAction[]>(() => {
  if (detail.value?.status === 'requested') return ['approve', 'reject']
  if (detail.value?.status === 'approved') {
    if (queue.value?.sandbox_payout_enabled) return ['payout_start', 'reject']
    return queue.value?.manual_payout_enabled ? ['begin', 'reject'] : ['reject']
  }
  if (activeAttempt.value) {
    if (!queue.value?.sandbox_payout_enabled || activeAttempt.value.channel) return []
    return activeAttempt.value.status === 'processing'
      ? ['payout_timeout', 'payout_paid', 'payout_failed'] : ['payout_paid', 'payout_failed']
  }
  return detail.value?.status === 'processing' ? ['record_paid', 'return_approved'] : []
})

function format(value: string) { return formatter.format(new Date(value)) }

function decisionLabel(option: PayoutAction) {
  return option === 'reject' && detail.value?.payout_attempts?.some(attempt => attempt.status === 'failed')
    ? '驳回并释放预留' : actionLabels[option]
}

function fail(reason: unknown) {
  error.value = reason instanceof Error ? reason.message : '暂时无法处理这笔申请，请稍后重试'
}

async function fetchQueue(next = page.value) {
  const result = await platformApi.withdrawalQueue(filter.value, next)
  queue.value = result
  page.value = next
  if (next > pages.value) {
    page.value = pages.value
    queue.value = await platformApi.withdrawalQueue(filter.value, page.value)
  }
}

async function load(next = page.value) {
  if (busy.value || !platformSession.token) return
  busy.value = true
  error.value = ''
  try {
    await fetchQueue(next)
  } catch (reason) {
    fail(reason)
  } finally {
    busy.value = false
  }
}

function fillForm(value: WithdrawalDetail) {
  detail.value = value
  action.value = actions.value[0] ?? ''
  note.value = reference.value = ''
}

async function open(row: WithdrawalRow) {
  if (busy.value) return
  busy.value = true
  error.value = notice.value = ''
  try {
    const value = await platformApi.withdrawalDetail(row.id)
    selected.value = row
    fillForm(value)
    await nextTick()
    panel.value?.scrollIntoView({ block: 'start', behavior: 'smooth' })
  } catch (reason) {
    fail(reason)
  } finally {
    busy.value = false
  }
}

async function submit() {
  const current = detail.value
  const selectedAction = action.value
  if (busy.value || !current || !selectedAction || note.value.trim().length < 2) return
  const proof = reference.value.trim()
  if (selectedAction === 'record_paid' && !/^[A-Za-z0-9][A-Za-z0-9_-]{5,79}$/.test(proof)) {
    error.value = '请填写有效的外部交易凭证号。'
    return
  }
  if (selectedAction === 'record_paid') {
    const ok = await confirmDialog.value?.ask({
      title: '确认登记外部打款凭证',
      description: '请核对外部打款凭证的收款对象、金额和交易号，登记后将标记为已打款。',
      action: '确定登记',
    })
    if (!ok) return
  }
  if (selectedAction === 'return_approved') {
    const ok = await confirmDialog.value?.ask({
      title: '退回待打款状态',
      description: '请确认已经核实这笔款项未转出，再退回待打款队列。',
      action: '退回待打款',
      destructive: true,
    })
    if (!ok) return
  }
  busy.value = true
  error.value = notice.value = ''
  try {
    const fields = { expected_revision: current.revision, note: note.value.trim() }
    let result: WithdrawalDetail
    if (isSandboxAction(selectedAction)) {
      const decision = { ...fields, action: selectedAction,
        ...(selectedAction !== 'payout_start' ? { attempt_id: activeAttempt.value?.id } : {}) }
      const signature = JSON.stringify([current.id, decision])
      if (signature !== payoutSignature || !payoutRequestId) {
        payoutSignature = signature
        payoutRequestId = crypto.randomUUID()
      }
      result = await platformApi.sandboxPayout(current.id, { ...decision, request_id: payoutRequestId })
      payoutRequestId = ''
    } else {
      result = await platformApi.updateWithdrawal(current.id, { ...fields, action: selectedAction,
        ...(selectedAction === 'record_paid' ? { payout_reference: proof } : {}) })
    }
    fillForm(result)
    notice.value = '操作已保存 · ' + withdrawalLabel(result)
    pushToast(notice.value, 'success')
    await fetchQueue()
  } catch (reason) {
    fail(reason)
  } finally {
    busy.value = false
  }
}

async function queryPayout(attemptId: string, wechat: boolean) {
  if (busy.value || !detail.value) return
  const id = detail.value.id
  busy.value = true
  error.value = notice.value = ''
  try {
    const response = await platformApi.queryPayout(id, attemptId, wechat)
    fillForm(response)
    notice.value = '查单完成 · ' + (evidenceOutcomeLabels[response.query_outcome] || response.query_outcome)
    await fetchQueue()
  } catch (reason) {
    fail(reason)
    // The service may have placed a processing attempt in the pending queue.
    try { fillForm(await platformApi.withdrawalDetail(id)) } catch { /* Keep the last available detail. */ }
  } finally {
    busy.value = false
  }
}

onMounted(() => load())
</script>

<template>
  <div class="page-flow withdrawals-page">
    <header class="page-heading">
      <div><RouterLink to="/platform-affiliate" class="text-link">‹ 分销管理</RouterLink>
        <h1>佣金提现审核</h1><p>审核提现申请、核对佣金余额并登记外部打款凭证</p></div>
      <button v-if="platformSession.token" type="button" class="outline-button" :disabled="busy" @click="load()">刷新队列</button>
    </header>
    <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
    <p v-if="notice" class="queue-notice" role="status">{{ notice }}</p>
    <div v-if="!platformSession.token" class="panel state-placeholder">请先到 <RouterLink to="/platform-review" class="text-link">平台审核中心登录</RouterLink></div>
    <template v-else>
      <section v-if="detail && selected" class="panel detail" ref="panel">
        <header class="queue-tools detail-head"><div><h2>{{ selected.nickname }} · ¥{{ detail.amount }}</h2>
          <small>{{ withdrawalLabel(detail) }} · {{ detail.id }}</small></div>
          <button class="outline-button" type="button" :disabled="busy" @click="open(selected)">刷新详情</button>
          <button class="outline-button" type="button" :disabled="busy" @click="detail = null; selected = null">关闭</button>
        </header>
        <dl class="snapshot">
          <div><dt>可提现</dt><dd>¥{{ detail.balance.available_amount }}</dd></div>
          <div><dt>售后冻结</dt><dd>¥{{ detail.balance.held_amount }}</dd></div>
          <div><dt>全部预留</dt><dd>¥{{ detail.balance.reserved_amount }}</dd></div>
          <div><dt>已登记打款</dt><dd>¥{{ detail.balance.paid_amount }}</dd></div>
          <div v-if="Number(detail.balance.shortfall_amount) > 0"><dt>待抵扣冲回</dt><dd>¥{{ detail.balance.shortfall_amount }}</dd></div>
        </dl>
        <p v-if="detail.payout_reference">{{ detail.payout_mode === 'sandbox' ? '模拟凭证号' : detail.payout_mode === 'wechat_transfer' ? '平台出款凭证' : '外部凭证号' }} {{ detail.payout_reference }} · {{ detail.paid_at ? format(detail.paid_at) : '—' }}</p>
        <p v-if="detail.status === 'payout_pending'" class="payout-pending">出款结果待确认。预留金额继续冻结，请核查原出款单。</p>
        <section v-if="detail.payout_attempts?.length" aria-label="出款单记录">
          <h3>出款单记录</h3>
          <ul class="history">
            <li v-for="attempt in detail.payout_attempts" :key="attempt.id">
              <strong>{{ attempt.mode === 'wechat_transfer' ? '微信商家转账' : '模拟出款' }} · {{ attemptLabels[attempt.status] }}</strong><span>¥{{ attempt.amount }}</span>
              <span>发起 {{ format(attempt.created_at) }}</span>
              <span v-if="attempt.resolved_at">结束 {{ format(attempt.resolved_at) }}</span><small>{{ attempt.id }}</small>
              <span v-if="attempt.channel_reference">渠道凭证 {{ attempt.channel_reference }}</span>
              <button v-if="attempt.channel === 'sandbox' && queue?.sandbox_channel_query_enabled" type="button" class="outline-button"
                :disabled="busy" @click="queryPayout(attempt.id, false)">模拟渠道查单</button>
              <button v-if="attempt.channel === 'wechat_transfer' && queue?.wechat_payout_verify_enabled" type="button" class="outline-button"
                :disabled="busy" @click="queryPayout(attempt.id, true)">微信转账查单</button>
            </li>
          </ul>
        </section>
        <section v-if="detail.payout_evidence?.length" aria-label="渠道回执">
          <h3>渠道回执</h3>
          <ul class="history">
            <li v-for="item in detail.payout_evidence" :key="item.id">
              <strong>{{ evidenceOutcomeLabels[item.outcome] || item.outcome }}</strong>
              <span>{{ item.source === 'callback' ? '验签通知' : '主动查单' }}</span>
              <span v-if="item.channel_state === 'WAIT_USER_CONFIRM'">待用户确认收款</span>
              <span v-else-if="item.channel_state">{{ item.channel_state }}</span>
              <span>¥{{ item.amount }}</span><span v-if="item.channel_reference">{{ item.channel_reference }}</span>
              <span>{{ format(item.occurred_at) }}</span>
            </li>
          </ul>
        </section>
        <form v-if="actions.length" class="action-form" @submit.prevent="submit">
          <label>处理决定<select v-model="action" :disabled="busy"><option v-for="option in actions" :key="option" :value="option">{{ decisionLabel(option) }}</option></select></label>
          <label v-if="action === 'record_paid'">外部交易凭证号 <input v-model.trim="reference" required maxlength="80" :disabled="busy" /></label>
          <label>{{ action === 'reject' ? '驳回说明（推广员可见）' : '操作说明' }}
            <textarea v-model.trim="note" required minlength="2" maxlength="500" rows="2" :disabled="busy" />
          </label>
          <p v-if="action === 'begin'" class="hint">进入处理后，通过已核实的外部渠道打款，再回来登记交易凭证。</p>
          <p v-if="action === 'payout_start' && queue?.sandbox_channel_ready" class="hint">创建模拟渠道出款单后，等待验签回执或按原单查询结果。</p>
          <p v-else-if="action && isSandboxAction(action)" class="hint">本次操作仅用于演练账务。确认失败后，可以重新发起或驳回以释放预留。</p>
          <button type="submit" class="primary-button" :disabled="busy || !action || note.length < 2">保存处理决定</button>
        </form>
        <h3>操作记录</h3>
        <ul class="history">
          <li v-for="event in detail.events" :key="event.id"><strong>{{ actionLabels[event.action] }}</strong><span>{{ format(event.created_at) }}</span><span v-if="event.note">{{ event.note }}</span><small :title="event.actor_user_id || undefined">{{ event.actor_user_id ? '操作人 ' + event.actor_user_id.slice(0, 8) : '渠道通知' }}</small><small v-if="event.payout_attempt_id" :title="event.payout_attempt_id">出款单 {{ event.payout_attempt_id.slice(0, 8) }}</small></li>
        </ul>
      </section>
      <PayoutReconciliationPanel v-if="queue?.sandbox_channel_ready" />
      <PayoutReconciliationPanel v-if="queue?.wechat_payout_verify_enabled" wechat />
      <section class="panel">
        <div v-if="queue" class="withdrawal-summary" aria-label="提现队列概况">
          <div><span>当前状态</span><strong>{{ withdrawalLabels[filter] }}</strong></div>
          <div><span>符合条件</span><strong>{{ queue.total }} 笔</strong></div>
          <div><span>人工打款入口</span><strong>{{ queue.manual_payout_enabled ? '已启用' : '已关闭' }}</strong></div>
          <div v-if="queue.sandbox_payout_enabled"><span>账务演练</span><strong>模拟出款已启用</strong></div>
        </div>
        <div class="queue-tools"><label>申请状态
          <select v-model="filter" :disabled="busy" @change="load(1)">
            <option v-for="(label, status) in withdrawalLabels" :key="status" :value="status">{{ label }}</option>
          </select>
        </label><small v-if="queue && !queue.manual_payout_enabled">当前环境的人工打款入口已关闭。</small></div>
        <div class="table-scroller">
          <table class="data-table payout-table">
            <thead><tr><th>推广员</th><th>申请金额</th><th>状态</th><th>申请时间（北京时间）</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-if="!queue?.items.length"><td colspan="5" class="table-empty">{{ busy ? '正在读取…' : '暂无符合条件的提现申请' }}</td></tr>
              <tr v-for="row in queue?.items" :key="row.id">
                <td><strong>{{ row.nickname }}</strong><small>{{ row.promoter_id }}</small></td>
                <td>¥{{ row.amount }}</td><td><span :class="['workflow-status', row.status]">{{ withdrawalLabel(row) }}</span></td><td>{{ format(row.created_at) }}</td>
                <td><button class="outline-button" type="button" :disabled="busy" @click="open(row)">查看详情</button></td>
              </tr>
            </tbody>
          </table>
        </div>
        <footer v-if="pages > 1" class="queue-tools">
          <button class="outline-button" type="button" :disabled="busy || page <= 1" @click="load(page - 1)">上一页</button>
          <span>{{ page }} / {{ pages }}</span><button class="outline-button" type="button" :disabled="busy || page >= pages" @click="load(page + 1)">下一页</button>
        </footer>
      </section>
    </template>
    <ActionConfirmDialog ref="confirmDialog" />
  </div>
</template>

<style scoped>

.withdrawal-summary { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:10px; padding:12px; }
.withdrawal-summary > div { display:grid; gap:5px; padding:11px; background:#f8f8fa; border:1px solid #ececf1; border-radius:8px; }
.withdrawal-summary span { color:var(--muted); font-size:12px; }
.withdrawal-summary strong { color:#dc2430; }
.payout-table thead th { background:#f8f8fa; }

.withdrawals-page { max-width:1380px; margin:auto; padding:28px clamp(14px,4vw,48px); }
.queue-tools { display:flex; gap:12px; align-items:center; flex-wrap:wrap; padding:14px 18px; }
.queue-tools select { margin-left:6px; }.queue-tools small,.hint { color:var(--muted); }
select,input,textarea { padding:8px 10px; border:1px solid var(--border); border-radius:8px; color:var(--ink); background:#fff; }
.queue-notice { color:var(--green); }.payout-table { min-width:670px; }
.payout-pending { padding:10px 12px; border-radius:8px; color:#76531f; background:#fff5df; }
.payout-table small { display:block; font-size:12px; color:var(--muted); margin-top:4px; overflow-wrap:anywhere; }
.detail { padding:18px; }.detail-head { padding:0; }.detail-head div { flex:1; }
.detail-head h2 { margin:0 0 5px; font-size:19px; }.detail h3 { font-size:16px; }
.snapshot { display:flex; flex-wrap:wrap; gap:17px; }.snapshot dt { color:var(--muted); font-size:13px; }.snapshot dd { margin:4px 0 0; font-weight:750; }
.action-form { display:grid; gap:8px; max-width:500px; }.action-form label { display:grid; gap:6px; }.action-form .primary-button { justify-self:start; }
.history { list-style:none; padding:0; }.history li { display:flex; flex-wrap:wrap; gap:10px; padding:7px 0; border-bottom:1px solid var(--border); font-size:13px; }
</style>
