<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { platformApi, platformSession, type PaymentAnomaly, type PaymentAnomalyDetail, type PaymentAnomalyList } from '../api/qualification'
const busy=ref(false),error=ref(''),info=ref('')
const list=ref<PaymentAnomalyList|null>(null)
const selected=ref<PaymentAnomalyDetail|null>(null)
function time(value:string){return new Date(value).toLocaleString('zh-CN',{hour12:false})}
async function load(){
 if(!platformSession.token)return
 busy.value=true;error.value=''
 try{list.value=await platformApi.paymentAnomalies()}
 catch(e){error.value=e instanceof Error?e.message:'查询支付异常失败'}
 finally{busy.value=false}
}
async function open(item:PaymentAnomaly){
 busy.value=true;error.value=''
 try{selected.value=await platformApi.paymentAnomalyDetail(item.id)}
 catch(e){error.value=e instanceof Error?e.message:'读取核查记录失败'}
 finally{busy.value=false}
}
async function recheck(){
 if(!selected.value||busy.value)return
 if(!confirm('此操作将从微信支付官方接口进行签名查单，只有可信的 SUCCESS/CLOSED 状态才允许更新订单。确认继续？'))return
 busy.value=true;error.value='';info.value=''
 try{
  const result=await platformApi.paymentRecheck(selected.value.id)
  info.value='官方查单：'+result.remote_state+' · 系统处理：'+result.result+'。此结果不代替财务日账单核对。'
  await load()
  selected.value=await platformApi.paymentAnomalyDetail(result.order_id)
 }catch(e){error.value=e instanceof Error?e.message:'微信支付查单失败（本地没有商户凭据时是正常限制）'}
 finally{busy.value=false}
}
onMounted(load)
</script>
<template>
 <div class="investigate">
  <header><div><RouterLink to="/platform-review">‹ 返回平台审核中心</RouterLink>
    <h1>支付异常对账工作台</h1><RouterLink to="/platform-refunds">进入退款售后工作台 ›</RouterLink><p>仅审核员可见 · 验签通知审计 / 微信支付签名查单 / 异常订单隔离</p></div>
    <button v-if="platformSession.token" @click="load" :disabled="busy">刷新异常队列</button>
  </header>
  <p class="warning">此页不是财务总对账平台。退款结果需要可信微信签名数据确认；每日交易账单下载核对仍未完成；不能手工将订单标记已支付或已退款。</p>
  <div v-if="!platformSession.token" class="panel">请先在 <RouterLink to="/platform-review">平台审核中心</RouterLink> 登录独立平台审核员账号。</div>
  <p v-if="error" class="error">{{error}}</p><p v-if="info" class="info">{{info}}</p>
  <div v-if="platformSession.token" class="layout">
   <section class="panel">
    <h2>异常订单 <small>{{list?.total??0}}</small></h2>
    <p v-if="busy&&!list">加载中…</p>
    <p v-if="!list?.items.length" class="muted">当前没有关联订单的异常支付记录。</p>
    <button v-for="item in list?.items||[]" :key="item.id" class="entry" :class="{active:selected?.id===item.id}" @click="open(item)">
      <strong>{{item.id.slice(0,13)}}…</strong><span>¥{{Number(item.total_amount).toFixed(2)}} · {{item.status}}</span>
      <small>{{item.exception_code||'支付通知异常'}} · {{time(item.created_at)}}</small>
    </button>
    <h3>未关联订单的异常通知</h3>
    <p class="muted">仅展示已验证签名的通知摘要，不展示交易号或用户资料。</p>
    <div v-for="e in list?.unlinked_notifications||[]" :key="e.id" class="unlinked">{{e.reason}} · {{time(e.created_at)}}</div>
   </section>
   <section class="panel">
    <h2>异常详情与核查记录</h2>
    <p v-if="!selected" class="muted">从左侧选择一笔异常订单。</p>
    <template v-else>
      <p><strong>订单：</strong>{{selected.id}}</p>
      <p><strong>状态：</strong>{{selected.status}} · <strong>金额：</strong>¥{{Number(selected.total_amount).toFixed(2)}}</p>
      <p><strong>异常代码：</strong>{{selected.exception_code||'通知异常'}}</p>
      <button :disabled="busy" @click="recheck">发起官方签名查单</button>
      <p class="muted">查单仅在微信支付已配置时可用。未确认或不匹配结果会保留库存/隔离异常，不会直接发货。</p>
      <h3>已验证通知</h3>
      <div v-for="row in selected.notifications" :key="row.id" class="history">{{time(row.created_at)}} · {{row.outcome}} · {{row.reason||'无异常代码'}}</div>
      <h3>查单历史</h3>
      <div v-for="row in selected.investigations" :key="row.id" class="history">{{time(row.created_at)}} · 微信 {{row.remote_state}} · {{row.result}}</div>
    </template>
   </section>
  </div>
 </div>
</template>
<style scoped>
.investigate{padding:36px 5%;background:#f5f9f5;min-height:100vh;color:#24533a}
header{display:flex;align-items:center;justify-content:space-between;gap:20px;margin-bottom:22px}
header a{color:#188049;text-decoration:none}h1{font-size:28px;margin:10px 0}header p,.muted{color:#8b9c8d;font-size:13px;line-height:1.8}
button{border:1px solid #c9e0cc;border-radius:9px;background:#167d43;color:white;padding:12px 18px;cursor:pointer}
button:disabled{opacity:.45}
.warning{background:#fff4df;color:#92672b;padding:17px;border-radius:12px;font-size:13px;line-height:1.8}
.layout{display:grid;grid-template-columns:minmax(300px,1fr) minmax(430px,1.6fr);gap:18px}
.panel{background:white;border:1px solid #dfeade;border-radius:16px;padding:23px;margin:15px 0;min-width:0}
h2{font-size:19px;margin:0 0 18px}h3{font-size:15px;margin-top:25px}
.entry{width:100%;text-align:left;background:white;color:#28533b;border:1px solid #e0e9df;margin:6px 0;display:flex;flex-direction:column;gap:7px}
.entry.active{background:#edf8ee;border-color:#198248}.entry span,.entry small{font-size:12px;color:#758e79}
.history,.unlinked{padding:12px 0;border-bottom:1px solid #e8eee8;font-size:13px}
.error{color:#b12222}.info{color:#168049}
@media(max-width:800px){.layout{grid-template-columns:1fr}header{flex-direction:column;align-items:start}}
</style>