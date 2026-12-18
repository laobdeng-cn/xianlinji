<template>
  <view class="product-cover">
    <image
      v-if="resolved"
      :src="resolved"
      class="product-image"
      :class="{ 'product-image--ready': loaded }"
      mode="aspectFill"
      lazy-load
      @load="onLoad"
      @error="onError"
    />
    <!-- Show a real placeholder until native image reports successful decode. -->
    <text v-if="!loaded" class="fallback" :style="{fontSize: emojiSize + 'rpx'}">
      {{ produceEmoji(name) }}
    </text>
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
const loaded = ref(false)
let sequence = 0

watch(() => props.src, async src => {
  const current = ++sequence
  loaded.value = false
  resolved.value = ''
  if (!src) return
  try {
    const url = await productImageSource(src)
    if (sequence === current) resolved.value = url
  } catch (error) {
    if (import.meta.env.DEV) console.warn('[自戎贡耕] 图片加载地址获取失败', error)
    if (sequence === current) resolved.value = ''
  }
}, { immediate: true })

function onLoad() {
  loaded.value = true
}

function onError(event: Event) {
  loaded.value = false
  const original = imageUrl(props.src)
  if (import.meta.env.DEV) {
    console.warn('[自戎贡耕] 商品图片解码失败', event, resolved.value)
  }
  // #ifdef MP-WEIXIN
  if (import.meta.env.DEV && /^http:\/\/(?:127\.0\.0\.1|localhost)(?::\d+)?\//i.test(original)
      && resolved.value !== original) {
    resolved.value = original
    return
  }
  // #endif
  resolved.value = ''
}
</script>

<style scoped>
/* The WeChat custom-component host is separately sized by each parent. */
.product-cover{position:relative;width:100%;height:100%;display:flex;align-items:center;justify-content:center;overflow:hidden;background:#f5f5f7}
.product-image{width:100%;height:100%;display:block;opacity:0;transition:opacity 0.22s ease}
.product-image--ready{opacity:1}
.fallback{position:absolute;left:0;top:0;width:100%;height:100%;display:flex;align-items:center;justify-content:center;line-height:1}
</style>
