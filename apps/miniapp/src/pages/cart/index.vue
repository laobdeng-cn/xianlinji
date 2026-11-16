<template>
  <view class="page-root">
    <view class="header"><text class="page-title">我的购物车</text><text class="muted">本机保存 · {{ count }} 件商品</text></view>
    <view v-if="loading"><view class="skeleton"/><view class="skeleton"/></view>
    <view v-else-if="!items.length" class="empty-panel">
      <text class="empty-icon">🛒</text><text class="empty-title">购物车还是空的</text><text class="empty-note">去发现一些新鲜好物吧</text><view class="go-shopping" @tap="browse">去逛逛</view>
    </view>
    <view v-else>
      <view class="hint">已根据公开商品 API 刷新价格与库存，未上架商品不可结算。</view>
      <view v-for="item in items" :key="item.productId" class="cart-row surface">
        <view class="pic" @tap="detail(item.productId)">
          <image v-if="item.imageUrl" :src="imageUrl(item.imageUrl)" mode="aspectFill" class="photo"/>
          <text v-else class="emoji">{{produceEmoji(item.name)}}</text>
        </view>
        <view class="content">
          <text class="title" @tap="detail(item.productId)">{{item.name}}</text>
          <text class="unit">{{item.unit}}</text>
          <text v-if="!item.available" class="unavailable">商品已下架或无货</text>
          <view class="line-bottom">
            <text class="price">¥{{yuan(item.price)}}</text>
            <view v-if="item.available" class="stepper"><text @tap="change(item,-1)">－</text><text>{{item.quantity}}</text><text @tap="change(item,1)">＋</text></view>
            <text v-else class="remove" @tap="remove(item.productId)">移除</text>
          </view>
        </view>
        <text class="delete" @tap="remove(item.productId)">×</text>
      </view>
      <view class="summary surface"><text>商品金额</text><text class="amount">¥{{total}}</text></view>
      <view class="not-ready">可以创建待支付测试订单，库存预占 15 分钟；微信支付、配送费用尚未接入。</view>
    </view>
    <view v-if="items.length" class="cart-footer"><view><text class="total-title">合计</text><text class="total">¥{{total}}</text></view><view class="checkout" :class="{active:canCheckout}" @tap="checkout">{{canCheckout?'去结算（测试）':'暂无可结算商品'}}</view></view>
    <BottomNav current="cart"/>
  </view>
</template>
<script setup lang="ts">
import { ref, computed } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import BottomNav from '@/components/BottomNav.vue'
import {imageUrl,produceEmoji,yuan} from '@/services/api'
import {getCart,refreshCart,setCartQuantity,removeFromCart,cartTotal,type CartItem} from '@/services/cart'
const items=ref<CartItem[]>([])
const loading=ref(false)
const count=computed(()=>items.value.reduce((s,i)=>s+i.quantity,0))
const total=computed(()=>cartTotal(items.value))
const canCheckout=computed(()=>items.value.some(x=>x.available))
function update(){items.value=getCart()}
async function load(){loading.value=true;update();try{items.value=await refreshCart()}finally{loading.value=false}}
function change(item:CartItem,delta:number){items.value=setCartQuantity(item.productId,item.quantity+delta)}
function remove(id:string){items.value=removeFromCart(id)}
function browse(){uni.reLaunch({url:'/pages/index/index'})}
function detail(id:string){uni.navigateTo({url:'/pages/product/detail?id='+encodeURIComponent(id)})}
function checkout(){if(!canCheckout.value)return uni.showToast({title:'没有可结算商品',icon:'none'});uni.navigateTo({url:'/pages/checkout/index'})}
onShow(load)
</script>
<style scoped>
/* Keep the checkout preview fully above the custom tab bar and iPhone safe area. */
.page-root{padding-bottom:calc(300rpx + env(safe-area-inset-bottom))}
.header{display:flex;justify-content:space-between;align-items:end;margin:12rpx 0 27rpx}
.hint{background:#eef8e9;color:#4f8059;padding:20rpx 21rpx;font-size:21rpx;border-radius:19rpx;margin-bottom:21rpx;line-height:1.5}
.cart-row{display:flex;align-items:center;padding:18rpx;margin-bottom:18rpx;gap:18rpx;position:relative}
.pic{height:151rpx;width:155rpx;background:#ebf5dc;border-radius:17rpx;display:flex;align-items:center;justify-content:center;overflow:hidden}
.photo{width:100%;height:100%}.emoji{font-size:77rpx}
.content{flex:1;min-width:0}
.title{display:block;color:#25412d;font-size:26rpx;font-weight:800;margin-bottom:7rpx}
.unit{display:block;color:#98a497;font-size:22rpx}
.unavailable{display:block;color:#c34724;font-size:21rpx;margin-top:5rpx}
.line-bottom{display:flex;justify-content:space-between;align-items:center;margin-top:16rpx}
.price,.amount{color:#f25a20;font-weight:900;font-size:30rpx}
.stepper{display:flex;align-items:center;justify-content:space-between;width:151rpx;height:50rpx;border:1rpx solid #dfebe0;border-radius:16rpx;color:#247447;font-size:23rpx}
.stepper text{padding:6rpx}
.delete{position:absolute;top:8rpx;right:13rpx;color:#b8c2b8;font-size:35rpx}
.remove{color:#c76c48;font-size:22rpx}
.summary{padding:29rpx;display:flex;align-items:center;justify-content:space-between;font-size:26rpx;color:#4f6753}
.not-ready{color:#9aa99b;font-size:21rpx;line-height:1.7;padding:30rpx 9rpx}
.go-shopping{display:inline-block;background:#0d7d3a;color:#fff;border-radius:30rpx;padding:15rpx 33rpx;margin-top:25rpx}
.cart-footer{position:fixed;bottom:calc(120rpx + env(safe-area-inset-bottom));left:0;right:0;padding:18rpx 26rpx;background:#fff;border-top:1rpx solid #e5ebe5;display:flex;justify-content:space-between;align-items:center;z-index:12}
.total-title{font-size:22rpx;color:#687a6a;margin-right:6rpx}
.total{color:#f06025;font-size:35rpx;font-weight:900}
.checkout{background:#d9e5d8;color:#6f866f;border-radius:40rpx;font-size:25rpx;font-weight:700;padding:21rpx 34rpx}

.checkout.active{background:#127f3e;color:#fff}
</style>
