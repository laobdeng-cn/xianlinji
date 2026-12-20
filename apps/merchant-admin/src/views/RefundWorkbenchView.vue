<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { money } from '../api/catalog'
import AppIcon from '../components/AppIcon.vue'
import ActionConfirmDialog from '../components/ActionConfirmDialog.vue'
import { platformApi, platformSession, type RefundQueue, type RefundQueueRow, type RefundView } from '../api/qualification'

const loading=ref(false),working=ref(false),error=ref(''),notice=ref('')
const queue=ref<RefundQueue|null>(null),selected=ref<RefundQueueRow|null>(null)
const queueView = ref<'all' | 'new' | 'existing'>('all')
const search = ref('')
const currentRows = computed(() => (queue.value?.items || []).filter(item => {
  if (queueView.value === 'new' && item.refund) return false
  if (queueView.value === 'existing' && !item.refund) return false
  const term = search.value.trim().toLowerCase()
  return !term || [item.store_name, item.merchant_order_id].some(value => value.toLowerCase().includes(term))
}))
const offset = ref(0)
const details=ref<RefundView|null>(null)
const route = useRoute()
const confirmDialog = ref<InstanceType<typeof ActionConfirmDialog> | null>(null)
const labels:Record<string,string>={
 submitting:'退款申请已登记 · 等待查询',processing:'微信受理 · 退款处理中',
 succeeded:'微信已确认退款成功',closed:'退款已关闭',
 abnormal:'退款异常 · 需人工处理',verification_required:'退款结果不确定 · 待核查',
}
const sources: Record<string, string> = { platform: '平台提交', query: '官方查单', callback: '支付回调' }
function isWalletRefund(item: RefundQueueRow | null): boolean {
  return item?.payment_method === 'wallet'
}
function centsYuan(cents: number): string {
  const safe = Math.max(0, Math.round(cents))
  return money(`${Math.floor(safe / 100)}.${String(safe % 100).padStart(2, '0')}`)
}
function time(s: string | null) {
  return s ? new Date(s).toLocaleString('zh-CN', { hour12: false, timeZone: 'Asia/Shanghai' }) : '—'
}
async function load(nextOffset = offset.value, caseId = selected.value?.request_id){
 if(!platformSession.token)return
 loading.value=true;error.value=''
 try{
  queue.value=await platformApi.refundQueue(nextOffset)
  offset.value = nextOffset
  if(caseId){
   let row = queue.value.items.find(x=>x.request_id===caseId)
   if (!row) {
    const sale = await platformApi.refundDetail(caseId)
    row = {
     request_id: sale.id, merchant_order_id: sale.merchant_order_id, store_name: sale.store_name,
     requested_amount: sale.requested_amount, reviewed_at: sale.reviewed_at, items: sale.items, refund: sale.refund,
     payment_method: sale.payment_method, wallet_applied_cents: sale.wallet_applied_cents,
    }
   }
   selected.value = row
   details.value = row.refund
  }
 }catch(e){error.value=e instanceof Error?e.message:'读取售后退款队列失败'}
 finally{loading.value=false}
}
function choose(item: RefundQueueRow) {
  if (working.value || loading.value) return
  selected.value = item
  details.value = item.refund
  notice.value = ''
  error.value = ''
}
async function submit(){
 if(!selected.value||selected.value.refund||working.value)return
 const walletMode = isWalletRefund(selected.value)
 const accepted = await confirmDialog.value?.ask({
   title: walletMode ? '确认退回储值余额' : '确认发起微信退款',
   description: walletMode
     ? `将向买家储值钱包原路退回 ${money(selected.value.requested_amount)}（免微信商户号）。确认后余额即时返还，请先核对售后金额。`
     : `将向微信支付提交 ${money(selected.value.requested_amount)} 的真实退款申请。提交后无法撤销，请先核对原交易。`,
   action: walletMode ? '确认退回储值余额' : '确认发起退款',
   destructive: !walletMode,
 })
 if (!accepted) return
 working.value=true;error.value='';notice.value=''
 try{
  const res=await platformApi.submitRefund(selected.value.request_id)
  notice.value=res.note || (walletMode ? '已原路退回买家储值余额' : '已发起退款申请')
  await load()
 }catch(e){error.value=e instanceof Error?e.message:(walletMode ? '储值余额退回失败' : '退款发起失败，请检查商户配置')}
 finally{working.value=false}
}
async function recheck(){
 if(!selected.value||!selected.value.refund||working.value)return
 working.value=true;error.value='';notice.value=''
 try{
  const result=await platformApi.queryRefund(selected.value.request_id)
  details.value=result
  notice.value='官方验签查单完成：'+(labels[result.status]||result.status)
  await load()
 }catch(e){error.value=e instanceof Error?e.message:'微信退款查单失败，资金状态没有被强制修改'}
 finally{working.value=false}
}
onMounted(() => load(0, typeof route.query.case === 'string' ? route.query.case : undefined))
</script>
<template>
  <main class="refund-page page-flow">
    <header class="page-heading">
      <div><h1>退款售后工作台</h1><p>处理商家已同意的售后申请，核对微信退款结果。</p></div>
      <button v-if="platformSession.token" type="button" class="outline-button" :disabled="loading || working" @click="load()">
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
            <button type="button" :aria-pressed="queueView === 'all'" @click="queueView = 'all'">全部</button>
            <button type="button" :aria-pressed="queueView === 'new'" @click="queueView = 'new'">待发起</button>
            <button type="button" :aria-pressed="queueView === 'existing'" @click="queueView = 'existing'">已发起</button>
          </div>
          <label class="filter-search"><AppIcon name="search" :size="16" /><input v-model="search" type="search" placeholder="搜索本页店铺或子订单" aria-label="搜索本页退款" /></label>
        </div>
        <p v-if="loading && !queue" class="state-placeholder">正在读取售后队列…</p>
        <p v-else-if="!currentRows.length" class="state-placeholder">{{ error ? '暂未读取到售后队列' : queue?.items.length ? '本页无匹配售后单' : '暂无需要退款处理的售后单' }}</p>
        <button v-for="item in currentRows" :key="item.request_id" type="button" class="queue-item"
          :aria-pressed="selected?.request_id === item.request_id" :disabled="loading || working" @click="choose(item)">
          <span class="queue-title"><strong>{{ item.store_name }}</strong><strong>{{ money(item.requested_amount) }}</strong></span>
          <span v-if="item.payment_method === 'wallet'" class="wallet-badge">储值原路退回（免微信商户号）</span>
          <span v-else-if="item.payment_method === 'wallet_wechat'" class="wallet-mix-badge">储值+微信</span>
          <span :class="['workflow-status', item.refund?.status || 'pending']">{{ item.refund ? labels[item.refund.status] || item.refund.status : '待发起退款' }}</span>
          <small>子订单 {{ item.merchant_order_id.slice(0, 8) }} · {{ time(item.reviewed_at) }}</small>
        </button>
        <div v-if="queue && queue.total > queue.limit" class="refund-pagination">
          <button type="button" class="outline-button" :disabled="offset === 0 || loading || working" @click="load(Math.max(0, offset - queue.limit))">上一页</button>
          <button type="button" class="outline-button" :disabled="offset + queue.limit >= queue.total || loading || working" @click="load(offset + queue.limit)">下一页</button>
        </div>
      </section>

      <section class="panel refund-details" aria-label="退款详情">
        <header class="panel-header"><h2>退款详情</h2></header>
        <div v-if="!selected" class="state-placeholder detail-empty"><AppIcon name="wallet" :size="25" />选择一笔售后单查看退款详情</div>
        <div v-else class="detail-content" :aria-busy="working">
          <div class="refund-summary">
            <div>
              <span>申请退款金额</span>
              <strong>{{ money(selected.requested_amount) }}</strong>
              <span v-if="isWalletRefund(selected)" class="wallet-badge summary-wallet-badge">储值原路退回（免微信商户号）</span>
            </div>
            <span :class="['workflow-status', details?.status || 'pending']">{{ details ? labels[details.status] || details.status : '待发起退款' }}</span>
          </div>
          <dl class="refund-facts">
            <div><dt>店铺</dt><dd>{{ selected.store_name }}</dd></div>
            <div><dt>商家同意时间</dt><dd>{{ time(selected.reviewed_at) }}</dd></div>
            <div v-if="selected.payment_method === 'wallet'"><dt>退款渠道</dt><dd class="wallet-channel-text">储值原路退回（免微信商户号）</dd></div>
            <div v-else-if="selected.payment_method === 'wallet_wechat'"><dt>支付方式</dt><dd>储值+微信</dd></div>
            <div v-if="selected.wallet_applied_cents && selected.wallet_applied_cents > 0"><dt>储值抵扣金额</dt><dd>{{ centsYuan(selected.wallet_applied_cents) }}</dd></div>
            <div class="wide"><dt>子订单编号</dt><dd><code>{{ selected.merchant_order_id }}</code></dd></div>
            <template v-if="details">
              <div><dt>退款编号</dt><dd>{{ details.out_refund_no }}</dd></div>
              <div><dt>申请时间</dt><dd>{{ time(details.requested_at) }}</dd></div>
              <div v-if="details.wechat_accepted_at"><dt>微信受理时间</dt><dd>{{ time(details.wechat_accepted_at) }}</dd></div>
              <div v-if="details.verified_at"><dt>微信确认时间</dt><dd>{{ time(details.verified_at) }}</dd></div>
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
          <div class="refund-action">
            <p v-if="!details && isWalletRefund(selected)" class="refund-wallet-note">
              该订单使用储值余额支付，确认后将原路退回买家储值钱包，无需微信商户号。
            </p>
            <p v-else-if="!details" class="refund-warning">发起后将向微信支付提交真实退款。请核对原交易与金额，退款状态以微信支付确认结果为准。</p>
            <button v-if="!details" type="button" :class="['primary-button', { 'wallet-submit-btn': isWalletRefund(selected) }]" :disabled="working || loading" @click="submit">
              {{ working ? '处理中…' : isWalletRefund(selected) ? '退回储值余额' : '发起微信退款' }}
            </button>
            <button v-else type="button" class="outline-button" :disabled="working || loading" @click="recheck">
              {{ working ? '查询中…' : isWalletRefund(selected) ? '查询退款状态' : '查询微信退款结果' }}
            </button>
          </div>
          <h3>处理记录</h3>
          <p v-if="!details?.events.length" class="audit-empty">{{ isWalletRefund(selected) ? '暂无储值退款处理记录。' : '暂无微信退款处理记录。' }}</p>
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

.refund-page { padding:35px 5%; color:var(--ink); }
.refund-layout { display:grid; grid-template-columns:minmax(250px,.77fr) minmax(0,1.52fr); align-items:start; gap:16px; }
.refund-layout h2 { margin:0; font-size:16px; }
.refund-layout .panel-header { border-bottom:1px solid var(--border); }
.count { color:#666666; font-size:12px; }
.refund-queue { padding-bottom:10px; }
.refund-pagination { display:flex; gap:8px; padding:10px; }
.refund-lines { list-style:none; padding:0; margin:8px 0 14px; }
.refund-lines li { display:flex; justify-content:space-between; gap:12px; padding:8px 0; border-bottom:1px solid var(--border); font-size:13px; }
.queue-item { display:grid; justify-items:start; width:calc(100% - 24px); gap:9px; padding:12px; text-align:left; margin:9px 12px; border:1px solid #ececf1; border-radius:11px; background:white; color:var(--ink); }
.queue-item[aria-pressed=true] { background:#f8f8fa; border-color:#d8dae3; }
.queue-item:hover:not(:disabled) { border-color:#d8dae3; }
.queue-title { display:flex; justify-content:space-between; gap:9px; width:100%; font-size:13px; overflow-wrap:anywhere; }
.queue-title strong:last-child { white-space:nowrap; }
.queue-item small,.audit-empty,.event-list small { color:#666666; font-size:12px; }
.detail-empty { display:grid; justify-items:center; gap:10px; padding:46px 16px; }
.detail-content { padding:16px; }
.refund-summary { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; padding:15px; border-radius:13px; background:#f8f8fa; }
.refund-summary div span { display:block; font-size:12px; color:#dc2430; }
.refund-summary strong { display:block; font-size:29px; margin-top:5px; font-variant-numeric:tabular-nums; }
.refund-facts { display:grid; grid-template-columns:1fr 1fr; gap:12px; margin:14px 0; }
.refund-facts>div { min-width:0; padding:8px 0; border-bottom:1px solid var(--border); }
.refund-facts .wide { grid-column:1 / -1; }
.refund-facts dt { color:#666666; font-size:12px; }
.refund-facts dd { margin:5px 0 0; font-size:13px; overflow-wrap:anywhere; }
.refund-facts code { font-size:12px; }
.refund-warning { background:#f9eedb; color:#785324; border-radius:10px; padding:10px 12px; line-height:1.6; font-size:12px; }
.refund-wallet-note { background:#ecfdf3; color:#15803d; border:1px solid #bbf7d0; border-radius:10px; padding:10px 12px; line-height:1.6; font-size:12px; }
.wallet-badge { display:inline-flex; align-items:center; padding:2px 8px; border-radius:999px; background:#ecfdf3; border:1px solid #bbf7d0; color:#15803d; font-size:11px; font-weight:600; line-height:1.4; }
.wallet-mix-badge { display:inline-flex; align-items:center; padding:2px 8px; border-radius:999px; background:#fffbeb; border:1px solid #fde68a; color:#b45309; font-size:11px; font-weight:600; line-height:1.4; }
.summary-wallet-badge { margin-top:8px; width:fit-content; }
.wallet-channel-text { color:#15803d; font-weight:600; }
.wallet-submit-btn { background:#15803d; border-color:#15803d; }
.wallet-submit-btn:hover:not(:disabled) { background:#166534; }
.detail-content h3 { font-size:14px; margin:18px 0 8px; border-top:1px solid var(--border); padding-top:12px; }
.event-list { list-style:none; padding:0; margin:0; }
.event-list li { border-left:2px solid #ececf1; padding:8px 12px; font-size:13px; }
.event-list small { display:block; margin-top:4px; }
@media(max-width:870px) { .refund-layout { grid-template-columns:minmax(0,1fr); } }
</style>
