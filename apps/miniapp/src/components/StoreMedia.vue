<template>
  <view class="store-media" :class="{ 'store-media--fill': fill }">
    <image v-if="resolved" :key="resolved" class="store-media-image" :src="resolved" :aria-label="label"
      mode="aspectFill" @load="loaded = true" @error="resolved = ''; loaded = false" />
    <view v-if="!loaded" class="store-media-fallback"><slot /></view>
  </view>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { productImageSource } from '@/services/product-image'

const props = defineProps<{ src?: string | null; label?: string; fill?: boolean }>()
const resolved = ref('')
const loaded = ref(false)
watch(() => props.src, async (src, _previous, onCleanup) => {
  let current = true
  onCleanup(() => { current = false })
  loaded.value = false
  resolved.value = ''
  const path = await productImageSource(src)
  if (current) resolved.value = path
}, { immediate: true })
</script>

<style scoped>
.store-media { position: relative; display: block; overflow: hidden; }
.store-media--fill { width: 100%; height: 100%; }
.store-media-image,.store-media-fallback { position: absolute; inset: 0; width: 100%; height: 100%; }
.store-media-fallback { display: grid; place-items: center; }
</style>
