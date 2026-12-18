<template>
  <view class="storefront-top" :style="{ paddingTop: top + 'px' }">
    <view v-if="top" class="status-shield" :style="{ height: top + 'px' }" aria-hidden="true" />
    <view class="top-inner" :style="{ minHeight: bar + 'px', '--capsule-space': right + 'px' }">
      <button v-if="back" class="market-back" aria-label="返回" @tap="goBack"><MarketIcon name="back" :size="28" /></button>
      <view v-else-if="title" class="market-heading">
        <view class="market-brand"><text>自戎贡耕</text><MarketIcon name="leaf" :size="24" /></view>
        <text class="market-title">{{ title }}</text>
      </view>
      <slot v-else />
    </view>
  </view>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import MarketIcon from './MarketIcon.vue'

const props = defineProps<{ back?: boolean; title?: string; customBack?: boolean }>()
const emit = defineEmits<{ (event: 'back'): void }>()
const top = ref(0)
const bar = ref(48)
const right = ref(14)
// #ifdef MP-WEIXIN
function measureCapsule() {
  const info = typeof uni.getWindowInfo === 'function' ? uni.getWindowInfo() : uni.getSystemInfoSync()
  const capsule = uni.getMenuButtonBoundingClientRect()
  top.value = info.statusBarHeight || 0
  const valid = capsule.width > 0 && capsule.top >= top.value
  bar.value = valid ? Math.max(44, capsule.height + 2 * (capsule.top - top.value)) : 48
  right.value = valid ? Math.max(14, info.windowWidth - capsule.left + 10) : 14
}
measureCapsule()
onMounted(() => uni.onWindowResize?.(measureCapsule))
onUnmounted(() => uni.offWindowResize?.(measureCapsule))
// #endif
function goBack() {
  if (props.customBack) return emit('back')
  const home = () => uni.reLaunch({ url: '/pages/index/index' })
  if (getCurrentPages().length < 2) return home()
  uni.navigateBack({ delta: 1, fail: home })
}
</script>

<style scoped>
.status-shield { position: fixed; z-index: 32; inset: 0 0 auto; background: var(--ui-header-background, var(--ui-bg, #f5f5f7)); pointer-events: none; }
.top-inner { display: flex; align-items: center; padding-left: var(--ui-header-gutter, var(--ui-gutter, 16px)); padding-right: max(var(--ui-header-gutter, var(--ui-gutter, 16px)), calc(var(--capsule-space) - max(0px, (100vw - var(--ui-max-width, 760px)) / 2))); }
.market-heading { display: flex; align-items: center; min-width: 0; gap: 10px; padding: 6px 0; white-space: nowrap; }
.market-brand { display: inline-flex; align-items: center; gap: 4px; color: var(--ui-brand, #dc2430); font-size: clamp(19px, 5vw, 22px); font-weight: 800; line-height: 1.15; letter-spacing: -0.01em; }
.market-title { padding-left: 10px; border-left: 1px solid var(--ui-line, #ececf0); color: var(--ui-text, #18181b); font-size: clamp(15px, 4vw, 17px); font-weight: 700; line-height: 1.2; overflow: hidden; text-overflow: ellipsis; }
.market-back { display: flex; align-items: center; justify-content: center; flex: none; width: var(--ui-tap, 44px); height: var(--ui-tap, 44px); min-width: var(--ui-tap, 44px); min-height: var(--ui-tap, 44px); margin: 0; padding: 0; border-radius: var(--ui-radius, 10px); background: var(--ui-surface, #ffffff); border: 1px solid var(--ui-line, #ececf0); color: var(--ui-text, #18181b); }
.market-back:active { opacity: 0.72; }
.market-back::after { border: 0; }
</style>
