<template>
  <view class="product-tile" :class="{ 'product-tile--wide': wide }" @tap="open">
    <view class="tile-image">
      <ProductCover :src="product.image_url" :name="product.name" :emoji-size="100" style="display:block;width:100%;height:100%" />
      <text v-if="!product.stock_quantity" class="stock-label">暂时无货</text>
    </view>
    <view class="tile-body">
      <text class="product-title">{{ product.name }}</text>
      <text v-if="product.origin_place" class="product-subtitle">{{ product.origin_place }}</text>
      <view class="tile-price">
        <view class="price-main"><text class="currency">¥</text><text class="price">{{ yuan(product.price) }}</text>
          <text v-if="product.unit" class="price-unit"> / {{ product.unit }}</text></view>
        <button v-if="product.stock_quantity" class="quick-add" :aria-label="'加入购物车 ' + product.name" @tap.stop="add">＋</button>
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
async function add() {
  try {
    if (!await addToCart(props.product)) return uni.showToast({ title: '该商品暂时无货', icon: 'none' })
    uni.showToast({ title: '已加入购物车', icon: 'success' })
  } catch { uni.showToast({ title: '购物车更新失败，请重试', icon: 'none' }) }
}
</script>

<style scoped>
.product-tile { min-width:0; background:#fff; border:1rpx solid #dfe7db; border-radius:22rpx; overflow:hidden; }
.tile-image { background:#eaf0e6; position:relative; }
.stock-label { position:absolute; left:12rpx; bottom:11rpx; color:#fff; background:#2a3d33; border-radius:6rpx; padding:5rpx 10rpx; font-size:19rpx; }
.product-title,.product-subtitle { display:block; overflow:hidden; white-space:nowrap; text-overflow:ellipsis; }
.product-title { font-weight:780; color:#203328; }
.product-subtitle { font-size:21rpx; color:#596e61; margin-top:5rpx; }
.tile-price { display:flex; align-items:center; justify-content:space-between; min-height:62rpx; margin-top:6rpx; }
.price-main { min-width:0; color:#a64224; font-weight:850; font-variant-numeric:tabular-nums; white-space:nowrap; }
.currency { font-size:21rpx; }
.price-unit { display:block; overflow:hidden; text-overflow:ellipsis; color:#5f7065; font-size:19rpx; font-weight:500; }
.quick-add { margin:0; padding:0; background:#e4efdf; color:#215a41; border-radius:18rpx; text-align:center; flex:none; }
.product-tile--wide { display:flex; align-items:stretch; }
.product-tile--wide .tile-image { flex:0 0 37%; height:auto; }
.product-tile--wide .tile-image :deep(.product-cover) { position:absolute; inset:0; }
.product-tile--wide .tile-body { flex:1; min-width:0; display:flex; flex-direction:column; justify-content:center; }

.tile-image { height: auto; aspect-ratio: 4 / 3; }
.tile-body { padding: 12px; }
.product-title { font-size: 15px; white-space: normal; overflow-wrap: anywhere; line-height: 1.4; }
.product-subtitle, .price-unit { font-size: 12px; }
.tile-price { gap: 8px; }
.price { font-size: 18px; }
.quick-add { width: 36px; height: 36px; line-height: 36px; font-size: 19px; }
.product-tile--wide .tile-image { min-height: 92px; }
.product-tile--wide .tile-body { padding: 12px; }
</style>
