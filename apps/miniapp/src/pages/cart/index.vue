<template>
  <view class="page-root">
    <view class="header"><text class="page-title">购物车</text><text class="muted">{{ count }} 件商品</text></view>
    <view v-if="loading"><view class="skeleton"/><view class="skeleton"/></view>
    <view v-else-if="!items.length" class="empty-panel">
      <text class="empty-icon">🛒</text><text class="empty-title">购物车还是空的</text><text class="empty-note">去发现一些新鲜好物吧</text><view class="go-shopping" @tap="browse">去逛逛</view>
    </view>
    <view v-else>
      <view v-for="item in items" :key="item.productId" class="cart-row surface">
        <view class="pic" @tap="detail(item.productId)">
          <ProductCover :src="item.imageUrl" :name="item.name" :emoji-size="77" style="display:block;width:100%;height:100%" />
        </view>
        <view class="content">
          <view class="item-heading"><text class="title" @tap="detail(item.productId)">{{item.name}}</text><text class="remove" @tap="remove(item.productId)">移除</text></view>
          <text class="unit">{{item.unit}}</text>
          <text v-if="!item.available" class="unavailable">商品已下架或无货</text>
          <view class="line-bottom">
            <text class="price">¥{{yuan(item.price)}}</text>
            <view v-if="item.available" class="stepper"><text @tap="change(item,-1)">－</text><text>{{item.quantity}}</text><text @tap="change(item,1)">＋</text></view>
          </view>
        </view>
      </view>
    </view>
    <view v-if="items.length && !loading" class="cart-footer"><view><text class="total-title">商品合计</text><text class="total">¥{{total}}</text></view><button class="checkout" :disabled="!canCheckout" @tap="checkout">{{canCheckout?'去结算':'暂无可结算商品'}}</button></view>
    <BottomNav current="cart"/>
  </view>
</template>
<script setup lang="ts">
import { ref, computed } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import BottomNav from '@/components/BottomNav.vue'
import {yuan} from '@/services/api'
import ProductCover from '@/components/ProductCover.vue'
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
.page-root { padding-bottom:calc(221rpx + env(safe-area-inset-bottom)); }
.header { display:flex; justify-content:space-between; align-items:center; margin:7rpx 0 22rpx; }
.cart-row { display:flex; align-items:center; padding:15rpx; margin-bottom:13rpx; gap:14rpx; }
.pic { height:123rpx; width:123rpx; border-radius:12rpx; background:#e4eee2; overflow:hidden; flex:none; }
.content { flex:1; min-width:0; }
.item-heading { display:flex; justify-content:space-between; align-items:flex-start; gap:8rpx; }
.title { display:block; min-width:0; color:#203328; font-size:26rpx; font-weight:750; overflow-wrap:anywhere; }
.unit,.unavailable { display:block; font-size:21rpx; margin-top:5rpx; color:#607266; }
.unavailable { color:#8c4c28; }
.line-bottom { display:flex; justify-content:space-between; align-items:center; margin-top:10rpx; min-height:47rpx; }
.price,.total { color:#ad3f1c; font-weight:850; font-size:30rpx; font-variant-numeric:tabular-nums; }
.stepper { display:flex; align-items:center; justify-content:space-between; gap:6rpx; color:#254734; font-size:22rpx; }
.stepper text:first-child,.stepper text:last-child { width:43rpx; height:43rpx; line-height:41rpx; background:#edf3ec; text-align:center; border-radius:8rpx; }
.remove { color:#7b4f3d; font-size:20rpx; flex:none; padding:0 2rpx 9rpx; }
.go-shopping { display:inline-block; background:#146444; color:#fff; border-radius:16rpx; padding:15rpx 29rpx; margin-top:24rpx; }
.cart-footer { position:fixed; bottom:calc(99rpx + env(safe-area-inset-bottom)); left:0; right:0; z-index:13; padding:12rpx 24rpx; background:#fff; border-top:1rpx solid #dde6df; display:flex; justify-content:space-between; align-items:center; gap:15rpx; }
.total-title { display:block; font-size:20rpx; color:#526759; }.total { font-size:35rpx; }
.checkout { flex:none; background:#146444; color:#fff; border-radius:16rpx; font-size:24rpx; font-weight:750; height:69rpx; line-height:69rpx; padding:0 34rpx; margin:0; }
.checkout[disabled] { color:#627366; background:#e4e8e2; }
</style>
