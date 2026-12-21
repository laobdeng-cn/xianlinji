<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { money } from '../api/catalog'
import AppIcon from '../components/AppIcon.vue'
import ActionConfirmDialog from '../components/ActionConfirmDialog.vue'
import { platformApi, platformSession, type RefundQueue, type RefundQueueRow, type RefundView } from '../api/qualification'

const loading = ref(false)
const working = ref(false)
const confirming = ref(false)
const error = ref('')
const notice = ref('')
const queue = ref<RefundQueue | null>(null)
const selected = ref<RefundQueueRow | null>(null)
const pinnedDeepLinkId = ref('')
const queueView = ref<'all' | 'new' | 'existing'>('all')
const search = ref('')
const offset = ref(0)
const details = ref<RefundView | null>(null)
const route = useRoute()
const confirmDialog = ref<InstanceType<typeof ActionConfirmDialog> | null>(null)

const locked = computed(() => loading.value || working.value || confirming.value)

const currentRows = computed(() => (queue.value?.items || []).filter(item => {
  if (queueView.value === 'new' && item.refund) return false
  if (queueView.value === 'existing' && !item.refund) return false
  const term = search.value.trim().toLowerCase()
  return !term || [item.store_name, item.merchant_order_id].some(value => value.toLowerCase().includes(term))
}))

// Clear right-hand selection whenever search/filter hides it so operators never act on a stale case.
watch([queueView, search], () => {
  if (working.value || confirming.value) return
  pinnedDeepLinkId.value = ''
})

watch(currentRows, (rows) => {
  if (working.value || confirming.value || !selected.value) return
  if (pinnedDeepLinkId.value && selected.value.request_id === pinnedDeepLinkId.value) return
  if (!rows.some(item => item.request_id === selected.value?.request_id)) {
    selected.value = null
    details.value = null
  }
})

const labels: Record<string, string> = {
  submitting: '退款申请已登记 · 等待查询',
  processing: '微信受理 · 退款处理中',
  succeeded: '已确认退款成功',
  closed: '退款已关闭',
  abnormal: '退款异常 · 需人工处理',
  verification_required: '退款结果不确定 · 待核查',
}
const sources: Record<string, string> = { platform: '平台提交', query: '官方查单', callback: '支付回调' }

function centsYuan(cents: number): string {
  const safe = Math.max(0, Math.round(cents))
  return money(`${Math.floor(safe / 100)}.${String(safe % 100).padStart(2, '0')}`)
}

function orderTail(orderId: string): string {
  return orderId.length > 8 ? `…${orderId.slice(-8)}` : orderId
}

interface ChannelBreakdown {
  mode: 'wallet' | 'wechat' | 'mixed'
  wechatCents: number
  walletCents: number
  principalCents: number
  bonusCents: number
  label: string
}

function refundBreakdown(item: RefundQueueRow | null, detail?: RefundView | null): ChannelBreakdown {
  if (!item) {
    return { mode: 'wechat', wechatCents: 0, walletCents: 0, principalCents: 0, bonusCents: 0, label: '微信原路退回' }
  }
  const reqCents = Math.max(0, Math.round(Number(item.requested_amount || 0) * 100))
  const wxCents = detail?.wechat_refund_cents != null
    ? Math.max(0, detail.wechat_refund_cents)
    : item.estimated_wechat_refund_cents != null
      ? Math.max(0, item.estimated_wechat_refund_cents)
      : item.payment_method === 'wallet'
        ? 0
        : reqCents
  const walCents = detail?.wallet_refund_cents != null
    ? Math.max(0, detail.wallet_refund_cents)
    : item.estimated_wallet_refund_cents != null
      ? Math.max(0, item.estimated_wallet_refund_cents)
      : item.payment_method === 'wallet'
        ? reqCents
        : 0
  const principalCents = Math.max(0, detail?.wallet_principal_refund_cents || 0)
  const bonusCents = Math.max(0, detail?.wallet_bonus_refund_cents || 0)
  if (wxCents > 0 && walCents > 0) {
    return { mode: 'mixed', wechatCents: wxCents, walletCents: walCents, principalCents, bonusCents, label: '微信 + 储值混合退回' }
  }
  if (walCents > 0 && wxCents === 0) {
    return { mode: 'wallet', wechatCents: 0, walletCents: walCents, principalCents, bonusCents, label: '储值余额原路退回（免微信商户号）' }
  }
  return { mode: 'wechat', wechatCents: wxCents || reqCents, walletCents: 0, principalCents: 0, bonusCents: 0, label: '微信支付原路退回' }
}

const selectedBreakdown = computed(() => refundBreakdown(selected.value, details.value))

function isWalletOnly(item: RefundQueueRow | null, detail?: RefundView | null): boolean {
  return refundBreakdown(item, detail).mode === 'wallet'
}

function time(s: string | null) {
  return s ? new Date(s).toLocaleString('zh-CN', { hour12: false, timeZone: 'Asia/Shanghai' }) : '—'
}

async function load(nextOffset = offset.value, caseId?: string, allowOffPageFetch = false) {
  if (!platformSession.token) return
  loading.value = true
  error.value = ''
  try {
    queue.value = await platformApi.refundQueue(nextOffset)
    offset.value = nextOffset
    if (caseId) {
      let row = queue.value.items.find(x => x.request_id === caseId)
      if (!row && allowOffPageFetch) {
        const sale = await platformApi.refundDetail(caseId)
        row = {
          request_id: sale.id,
          merchant_order_id: sale.merchant_order_id,
          store_name: sale.store_name,
          requested_amount: sale.requested_amount,
          reviewed_at: sale.reviewed_at,
          items: sale.items,
          refund: sale.refund,
          payment_method: sale.payment_method,
          wallet_applied_cents: sale.wallet_applied_cents,
          estimated_wechat_refund_cents: sale.estimated_wechat_refund_cents,
          estimated_wallet_refund_cents: sale.estimated_wallet_refund_cents,
        }
      }
      if (row) {
        selected.value = row
        details.value = row.refund
      } else {
        selected.value = null
        details.value = null
      }
    } else {
      selected.value = null
      details.value = null
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : '读取售后退款队列失败'
  } finally {
    loading.value = false
  }
}

function paginate(nextOffset: number) {
  if (locked.value) return
  pinnedDeepLinkId.value = ''
  selected.value = null
  details.value = null
  notice.value = ''
  void load(nextOffset, undefined, false)
}

function refreshQueue() {
  if (locked.value) return
  const keepId = selected.value?.request_id
  const isDeepLink = Boolean(pinnedDeepLinkId.value && keepId === pinnedDeepLinkId.value)
  void load(offset.value, keepId, isDeepLink)
}

function choose(item: RefundQueueRow) {
  if (locked.value) return
  pinnedDeepLinkId.value = ''
  selected.value = item
  details.value = item.refund
  notice.value = ''
  error.value = ''
}

function setQueueView(view: 'all' | 'new' | 'existing') {
  if (locked.value) return
  queueView.value = view
}

async function submit() {
  if (!selected.value || selected.value.refund || locked.value) return
  const target = selected.value
  const breakdown = refundBreakdown(target, null)
  const channelSummary = breakdown.mode === 'mixed'
    ? `微信原路退回 ${centsYuan(breakdown.wechatCents)} + 储值余额退回 ${centsYuan(breakdown.walletCents)}`
    : breakdown.mode === 'wallet'
      ? `储值余额原路退回 ${centsYuan(breakdown.walletCents)}（免微信商户号）`
      : `微信支付原路退回 ${centsYuan(breakdown.wechatCents)}`

  const title = breakdown.mode === 'wallet'
    ? '确认退回储值余额'
    : breakdown.mode === 'mixed'
      ? '确认发起混合渠道退款'
      : '确认发起微信退款'

  const description = [
    `店铺：${target.store_name}`,
    `子订单尾号：${orderTail(target.merchant_order_id)}`,
    `退款总金额：${money(target.requested_amount)}`,
    `预计退回渠道：${channelSummary}`,
    breakdown.mode === 'wallet'
      ? '确认后余额将即时返还至买家储值钱包，请再次核对对象与金额。'
      : '提交后将向微信支付发起真实退款（混合单剩余储值部分在微信确认后同步原路退回），提交后无法撤销。',
  ].join(' ｜ ')

  confirming.value = true
  let accepted = false
  try {
    accepted = Boolean(await confirmDialog.value?.ask({
      title,
      description,
      action: breakdown.mode === 'wallet' ? '确认退回储值余额' : '确认发起退款',
      destructive: breakdown.mode !== 'wallet',
    }))
  } finally {
    confirming.value = false
  }
  if (!accepted) return

  working.value = true
  error.value = ''
  notice.value = ''
  try {
    const res = await platformApi.submitRefund(target.request_id)
    notice.value = res.note || (breakdown.mode === 'wallet' ? '已原路退回买家储值余额' : '已发起退款申请')
    await load(offset.value, target.request_id, true)
  } catch (e) {
    error.value = e instanceof Error ? e.message : (breakdown.mode === 'wallet' ? '储值余额退回失败' : '退款发起失败，请检查商户配置')
  } finally {
    working.value = false
  }
}

async function recheck() {
  if (!selected.value || !selected.value.refund || locked.value) return
  const target = selected.value
  working.value = true
  error.value = ''
  notice.value = ''
  try {
    const result = await platformApi.queryRefund(target.request_id)
    details.value = result
    notice.value = '官方验签查单完成：' + (labels[result.status] || result.status)
    await load(offset.value, target.request_id, true)
  } catch (e) {
    error.value = e instanceof Error ? e.message : '微信退款查单失败，资金状态没有被强制修改'
  } finally {
    working.value = false
  }
}

onMounted(() => {
  const caseParam = typeof route.query.case === 'string' && route.query.case.trim() ? route.query.case.trim() : undefined
  pinnedDeepLinkId.value = caseParam || ''
  void load(0, caseParam, Boolean(caseParam))
})
</script>

<template>
  <main class="refund-page page-flow">
    <header class="page-heading">
      <div><h1>退款售后工作台</h1><p>处理商家已同意的售后申请，核对分渠道退款与微信查单结果。</p></div>
      <button v-if="platformSession.token" type="button" class="outline-button" :disabled="locked" @click="refreshQueue">
        <AppIcon name="refresh" :size="16" />刷新队列
      </button>
    </header>
    <div v-if="!platformSession.token" class="panel state-placeholder">
      请先使用独立审核员账号在 <RouterLink to="/platform-review">平台审核中心</RouterLink> 登录。
    </div>
    <p v-if="error" role="alert" class="alert-error">{{ error }}</p>
    <p v-if="notice" role="status" class="success-notice">{{ notice }}</p>
    <div v-if="platformSession.token" class="refund-layout">
      <section class="panel refund-queue" aria-label="已审核售后">
        <header class="panel-header">
          <h2>已审核售后</h2><span v-if="queue" class="count">{{ queue.total }} 笔</span>
        </header>
        <div class="refund-controls">
          <div class="refund-tabs" aria-label="筛选本页退款">
            <button type="button" :disabled="locked" :aria-pressed="queueView === 'all'" @click="setQueueView('all')">全部</button>
            <button type="button" :disabled="locked" :aria-pressed="queueView === 'new'" @click="setQueueView('new')">待发起</button>
            <button type="button" :disabled="locked" :aria-pressed="queueView === 'existing'" @click="setQueueView('existing')">已发起</button>
          </div>
          <label class="filter-search">
            <AppIcon name="search" :size="16" />
            <input v-model="search" :disabled="locked" type="search" placeholder="搜索本页店铺或子订单" aria-label="搜索本页退款" />
          </label>
        </div>
        <p v-if="loading && !queue" class="state-placeholder">正在读取售后队列…</p>
        <p v-else-if="!currentRows.length" class="state-placeholder">{{ error ? '暂未读取到售后队列' : queue?.items.length ? '本页无匹配售后单' : '暂无需要退款处理的售后单' }}</p>
        <button v-for="item in currentRows" :key="item.request_id" type="button" class="queue-item"
          :aria-pressed="selected?.request_id === item.request_id" :disabled="locked" @click="choose(item)">
          <span class="queue-title"><strong>{{ item.store_name }}</strong><strong>{{ money(item.requested_amount) }}</strong></span>
          <span v-if="isWalletOnly(item, item.refund)" class="wallet-badge">储值原路退回（免微信商户号）</span>
          <span v-else-if="refundBreakdown(item, item.refund).mode === 'mixed'" class="wallet-mix-badge">
            混合退回 · 微信 {{ centsYuan(refundBreakdown(item, item.refund).wechatCents) }} + 储值 {{ centsYuan(refundBreakdown(item, item.refund).walletCents) }}
          </span>
          <span :class="['workflow-status', item.refund?.status || 'pending']">{{ item.refund ? labels[item.refund.status] || item.refund.status : '待发起退款' }}</span>
          <small>子订单 {{ orderTail(item.merchant_order_id) }} · {{ time(item.reviewed_at) }}</small>
        </button>
        <div v-if="queue && queue.total > queue.limit" class="refund-pagination">
          <button type="button" class="outline-button" :disabled="offset === 0 || locked" @click="paginate(Math.max(0, offset - queue.limit))">上一页</button>
          <button type="button" class="outline-button" :disabled="offset + queue.limit >= queue.total || locked" @click="paginate(offset + queue.limit)">下一页</button>
        </div>
      </section>

      <section class="panel refund-details" aria-label="退款详情">
        <header class="panel-header">
          <h2>退款详情</h2>
          <span v-if="confirming || working" class="lock-pill">操作锁定中 · 禁止切换工单</span>
        </header>
        <div v-if="!selected" class="state-placeholder detail-empty"><AppIcon name="wallet" :size="25" />选择一笔售后单查看退款详情</div>
        <div v-else class="detail-content" :aria-busy="working || confirming">
          <!-- 1280px 首屏同时可见：店铺身份、子订单尾号、退款总额、分渠道预计退回与操作主按钮 -->
          <div class="refund-summary">
            <div class="summary-main">
              <div class="summary-identity">
                <strong class="summary-store">{{ selected.store_name }}</strong>
                <code class="summary-tail">订单尾号 {{ orderTail(selected.merchant_order_id) }}</code>
              </div>
              <div class="summary-money-row">
                <strong class="summary-amount">{{ money(selected.requested_amount) }}</strong>
                <span :class="['workflow-status', details?.status || 'pending']">{{ details ? labels[details.status] || details.status : '待发起退款' }}</span>
              </div>
              <div class="summary-channels">
                <span v-if="selectedBreakdown.mode === 'wallet'" class="wallet-badge">
                  {{ details ? '已退储值' : '预计储值退回' }} {{ centsYuan(selectedBreakdown.walletCents) }}（免微信商户号）
                </span>
                <template v-else-if="selectedBreakdown.mode === 'mixed'">
                  <span class="wallet-mix-badge">
                    {{ details ? '微信退回' : '预计微信退回' }} {{ centsYuan(selectedBreakdown.wechatCents) }}
                  </span>
                  <span class="wallet-badge">
                    {{ details ? '储值退回' : '预计储值退回' }} {{ centsYuan(selectedBreakdown.walletCents) }}
                  </span>
                </template>
                <span v-else class="wx-badge">
                  {{ details ? '微信退回' : '预计微信退回' }} {{ centsYuan(selectedBreakdown.wechatCents) }}
                </span>
              </div>
            </div>
            <div class="summary-cta">
              <button
                v-if="!details"
                type="button"
                :class="['primary-button', { 'wallet-submit-btn': selectedBreakdown.mode === 'wallet' }]"
                :disabled="locked"
                @click="submit"
              >
                {{ working ? '处理中…' : confirming ? '等待确认…' : selectedBreakdown.mode === 'wallet' ? '退回储值余额' : selectedBreakdown.mode === 'mixed' ? '发起混合退款' : '发起微信退款' }}
              </button>
              <button v-else type="button" class="outline-button" :disabled="locked" @click="recheck">
                {{ working ? '查询中…' : selectedBreakdown.mode === 'wallet' ? '查询退款状态' : '查询微信退款结果' }}
              </button>
            </div>
          </div>

          <p v-if="!details && selectedBreakdown.mode === 'wallet'" class="refund-wallet-note">
            该订单将全额原路退回买家储值钱包余额 {{ centsYuan(selectedBreakdown.walletCents) }}，无需微信商户号。
          </p>
          <p v-else-if="!details && selectedBreakdown.mode === 'mixed'" class="refund-warning">
            该笔为储值+微信混合支付：将向微信支付发起 {{ centsYuan(selectedBreakdown.wechatCents) }} 真实退款，并在微信确认后同步原路退回储值余额 {{ centsYuan(selectedBreakdown.walletCents) }}。
          </p>
          <p v-else-if="!details" class="refund-warning">发起后将向微信支付提交 {{ centsYuan(selectedBreakdown.wechatCents) }} 真实退款。请核对原交易与金额，退款状态以微信支付确认结果为准。</p>

          <dl class="refund-facts">
            <div><dt>店铺</dt><dd>{{ selected.store_name }}</dd></div>
            <div><dt>商家同意时间</dt><dd>{{ time(selected.reviewed_at) }}</dd></div>
            <div><dt>退款渠道</dt><dd :class="{ 'wallet-channel-text': selectedBreakdown.mode === 'wallet' }">{{ selectedBreakdown.label }}</dd></div>
            <div>
              <dt>{{ details ? '分渠道退款金额' : '预计分渠道退回' }}</dt>
              <dd>
                <template v-if="selectedBreakdown.mode === 'mixed'">
                  微信 {{ centsYuan(selectedBreakdown.wechatCents) }} + 储值 {{ centsYuan(selectedBreakdown.walletCents) }}
                </template>
                <template v-else-if="selectedBreakdown.mode === 'wallet'">
                  储值 {{ centsYuan(selectedBreakdown.walletCents) }}
                  <span v-if="selectedBreakdown.principalCents || selectedBreakdown.bonusCents">
                    （本金 {{ centsYuan(selectedBreakdown.principalCents) }} / 赠金 {{ centsYuan(selectedBreakdown.bonusCents) }}）
                  </span>
                </template>
                <template v-else>
                  微信 {{ centsYuan(selectedBreakdown.wechatCents) }}
                </template>
              </dd>
            </div>
            <div v-if="selected.wallet_applied_cents && selected.wallet_applied_cents > 0"><dt>原单储值抵扣</dt><dd>{{ centsYuan(selected.wallet_applied_cents) }}</dd></div>
            <div class="wide"><dt>子订单编号</dt><dd><code>{{ selected.merchant_order_id }}</code></dd></div>
            <template v-if="details">
              <div><dt>退款编号</dt><dd>{{ details.out_refund_no }}</dd></div>
              <div><dt>申请时间</dt><dd>{{ time(details.requested_at) }}</dd></div>
              <div v-if="details.wechat_accepted_at"><dt>微信受理时间</dt><dd>{{ time(details.wechat_accepted_at) }}</dd></div>
              <div v-if="details.verified_at"><dt>退款确认时间</dt><dd>{{ time(details.verified_at) }}</dd></div>
              <div v-if="details.exception_code"><dt>待核查异常</dt><dd>{{ details.exception_code }}</dd></div>
            </template>
          </dl>
          <template v-if="selected.items.length">
            <h3>退款商品</h3>
            <ul class="refund-lines">
              <li v-for="item in selected.items" :key="item.order_item_id">
                <span>{{ item.name }} × {{ item.quantity }} {{ item.unit }}</span><strong>{{ money(item.amount) }}</strong>
              </li>
            </ul>
          </template>
          <p v-else class="audit-empty">整笔店铺订单退款</p>
          <h3>处理记录</h3>
          <p v-if="!details?.events.length" class="audit-empty">{{ selectedBreakdown.mode === 'wallet' ? '暂无储值退款处理记录。' : '暂无微信退款处理记录。' }}</p>
          <ol v-else class="event-list">
            <li v-for="event in details.events" :key="event.id">
              <strong>{{ labels[event.action] || event.action }}</strong><small>{{ time(event.created_at) }} · {{ sources[event.source] || event.source }}</small>
            </li>
          </ol>
        </div>
      </section>
    </div>
    <ActionConfirmDialog ref="confirmDialog" />
  </main>
</template>

<style scoped>
.refund-controls { display:grid; gap:9px; padding:0 12px 10px; }
.refund-controls .filter-search { width:100%; }
.refund-tabs { display:flex; gap:7px; }
.refund-tabs button { flex:1; padding:7px 8px; border:1px solid #ececf1; border-radius:7px; background:#fafafa; color:#dc2430; font-size:12px; font-weight:680; }
.refund-tabs [aria-pressed=true] { background:#f7d8dc; border-color:#f7c6ca; color:#dc2430; }

.refund-page { padding:24px 4%; color:var(--ink); }
.refund-layout { display:grid; grid-template-columns:minmax(260px,.8fr) minmax(0,1.5fr); align-items:start; gap:16px; }
.refund-layout h2 { margin:0; font-size:16px; }
.refund-layout .panel-header { border-bottom:1px solid var(--border); }
.count { color:#666666; font-size:12px; }
.lock-pill { display:inline-flex; align-items:center; padding:2px 9px; border-radius:999px; background:#fef2f2; border:1px solid #fecaca; color:#b91c1c; font-size:11px; font-weight:700; }
.refund-queue { padding-bottom:10px; }
.refund-pagination { display:flex; gap:8px; padding:10px; }
.refund-lines { list-style:none; padding:0; margin:8px 0 14px; }
.refund-lines li { display:flex; justify-content:space-between; gap:12px; padding:8px 0; border-bottom:1px solid var(--border); font-size:13px; }
.queue-item { display:grid; justify-items:start; width:calc(100% - 24px); gap:8px; padding:11px 12px; text-align:left; margin:8px 12px; border:1px solid #ececf1; border-radius:11px; background:white; color:var(--ink); }
.queue-item[aria-pressed=true] { background:#fff5f5; border-color:#dc2430; }
.queue-item:hover:not(:disabled) { border-color:#d8dae3; }
.queue-title { display:flex; justify-content:space-between; gap:9px; width:100%; font-size:13px; overflow-wrap:anywhere; }
.queue-title strong:last-child { white-space:nowrap; }
.queue-item small,.audit-empty,.event-list small { color:#666666; font-size:12px; }
.detail-empty { display:grid; justify-items:center; gap:10px; padding:46px 16px; }
.detail-content { padding:14px 16px 16px; }
.refund-summary { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:12px; padding:14px 15px; border-radius:13px; background:#f8f8fa; border:1px solid #ececf1; }
.summary-main { display:flex; flex-direction:column; gap:6px; min-width:0; flex:1; }
.summary-identity { display:flex; align-items:center; flex-wrap:wrap; gap:8px; }
.summary-store { font-size:15px; color:#18181b; }
.summary-tail { font-size:12px; padding:2px 7px; border-radius:6px; background:#fff; border:1px solid #e4e4e7; color:#52525b; }
.summary-money-row { display:flex; align-items:center; flex-wrap:wrap; gap:10px; }
.summary-amount { font-size:26px; font-variant-numeric:tabular-nums; color:#18181b; line-height:1.1; }
.summary-channels { display:flex; flex-wrap:wrap; gap:6px; }
.summary-cta { flex:none; display:flex; align-items:center; }
.refund-facts { display:grid; grid-template-columns:1fr 1fr; gap:10px 14px; margin:12px 0; }
.refund-facts>div { min-width:0; padding:7px 0; border-bottom:1px solid var(--border); }
.refund-facts .wide { grid-column:1 / -1; }
.refund-facts dt { color:#666666; font-size:12px; }
.refund-facts dd { margin:4px 0 0; font-size:13px; overflow-wrap:anywhere; }
.refund-facts code { font-size:12px; }
.refund-warning { background:#f9eedb; color:#785324; border-radius:10px; padding:9px 12px; margin:10px 0 0; line-height:1.55; font-size:12px; }
.refund-wallet-note { background:#ecfdf3; color:#15803d; border:1px solid #bbf7d0; border-radius:10px; padding:9px 12px; margin:10px 0 0; line-height:1.55; font-size:12px; }
.wallet-badge { display:inline-flex; align-items:center; padding:2px 8px; border-radius:999px; background:#ecfdf3; border:1px solid #bbf7d0; color:#15803d; font-size:11px; font-weight:600; line-height:1.4; }
.wallet-mix-badge { display:inline-flex; align-items:center; padding:2px 8px; border-radius:999px; background:#fffbeb; border:1px solid #fde68a; color:#b45309; font-size:11px; font-weight:600; line-height:1.4; }
.wx-badge { display:inline-flex; align-items:center; padding:2px 8px; border-radius:999px; background:#eff6ff; border:1px solid #bfdbfe; color:#1d4ed8; font-size:11px; font-weight:600; line-height:1.4; }
.wallet-channel-text { color:#15803d; font-weight:600; }
.wallet-submit-btn { background:#15803d; border-color:#15803d; }
.wallet-submit-btn:hover:not(:disabled) { background:#166534; }
.detail-content h3 { font-size:14px; margin:16px 0 8px; border-top:1px solid var(--border); padding-top:12px; }
.event-list { list-style:none; padding:0; margin:0; }
.event-list li { border-left:2px solid #ececf1; padding:8px 12px; font-size:13px; }
.event-list small { display:block; margin-top:4px; }
@media(max-width:870px) { .refund-layout { grid-template-columns:minmax(0,1fr); } }
</style>
