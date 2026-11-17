<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { platformApi, platformSession, type RefundQueue, type RefundQueueRow, type RefundView } from '../api/qualification'

const loading=ref(false),working=ref(false),error=ref(''),notice=ref('')
const queue=ref<RefundQueue|null>(null),selected=ref<RefundQueueRow|null>(null)
const details=ref<RefundView|null>(null)
const labels:Record<string,string>={
 submitting:'退款申请已登记 · 等待查询',processing:'微信受理 · 退款处理中',
 succeeded:'微信已确认退款成功',closed:'退款关闭 · 需人工处理',
 abnormal:'退款异常 · 需人工处理',verification_required:'退款结果不确定 · 待核查',
}
function time(s:string|null){return s?new Date(s).toLocaleString('zh-CN',{hour12:false}):'—'}
async function load(){
 if(!platformSession.token)return
 loading.value=true;error.value=''
 try{
  queue.value=await platformApi.refundQueue()
  if(selected.value){
   selected.value=queue.value.items.find(x=>x.request_id===selected.value?.request_id)||null
   details.value=selected.value?.refund||null
  }
 }catch(e){error.value=e instanceof Error?e.message:'读取售后退款队列失败'}
 finally{loading.value=false}
}
function choose(item:RefundQueueRow){selected.value=item;details.value=item.refund;notice.value='';error.value=''}
async function submit(){
 if(!selected.value||selected.value.refund||working.value)return
 if(!confirm('此操作会向微信支付发起真实资金退款，不能撤销。确认已审查该店铺订单的退款金额及原交易？'))return
 working.value=true;error.value='';notice.value=''
 try{
  const res=await platformApi.submitRefund(selected.value.request_id)
  notice.value=res.note
  await load()
 }catch(e){error.value=e instanceof Error?e.message:'退款发起失败，请检查商户配置'}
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
onMounted(load)
</script>
<template>
 <div class="refund-page">
  <header><div><RouterLink to="/platform-review">‹ 返回平台审核中心</RouterLink> · <RouterLink to="/platform-analytics">运营数据分析</RouterLink>
   <h1>退款售后工作台</h1><p>独立平台权限 · 商家审批后 · 微信签名退款申请与可信查询</p></div>
   <button :disabled="loading" @click="load">刷新队列</button>
  </header>
  <p class="warning"><strong>资金安全：</strong>点击“发起微信退款”会发生真实资金操作，必须配置生产商户与专用 HTTPS 回调地址。受理不等于成功；仅可信退款回调/官方查单 SUCCESS 可标记成功。退款异常请前往微信支付商户平台人工核查。</p>
  <div v-if="!platformSession.token" class="panel">请先使用独立平台审核员账号在 <RouterLink to="/platform-review">平台审核中心</RouterLink> 登录。</div>
  <p v-if="error" role="alert" class="error">{{error}}</p><p v-if="notice" class="info">{{notice}}</p>
  <div v-if="platformSession.token" class="layout">
   <section class="panel">
    <h2>商家已同意的售后 <span>{{queue?.total||0}}</span></h2>
    <p v-if="loading&&!queue">加载中…</p>
    <p v-if="!queue?.items.length" class="muted">暂时没有需要退款处理的售后单。</p>
    <button v-for="item in queue?.items||[]" :key="item.request_id" class="queue-item"
      :class="{active:selected?.request_id===item.request_id}" @click="choose(item)">
      <strong>{{item.store_name}}</strong>
      <span>申请 ¥{{Number(item.requested_amount).toFixed(2)}} · {{time(item.reviewed_at)}}</span>
      <small>{{item.refund?(labels[item.refund.status]||item.refund.status):'待发起真实退款'}}</small>
    </button>
   </section>
   <section class="panel">
    <h2>退款详情与官方结果</h2>
    <p v-if="!selected" class="muted">选择左侧一笔已审核售后单。</p>
    <template v-else>
      <p><strong>店铺：</strong>{{selected.store_name}}</p>
      <p><strong>子订单：</strong><code>{{selected.merchant_order_id}}</code></p>
      <p><strong>退款金额：</strong>¥{{Number(selected.requested_amount).toFixed(2)}}</p>
      <div v-if="details" class="refund-state">
        <strong>{{labels[details.status]||details.status}}</strong>
        <p><strong>退款编号：</strong>{{details.out_refund_no}}</p>
        <p><strong>申请时间：</strong>{{time(details.requested_at)}}</p>
        <p v-if="details.verified_at"><strong>可信结果时间：</strong>{{time(details.verified_at)}}</p>
        <p v-if="details.exception_code" class="error"><strong>异常：</strong>{{details.exception_code}}</p>
      </div>
      <p v-else class="muted">尚未发起真实微信退款；没有任何已退款资金记录。</p>
      <div class="actions">
        <button v-if="!details" class="primary" :disabled="working" @click="submit">{{working?'处理中…':'发起真实微信退款'}}</button>
        <button v-else class="primary" :disabled="working" @click="recheck">{{working?'查询中…':'向微信支付查询最新退款结果'}}</button>
      </div>
      <h3>结果审计</h3>
      <div v-for="event in details?.events||[]" :key="event.id" class="event">
        <strong>{{event.action}}</strong> · {{event.source}}<small>{{time(event.created_at)}}</small>
      </div>
      <p class="muted">退款关闭或异常不会自动创建第二笔退款；需要人工处理，避免重复扣减资金。</p>
    </template>
   </section>
  </div>
 </div>
</template>
<style scoped>
.refund-page{padding:35px 5%;background:#f5f9f4;min-height:100vh;color:#244e34}
header{display:flex;align-items:center;justify-content:space-between;gap:20px}
h1{font-size:28px;margin:10px 0}h2{font-size:19px;margin:0 0 15px}h3{font-size:15px;margin-top:28px}
a{color:#127f48;text-decoration:none}header p,.muted{font-size:13px;color:#849a87;line-height:1.8}
button{padding:12px 19px;border-radius:10px;color:#22794b;background:white;border:1px solid #cfe4d4;cursor:pointer}
button:disabled{opacity:.48;cursor:not-allowed}
.warning{background:#fff2df;color:#95652b;border-radius:12px;padding:18px;line-height:1.8;font-size:13px}
.layout{display:grid;grid-template-columns:minmax(290px,1fr) minmax(400px,1.6fr);gap:18px;margin-top:22px}
.panel{border-radius:16px;border:1px solid #e0ebe0;background:#fff;padding:24px;min-width:0}
.queue-item{display:flex;flex-direction:column;width:100%;gap:8px;text-align:left;margin:8px 0;color:#234d35;background:#fff}
.queue-item.active{background:#e8f5e9;border-color:#279654}
.queue-item small{font-size:12px;color:#4b9a64}.queue-item span{font-size:12px;color:#8da18e}
.refund-state{border-radius:12px;background:#f0f9ef;padding:18px;line-height:1.75;font-size:13px;overflow-wrap:anywhere}
.refund-state>strong{font-size:16px;color:#167846}
.actions{margin:20px 0}.primary{background:#117c44;color:white;border:0}
.event{border-bottom:1px solid #e7eee7;padding:12px 0;font-size:13px}
.event small{display:block;margin-top:5px;color:#8ea193}.error{color:#af3632}.info{color:#20824d}
code{font-size:12px;word-break:break-all}
@media(max-width:800px){.layout{grid-template-columns:1fr}header{flex-direction:column;align-items:start}}
</style>