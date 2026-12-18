<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import ActionConfirmDialog from '../components/ActionConfirmDialog.vue'
import AppIcon from '../components/AppIcon.vue'
import { RouterLink, useRoute } from 'vue-router'
import { platformApi, platformSession, type PaymentAnomalyDetail, type PaymentAnomalyList } from '../api/qualification'
import { pushToast } from '../utils/toast'
const route = useRoute()
const confirmDialog = ref<InstanceType<typeof ActionConfirmDialog> | null>(null)
const busy=ref(false),error=ref(''),info=ref('')
const list=ref<PaymentAnomalyList|null>(null)
const selected=ref<PaymentAnomalyDetail|null>(null)
const keyword = ref('')
const visibleOrders = computed(() => (list.value?.items || []).filter(item => {
  const term = keyword.value.trim().toLowerCase()
  return !term || [item.id, item.exception_code].some(value => value?.toLowerCase().includes(term))
}))
function time(value:string){return new Date(value).toLocaleString('zh-CN',{hour12:false,timeZone:'Asia/Shanghai'})}
async function load(){
 if(!platformSession.token)return
 busy.value=true;error.value=''
 try{list.value=await platformApi.paymentAnomalies()}
 catch(e){error.value=e instanceof Error?e.message:'查询支付异常失败'}
 finally{busy.value=false}
}
async function open(id:string){
 busy.value=true;error.value=''
 try{selected.value=await platformApi.paymentAnomalyDetail(id)}
 catch(e){error.value=e instanceof Error?e.message:'读取核查记录失败'}
 finally{busy.value=false}
}
async function recheck(){
 if(!selected.value||busy.value)return
 const ok = await confirmDialog.value?.ask({
   title: '发起微信支付官方查单',
   description: '此操作将从微信支付官方接口进行签名查单，只有可信的 SUCCESS/CLOSED 状态才允许更新订单。确认继续？',
   action: '确认查单',
 })
 if(!ok)return
 busy.value=true;error.value='';info.value=''
 try{
  const result=await platformApi.paymentRecheck(selected.value.id)
  info.value='官方查单：'+result.remote_state+' · 系统处理：'+result.result+'。此结果不代替财务日账单核对。'
  pushToast('微信官方查单完成：' + result.remote_state, 'info')
  await load()
  selected.value=await platformApi.paymentAnomalyDetail(result.order_id)
 }catch(e){error.value=e instanceof Error?e.message:'微信支付查单失败（本地没有商户凭据时是正常限制）'}
 finally{busy.value=false}
}
onMounted(async () => {
 await load()
 if (platformSession.token && typeof route.query.order === 'string') await open(route.query.order)
})
</script>
<template>
 <div class="investigate">
  <ActionConfirmDialog ref="confirmDialog" />
  <header><div><RouterLink class="platform-local-nav text-link" to="/platform-review">‹ 返回平台审核中心</RouterLink>
    <h1>支付异常对账工作台</h1><RouterLink to="/platform-refunds">进入退款售后工作台 ›</RouterLink><p>仅审核员可见 · 验签通知审计 / 微信支付签名查单 / 异常订单隔离</p></div>
    <button v-if="platformSession.token" @click="load" :disabled="busy">刷新异常队列</button>
  </header>
  <p class="warning">这里展示微信验签后的支付异常。每日账单的逐笔差异可在 <RouterLink to="/platform-trade-bills">交易账单对账</RouterLink> 查看。</p>
  <div v-if="!platformSession.token" class="panel">请先在 <RouterLink to="/platform-review">平台审核中心</RouterLink> 登录独立平台审核员账号。</div>
  <p v-if="error" class="error">{{error}}</p><p v-if="info" class="info">{{info}}</p>
  <div v-if="platformSession.token" class="layout">
   <section class="panel">
    <h2>待核查订单 <small>{{ list?.total ?? 0 }}</small></h2>
    <label class="anomaly-search"><AppIcon name="search" :size="16" /><input v-model="keyword" type="search" placeholder="搜索本页订单号或异常代码" aria-label="搜索本页异常订单" /></label>
    <div class="table-scroller">
      <table class="data-table anomaly-table">
        <thead><tr><th>订单</th><th>异常</th><th>金额</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-if="!visibleOrders.length"><td colspan="4" class="table-empty">{{ busy && !list ? '加载中…' : keyword ? '本页没有匹配订单' : '暂无关联订单的支付异常' }}</td></tr>
          <tr v-for="item in visibleOrders" :key="item.id" :class="{ active: selected?.id === item.id }">
            <td><strong class="id-short">{{ item.id.slice(0, 12) }}</strong><small>{{ time(item.created_at) }}</small></td>
            <td><span class="anomaly-code">{{ item.exception_code || '支付通知异常' }}</span></td>
            <td>¥{{ Number(item.total_amount).toFixed(2) }}</td>
            <td><button class="outline-button" :disabled="busy" @click="open(item.id)">核查</button></td>
          </tr>
        </tbody>
      </table>
    </div>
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
      <p v-if="selected.wechat_paid_at"><strong>微信支付时间</strong> {{time(selected.wechat_paid_at)}}（北京时间）</p>
      <p v-if="selected.exception_code"><strong>异常代码：</strong>{{selected.exception_code}}</p>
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
.investigate{padding:36px 5%;background:#f5f9f5;min-height:100vh;color:#dc2430}
header{display:flex;align-items:center;justify-content:space-between;gap:20px;margin-bottom:22px}
header a{color:#dc2430;text-decoration:none}h1{font-size:28px;margin:10px 0}header p,.muted{color:#666666;font-size:13px;line-height:1.8}
button{border:1px solid #f7d8dc;border-radius:9px;background:#dc2430;color:white;padding:12px 18px;cursor:pointer}
button:disabled{opacity:.45}
.warning{background:#fff4df;color:#92672b;padding:17px;border-radius:12px;font-size:13px;line-height:1.8}
.layout{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(290px,1fr);gap:14px;align-items:start}
.panel{background:white;border:1px solid #ececf1;border-radius:16px;padding:23px;margin:15px 0;min-width:0}
h2{font-size:19px;margin:0 0 18px}h3{font-size:15px;margin-top:25px}
.anomaly-search{display:flex;align-items:center;gap:8px;padding:0 9px;min-height:36px;margin:0 0 12px;border:1px solid #ececf1;border-radius:7px;background:#fafafa}
.anomaly-search input{border:0;min-width:0;width:100%;background:transparent}
.anomaly-table{min-width:380px}
.anomaly-table tr.active{background:#f8f8fa}
.anomaly-table td small{display:block;margin-top:4px;color:#666666;font-size:11px}
.id-short{font-variant-numeric:tabular-nums}
.anomaly-code{display:inline-block;padding:4px 6px;border-radius:6px;background:#fbedd6;color:#824d21;overflow-wrap:anywhere;font-size:11px}
.history,.unlinked{padding:12px 0;border-bottom:1px solid #ececf1;font-size:13px}
.error{color:#b12222}.info{color:#dc2430}
@media(max-width:800px){.layout{grid-template-columns:1fr}header{flex-direction:column;align-items:start}}
</style>
