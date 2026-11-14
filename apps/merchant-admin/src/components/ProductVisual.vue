<script setup lang="ts">
import { productEmoji, productTone } from '../api/catalog'
defineProps<{ name: string; imageUrl?: string | null; large?: boolean }>()
</script>

<template>
  <div class="product-visual" :class="[productTone(name), { 'product-visual--large': large }]">
    <img v-if="imageUrl" :src="imageUrl" :alt="name" loading="lazy" />
    <span v-else role="img" :aria-label="name">{{ productEmoji(name) }}</span>
  </div>
</template>
