<template>
  <view class="page-root">
    <view class="section-header"><text class="section-name">我的订单</text><text class="section-more">已创建的订单</text></view>
    <view class="tip">当前仅支持创建待支付订单与取消。尚未接入微信支付及配送，不会自动完成交易。</view>
    <view v-if="loading"><view class="skeleton"/><view class="skeleton"/></view>
    <view v-else-if="error" class="empty-panel"><text class="empty-title">{{error}}</text><view class="link" @tap="load">重试</view></view>
    <view v-else-if="orders.length===0" class="empty-panel"><text class="empty-icon">📦</text><text class="empty-title">还没有订单</text><text class="empty-note">去购物车选择商品试着创建待支付订单</text></view>
    <view v-else>
      <view v-for="order in orders" :key="order.id" class="order surface">
        <view class="order-head"><text>订单号 {{order.id.slice(0,8)}}…</text><text class="status">{{statusText(order.status)}}</text></view>
        <view v-for="store in order.stores" :key="store.id" class="store">
          <text class="store-name">🌿 {{store.store_name}}</text>
          <view v-for="item in store.items" :key="item.id" class="line"><text>{{item.name}} × {{item.quantity}}</text><text>¥{{yuan(item.line_total)}}</text></view>
        </view>
        <view class="total-line"><text>总计 ¥{{yuan(order.total_amount)}}</text><text v-if="order.status==='pending_payment'" class="cancel" @tap="cancel(order.id)">取消订单</text></view>
        <text class="date">创建于 {{formatTime(order.created_at)}} · {{order.status==='pending_payment'?'付款截止 '+formatTime(order.expires_at):'当前状态 '+statusText(order.status)}}</text>
      </view>
    </view>
    <view class="back" @tap="home">继续逛逛 ›</view>
  </view>
</template>
<script setup lang="ts">
import {ref} from 'vue'
import {onLoad,onShow} from '@dcloudio/uni-app'
import {fetchOrders,cancelOrder,isLoggedIn,type ConsumerOrder} from '@/services/consumer'
import {yuan} from '@/services/api'
const orders=ref<ConsumerOrder[]>([])
const loading=ref(true)
const error=ref('')
function formatTime(value:string){
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '时间未知'
  const pad = (n:number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth()+1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}
function statusText(value:string){return ({pending_payment:'待支付（测试）',cancelled:'已取消',expired:'已超时',paid:'已支付'} as Record<string,string>)[value]||value}
async function load(){
 if(!isLoggedIn()){loading.value=false;uni.navigateTo({url:'/pages/auth/login'});return}
 loading.value=true;error.value=''
 try{orders.value=(await fetchOrders()).items}
 catch(e){error.value=e instanceof Error?e.message:'订单加载失败'}
 finally{loading.value=false}
}
function cancel(id:string){
 uni.showModal({title:'取消订单',content:'确认取消？预占库存将释放。',success:async r=>{
   if(!r.confirm)return
   try{await cancelOrder(id);await load()}catch(e){uni.showToast({title:e instanceof Error?e.message:'取消失败',icon:'none'})}
 }})
}
function home(){uni.reLaunch({url:'/pages/index/index'})}
onLoad(()=>{})
onShow(load)
</script>
<style scoped>
.tip{background:#fff6e8;color:#a0783d;font-size:22rpx;line-height:1.6;padding:19rpx;border-radius:17rpx;margin-bottom:20rpx}
.order{padding:23rpx;margin-bottom:20rpx}.order-head{display:flex;justify-content:space-between;color:#94a597;font-size:22rpx;border-bottom:1rpx solid #edf1e9;padding-bottom:16rpx}.status{font-size:24rpx;color:#d28728;font-weight:700}
.store{padding:15rpx 0;border-bottom:1rpx solid #edf1e9}.store-name{display:block;color:#1e6033;font-size:27rpx;font-weight:800;margin-bottom:14rpx}
.line{display:flex;justify-content:space-between;color:#556a59;font-size:23rpx;padding:8rpx 0}
.total-line{display:flex;justify-content:space-between;align-items:center;font-size:28rpx;color:#ef642d;font-weight:900;padding:17rpx 0}.cancel{font-size:23rpx;color:#a65c30;border:1rpx solid #e8c7b1;border-radius:25rpx;padding:12rpx 20rpx}
.date{display:block;color:#9aaa9c;font-size:20rpx;line-height:1.5}
.link,.back{color:#157b42;text-align:center;padding:23rpx;font-size:23rpx}
</style>
