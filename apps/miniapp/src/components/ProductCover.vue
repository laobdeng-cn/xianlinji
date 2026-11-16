<template>
  <view class="product-cover">
    <image v-if="resolved" :src="resolved" class="product-image" mode="aspectFill" @error="onError"/>
    <text v-else class="fallback" :style="{fontSize: emojiSize + 'rpx'}">{{produceEmoji(name)}}</text>
  </view>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { produceEmoji, imageUrl } from '@/services/api'
import { productImageSource } from '@/services/product-image'

const props = withDefaults(defineProps<{
  src: string | null | undefined
  name: string
  emojiSize?: number
}>(), { emojiSize: 90 })
const resolved = ref('')
let sequence = 0

watch(() => props.src, async src => {
  const current = ++sequence
  resolved.value = ''
  if (!src) return
  try {
    const url = await productImageSource(src)
    if (sequence === current) resolved.value = url
  } catch {
    // Never block commerce UI because an optional image did not load.
    if (sequence === current) resolved.value = ''
  }
}, { immediate: true })

function onError() {
  const original = imageUrl(props.src)
  // The downloaded temp path may be unusable on some simulator versions.
  // Fall back to the previously working original only in local dev builds.
  // #ifdef MP-WEIXIN
  if (import.meta.env.DEV && /^http:\/\/(?:127\.0\.0\.1|localhost)(?::\d+)?\//i.test(original)
      && resolved.value !== original) {
    console.warn('[鲜邻集] 本地临时图片无法显示，回退到模拟器 HTTP 图片预览')
    resolved.value = original
    return
  }
  // #endif
  resolved.value = ''
}
</script>

<style scoped>
.product-cover{width:100%;height:100%;display:flex;justify-content:center;align-items:center}
.product-image{width:100%;height:100%;display:block}
.fallback{line-height:1}
</style>
