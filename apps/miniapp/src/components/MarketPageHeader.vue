<template>
  <view class="market-page-header">
    <view class="header-navigation">
      <StorefrontTop :back="back" />
      <view class="header-identity"><MarketIcon name="leaf" :size="29" /><text>自戎贡耕</text></view>
    </view>
    <text v-if="title" class="header-title">{{ title }}</text>
  </view>
</template>

<script setup lang="ts">
import MarketIcon from './MarketIcon.vue'
import StorefrontTop from './StorefrontTop.vue'

withDefaults(defineProps<{ title?: string; back?: boolean }>(), { back: true })
</script>

<style scoped>
.market-page-header { position: sticky; z-index: 26; top: 0; padding-bottom: 1px; background: var(--ui-header-background, var(--ui-bg, #f5f5f7)); color: var(--ui-text, #18181b); border-bottom: 1px solid var(--ui-line, #ececf0); }
.header-navigation { position: relative; }
.header-identity { position: absolute; bottom: 0; left: 50%; transform: translateX(-50%); display: flex; align-items: center; justify-content: center; min-height: var(--ui-tap, 44px); gap: 5px; color: var(--ui-brand, #dc2430); font-size: 16px; font-weight: 800; line-height: 1.25; white-space: nowrap; pointer-events: none; }
.header-title { display: block; margin: 4px var(--ui-gutter, 16px) 12px; text-align: center; color: var(--ui-text, #18181b); font-size: clamp(20px, 5.4vw, 26px); font-weight: 800; line-height: 1.25; }
</style>
