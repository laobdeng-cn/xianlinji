<script setup lang="ts">
import { ref, watch } from 'vue'
import { productEmoji, productTone } from '../api/catalog'
const props = defineProps<{ name: string; imageUrl?: string | null; large?: boolean }>()
const imgFailed = ref(false)
watch(() => props.imageUrl, () => { imgFailed.value = false })
</script>

<template>
  <div class="product-visual" :class="[productTone(name), { 'product-visual--large': large }]">
    <img v-if="imageUrl && !imgFailed" :src="imageUrl" :alt="name" loading="lazy" @error="imgFailed = true" />
    <span v-else role="img" :aria-label="name">{{ productEmoji(name) }}</span>
  </div>
</template>
