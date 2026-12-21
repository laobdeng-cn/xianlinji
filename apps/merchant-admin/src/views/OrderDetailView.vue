<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { money } from '../api/catalog'
import AppIcon from '../components/AppIcon.vue'
import ActionConfirmDialog from '../components/ActionConfirmDialog.vue'
import CarrierFields from '../components/CarrierFields.vue'
import { merchantShippingLabels } from '../api/shipping'
import { deliveryWindowLabel, merchantApi, orderStatusLabel, type MerchantOrder, type ReturnAction } from '../api/merchant'
import type { ShipmentBatches } from '../api/productTrace'

const route=useRoute()
const id = String(route.params.id || '')
const returnLink = computed(() => {
  const target = route.query.returnTo
  return typeof target === 'string' && /^\/(?:orders|fulfillment)(?:\?|$)/.test(target) ? target : '/orders'
})
const order=ref<MerchantOrder|null>(null)
const loading=ref(true), busy=ref(false), error=ref(''), success=ref('')
const carrier=ref(''), providerCode=ref(''), tracking=ref(''), eventType=ref('in_transit'), eventText=ref('')
const pickupCodeInput = ref('')
const confirmDialog = ref<InstanceType<typeof ActionConfirmDialog> | null>(null)
const reviewNote=ref(''), shippingError=ref(''), saleError=ref('')
const returnAddress = ref({ recipient:'', phone:'', detail:'' })
const inspectionNote = ref('')
const shipmentBlocked = computed(() => !!order.value?.shipment_blocked)
const isPickupOrder = computed(() => order.value?.fulfillment_mode === 'pickup')
const isPaidOrder = computed(() => !!order.value && !['pending_payment', 'expired', 'cancelled'].includes(order.value.status))
const canVerifyPickup = computed(() => isPickupOrder.value && order.value?.status === 'awaiting_fulfillment' && !shipmentBlocked.value && !order.value?.pickup_verified_at)
const paymentMethodMeta = computed(() => {
  const method = order.value?.payment_method
  if (method === 'wallet') return { label: '储值余额支付', cls: 'wallet' }
  if (method === 'wallet_wechat') return { label: '储值+微信', cls: 'wallet-mix' }
  return null
})
const reconciliation = computed(() => order.value?.reconciliation ?? null)
const pickedBatches = ref<ShipmentBatches>({})
function centsMoney(cents: number, isDeduction = false): string {
  const value = Math.round(cents)
  const negative = value < 0 || (isDeduction && value > 0)
  const abs = Math.abs(value)
  const amount = `${Math.floor(abs / 100)}.${String(abs % 100).padStart(2, '0')}`
  return `${negative ? '-' : ''}${money(amount)}`
}
const traceLines = computed(() => order.value?.items.filter(item => item.fulfillment_quantity > 0 && item.available_batches?.length) || [])
function updateBatch(lineId: string, batchId: string, event: Event) {
  const qty = Number((event.target as HTMLInputElement).value)
  const batches = { ...pickedBatches.value[lineId] }
  if (Number.isInteger(qty) && qty > 0) batches[batchId] = qty
  else delete batches[batchId]
  pickedBatches.value[lineId] = batches
}
const saleNames:Record<string,string>={requested:'待商家审核',awaiting_return:'待买家寄回',return_in_transit:'待签收退货',
 return_received:'待验货',approved_pending_refund:'审核通过 · 待退款',rejected:'售后未通过'}
const saleEventNames: Record<string, string> = {
  requested: '消费者提交申请', approved_pending_refund: '商家同意售后', rejected: '商家驳回申请',
  awaiting_return: '商家同意退货', return_in_transit: '买家已提交寄回运单', return_received: '商家已签收',
}
const refundNames:Record<string,string>={
 submitting:'退款申请提交中，待查单',processing:'微信已受理，等待实际退款结果',
 succeeded:'微信已确认退款成功',closed:'退款已关闭',
 abnormal:'退款异常，需平台处理',verification_required:'退款结果未确认，需平台核查',
}

const eventTypes=[{key:'picked_up',label:'承运人揽件'},{key:'in_transit',label:'运输途中'},
 {key:'out_for_delivery',label:'派送中'},{key:'delivery_attempted',label:'派送未成功'}]
function time(s:string){return new Date(s).toLocaleString('zh-CN',{hour12:false,timeZone:'Asia/Shanghai'})}
async function load(){
 loading.value=true;error.value=''
 try{
  order.value=await merchantApi.orderDetail(id)
  const rawCode = order.value.pickup_code || ''
  pickupCodeInput.value = rawCode && !rawCode.includes('*') ? rawCode : ''
 }
 catch(e){error.value=e instanceof Error?e.message:'订单加载失败'}
 finally{loading.value=false}
}
async function verifyPickupOrder(){
 if(!order.value||busy.value||loading.value||!canVerifyPickup.value)return
 const code = pickupCodeInput.value.trim().toUpperCase()
 if (code.length < 4 || code.includes('*')) {
   shippingError.value = '请先向会员核对并输入完整的自提核销码（如 ZT-XXXXXX）'
   return
 }
 const accepted = await confirmDialog.value?.ask({
   title: '确认核销自提订单',
   description: `请核对核销码 ${code} 与提货人信息，确认已完成现场自提交付？`,
   action: '确认核销',
 })
 if (!accepted) return
 busy.value=true;shippingError.value='';success.value=''
 try{
   await merchantApi.verifyMerchantPickupOrder(id, code)
   await load()
   success.value = `已核销自提订单：${code}`
 } catch(e){
   shippingError.value = e instanceof Error ? e.message : '自提核销失败'
 } finally {
   busy.value = false
 }
}
async function sendShipment(){
 if(!order.value||busy.value||loading.value||shipmentBlocked.value)return
 const localDelivery = !!order.value.delivery_slot
 if (!localDelivery && order.value.wechat_shipping_enabled && !providerCode.value) {
   shippingError.value = '请选择微信支持的快递公司。'
   return
 }
 if(!localDelivery && (carrier.value.trim().length<2||!/^[A-Za-z0-9-]{4,100}$/.test(tracking.value.trim()))){shippingError.value='请填写承运人和有效运单号';return}
 const invalidBatch = traceLines.value.find(item => Object.values(pickedBatches.value[item.id] || {}).reduce((sum, qty) => sum + qty, 0) !== item.fulfillment_quantity)
 if (invalidBatch) { shippingError.value = `「${invalidBatch.name}」的批次数量须合计 ${invalidBatch.fulfillment_quantity}。`; return }
 const accepted = await confirmDialog.value?.ask({
   title: localDelivery ? '确认开始配送' : '确认录入发货',
   description: localDelivery ? '已出发配送后再确认。消费者可以在订单中查看配送进度。' : `将记录 ${carrier.value.trim()} · ${tracking.value.trim()}，并同步订单的配送状态。`,
   action: localDelivery ? '确认配送' : '确认发货',
 })
 if (!accepted) return
 busy.value=true;shippingError.value=''
 try{await merchantApi.shipOrder(id, localDelivery ? '商家配送' : carrier.value.trim(), localDelivery ? undefined : tracking.value.trim(), providerCode.value || undefined, pickedBatches.value);await load();success.value=localDelivery ? '已记录开始配送' : '已记录发货'}
 catch(e){shippingError.value=e instanceof Error?e.message:'发货失败'}
 finally{busy.value=false}
}
async function progress(){
 if(busy.value||loading.value||eventText.value.trim().length<4)return
 busy.value=true;shippingError.value=''
 try{await merchantApi.addLogisticsEvent(id,eventType.value,eventText.value.trim());eventText.value='';await load();success.value='商家物流节点已记录（非快递公司实时轨迹）'}
 catch(e){shippingError.value=e instanceof Error?e.message:'物流节点保存失败'}
 finally{busy.value=false}
}
async function review(decision:'approved'|'rejected'){
 const sale=order.value?.after_sale
 if(!sale||busy.value||loading.value)return
 if(reviewNote.value.trim().length<5){saleError.value='审核意见至少 5 个字';return}
 const approved = decision === 'approved'
 const returning = approved && sale.kind === 'return_refund'
 const address = returnAddress.value
 if (returning && (address.recipient.trim().length < 2 || !/^[0-9+() -]{7,24}$/.test(address.phone.trim()) || address.detail.trim().length < 8)) {
   saleError.value = '请填写有效的退货收件人、联系电话和详细地址。'
   return
 }
 const accepted = await confirmDialog.value?.ask({
   title: approved ? '同意售后申请' : '驳回售后申请',
   description: returning ? `买家将按所填地址寄回。签收并且完成验货后才能处理 ${money(sale.requested_amount)} 的退款。`
     : approved ? `申请金额 ${money(sale.requested_amount)}。同意后交由平台核对并处理退款。` : '驳回后，消费者可以在订单详情查看审核意见。',
   action: approved ? '确认同意' : '确认驳回',
   destructive: !approved,
 })
 if (!accepted) return
 busy.value=true;saleError.value=''
 try {
  await merchantApi.reviewAfterSale(sale.id,decision,reviewNote.value.trim(),returning ? address : undefined)
  reviewNote.value=''
  returnAddress.value = { recipient:'', phone:'', detail:'' }
  await load()
  success.value = returning ? '已同意退货，等待买家寄回' : approved ? '已同意售后，等待退款处理' : '已驳回并留存审核记录'
 }
 catch(e){saleError.value=e instanceof Error?e.message:'审核失败'}
 finally{busy.value=false}
}
async function finishReturn(caseId: string, action: ReturnAction) {
  if (busy.value || loading.value) return
  const note = action === 'receive' ? undefined : inspectionNote.value.trim()
  if (note !== undefined && note.length < 5) { saleError.value = '请填写至少 5 个字的验货结论'; return }
  const actions = { receive:'确认签收', accept:'验货通过', reject:'验货未通过' }
  const confirmed = await confirmDialog.value?.ask({ title: actions[action], action: actions[action],
    description: action === 'receive' ? '请在实际收到该退货包裹后确认。' : `验货结论将留在售后记录。${action === 'accept' ? '平台随后可处理退款。' : ''}`,
    destructive: action === 'reject' })
  if (!confirmed) return
  busy.value = true
  saleError.value = ''
  try {
    await merchantApi.processReturn(caseId, action, note)
    inspectionNote.value = ''
    await load()
    success.value = '已记录' + actions[action]
  } catch (e) { saleError.value = e instanceof Error ? e.message : '退货处理失败' }
  finally { busy.value = false }
}
async function moreSales() {
 const current = order.value
 if (!current || loading.value || busy.value) return
 busy.value = true
 saleError.value = ''
 try {
  const history = await merchantApi.orderAfterSales(id, current.after_sales.length)
  const seen = new Set(current.after_sales.map(sale => sale.id))
  current.after_sales.push(...history.items.filter(sale => !seen.has(sale.id)))
  current.after_sale_count = history.total
 } catch (e) {
  saleError.value = e instanceof Error ? e.message : '读取售后失败'
 } finally { busy.value = false }
}
async function refreshReturnTrack(caseId: string) {
 if (busy.value || loading.value) return
 busy.value = true
 saleError.value = ''
 success.value = ''
 try {
  const res = await merchantApi.refreshReturnTracking(caseId)
  if (order.value) {
   const target = order.value.after_sales.find(item => item.id === caseId)
   if (target) target.return_tracking = res.items
  }
  const labels: Record<string, string> = {
   updated: '退货寄回物流轨迹已更新',
   recent: '5 分钟内已查询，请稍后再试',
   manual: '暂未接入快递自动查询，请以承运商官网为准',
   unavailable: '承运商查询暂不可用，请稍后重试',
  }
  success.value = labels[res.refresh] || '已刷新退货物流'
 } catch (e) {
  saleError.value = e instanceof Error ? e.message : '刷新退货物流失败'
 } finally { busy.value = false }
}
onMounted(load)
</script>
<template>
  <main class="detail-page page-flow">
    <header class="page-heading detail-heading">
      <div>
        <RouterLink :to="returnLink" class="text-link back-link">‹ 返回订单列表</RouterLink>
        <h1>订单详情</h1>
        <p class="heading-meta">
          <span class="order-code">子订单 {{ id.slice(0, 8) }}</span>
          <span v-if="order">{{ time(order.created_at) }}</span>
        </p>
      </div>
      <button type="button" class="outline-button" :disabled="loading || busy" @click="load"><AppIcon name="refresh" :size="16" />刷新</button>
    </header>

    <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
    <p v-if="success" class="success-notice" role="status">{{ success }}</p>
    <div v-if="loading && !order" class="panel state-placeholder">正在加载订单…</div>
    <template v-else-if="order">
      <section class="order-status-banner" aria-label="订单当前状态">
        <span class="order-status-emblem"><AppIcon :name="isPickupOrder ? 'location' : 'truck'" :size="23" /></span>
        <div>
          <strong>当前状态</strong>
          <span :class="['workflow-status', order.status]">{{ orderStatusLabel(order.status) }}</span>
          <span v-if="isPickupOrder" class="order-tag pickup">本地自提</span>
          <span v-if="paymentMethodMeta" :class="['order-tag', paymentMethodMeta.cls]">{{ paymentMethodMeta.label }}</span>
          <p>{{ order.store_name }} · {{ time(order.created_at) }}</p>
        </div>
        <div class="status-total"><span>应付金额</span><strong>{{ money(order.charge_amount) }}</strong></div>
      </section>
      <div class="detail-layout" :class="{ 'sale-first': order.after_sale?.status === 'requested' }">
      <section class="panel detail-panel order-overview">
        <header class="detail-panel-heading"><AppIcon name="bag" :size="19" /><h2>商品清单</h2><span class="overview-store">{{ order.store_name }}</span></header>
        <div v-for="item in order.items" :key="item.id" class="item">
          <div>
            <strong>{{ item.name }}<template v-if="item.spec_label"> · {{ item.spec_label }}</template></strong>
            <small>{{ item.unit }} × {{ item.quantity }}<template v-if="item.sku"> · SKU {{ item.sku }}</template></small>
            <small v-if="item.fulfillment_quantity !== item.quantity">实际{{ order.status === 'awaiting_fulfillment' ? '待发' : '已发' }} {{ item.fulfillment_quantity }} {{ item.unit }}</small>
            <small v-for="batch in item.trace_batches" :key="batch.id">发货批次 {{ batch.code }} · {{ batch.quantity }} 件 · {{ batch.origin }}</small>
          </div>
          <strong>{{ money(item.line_total) }}</strong>
        </div>
        <section v-if="reconciliation" class="reconciliation" aria-label="本店收退款核对摘要">
          <h3>本店收退款核对摘要</h3>
          <dl class="amounts reconciliation-amounts">
            <div><dt>原价商品总额</dt><dd>{{ centsMoney(reconciliation.goods_cents) }}</dd></div>
            <div><dt>优惠券抵扣</dt><dd>{{ centsMoney(reconciliation.coupon_cents, true) }}</dd></div>
            <div><dt>积分抵扣</dt><dd>{{ centsMoney(reconciliation.points_cents, true) }}</dd></div>
            <div><dt>配送费</dt><dd>{{ centsMoney(reconciliation.delivery_cents) }}</dd></div>
            <div class="reconciliation-charged"><dt>本店应付</dt><dd>{{ centsMoney(reconciliation.charged_cents) }}</dd></div>
            <div class="reconciliation-split"><dt>已收</dt><dd>{{ centsMoney(reconciliation.paid_cents) }}</dd></div>
            <div><dt>已核实退款</dt><dd>{{ centsMoney(reconciliation.refunded_cents, true) }}</dd></div>
            <div v-if="(reconciliation.wechat_refunded_cents || 0) > 0 && (reconciliation.wallet_refunded_cents || 0) > 0">
              <dt>其中微信退回 / 储值退回</dt>
              <dd>{{ centsMoney(reconciliation.wechat_refunded_cents || 0, true) }} / {{ centsMoney(reconciliation.wallet_refunded_cents || 0, true) }}</dd>
            </div>
            <div v-if="reconciliation.pending_refunds > 0" class="reconciliation-pending">
              <dt>待核实退款</dt><dd>{{ reconciliation.pending_refunds }} 笔{{ (reconciliation.pending_refund_cents || 0) > 0 ? `（${centsMoney(reconciliation.pending_refund_cents || 0)}）` : '' }}</dd>
            </div>
            <div class="total" :class="{ negative: reconciliation.net_cents < 0 }">
              <dt>收款净额</dt><dd>{{ centsMoney(reconciliation.net_cents) }}</dd>
            </div>
          </dl>
          <p v-if="reconciliation.needs_review" class="shipment-sync paused reconciliation-alert" role="status">
            账有差异需核对：请核对本店收款与已核实退款记录。
          </p>
          <p class="hint reconciliation-note">仅汇总本店收款与已核实退款，非商家结算划款。</p>
        </section>
        <dl v-else class="amounts">
          <div v-if="order.delivery_slot"><dt>商品金额</dt><dd>{{ money(order.subtotal_amount) }}</dd></div>
          <div v-if="order.delivery_slot"><dt>配送费</dt><dd>{{ money(order.delivery_fee) }}</dd></div>
          <div v-if="order.wallet_applied_cents && order.wallet_applied_cents > 0"><dt>储值余额抵扣</dt><dd class="wallet-deduction">{{ centsMoney(order.wallet_applied_cents, true) }}</dd></div>
          <div class="total"><dt>应付金额</dt><dd>{{ money(order.charge_amount) }}</dd></div>
        </dl>
        <p v-if="reconciliation && order.wallet_applied_cents && order.wallet_applied_cents > 0" class="wallet-note">
          其中储值余额支付抵扣 <strong>{{ centsMoney(order.wallet_applied_cents) }}</strong>
          <span v-if="paymentMethodMeta">（{{ paymentMethodMeta.label }}）</span>
        </p>
        <details class="identifiers">
          <summary>查看订单编号</summary>
          <p>子订单 {{ id }}</p><p>主订单 {{ order.consumer_order_id }}</p>
        </details>
        <div v-if="order.live_sources?.length" class="live-sources">
          <strong>直播来源</strong>
          <RouterLink v-for="source in order.live_sources" :key="source.id" class="text-link" :to="{ path: '/orders', query: { live: source.id } }">{{ source.title }}</RouterLink>
        </div>
      </section>

      <section class="panel detail-panel fulfillment-panel">
        <header class="detail-panel-heading"><AppIcon :name="isPickupOrder ? 'location' : 'truck'" :size="19" /><h2>{{ isPickupOrder ? '本地自提核销' : '配送履约' }}</h2></header>
        <template v-if="isPickupOrder">
          <div class="pickup-card">
            <h3>自提点信息</h3>
            <dl class="shipment-facts">
              <div><dt>自提点</dt><dd><strong>{{ order.pickup_point_name || '—' }}</strong></dd></div>
              <div v-if="order.pickup_point_address"><dt>自提地址</dt><dd>{{ order.pickup_point_address }}</dd></div>
              <div v-if="order.pickup_hours"><dt>自提时段</dt><dd>{{ order.pickup_hours }}</dd></div>
              <div v-if="isPaidOrder && order.pickup_code"><dt>自提核销码</dt><dd><code class="pickup-code-pill">{{ order.pickup_code }}</code></dd></div>
              <div v-if="order.pickup_verified_at"><dt>核销时间</dt><dd>{{ time(order.pickup_verified_at) }}</dd></div>
            </dl>
          </div>
          <div v-if="order.recipient" class="address">
            <h3>提货人信息</h3><p>{{ order.recipient.name }} · {{ order.recipient.phone }}</p>
            <p v-if="order.recipient.buyer_note" class="hint">买家备注 {{ order.recipient.buyer_note }}</p>
          </div>
          <form v-if="canVerifyPickup" class="action-form" @submit.prevent="verifyPickupOrder">
            <h3>核销自提</h3>
            <label class="form-field">自提核销码（必填，请向提货人核对完整核销码）
              <input v-model="pickupCodeInput" maxlength="32" placeholder="请输入买家出示的完整核销码，如 ZT-XXXXXX" :disabled="busy || loading" />
            </label>
            <p class="hint">核对买家提供的核销码与提货人身份后点击核销。</p>
            <p v-if="shippingError" class="alert-error" role="alert">{{ shippingError }}</p>
            <button class="primary-button verify-pickup-btn" :disabled="busy || loading" type="submit">{{ busy ? '核销中…' : '核销自提' }}</button>
          </form>
          <p v-else-if="order.status === 'awaiting_fulfillment' && shipmentBlocked" class="shipment-sync paused">
            {{ order.items.some(item => item.fulfillment_quantity > 0) ? '售后处理中，核销已暂停。' : '所有商品均已退款，无需核销。' }}
          </p>
        </template>
        <template v-else>
        <div v-if="order.recipient" class="address">
          <h3>收货信息</h3><p>{{ order.recipient.name }} · {{ order.recipient.phone }}</p>
          <p>{{ order.recipient.address }}</p><p v-if="order.recipient.buyer_note" class="hint">买家备注 {{ order.recipient.buyer_note }}</p>
        </div>
        <p v-else class="hint">支付确认后可查看收货信息和录入发货。</p>

        <p v-if="order.delivery_slot" class="shipment-sync">预约配送 {{ deliveryWindowLabel(order.delivery_slot) }}（北京时间）</p>
        <p v-if="order.shipment_reminded_at && order.status === 'awaiting_fulfillment'" class="shipment-sync">买家已催发货 · {{ time(order.shipment_reminded_at) }}</p>
        <p v-if="order.wechat_shipping?.status && order.wechat_shipping.status !== 'disabled'" class="shipment-sync">
          微信发货同步 · {{ merchantShippingLabels[order.wechat_shipping.status] }}
          <template v-if="order.wechat_shipping.synced_at"> · {{ time(order.wechat_shipping.synced_at) }}</template>
        </p>

        <form v-if="order.status === 'awaiting_fulfillment' && !shipmentBlocked" class="action-form" @submit.prevent="sendShipment">
          <h3>{{ order.delivery_slot ? '开始配送' : '录入运单' }}</h3>
          <div v-if="!order.delivery_slot" class="field-grid">
            <CarrierFields :official="order.wechat_shipping_enabled" :disabled="busy || loading"
              v-model:carrier="carrier" v-model:provider-code="providerCode" v-model:tracking="tracking" />
          </div>
          <fieldset v-for="item in traceLines" :key="item.id" class="batch-fields">
            <legend>{{ item.name }} · 待发 {{ item.fulfillment_quantity }} 件</legend>
            <label v-for="batch in item.available_batches" :key="batch.id">
              {{ batch.code }} · {{ batch.origin }}
              <input type="number" min="0" :max="item.fulfillment_quantity" step="1" :value="pickedBatches[item.id]?.[batch.id] || ''"
                :aria-label="'批次 ' + batch.code + ' 的发货数量'" :disabled="busy || loading" @input="updateBatch(item.id, batch.id, $event)" />
            </label>
          </fieldset>
          <p class="hint">{{ order.delivery_slot ? '出发配送后确认，消费者可查看配送进度。' : '请在交付承运人后确认。' }}</p>
          <p v-if="shippingError" class="alert-error" role="alert">{{ shippingError }}</p>
          <button class="primary-button" :disabled="busy || loading" type="submit">{{ busy ? '提交中…' : order.delivery_slot ? '开始配送' : '确认发货' }}</button>
        </form>
        <p v-else-if="order.status === 'awaiting_fulfillment' && shipmentBlocked" class="shipment-sync paused">
          {{ order.items.some(item => item.fulfillment_quantity > 0) ? '售后处理中，发货已暂停。' : '所有商品均已退款，无需发货。' }}
        </p>
        <dl v-if="order.shipping_carrier" class="shipment-facts">
          <div><dt>物流公司</dt><dd>{{ order.shipping_carrier }}</dd></div>
          <div v-if="order.shipping_tracking"><dt>运单号</dt><dd>{{ order.shipping_tracking }}</dd></div>
        </dl>
        <h3 class="timeline-heading">配送记录</h3>
        <ol v-if="order.logistics.length" class="timeline">
          <li v-for="event in order.logistics" :key="event.id"><strong>{{ event.description }}</strong>
            <small>{{ time(event.created_at) }} · {{ event.source === 'customer_confirmation' ? '消费者确认' : '商家记录' }}</small></li>
        </ol>
        <p v-else class="hint">暂无配送记录。</p>
        <form v-if="order.status === 'shipped'" class="action-form" @submit.prevent="progress">
          <div class="field-grid">
            <label class="form-field">配送节点 <select v-model="eventType" :disabled="busy || loading"><option v-for="type in eventTypes" :key="type.key" :value="type.key">{{ type.label }}</option></select></label>
            <label class="form-field">节点说明 <input v-model="eventText" maxlength="200" placeholder="4–200 字" :disabled="busy || loading" /></label>
          </div>
          <p v-if="shippingError" class="alert-error" role="alert">{{ shippingError }}</p>
          <button class="outline-button" type="submit" :disabled="busy || loading || eventText.trim().length < 4">记录节点</button>
        </form>
        </template>
      </section>

      <section class="panel detail-panel sale-panel">
        <header class="detail-panel-heading"><AppIcon name="refresh" :size="19" /><h2>退款售后</h2></header>
        <article v-for="sale in order.after_sales" :key="sale.id" class="sale-case">
          <div class="sale-heading">
            <span :class="['workflow-status', sale.refund?.status ?? sale.status]">{{ sale.refund ? refundNames[sale.refund.status] : saleNames[sale.status] }}</span>
            <span>申请退款 <strong>{{ money(sale.requested_amount) }}</strong></span>
          </div>
          <ul v-if="sale.items.length" class="sale-items">
            <li v-for="line in sale.items" :key="line.order_item_id">
              <span>{{ line.name }} × {{ line.quantity }} {{ line.unit }}</span><strong>{{ money(line.amount) }}</strong>
            </li>
          </ul>
          <p v-else class="hint">整笔店铺订单退款</p>
          <dl class="sale-facts">
            <div><dt>售后类型</dt><dd>{{ sale.kind === 'return_refund' ? '退货退款' : '仅退款' }}</dd></div>
            <div><dt>申请原因</dt><dd>{{ sale.reason }}</dd></div>
            <div v-if="sale.review_note"><dt>审核意见</dt><dd>{{ sale.review_note }}</dd></div>
            <div v-if="sale.return_address"><dt>退货地址</dt><dd>{{ sale.return_address.recipient }} · {{ sale.return_address.phone }} · {{ sale.return_address.detail }}</dd></div>
            <div v-if="sale.return_waybill"><dt>寄回运单</dt><dd>{{ sale.return_waybill.carrier }} · {{ sale.return_waybill.number }}
              <button type="button" class="text-link return-track-btn" :disabled="busy || loading" @click="refreshReturnTrack(sale.id)">刷新退货物流</button>
            </dd></div>
          </dl>
          <ol v-if="sale.return_tracking?.length" class="timeline return-track-list">
            <li v-for="ev in sale.return_tracking" :key="ev.id"><strong>{{ ev.description }}</strong>
              <small>{{ time(ev.created_at) }} · 承运商轨迹</small></li>
          </ol>
          <dl v-if="sale.refund" class="refund-result">
            <div><dt>退款金额</dt><dd><strong>{{ money(sale.refund.amount) }}</strong></dd></div>
            <div><dt>退款单号</dt><dd>{{ sale.refund.out_refund_no }}</dd></div>
            <div v-if="sale.refund.verified_at"><dt>{{ order.payment_method === 'wallet' ? '退款到账时间' : '微信确认时间' }}</dt><dd>{{ time(sale.refund.verified_at) }}</dd></div>
            <div v-if="sale.refund.exception_code"><dt>核查代码</dt><dd>{{ sale.refund.exception_code }}</dd></div>
          </dl>
          <p v-else-if="sale.status === 'approved_pending_refund'" class="shipment-sync">
            {{ order.payment_method === 'wallet' ? '等待平台将退款原路退回买家储值钱包。' : '等待平台发起微信退款。' }}
          </p>
          <div v-if="sale.id === order.after_sale?.id && sale.status === 'requested'" class="action-form">
            <label class="form-field">审核意见 <textarea v-model="reviewNote" maxlength="500" rows="3" placeholder="填写至少 5 个字" :disabled="busy || loading" /></label>
            <template v-if="sale.kind === 'return_refund'">
              <p class="hint">同意退货时，请填写买家寄回商品使用的地址。</p>
              <label class="form-field">退货收件人 <input v-model="returnAddress.recipient" maxlength="40" :disabled="busy || loading" /></label>
              <label class="form-field">联系电话 <input v-model="returnAddress.phone" type="tel" maxlength="24" :disabled="busy || loading" /></label>
              <label class="form-field">寄回地址 <input v-model="returnAddress.detail" maxlength="240" :disabled="busy || loading" /></label>
            </template>
            <p v-else class="hint">同意后交由平台处理退款。</p>
            <div class="decision-actions">
              <button type="button" class="outline-button" :disabled="busy || loading" @click="review('rejected')">驳回申请</button>
              <button type="button" class="primary-button" :disabled="busy || loading" @click="review('approved')">同意售后</button>
            </div>
          </div>
          <button v-if="sale.status === 'return_in_transit'" type="button" class="primary-button" :disabled="busy || loading" @click="finishReturn(sale.id,'receive')">确认已签收</button>
          <div v-if="sale.status === 'return_received'" class="action-form">
            <label class="form-field">验货结论 <textarea v-model="inspectionNote" maxlength="500" rows="3" :disabled="busy || loading" /></label>
            <div class="decision-actions">
              <button type="button" class="outline-button" :disabled="busy || loading" @click="finishReturn(sale.id,'reject')">验货未通过</button>
              <button type="button" class="primary-button" :disabled="busy || loading" @click="finishReturn(sale.id,'accept')">验货通过</button>
            </div>
          </div>
          <h3 class="timeline-heading">售后记录</h3>
          <ol class="timeline">
            <li v-for="event in sale.events" :key="event.id"><strong>{{ saleEventNames[event.action] || event.action }}</strong>
              <small>{{ time(event.created_at) }}<template v-if="event.note"> · {{ event.note }}</template></small></li>
          </ol>
        </article>
        <p v-if="!order.after_sales.length" class="hint">此订单暂无售后申请。</p>
        <p v-if="saleError" class="alert-error" role="alert">{{ saleError }}</p>
        <button v-if="order.after_sales.length < order.after_sale_count" type="button" class="outline-button" :disabled="busy || loading" @click="moreSales">查看更多售后</button>
      </section>
    </div>
    <ActionConfirmDialog ref="confirmDialog" />
    </template>
  </main>
</template>

<style scoped>
.batch-fields { display:grid; gap:8px; min-width:0; border:1px solid #ececf1; border-radius:10px; }
.batch-fields label { display:flex; align-items:center; flex-wrap:wrap; justify-content:space-between; gap:8px; }
.batch-fields input { width:82px; }
.order-status-banner { display:flex; align-items:center; gap:11px; padding:13px 16px; background:#f8f4e7; border:1px solid #ece5d3; border-radius:11px; }
.order-status-banner strong { font-size:15px; color:#dc2430; }
.order-status-banner .workflow-status { margin-left:9px; }
.order-tag { display:inline-flex; align-items:center; margin-left:8px; padding:2px 8px; border-radius:999px; font-size:12px; font-weight:600; border:1px solid transparent; vertical-align:middle; }
.order-tag.pickup { background:#eff6ff; color:#1d4ed8; border-color:#bfdbfe; }
.order-tag.wallet { background:#ecfdf3; color:#15803d; border-color:#bbf7d0; }
.order-tag.wallet-mix { background:#fffbeb; color:#b45309; border-color:#fde68a; }
.pickup-card { background:#eff6ff; border:1px solid #bfdbfe; border-radius:8px; padding:12px 14px; margin:12px 0; }
.pickup-card h3 { margin:0 0 8px; color:#1e40af; }
.pickup-code-pill { font-family:ui-monospace,SFMono-Regular,monospace; font-size:14px; font-weight:700; color:#1d4ed8; background:#fff; border:1px solid #bfdbfe; padding:2px 8px; border-radius:6px; letter-spacing:0.5px; }
.verify-pickup-btn { background:#15803d; border-color:#15803d; }
.verify-pickup-btn:hover:not(:disabled) { background:#166534; }
.wallet-deduction { color:#15803d; font-weight:600; }
.wallet-note { margin:8px 0 0; padding:8px 10px; border-radius:7px; background:#ecfdf3; border:1px solid #bbf7d0; color:#15803d; font-size:12px; }
.order-status-banner p { margin:4px 0 0; color:var(--muted); font-size:12px; }
.order-status-emblem { display:grid; place-items:center; width:44px; height:44px; flex:none; background:#f3e5c8; color:#85542b; border-radius:9px; }
.status-total { margin-left:auto; text-align:right; }
.status-total span { display:block; color:var(--muted); font-size:12px; }
.status-total strong { font-size:19px; font-variant-numeric:tabular-nums; white-space:nowrap; }

.detail-page { padding:30px; max-width:1100px; margin:auto; color:var(--ink); }
.detail-heading p { margin:6px 0 0; }
.back-link { display:inline-flex; margin-bottom:9px; }
.heading-meta,.detail-panel-heading,.decision-actions { display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
.order-code { font-variant-numeric: tabular-nums; }
.detail-layout { display:grid; grid-template-columns:minmax(0,.85fr) minmax(0,1.15fr); gap:16px; align-items:start; }
.detail-panel { padding:19px; }
.detail-panel h2,.detail-panel h3 { margin:0; color:var(--ink); }
.detail-panel h2 { font-size:17px; }
.detail-panel h3 { font-size:13px; margin:14px 0 8px; }
.detail-panel-heading { border-bottom:1px solid var(--border); padding-bottom:13px; color:var(--merchant-accent); }
.overview-store { margin-left: auto; color: var(--muted); font-size: 12px; overflow-wrap: anywhere; }
.sale-panel { grid-column:1 / -1; }
.sale-case { padding: 14px 0; }
.sale-case + .sale-case { border-top: 1px solid var(--border); }
.sale-items { list-style: none; margin: 8px 0; padding: 0; }
.sale-items li { display: flex; justify-content: space-between; gap: 12px; padding: 8px 0; border-bottom: 1px solid var(--border); font-size: 13px; }
.sale-first .sale-panel { grid-column:2; grid-row:1; }
.sale-first .fulfillment-panel { grid-column:1 / -1; }
.item,.amounts>div,.sale-heading { display:flex; align-items:start; justify-content:space-between; gap:12px; }
.item { padding:10px 0; border-bottom:1px solid var(--border); font-size:13px; }
.item strong { overflow-wrap:anywhere; }
.item small { display:block; margin-top:5px; color:var(--muted); }
.amounts { margin:12px 0; color:var(--muted); font-size:13px; }
.amounts>div { margin:8px 0; }
.amounts dd,.sale-facts dd { margin:0; }
.total { font-weight:800; color:var(--ink); background:#f4f6fc; border-radius:7px; padding:9px 10px; align-items:center; }
.total dd { font-size:18px; font-variant-numeric:tabular-nums; }
.reconciliation { margin:12px 0; }
.reconciliation h3 { margin:0 0 8px; }
.reconciliation-amounts { margin:0; }
.reconciliation-amounts > div { flex-wrap:wrap; }
.reconciliation-amounts dd { font-variant-numeric:tabular-nums; white-space:nowrap; }
.reconciliation-amounts > .reconciliation-charged { color:var(--ink); font-weight:700; }
.reconciliation-amounts > .reconciliation-split { border-top:1px dashed var(--border); padding-top:8px; margin-top:10px; }
.reconciliation-amounts > .reconciliation-pending { color:#774d24; font-weight:600; }
.reconciliation-amounts > .total.negative dd { color:#dc2430; }
.shipment-sync.reconciliation-alert { margin:10px 0 8px; }
.reconciliation-note { margin:8px 0 0; }
.hint,.identifiers { font-size:12px; line-height:1.65; color:var(--muted); }
.identifiers summary { cursor:pointer; color:var(--merchant-accent); }
.identifiers p { overflow-wrap:anywhere; margin:6px 0 0; }
.address,.shipment-sync,.refund-result { background:#f3f6fd; border-radius:7px; padding:11px 13px; margin:12px 0; font-size:13px; overflow-wrap:anywhere; }
.address h3 { margin-top:0; }
.address p { margin:5px 0 0; }
.refund-result,.shipment-facts { display: grid; gap: 7px; font-size: 13px; }
.refund-result > div,.shipment-facts > div { display: grid; gap: 8px; grid-template-columns: 84px minmax(0,1fr); }
.refund-result dt,.shipment-facts dt { color: var(--muted); }
.refund-result dd,.shipment-facts dd { margin: 0; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.shipment-sync.paused { background:#f9eedb; color:#774d24; }
.action-form { margin-top:12px; }
.field-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:9px; }
.field-grid :deep(.provider-error) { grid-column:1 / -1; }
.action-form>button { margin-top:8px; }
.action-form textarea { resize:vertical; }
.timeline-heading { border-top:1px solid var(--border); padding-top:12px; }
.timeline { list-style:none; margin:0; padding:0; }
.timeline li { position:relative; border-left:2px solid #d7e1f7; margin:0 0 0 5px; padding:7px 12px; font-size:13px; overflow-wrap:anywhere; }
.timeline li::before { content:''; position:absolute; inset:13px auto auto -4px; width:6px; height:6px; border-radius:50%; background:#7995d8; }
.timeline small { display:block; color:var(--muted); margin-top:4px; }
.sale-heading { align-items:center; font-size:13px; margin:0 0 12px; overflow-wrap:anywhere; }
.sale-facts { display:grid; gap:8px; font-size:13px; }
.sale-facts>div { display:grid; grid-template-columns:68px 1fr; gap:8px; }
.sale-facts dt { color:var(--muted); }
.sale-facts dd { overflow-wrap:anywhere; }
.live-sources { display:flex; gap:12px; align-items:center; flex-wrap:wrap; margin:12px 0; font-size:13px; }
@media(max-width:940px) {
  .detail-layout { grid-template-columns:minmax(0,1fr); }
  .sale-first .sale-panel { grid-column:1; grid-row:2; }
}
@media(max-width:420px) { .field-grid { grid-template-columns:minmax(0,1fr); } }
</style>
