<template>
 <view class="detail-page">
  <view v-if="loading" class="panel">加载订单详情中…</view>
  <view v-else-if="error" class="panel warn">{{error}}<view @tap="load">点击重试</view></view>
  <view v-else-if="order">
   <view class="panel"><text class="heading">订单详情</text>
    <view class="line"><text>订单状态</text><text>{{state(order.status)}}</text></view>
    <view class="line"><text>实付状态</text><text>{{order.status==='paid'?'服务端已核验支付':'未确认支付成功'}}</text></view>
    <view class="line"><text>订单号</text><text selectable>{{order.id}}</text></view>
    <view class="line"><text>下单时间</text><text>{{time(order.created_at)}}</text></view>
    <view class="line"><text>订单总计</text><text class="price">¥{{yuan(order.total_amount)}}</text></view>
    <view class="address"><text>{{order.recipient_name}} {{order.recipient_phone}}</text>
    <text>{{order.address_text}}</text></view>
   </view>
   <view v-for="store in order.stores" :key="store.id" class="panel">
    <text class="heading">{{store.store_name}}</text>
    <view class="line"><text>店铺状态</text><text>{{state(store.status)}}</text></view>
    <view v-for="item in store.items" :key="item.id" class="line"><text>{{item.name}} × {{item.quantity}}</text><text>¥{{yuan(item.line_total)}}</text></view>
    <view class="line"><text>小计</text><text class="price">¥{{yuan(store.subtotal_amount)}}</text></view>
    <view class="separator"/>
    <text class="heading-sm">配送轨迹</text>
    <text class="hint">仅展示商家自行录入的物流节点，不是快递公司实时轨迹。</text>
    <view v-if="store.shipping_tracking" class="note">物流：{{store.shipping_carrier}} · {{store.shipping_tracking}}</view>
    <view v-if="!store.logistics?.length" class="hint">商家尚未发货或没有物流记录。</view>
    <view v-for="step in store.logistics||[]" :key="step.id" class="timeline">
      <view class="dot"/><view><text class="event">{{step.description}}</text><text class="hint">{{time(step.created_at)}} · {{step.source==='customer_confirmation'?'消费者确认':'商家录入'}}</text></view>
    </view>
    <view class="separator"/>
    <text class="heading-sm">退款 / 售后</text>
    <view v-if="store.after_sale" class="note">
      <text>处理状态：{{saleState(store.after_sale.status)}}</text>
      <text>申请金额：¥{{yuan(store.after_sale.requested_amount)}}</text>
      <text>原因：{{store.after_sale.reason}}</text>
      <text v-if="store.after_sale.review_note">商家意见：{{store.after_sale.review_note}}</text>
      <text class="warn">审核同意不代表退款到账；本阶段未开放真实退款。</text>
      <view v-for="e in store.after_sale.events" :key="e.id" class="line history">{{time(e.created_at)}} · {{e.action}}</view>
    </view>
    <view v-else-if="order.status==='paid' && ['awaiting_fulfillment','shipped','completed'].includes(store.status)">
      <textarea v-model="reasons[store.id]" maxlength="500" placeholder="请输入具体售后原因（至少8字）" class="reason" />
      <view class="btn" @tap="apply(store.id)">申请本店铺订单全额售后</view>
    </view>
    <text v-else class="hint">仅已核验付款的店铺订单可发起售后。</text>
    <view v-if="store.status==='shipped'" class="btn outline" @tap="confirm(store.id)">确认收货</view>
   </view>
  </view>
 </view>
</template>
<script setup lang="ts">
import {ref} from 'vue'
import {onLoad} from '@dcloudio/uni-app'
import {fetchOrder, requestAfterSale, confirmDelivery, type ConsumerOrder} from '@/services/consumer'
import {yuan} from '@/services/api'
const orderId=ref('')
const loading=ref(true),error=ref('')
const order=ref<ConsumerOrder|null>(null)
const reasons=ref<Record<string,string>>({})
const states:Record<string,string>={pending_payment:'待支付',cancelled:'已取消',expired:'已超时',
 paid:'已支付',awaiting_fulfillment:'待发货',shipped:'配送中',completed:'已完成'}
function state(value:string){return states[value]||value}
function saleState(value:string){return ({requested:'等待商家审核',approved_pending_refund:'审核通过，待真实退款',rejected:'审核驳回'} as Record<string,string>)[value]||value}
function time(value:string){return new Date(value).toLocaleString('zh-CN',{hour12:false})}
async function load(){
 if(!orderId.value)return
 loading.value=true;error.value=''
 try{order.value=await fetchOrder(orderId.value)}
 catch(e){error.value=e instanceof Error?e.message:'读取订单失败'}
 finally{loading.value=false}
}
function apply(id:string){
 const reason=(reasons.value[id]||'').trim()
 if(reason.length<8){uni.showToast({title:'售后原因至少8字',icon:'none'});return}
 uni.showModal({title:'提交售后申请',content:'将申请当前店铺子订单的全部金额；仅审批，不会自动退款。',success:async r=>{
  if(!r.confirm)return
  try{await requestAfterSale(id,reason);await load();uni.showToast({title:'申请已提交',icon:'success'})}
  catch(e){uni.showToast({title:e instanceof Error?e.message:'提交失败',icon:'none'})}
 }})
}
function confirm(id:string){
 uni.showModal({title:'确认收货',content:'确认已经收到这个店铺的商品？',success:async r=>{
  if(!r.confirm)return
  try{await confirmDelivery(id);await load()}
  catch(e){uni.showToast({title:e instanceof Error?e.message:'操作失败',icon:'none'})}
 }})
}
onLoad(options=>{orderId.value=String(options?.id||'');void load()})
</script>
<style scoped>
.detail-page{min-height:100vh;background:#f5f8f2;padding:25rpx}
.panel{background:#fff;border-radius:22rpx;padding:26rpx;margin-bottom:22rpx;box-shadow:0 10rpx 24rpx rgba(23,75,42,.04)}
.heading{display:block;font-weight:800;color:#205534;font-size:34rpx;margin-bottom:17rpx}
.heading-sm{display:block;font-weight:800;color:#2d6440;font-size:28rpx;margin:16rpx 0}
.line{display:flex;align-items:flex-start;justify-content:space-between;gap:18rpx;font-size:24rpx;color:#647769;padding:14rpx 0}
.line text:last-child{text-align:right;word-break:break-all}
.price{color:#e9652e;font-weight:800}
.address{display:flex;flex-direction:column;background:#f6faf3;color:#54765c;padding:18rpx;border-radius:12rpx;font-size:23rpx;line-height:1.8}
.separator{height:1rpx;background:#e9efe9;margin:21rpx 0}
.hint{display:block;font-size:22rpx;color:#9baa9d;line-height:1.6}
.note{background:#f0f8ef;border-radius:12rpx;padding:17rpx;color:#456b4d;font-size:23rpx;line-height:1.9;display:flex;flex-direction:column}
.warn{color:#a7772e;font-size:23rpx}
.timeline{display:flex;gap:15rpx;border-left:2rpx solid #ccead2;margin-left:10rpx;padding:12rpx 16rpx}
.dot{width:12rpx;height:12rpx;border-radius:50%;background:#1b8a4b;flex-shrink:0}
.event{display:block;color:#326541;font-size:25rpx}
.reason{width:100%;box-sizing:border-box;background:#f7faf5;border-radius:12rpx;padding:15rpx;font-size:24rpx;min-height:145rpx}
.btn{background:#137e45;color:white;text-align:center;padding:19rpx;border-radius:36rpx;font-size:25rpx;margin-top:18rpx}
.outline{background:#e5f4e9;color:#176e3d}.history{font-size:21rpx}
</style>