<template>
  <view class="bottom-nav home-style" :class="{ 'flat-live': flatLive }" aria-label="主导航">
    <view
      v-for="tab in tabs"
      :key="tab.key"
      class="bottom-nav-item"
      :class="{ chosen: current === tab.key, 'live-nav': tab.key === 'live' }"
      :aria-current="current === tab.key ? 'page' : undefined"
      @tap="go(tab.url, tab.key)"
    >
      <view class="nav-icon-wrap">
        <image class="nav-svg" :src="tabIcon(tab.key, current === tab.key)" mode="aspectFit" aria-hidden="true" />
        <text
          v-if="tab.key === 'cart' && cartBadge > 0"
          class="cart-badge"
          :class="{ 'cart-badge--pop': badgePop }"
        >{{ cartBadge > 99 ? '99+' : cartBadge }}</text>
      </view>
      <text>{{ tab.label }}</text>
    </view>
  </view>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'

const props = withDefaults(defineProps<{ current: string; homeStyle?: boolean; flatLive?: boolean; cartBadge?: number }>(), {
  cartBadge: 0,
})

const tabs = [
  { key: 'home', label: '首页', url: '/pages/index/index' },
  { key: 'category', label: '分类', url: '/pages/category/index' },
  { key: 'live', label: '看直播', url: '/pages/live/index' },
  { key: 'cart', label: '菜篮子', url: '/pages/cart/index' },
  { key: 'mine', label: '我的', url: '/pages/mine/index' },
] as const

const badgePop = ref(false)
let popTimer: ReturnType<typeof setTimeout> | undefined

watch(() => props.cartBadge, (next, prev) => {
  if (typeof prev === 'number' && next > prev) {
    badgePop.value = false
    if (popTimer) clearTimeout(popTimer)
    setTimeout(() => { badgePop.value = true }, 16)
    popTimer = setTimeout(() => { badgePop.value = false }, 360)
  }
})

function tabIcon(key: string, active: boolean) {
  if (key === 'home') return active ? '/static/storefront/icons/tab-home-active.png' : '/static/storefront/icons/tab-home.png'
  if (key === 'category') return active ? '/static/storefront/icons/tab-category-active.png' : '/static/storefront/icons/tab-category.png'
  if (key === 'live') return active ? '/static/storefront/icons/tab-live-active.png' : '/static/storefront/icons/tab-live.png'
  if (key === 'cart') return active ? '/static/storefront/icons/tab-cart-active.png' : '/static/storefront/icons/tab-cart.png'
  return active ? '/static/storefront/icons/tab-mine-active.png' : '/static/storefront/icons/tab-mine.png'
}

function go(url: string, key: string) {
  if (key === props.current) return
  uni.redirectTo({
    url,
    fail: () => { uni.reLaunch({ url }) },
  })
}
</script>

<style scoped>
.bottom-nav {
  position: fixed;
  bottom: 0;
  left: 0;
  right: 0;
  z-index: 20;
  box-sizing: border-box;
  max-width: var(--ui-max-width, 760px);
  height: calc(var(--ui-nav-height, 60px) + env(safe-area-inset-bottom, 0px));
  margin: 0 auto;
  display: flex;
  align-items: stretch;
  justify-content: space-around;
  background: #ffffff;
  border-top: 1px solid #e7e1d6;
  box-shadow: 0 -2px 10px rgba(28, 25, 23, 0.04);
  padding: 2px 6px env(safe-area-inset-bottom, 0px);
}
.bottom-nav-item {
  flex: 1;
  min-width: 0;
  min-height: var(--ui-tap, 48px);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 3px;
  color: #44403c;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.2;
  white-space: nowrap;
}
.bottom-nav-item:active { opacity: 0.72; }
.bottom-nav-item.chosen { color: #c8232c; font-weight: 700; }
.bottom-nav-item.live-nav:not(.chosen) { color: #234b36; }
.nav-icon-wrap {
  position: relative;
  width: 40px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.nav-svg { width: 26px; height: 26px; display: block; }
@keyframes badgePop {
  0% { transform: scale(1); }
  45% { transform: scale(1.28); }
  100% { transform: scale(1); }
}
.cart-badge {
  position: absolute;
  z-index: 1;
  top: -4px;
  right: 1px;
  min-width: 17px;
  height: 17px;
  padding: 0 4px;
  border-radius: 999px;
  background: #dc2430;
  color: #ffffff;
  font-size: 10px;
  font-weight: 700;
  line-height: 17px;
  text-align: center;
  box-sizing: border-box;
}
.cart-badge--pop { animation: badgePop 0.32s ease-out; }
</style>
