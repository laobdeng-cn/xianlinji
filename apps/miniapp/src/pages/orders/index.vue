<template>
  <view class="page-root">
    <view class="section-header"><text class="section-name">我的订单</text><text class="section-more">已创建的订单</text></view>
    <scroll-view scroll-x class="filter-scroll" :show-scrollbar="false">
      <view class="filter-tabs">
        <view v-for="tab in filters" :key="tab.key" class="filter-tab" :class="{ active: filter === tab.key }" @tap="chooseFilter(tab.key)">{{ tab.label }}</view>
      </view>
    </scroll-view>
    <view class="tip">{{paymentEnabled ? '支付状态以服务器核验结果为准，前端付款提示不代表到账。' : '当前未开放真实微信支付；可浏览订单及测试取消流程。'}}</view>
    <view v-if="loading"><view class="skeleton"/><view class="skeleton"/></view>
    <view v-else-if="error" class="empty-panel"><text class="empty-title">{{error}}</text><view class="link" @tap="load">重试</view></view>
    <view v-else-if="orders.length===0" class="empty-panel"><text class="empty-icon">📦</text><text class="empty-title">还没有订单</text><text class="empty-note">去购物车选择商品试着创建待支付订单</text></view>
    <view v-else>
      <view v-if="!visibleOrders.length" class="empty-panel"><text class="empty-icon">📋</text><text class="empty-title">当前已加载订单中暂无{{currentFilterLabel}}</text><text class="empty-note">{{hasMore ? '可继续加载更早的订单查找记录' : '其他状态可点击上方标签查看'}}</text></view>
      <view v-for="order in visibleOrders" :key="order.id" class="order surface">
        <view class="order-head"><text>订单号 {{order.id.slice(0,8)}}…</text><text class="status">{{statusText(order.status)}}</text></view>
        <view v-for="store in order.stores" :key="store.id" class="store">
          <text class="store-name">🌿 {{store.store_name}} · {{subStatus(store.status)}}</text>
          <view v-for="item in store.items" :key="item.id" class="line"><text>{{item.name}} × {{item.quantity}}</text><text>¥{{yuan(item.line_total)}}</text></view>
          <text v-if="store.shipping_tracking" class="tracking">物流：{{store.shipping_carrier}} · {{store.shipping_tracking}}</text>
          <view v-if="store.status==='shipped'" class="confirm" @tap="receipt(store.id)">确认收货</view>
        </view>
        <view class="total-line"><text>总计 ¥{{yuan(order.total_amount)}}</text><view class="actions"><text v-if="order.status==='pending_payment' && paymentEnabled" class="pay" @tap="pay(order.id)">微信支付</text><text v-if="order.status==='pending_payment'" class="cancel" @tap="cancel(order.id)">取消订单</text></view></view>
        <view class="detail-link" @tap="openDetail(order.id)">查看订单详情、物流与售后 ›</view>
        <text class="date">创建于 {{formatTime(order.created_at)}} · {{order.status==='pending_payment'?'付款截止 '+formatTime(order.expires_at):'当前状态 '+statusText(order.status)}}</text>
      </view>
      <view v-if="hasMore" class="load-more" @tap="loadMore">{{loadingMore ? '加载中…' : '加载更早的订单 (' + orders.length + '/' + total + ')'}}</view>
    </view>
    <view class="back" @tap="home">继续逛逛 ›</view>
  </view>
</template>
<script setup lang="ts">
import {computed, ref} from 'vue'
import {onLoad,onShow} from '@dcloudio/uni-app'
import {fetchOrders,cancelOrder,confirmDelivery,paymentCapabilities,prepareWechatPayment,isLoggedIn,type ConsumerOrder} from '@/services/consumer'
import {yuan} from '@/services/api'
type FilterKey = 'all' | 'pending_payment' | 'awaiting_fulfillment' | 'shipped' | 'after_sale'
const filters: {key:FilterKey;label:string}[] = [
  {key:'all',label:'全部'}, {key:'pending_payment',label:'待付款'},
  {key:'awaiting_fulfillment',label:'待发货'}, {key:'shipped',label:'待收货'},
  {key:'after_sale',label:'退款售后'},
]
const filter=ref<FilterKey>('all')
const orders=ref<ConsumerOrder[]>([])
const total=ref(0)
const loadingMore=ref(false)
const hasMore=computed(()=>orders.value.length<total.value)
const visibleOrders=computed(()=>orders.value.filter(order=>{
  if(filter.value==='all')return true
  if(filter.value==='pending_payment')return order.status==='pending_payment'
  if(filter.value==='after_sale')return order.stores.some(store=>!!store.after_sale)
  return order.stores.some(store=>store.status===filter.value)
}))
const currentFilterLabel=computed(()=>filters.find(item=>item.key===filter.value)?.label || '相关订单')
function chooseFilter(key:FilterKey){filter.value=key}
const paymentEnabled=ref(false)
const paying=ref(false)
const loading=ref(true)
const error=ref('')
function formatTime(value:string){
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '时间未知'
  const pad = (n:number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth()+1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}
function statusText(value:string){return ({pending_payment:'待支付',cancelled:'已取消',expired:'已超时',paid:'已支付'} as Record<string,string>)[value]||value}
function subStatus(value:string){return ({pending_payment:'待支付',awaiting_fulfillment:'待发货',shipped:'配送中',completed:'已完成',cancelled:'已取消',expired:'已超时'} as Record<string,string>)[value]||value}
async function load(){
 if(!isLoggedIn()){loading.value=false;uni.navigateTo({url:'/pages/auth/login'});return}
 loading.value=true;error.value=''
 try{
   const page=await fetchOrders(50)
   orders.value=page.items
   total.value=page.total
   try{paymentEnabled.value=(await paymentCapabilities()).wechat_pay_enabled}
   catch{paymentEnabled.value=false}
 } catch(e){error.value=e instanceof Error?e.message:'订单加载失败'}
 finally{loading.value=false}
}
async function loadMore(){
 if(loading.value||loadingMore.value||!hasMore.value)return
 loadingMore.value=true
 try{
   const page=await fetchOrders(50,orders.value.length)
   const known=new Set(orders.value.map(order=>order.id))
   orders.value=[...orders.value,...page.items.filter(order=>!known.has(order.id))]
   total.value=page.total
 }catch(e){uni.showToast({title:e instanceof Error?e.message:'加载失败',icon:'none'})}
 finally{loadingMore.value=false}
}
function cancel(id:string){
 uni.showModal({title:'取消订单',content:'确认取消？预占库存将释放。',success:async r=>{
   if(!r.confirm)return
   try{await cancelOrder(id);await load()}catch(e){uni.showToast({title:e instanceof Error?e.message:'取消失败',icon:'none'})}
 }})
}

async function pay(id:string){
 if(paying.value)return
 paying.value=true
 try {
  const params=await prepareWechatPayment(id)
  // #ifdef MP-WEIXIN
  await new Promise<void>((resolve,reject)=>{
   uni.requestPayment({
    provider:'wxpay',timeStamp:params.timeStamp,nonceStr:params.nonceStr,
    package:params.package,signType:params.signType,paySign:params.paySign,
    success(){resolve()},fail(err){reject(new Error(err.errMsg||'微信付款取消或失败'))}
   })
  })
  // #endif
  // #ifndef MP-WEIXIN
  throw new Error('请使用正式微信小程序支付，浏览器不能支付')
  // #endif
  uni.showToast({title:'支付处理中，请刷新核对',icon:'none'})
  await load()
 }catch(e){uni.showToast({title:e instanceof Error?e.message:'发起微信支付失败',icon:'none',duration:3000});await load()}
 finally{paying.value=false}
}
function receipt(id:string){
 uni.showModal({title:'确认收货',content:'确认已收到这家店铺的商品？',success:async r=>{
  if(!r.confirm)return
  try{await confirmDelivery(id);await load()}
  catch(e){uni.showToast({title:e instanceof Error?e.message:'确认失败',icon:'none'})}
 }})
}
function openDetail(id:string){uni.navigateTo({url:'/pages/orders/detail?id='+encodeURIComponent(id)})}
function home(){uni.reLaunch({url:'/pages/index/index'})}
onLoad(options=>{
 const requested=String(options?.filter || 'all')
 if(filters.some(tab=>tab.key===requested))filter.value=requested as FilterKey
})
onShow(load)
</script>
<style scoped>
.filter-scroll{width:100%;white-space:nowrap;margin:0 0 18rpx}
.filter-tabs{display:flex;align-items:center;gap:12rpx;width:max-content;padding:3rpx 0}
.filter-tab{font-size:23rpx;font-weight:700;color:#63816b;background:#fff;border:1rpx solid #e4ece4;border-radius:33rpx;padding:16rpx 25rpx;white-space:nowrap}
.filter-tab.active{color:white;background:#128049;border-color:#128049;box-shadow:0 6rpx 17rpx rgba(18,128,73,.15)}
.load-more{text-align:center;color:#247b48;font-size:23rpx;padding:24rpx 8rpx;margin-top:5rpx}
.tip{background:#fff6e8;color:#a0783d;font-size:22rpx;line-height:1.6;padding:19rpx;border-radius:17rpx;margin-bottom:20rpx}
.order{padding:23rpx;margin-bottom:20rpx}.order-head{display:flex;justify-content:space-between;color:#94a597;font-size:22rpx;border-bottom:1rpx solid #edf1e9;padding-bottom:16rpx}.status{font-size:24rpx;color:#d28728;font-weight:700}
.store{padding:15rpx 0;border-bottom:1rpx solid #edf1e9}.store-name{display:block;color:#1e6033;font-size:27rpx;font-weight:800;margin-bottom:14rpx}
.line{display:flex;justify-content:space-between;color:#556a59;font-size:23rpx;padding:8rpx 0}
.total-line{display:flex;justify-content:space-between;align-items:center;font-size:28rpx;color:#ef642d;font-weight:900;padding:17rpx 0}.cancel{font-size:23rpx;color:#a65c30;border:1rpx solid #e8c7b1;border-radius:25rpx;padding:12rpx 20rpx}
.date{display:block;color:#9aaa9c;font-size:20rpx;line-height:1.5}
.link,.back{color:#157b42;text-align:center;padding:23rpx;font-size:23rpx}

.actions{display:flex;gap:12rpx;flex-wrap:wrap;justify-content:flex-end}
.pay,.confirm{font-size:23rpx;color:#fff;background:#147e43;border-radius:25rpx;padding:12rpx 20rpx}
.confirm{display:inline-block;margin:10rpx 0}
.detail-link{padding:16rpx 0;text-align:right;color:#157f49;font-size:23rpx}
.tracking{display:block;color:#62866e;font-size:22rpx;padding:10rpx 0}
</style>
