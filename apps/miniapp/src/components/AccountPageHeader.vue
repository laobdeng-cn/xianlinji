<template>
  <view class="account-nav">
    <StorefrontTop back :custom-back="customBack" @back="$emit('back')" />
    <text class="account-nav-title" role="heading">{{ title }}</text>
  </view>
  <view v-if="banner" class="account-banner" :class="{ 'with-intro': $slots.default }">
    <view class="banner-inner">
      <view class="brand-copy">
        <text class="brand-name">自戎贡耕</text>
        <text class="brand-caption">本地农产 · 直播带货</text>
      </view>
      <text v-if="preview" class="preview-mark">演示数据</text>
    </view>
    <view v-if="$slots.default" class="banner-intro"><slot /></view>
  </view>
</template>

<script setup lang="ts">
import StorefrontTop from './StorefrontTop.vue'

defineProps<{ title: string; banner?: boolean; preview?: boolean; produce?: boolean; customBack?: boolean }>()
defineEmits<{ (event: 'back'): void }>()
</script>

<style scoped>
.account-nav { position: sticky; top: 0; z-index: 22; background: var(--ui-header-background, var(--ui-bg, #f5f5f7)); color: var(--ui-text, #18181b); border-bottom: 1px solid var(--ui-line, #ececf0); }
.account-nav-title { position: absolute; left: 50%; bottom: 0; display: flex; align-items: center; justify-content: center; min-height: var(--ui-tap, 44px); max-width: calc(100% - 132px); color: var(--ui-text, #18181b); font-size: clamp(16px, 4.4vw, 19px); font-weight: 700; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; transform: translateX(-50%); pointer-events: none; }
.account-banner { background: var(--ui-header-background, var(--ui-bg, #f5f5f7)); border-bottom: 1px solid var(--ui-line, #ececf0); }
.banner-inner { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px var(--ui-gutter, 16px); }
.with-intro .banner-inner { padding-bottom: 8px; }
.brand-copy { display: flex; align-items: baseline; flex-wrap: wrap; min-width: 0; gap: 4px 10px; }
.brand-name { color: var(--ui-brand, #dc2430); font-size: clamp(16px, 4.4vw, 19px); line-height: 1.2; font-weight: 800; letter-spacing: -0.01em; }
.brand-caption { color: var(--ui-muted, #6b7280); font-size: 12px; line-height: 1.35; }
.preview-mark { flex: none; padding: 2px 8px; border: 1px solid var(--ui-line, #ececf0); border-radius: var(--ui-radius-sm, 8px); background: var(--ui-surface, #ffffff); color: var(--ui-muted, #6b7280); font-size: 11px; font-weight: 600; line-height: 1.4; }
.banner-intro { padding: 0 var(--ui-gutter, 16px) 14px; color: var(--ui-text, #18181b); font-size: 14px; line-height: 1.55; }
</style>
