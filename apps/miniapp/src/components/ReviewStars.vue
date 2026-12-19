<template>
  <view class="review-stars" :class="{ interactive }" :aria-label="label">
    <template v-if="interactive">
      <button v-for="star in 5" :key="star" class="star" :class="{ filled: star <= value }" :aria-label="label + ' ' + star + '星'"
        :aria-pressed="star === value" :disabled="disabled" @tap="$emit('update:value', star)">★</button>
    </template>
    <text v-else v-for="star in 5" :key="star" class="star" :class="{ filled: star <= Math.round(value) }" aria-hidden="true">★</text>
  </view>
</template>

<script setup lang="ts">
withDefaults(defineProps<{ value: number; label?: string; interactive?: boolean; disabled?: boolean }>(), { label: '评分' })
defineEmits<{ (event: 'update:value', value: number): void }>()
</script>

<style scoped>
.review-stars { display:inline-flex; align-items:center; flex:none; gap:var(--review-star-gap,3px); white-space:nowrap; }
.star { display:grid; place-items:center; margin:0; padding:0; border:0; background:transparent; color:#c7d0c8; font-size:var(--review-star-size,18px); line-height:1.15; }
.star::after { border:0; }
.star.filled { color:#f5aa0b; }
.interactive .star { min-width:var(--review-star-target,36px); min-height:42px; }
.interactive .star[disabled] { opacity:.72; background:transparent; }
</style>
