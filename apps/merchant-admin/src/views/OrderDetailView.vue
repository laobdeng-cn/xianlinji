<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { merchantApi, type MerchantOrder } from '../api/merchant'

const route=useRoute()
const id=String(route.params.id||'')
const order=ref<MerchantOrder|null>(null)
const loading=ref(true), busy=ref(false), error=ref(''), success=ref('')
const carrier=ref(''), tracking=ref(''), eventType=ref('in_transit'), eventText=ref('')
const reviewNote=ref('')
const names:Record<string,string>={pending_payment:'待支付',cancelled:'已取消',expired:'已超时',
 awaiting_fulfillment:'待发货',shipped:'配送中',completed:'已完成'}
const saleNames:Record<string,string>={requested:'待商家审核',approved_pending_refund:'审核同意 · 待真实退款',rejected:'审核驳回'}
const eventTypes=[{key:'picked_up',label:'承运人揽件'},{key:'in_transit',label:'运输途中'},
 {key:'out_for_delivery',label:'派送中'},{key:'delivery_attempted',label:'派送未成功'}]
function time(s:string){return new Date(s).toLocaleString('zh-CN',{hour12:false})}
async function load(){
 loading.value=true;error.value=''
 try{order.value=await merchantApi.orderDetail(id)}
 catch(e){error.value=e instanceof Error?e.message:'订单加载失败'}
 finally{loading.value=false}
}
async function sendShipment(){
 if(!order.value||busy.value)return
 if(carrier.value.trim().length<2||!/^[A-Za-z0-9-]{4,100}$/.test(tracking.value.trim())){error.value='请填写承运人和有效运单号';return}
 if(!confirm('确认真实交付承运人后录入运单？'))return
 busy.value=true;error.value=''
 try{await merchantApi.shipOrder(id,carrier.value.trim(),tracking.value.trim());await load();success.value='已记录发货'}
 catch(e){error.value=e instanceof Error?e.message:'发货失败'}
 finally{busy.value=false}
}
async function progress(){
 if(busy.value||!eventText.value.trim())return
 busy.value=true;error.value=''
 try{await merchantApi.addLogisticsEvent(id,eventType.value,eventText.value.trim());eventText.value='';await load();success.value='商家物流节点已记录（非快递公司实时轨迹）'}
 catch(e){error.value=e instanceof Error?e.message:'物流节点保存失败'}
 finally{busy.value=false}
}
async function review(decision:'approved'|'rejected'){
 const sale=order.value?.after_sale
 if(!sale||busy.value||reviewNote.value.trim().length<5){error.value='审核意见至少 5 个字';return}
 if(!confirm(decision==='approved'?'同意该售后申请？注意：不会执行实际退款。':'驳回售后申请？'))return
 busy.value=true;error.value=''
 try{await merchantApi.reviewAfterSale(sale.id,decision,reviewNote.value.trim());await load();success.value=decision==='approved'?'已同意售后，等待真实退款处理':'已驳回并留存审核记录'}
 catch(e){error.value=e instanceof Error?e.message:'审核失败'}
 finally{busy.value=false}
}
onMounted(load)
</script>
<template>
 <div class="detail-page">
  <div class="detail-head"><div><RouterLink to="/orders">‹ 返回订单管理</RouterLink><h1>订单详情</h1><p>店铺子订单 {{id}}</p></div><button @click="load">刷新数据</button></div>
  <p v-if="error" class="error">{{error}}</p><p v-if="success" class="success">{{success}}</p>
  <div v-if="loading" class="panel">订单加载中…</div>
  <div v-else-if="order">
   <div class="panel"><h2>{{order.store_name}} · {{names[order.status]||order.status}}</h2>
    <div v-for="item in order.items" :key="item.product_id" class="item">
      <span>{{item.name}} · {{item.unit}} × {{item.quantity}}</span><strong>¥{{Number(item.line_total).toFixed(2)}}</strong></div>
    <p class="total">小计 ¥{{Number(order.subtotal_amount).toFixed(2)}}</p>
    <p class="meta">下单 {{time(order.created_at)}} · 主订单 {{order.consumer_order_id}}</p>
    <div v-if="order.recipient" class="address"><strong>已支付订单的收货信息</strong><p>{{order.recipient.name}} · {{order.recipient.phone}}</p>
    <p>{{order.recipient.address}}</p><p v-if="order.recipient.buyer_note">备注：{{order.recipient.buyer_note}}</p></div>
    <p v-else class="hint">未验证支付成功，收货信息不可查看，也不可发货。</p>
   </div>
   <div class="panel"><h2>物流轨迹</h2>
    <p class="hint">这里只展示商家人工录入的履约节点及消费者确认收货，不是快递公司实时轨迹。</p>
    <p v-if="order.shipping_tracking">承运人：{{order.shipping_carrier}} · 运单 {{order.shipping_tracking}}</p>
    <ol v-if="order.logistics.length" class="timeline"><li v-for="ev in order.logistics" :key="ev.id">
      <strong>{{ev.description}}</strong><small>{{time(ev.created_at)}} · {{ev.source==='customer_confirmation'?'消费者确认':'商家记录'}}</small>
    </li></ol><p v-else class="hint">尚无发货节点。</p>
    <div v-if="order.status==='awaiting_fulfillment'" class="form"><input v-model="carrier" maxlength="80" placeholder="物流公司"/><input v-model="tracking" maxlength="100" placeholder="运单号"/><button :disabled="busy" @click="sendShipment">确认发货</button></div>
    <div v-if="order.status==='shipped'" class="form">
      <select v-model="eventType"><option v-for="type in eventTypes" :key="type.key" :value="type.key">{{type.label}}</option></select>
      <input v-model="eventText" maxlength="200" placeholder="补充物流节点说明（4–200字）"/>
      <button :disabled="busy||eventText.trim().length<4" @click="progress">记录节点</button>
    </div>
   </div>
   <div class="panel"><h2>退款售后</h2>
    <p class="hint">同意售后只表示业务审核通过，实际微信退款功能尚未启用，绝不显示“已退款”。</p>
    <div v-if="order.after_sale">
      <p><strong>{{saleNames[order.after_sale.status]}}</strong> · 申请金额 ¥{{Number(order.after_sale.requested_amount).toFixed(2)}}</p>
      <p>申请原因：{{order.after_sale.reason}}</p><p v-if="order.after_sale.review_note">审核意见：{{order.after_sale.review_note}}</p>
      <ol class="timeline"><li v-for="ev in order.after_sale.events" :key="ev.id"><strong>{{ev.action}}</strong><small>{{time(ev.created_at)}} · {{ev.note}}</small></li></ol>
      <div v-if="order.after_sale.status==='requested'" class="form">
        <input v-model="reviewNote" maxlength="500" placeholder="请输入审核意见（至少5字）"/>
        <button :disabled="busy" @click="review('rejected')">驳回申请</button>
        <button :disabled="busy" @click="review('approved')">同意，待退款处理</button>
      </div>
    </div><p v-else class="hint">此订单暂无售后申请。</p>
   </div>
  </div>
 </div>
</template>
<style scoped>
.detail-page{padding:30px;max-width:1100px;margin:auto;color:#244e35}
.detail-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:22px}
.detail-head a{color:#1b834c;text-decoration:none}.detail-head h1{font-size:28px;margin:8px 0}
.detail-head p,.meta,.hint{color:#8b9b8c;font-size:13px;line-height:1.8}
button{background:#177d42;color:white;border:0;border-radius:9px;padding:12px 18px;cursor:pointer}button:disabled{opacity:.45}
.panel{border:1px solid #e4ede3;background:#fff;border-radius:16px;padding:24px;margin:16px 0}
.panel h2{font-size:19px;color:#1a5634;margin-bottom:18px}
.item{display:flex;justify-content:space-between;border-bottom:1px solid #edf1ec;padding:13px 0}
.total{font-weight:800;margin-top:18px}.address{background:#f4faf4;border-radius:10px;padding:16px;line-height:1.6}
.form{display:flex;gap:12px;flex-wrap:wrap;margin-top:20px}.form input,.form select{border:1px solid #d9e5d8;border-radius:8px;padding:11px;flex:1;min-width:190px}
.timeline{padding-left:24px}.timeline li{padding:9px 0;border-left:2px solid #def0e2;margin-left:6px;padding-left:16px}
.timeline small{display:block;color:#829586;margin-top:6px}
.error{color:#a22}.success{color:#157c46}
</style>