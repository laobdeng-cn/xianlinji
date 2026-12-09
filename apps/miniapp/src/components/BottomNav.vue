<template>
  <view class="bottom-nav" :class="{ 'home-style': homeStyle, 'flat-live': flatLive }" aria-label="主导航">
    <view v-for="tab in tabs" :key="tab.key" class="bottom-nav-item" :class="{ chosen: current === tab.key, 'live-nav': tab.key === 'live' }"
      :aria-current="current === tab.key ? 'page' : undefined" @tap="go(tab.url, tab.key)">
      <view class="nav-icon-wrap">
        <image v-if="homeStyle" class="nav-svg" :src="homeIcon(tab.key, current === tab.key)" mode="aspectFit" aria-hidden="true" />
        <view v-else :class="['nav-icon', tab.key]" />
        <text v-if="tab.key === 'cart' && cartBadge > 0" class="cart-badge">{{ cartBadge > 99 ? '99+' : cartBadge }}</text>
      </view>
      <text>{{ tab.label }}</text>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(defineProps<{ current: string; homeStyle?: boolean; flatLive?: boolean; cartBadge?: number }>(), {
  cartBadge: 0,
})
const tabs = computed(() => [
  { key: 'home', label: '首页', url: '/pages/index/index' },
  { key: 'category', label: '分类', url: '/pages/category/index' },
  props.homeStyle
    ? { key: 'live', label: '直播', url: '/pages/live/index' }
    : { key: 'nearby', label: '附近', url: '/pages/nearby/index' },
  { key: 'cart', label: '购物车', url: '/pages/cart/index' },
  { key: 'mine', label: '我的', url: '/pages/mine/index' },
])
function homeIcon(key: string, active: boolean) {
  if (key === 'home') return active ? '/static/storefront/icons/tab-home-active.svg' : '/static/storefront/icons/tab-home.svg'
  if (key === 'category') return active ? '/static/storefront/icons/tab-category-active.svg' : '/static/storefront/icons/tab-category.svg'
  if (key === 'live') return active ? '/static/storefront/icons/tab-live-active.svg' : '/static/storefront/icons/tab-live.svg'
  if (key === 'cart') return active ? '/static/storefront/icons/tab-cart-active.svg' : '/static/storefront/icons/tab-cart.svg'
  return active ? '/static/storefront/icons/tab-mine-active.svg' : '/static/storefront/icons/tab-mine.svg'
}
function go(url: string, key: string) {
  if (key === props.current) return
  uni.reLaunch({ url })
}
</script>

<style scoped>
.bottom-nav { position: fixed; bottom: 0; left: 0; right: 0; z-index: 20; box-sizing: border-box; max-width: var(--ui-max-width, 760px); height: calc(var(--ui-nav-height, 56px) + env(safe-area-inset-bottom, 0px)); margin: 0 auto; display: flex; align-items: stretch; justify-content: space-around; background: var(--ui-surface, #ffffff); border-top: 1px solid var(--ui-line, #e3e8df); box-shadow: none; padding: 0 var(--ui-gutter, 12px) env(safe-area-inset-bottom, 0px); }
.bottom-nav.home-style { border-top-color: #ececf0; background: #ffffff; padding: 0 8px env(safe-area-inset-bottom, 0px); }
.bottom-nav-item { flex: 1; min-width: 0; min-height: var(--ui-tap, 44px); display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 3px; color: var(--ui-muted, #606b62); font-size: 11px; font-weight: 500; line-height: 1.2; white-space: nowrap; }
.home-style .bottom-nav-item { color: #333333; gap: 2px; font-size: 11px; font-weight: 500; }
.bottom-nav-item:active { opacity: 0.72; }
.bottom-nav-item.chosen { color: var(--ui-brand, #23533a); font-weight: 700; }
.home-style .bottom-nav-item.chosen { color: #dc2430; font-weight: 600; }
.nav-icon-wrap { position: relative; width: 38px; height: 26px; border-radius: var(--ui-radius-sm, 8px); display: flex; align-items: center; justify-content: center; background: transparent; }
.chosen .nav-icon-wrap { background: var(--ui-brand-soft, #ebf2ed); }
.home-style .chosen .nav-icon-wrap { background: transparent; }
.nav-svg { width: 24px; height: 24px; display: block; }
.nav-icon { position: relative; width: 22px; height: 21px; }
.nav-icon::before, .nav-icon::after { content: ''; display: block; position: absolute; box-sizing: border-box; }
.home::before { top: 2px; left: 4px; width: 12px; height: 12px; transform: rotate(45deg); border-top: 2px solid currentColor; border-left: 2px solid currentColor; border-radius: 1px; }
.home::after { bottom: 2px; left: 3px; width: 14px; height: 9px; border: 2px solid currentColor; border-top: 0; border-radius: 0 0 2px 2px; }
.category::before { top: 2px; left: 3px; width: 6px; height: 6px; border-radius: 1px; background: currentColor; box-shadow: 8px 0 currentColor, 0 8px currentColor, 8px 8px currentColor; }
.live::before { top: 4px; left: 2px; width: 13px; height: 12px; border: 2px solid currentColor; border-radius: 3px; }
.live::after { top: 6px; left: 15px; width: 0; height: 0; border-top: 4px solid transparent; border-bottom: 4px solid transparent; border-right: 5px solid currentColor; }
.nearby::before { top: 2px; left: 4px; width: 12px; height: 12px; border: 2px solid currentColor; border-radius: 50% 50% 50% 1px; transform: rotate(-45deg); }
.nearby::after { top: 6px; left: 8px; width: 4px; height: 4px; border-radius: 50%; background: currentColor; }
.cart::before { top: 3px; left: 2px; width: 16px; height: 11px; transform: skew(-9deg); border: 2px solid currentColor; border-radius: 2px 2px 4px 2px; }
.cart::after { bottom: 1px; left: 5px; width: 3px; height: 3px; border-radius: 50%; background: currentColor; box-shadow: 7px 0 currentColor; }
.mine::before { top: 1px; left: 6px; width: 7px; height: 7px; border: 2px solid currentColor; border-radius: 50%; }
.mine::after { bottom: 1px; left: 3px; width: 14px; height: 7px; border: 2px solid currentColor; border-radius: 7px 7px 1px 1px; }
.chosen .home::before { background: currentColor; }
.chosen .home::after { background: linear-gradient(90deg, currentColor 0 37%, var(--ui-brand-soft, #ebf2ed) 37% 63%, currentColor 63% 100%); }
.chosen .live::before { background: currentColor; }
.chosen .nearby::before { background: currentColor; }
.chosen .nearby::after { background: var(--ui-brand-soft, #ebf2ed); }
.chosen .mine::before, .chosen .mine::after { background: currentColor; }
.cart-badge { position: absolute; z-index: 1; top: -3px; right: 0; min-width: 16px; height: 16px; padding: 0 4px; border-radius: var(--ui-radius-sm, 8px); background: var(--ui-purchase, #ad3e1b); color: #ffffff; font-size: 10px; font-weight: 700; line-height: 16px; text-align: center; }
.home-style .cart-badge { top: -4px; right: 1px; min-width: 17px; height: 17px; border-radius: 999px; background: #dc2430; line-height: 17px; box-sizing: border-box; }
</style>
