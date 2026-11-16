<template>
  <view class="product-tile" @tap="open">
    <view class="tile-image">
      <image v-if="product.image_url" :src="imageUrl(product.image_url)" mode="aspectFill" class="photo" />
      <text v-else class="fallback">{{ produceEmoji(product.name) }}</text>
      <text class="origin" v-if="product.origin_place">{{ product.origin_place }}直供</text>
    </view>
    <view class="tile-body">
      <text class="product-title">{{ product.name }}</text>
      <text class="product-subtitle">新鲜优选 · {{ product.unit }}</text>
      <view class="tile-price">
        <view><text class="currency">¥</text><text class="price">{{ yuan(product.price) }}</text><text class="unit">/{{ product.unit }}</text></view>
        <view class="round-cart" @tap.stop="add">＋</view>
      </view>
    </view>
  </view>
</template>
<script setup lang="ts">
import { imageUrl, produceEmoji, yuan, type Product } from '@/services/api'
import { addToCart } from '@/services/cart'
const props = defineProps<{ product: Product }>()
function open() { uni.navigateTo({ url: '/pages/product/detail?id=' + encodeURIComponent(props.product.id) }) }
function add() {
  if (!addToCart(props.product)) return uni.showToast({ title: '该商品暂时无货', icon: 'none' })
  uni.showToast({ title: '已加入购物车', icon: 'success' })
}
</script>
<style scoped>
.product-tile{background:#fff;border-radius:25rpx;overflow:hidden;box-shadow:0 6rpx 24rpx rgba(21,69,30,.06)}
.tile-image{height:265rpx;background:linear-gradient(145deg,#e4f4d7,#f8f6df);position:relative;display:flex;justify-content:center;align-items:center}
.photo{width:100%;height:100%}
.fallback{font-size:115rpx}
.origin{position:absolute;bottom:0;left:0;background:rgba(16,116,54,.91);color:#fff;border-radius:0 14rpx 0 0;padding:5rpx 15rpx;font-size:20rpx}
.tile-body{padding:17rpx 17rpx 19rpx}
.product-title{display:block;font-size:27rpx;font-weight:700;color:#1b3522;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.product-subtitle{display:block;font-size:20rpx;color:#8b988d;margin-top:6rpx}
.tile-price{display:flex;justify-content:space-between;align-items:end;margin-top:19rpx}
.currency,.price{color:#f15b1e;font-weight:800}
.currency{font-size:22rpx}.price{font-size:33rpx}.unit{color:#6d756e;font-size:19rpx}
.round-cart{background:#ff6c30;color:#fff;width:47rpx;height:47rpx;border-radius:50%;font-size:36rpx;line-height:44rpx;text-align:center}
</style>
