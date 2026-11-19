<template>
  <view class="product-tile" :class="{ 'product-tile--wide': wide }" @tap="open">
    <view class="tile-image">
      <ProductCover :src="product.image_url" :name="product.name" :emoji-size="100" style="display:block;width:100%;height:100%" />
      <text v-if="!product.stock_quantity" class="stock-label">暂时无货</text>
    </view>
    <view class="tile-body">
      <text class="product-title">{{ product.name }}</text>
      <text class="product-subtitle">{{ [product.origin_place, product.unit].filter(Boolean).join(' · ') }}</text>
      <view class="tile-price">
        <view class="price-main"><text class="currency">¥</text><text class="price">{{ yuan(product.price) }}</text></view>
        <view v-if="product.stock_quantity" class="quick-add" aria-label="加入购物车" @tap.stop="add">＋</view>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { yuan, type Product } from '@/services/api'
import ProductCover from '@/components/ProductCover.vue'
import { addToCart } from '@/services/cart'

const props = defineProps<{ product: Product; wide?: boolean }>()
function open() { uni.navigateTo({ url: '/pages/product/detail?id=' + encodeURIComponent(props.product.id) }) }
function add() {
  if (!addToCart(props.product)) return uni.showToast({ title: '该商品暂时无货', icon: 'none' })
  uni.showToast({ title: '已加入购物车', icon: 'success' })
}
</script>

<style scoped>
.product-tile { min-width:0; background:#fff; border:1rpx solid #e0e8df; border-radius:18rpx; overflow:hidden; }
.tile-image { height:219rpx; background:#e5eee2; position:relative; }
.stock-label { position:absolute; left:12rpx; bottom:11rpx; color:#fff; background:#2a3d33; border-radius:6rpx; padding:5rpx 10rpx; font-size:19rpx; }
.tile-body { padding:13rpx 13rpx 12rpx; }
.product-title,.product-subtitle { display:block; overflow:hidden; white-space:nowrap; text-overflow:ellipsis; }
.product-title { font-size:26rpx; font-weight:750; color:#203328; }
.product-subtitle { font-size:21rpx; color:#607266; margin-top:4rpx; }
.tile-price { display:flex; align-items:center; justify-content:space-between; min-height:54rpx; margin-top:6rpx; gap:5rpx; }
.price-main { min-width:0; color:#ad3f1c; font-weight:850; font-variant-numeric:tabular-nums; }
.currency { font-size:21rpx; }.price { font-size:30rpx; overflow-wrap:anywhere; }
.quick-add { width:50rpx; height:50rpx; line-height:48rpx; background:#e2f1e4; color:#17593d; border-radius:15rpx; font-size:33rpx; text-align:center; flex:none; }
.product-tile--wide { display:flex; align-items:stretch; }
.product-tile--wide .tile-image { flex:0 0 37%; height:auto; min-height:176rpx; }
.product-tile--wide .tile-image :deep(.product-cover) { position:absolute; inset:0; }
.product-tile--wide .tile-body { flex:1; min-width:0; display:flex; flex-direction:column; justify-content:center; padding:17rpx; }
</style>
