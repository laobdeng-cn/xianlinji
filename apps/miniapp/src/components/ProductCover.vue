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
    <!-- Unified brand placeholder shown while loading or when image is absent/failed. -->
    <image
      v-if="!loaded"
      src="/static/storefront/product-placeholder.png"
      class="fallback-image"
      mode="aspectFill"
      :aria-label="name || '商品默认图'"
    />
  </view>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { imageUrl } from '@/services/api'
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
.product-cover{position:relative;z-index:0;isolation:isolate;width:100%;height:100%;display:flex;align-items:center;justify-content:center;overflow:hidden;background:#F6F3EC}
.product-image{width:100%;height:100%;display:block;opacity:0;transition:opacity 0.22s ease;position:relative;z-index:1}
.product-image--ready{opacity:1}
.fallback-image{position:absolute;inset:0;width:100%;height:100%;display:block;z-index:0}
</style>
