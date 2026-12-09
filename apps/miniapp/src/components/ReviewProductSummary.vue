<template>
  <view class="review-summary" @tap="$emit('open')">
    <ProductCover class="summary-photo" :src="image" :name="name" :emoji-size="58" />
    <view class="summary-info">
      <text class="summary-name">{{ name }}</text>
      <text v-if="price" class="summary-price">¥{{ yuan(price) }}</text>
      <slot />
    </view>
    <MarketIcon class="summary-arrow" name="chevron" :size="23" />
  </view>
</template>

<script setup lang="ts">
import MarketIcon from './MarketIcon.vue'
import ProductCover from './ProductCover.vue'
import { yuan } from '@/services/api'
defineProps<{ image?: string; name: string; price?: string }>()
defineEmits<{ (event: 'open'): void }>()
</script>

<style scoped>
.review-summary { display:flex; align-items:center; gap:clamp(8px,2.7vw,15px); min-width:0; text-align:left; }
.summary-photo { display:block; flex:none; width:clamp(72px,22vw,121px); height:clamp(68px,19vw,109px); overflow:hidden; border-radius:10px; background:#edf6e9; }
.summary-info { flex:1; min-width:0; }
.summary-name { display:-webkit-box; overflow:hidden; color:#182019; font-weight:820; font-size:clamp(14px,4vw,18px); line-height:1.32; overflow-wrap:anywhere; -webkit-box-orient:vertical; -webkit-line-clamp:2; }
.summary-price { display:block; margin-top:4px; color:#d92329; font-size:clamp(15px,4.4vw,21px); font-weight:850; line-height:1.22; }
</style>
