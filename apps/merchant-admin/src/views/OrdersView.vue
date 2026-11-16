<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { merchantApi, type MerchantOrder } from '../api/merchant'

const route = useRoute()
const loading = ref(true)
const error = ref('')
const orders = ref<MerchantOrder[]>([])
const filter = ref(route.path === '/fulfillment' ? 'awaiting_fulfillment' : 'all')
watch(() => route.path, path => { filter.value = path === '/fulfillment' ? 'awaiting_fulfillment' : 'all' })
const busyId = ref('')
const inputs = ref<Record<string, { carrier: string; tracking: string }>>({})
function shippingForm(id: string) {
  if (!inputs.value[id]) inputs.value[id] = {carrier:'', tracking:''}
  return inputs.value[id]!
}
const labels: Record<string,string> = {
  pending_payment: '待支付', cancelled: '已取消', expired: '已超时',
  awaiting_fulfillment: '待发货', shipped: '配送中', completed: '已完成',
}
const rows = computed(() => filter.value === 'all' ? orders.value : orders.value.filter(x=>x.status === filter.value))
function dateText(value: string) {return new Date(value).toLocaleString('zh-CN', {hour12:false})}
async function load() {
  loading.value = true; error.value = ''
  try {
    orders.value = (await merchantApi.orders()).items
    for(const row of orders.value) {
      if(!inputs.value[row.id]) inputs.value[row.id] = {carrier:'',tracking:''}
    }
  } catch (e) { error.value = e instanceof Error ? e.message : '订单加载失败' }
  finally { loading.value = false }
}
async function ship(row: MerchantOrder) {
  if(busyId.value) return
  const form = inputs.value[row.id]
  if(!form || form.carrier.trim().length < 2 || !/^[A-Za-z0-9-]{4,100}$/.test(form.tracking.trim())) {
    error.value = '请填写物流公司及有效运单号（4–100 位字母、数字或横线）'; return
  }
  if(!window.confirm('确认已交付承运人并录入运单号？发货后不能直接修改运单号。')) return
  busyId.value = row.id; error.value = ''
  try { await merchantApi.shipOrder(row.id,form.carrier.trim(),form.tracking.trim()); await load() }
  catch(e) { error.value = e instanceof Error ? e.message : '发货失败' }
  finally { busyId.value = '' }
}
onMounted(load)
</script>
<template>
  <div class="page-flow fulfillment">
    <div class="page-heading">
      <div><span class="eyebrow">ORDERS · 履约中心</span><h1>{{ route.path === '/fulfillment' ? '配送履约' : '订单管理' }}</h1><p>仅展示当前商家所属店铺的订单；支付状态由服务端微信支付验签结果决定。</p></div>
      <button class="btn" type="button" @click="load">刷新订单</button>
    </div>
    <div class="notice">安全规则：待支付、已取消、已超时的订单禁止发货。只有“待发货”状态可录入真实承运人和运单号。支付/退款对账尚需正式商户环境联调。</div>
    <div class="filters">
      <button v-for="opt in [{key:'all',name:'全部'},{key:'pending_payment',name:'待支付'},{key:'awaiting_fulfillment',name:'待发货'},{key:'shipped',name:'配送中'},{key:'completed',name:'已完成'}]" :key="opt.key" type="button" :class="{selected:filter===opt.key}" @click="filter=opt.key">{{opt.name}}</button>
    </div>
    <div v-if="error" class="alert-error">{{ error }}</div>
    <div v-if="loading" class="empty">正在加载订单…</div>
    <div v-else-if="rows.length===0" class="empty">暂无对应订单。没有真实支付凭据时，新创建的订单将保持“待支付”且不可发货。</div>
    <article v-for="row in rows" :key="row.id" class="order">
      <div class="order-top"><div><strong>{{row.store_name}}</strong><small>子订单 {{row.id.slice(0,8)}} · {{dateText(row.created_at)}}</small></div><span class="status" :class="row.status">{{labels[row.status] || row.status}}</span></div>
      <div v-for="item in row.items" :key="item.product_id" class="line"><span>{{item.name}} · {{item.unit}} × {{item.quantity}}</span><strong>¥{{Number(item.line_total).toFixed(2)}}</strong></div>
      <div class="order-bottom"><strong>小计 ¥{{Number(row.subtotal_amount).toFixed(2)}}</strong><span>订单号 {{row.consumer_order_id.slice(0,8)}}…</span><RouterLink :to="'/orders/'+row.id">查看订单详情与售后 ›</RouterLink></div>
      <div v-if="row.recipient" class="recipient"><strong>收件信息（已核验支付）</strong><div>{{row.recipient.name}} · {{row.recipient.phone}}</div><div>{{row.recipient.address}}</div><div v-if="row.recipient.buyer_note">备注：{{row.recipient.buyer_note}}</div></div>
      <div v-if="row.status==='awaiting_fulfillment'" class="shipment">
        <label>物流公司 <input v-model="shippingForm(row.id).carrier" maxlength="80" placeholder="例如 顺丰速运" /></label>
        <label>运单号 <input v-model="shippingForm(row.id).tracking" maxlength="100" placeholder="字母/数字/横线" /></label>
        <button type="button" class="ship-button" :disabled="!!busyId" @click="ship(row)">{{busyId===row.id?'提交中…':'确认发货'}}</button>
      </div>
      <div v-if="row.status==='shipped'||row.status==='completed'" class="shipment-info">物流：{{row.shipping_carrier}} · {{row.shipping_tracking}} <span v-if="row.status==='completed'"> · 消费者已确认收货</span></div>
    </article>
    <p class="fineprint">本阶段无订单退款/结算操作入口。正式生产前仍需接入微信支付对账、退款和交易类小程序发货管理能力。</p>
  </div>
</template>
<style scoped>
.fulfillment{padding-bottom:35px}
.btn,.filters button{border:1px solid #dbe8dc;border-radius:10px;background:white;padding:11px 18px;color:#235a35;cursor:pointer}
.notice{background:#fff7e7;padding:17px 20px;border-radius:12px;color:#8c6120;font-size:13px;line-height:1.8;margin:15px 0 23px}
.filters{display:flex;gap:9px;flex-wrap:wrap;margin-bottom:18px}.filters .selected{background:#147d42;color:white}
.order{background:white;border:1px solid #e5eee5;border-radius:17px;padding:23px;margin:13px 0;box-shadow:0 8px 24px #19452b0b}
.order-top,.order-bottom,.line{display:flex;align-items:center;justify-content:space-between;gap:15px}
.order-top{border-bottom:1px solid #ebf0e9;padding-bottom:17px;margin-bottom:12px}
.order-top strong{font-size:19px;color:#1a4730}.order-top small{display:block;font-size:12px;color:#869889;margin-top:8px}
.status{border-radius:20px;padding:7px 12px;background:#fff2d8;color:#a26c1b;font-size:12px;font-weight:700}
.status.awaiting_fulfillment{background:#e6f7e9;color:#1c7840}.status.shipped{background:#e5efff;color:#295da4}.status.completed{background:#e0f0e1;color:#287147}
.line{padding:9px 0;font-size:14px;color:#496852}.line strong{color:#e8662b}
.order-bottom{border-top:1px solid #eef2ee;margin-top:10px;padding-top:15px;color:#285a3e}.order-bottom span{font-size:12px;color:#92a194}.order-bottom a{color:#147e42;font-size:13px;text-decoration:none}
.recipient{background:#f5faf4;padding:16px;border-radius:10px;color:#42654c;font-size:13px;line-height:1.8;margin-top:16px}
.shipment{display:flex;gap:12px;flex-wrap:wrap;margin-top:18px;align-items:end}.shipment label{font-size:12px;color:#597b60;display:flex;flex-direction:column;gap:7px}.shipment input{border:1px solid #dbe8dc;border-radius:8px;padding:11px;font-size:14px;min-width:190px}
.ship-button{padding:12px 22px;border:0;background:#0f7e42;color:white;border-radius:10px;cursor:pointer}.ship-button:disabled{opacity:.45}
.shipment-info{margin-top:14px;color:#217a48;font-size:13px}.empty{background:white;padding:55px;text-align:center;color:#91a093;border-radius:16px}.fineprint{color:#a0aea0;font-size:12px;line-height:1.7}
</style>