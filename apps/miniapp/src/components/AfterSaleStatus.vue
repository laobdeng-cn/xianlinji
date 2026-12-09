<template>
  <view class="sale-status" :class="tone">
    <view class="status-main">
      <view class="status-icon">
        <image class="status-svg" :src="statusSvg" mode="aspectFit" aria-hidden="true" />
      </view>
      <view class="status-copy">
        <text class="status-title">{{ title }}</text>
        <text class="status-description">{{ description }}</text>
      </view>
    </view>
    <slot />
  </view>
</template>

<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  title: string
  description: string
  icon: string
  tone?: 'done' | 'active' | 'issue'
}>()

const statusSvg = computed(() => {
  if (props.icon === 'truck') return '/static/storefront/icons/auth-benefit-truck.svg'
  if (props.icon === 'shield') return '/static/storefront/icons/auth-benefit-shield.svg'
  if (props.icon === 'live-hall-clock') return '/static/storefront/icons/region-clock-gray.svg'
  if (props.icon === 'settings-info') return '/static/storefront/icons/set-info.svg'
  return '/static/storefront/icons/as-refund-red.svg'
})
</script>

<style scoped>
.sale-status {
  --status-ink: #1a1a1a;
  --status-copy: #8c8c8c;
  --status-border: #f1f1f4;
  --status-icon-bg: #fff2f3;
  padding: 16px;
  border-radius: 16px;
  background: #ffffff;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.025);
  box-sizing: border-box;
}

.sale-status.issue {
  --status-icon-bg: #fff3eb;
}

.sale-status.done {
  --status-icon-bg: #f2f8f3;
}

.status-main {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}

.status-icon {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 46px;
  height: 46px;
  border-radius: 13px;
  background: var(--status-icon-bg);
}

.status-svg {
  width: 24px;
  height: 24px;
}

.status-copy {
  min-width: 0;
  flex: 1;
}

.status-title,
.status-description {
  display: block;
  overflow-wrap: anywhere;
}

.status-title {
  color: var(--status-ink);
  font-size: 18px;
  font-weight: 800;
  line-height: 1.25;
}

.status-description {
  margin-top: 5px;
  color: var(--status-copy);
  font-size: 12.5px;
  line-height: 1.5;
}
</style>
