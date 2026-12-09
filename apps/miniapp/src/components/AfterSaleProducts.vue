<template>
  <view class="sale-products">
    <view v-for="product in products" :key="product.id" class="sale-product">
      <ProductCover
        class="sale-image"
        :src="product.image || (product.productId ? catalog[product.productId] : '')"
        :name="product.name"
        :emoji-size="44"
      />
      <view class="product-copy">
        <text class="product-name">{{ product.name }}</text>
        <text v-if="product.unit" class="product-unit">{{ product.unit }}</text>
      </view>
      <view class="product-right">
        <text v-if="product.unitPrice" class="product-price">¥{{ yuan(product.unitPrice) }}</text>
        <text class="product-qty">×{{ product.quantity }}</text>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import ProductCover from './ProductCover.vue'
import { yuan } from '@/services/api'
import type { SaleProduct } from '@/services/after-sale-ui'

withDefaults(defineProps<{ products: SaleProduct[]; catalog?: Record<string, string> }>(), { catalog: () => ({}) })
</script>

<style scoped>
.sale-products {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.sale-product {
  display: flex;
  align-items: flex-start;
  gap: 11px;
  min-width: 0;
}

.sale-image {
  display: block;
  flex: none;
  width: 80px;
  height: 72px;
  overflow: hidden;
  border-radius: 10px;
  background: #f5f5f7;
}

.product-copy {
  flex: 1;
  min-width: 0;
  padding-top: 2px;
}

.product-name {
  display: -webkit-box;
  overflow: hidden;
  font-weight: 700;
  color: #1a1a1a;
  font-size: 15px;
  line-height: 1.35;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.product-unit {
  display: block;
  margin-top: 6px;
  color: #8c8c8c;
  font-size: 12px;
  line-height: 1.35;
}

.product-right {
  flex: none;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  padding-top: 2px;
}

.product-price {
  color: #dc2430;
  font-size: 15px;
  font-weight: 700;
  line-height: 1.25;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.product-qty {
  margin-top: 6px;
  color: #8c8c8c;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
</style>
