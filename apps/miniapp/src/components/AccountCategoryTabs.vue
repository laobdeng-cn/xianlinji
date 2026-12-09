<template>
  <view class="account-tabs" role="tablist" :aria-label="label" :style="{ '--tab-count': tabs.length }">
    <button v-for="tab in tabs" :key="tab.key" class="account-tab" :class="{ active: modelValue === tab.key }"
      role="tab" :aria-selected="modelValue === tab.key" @tap="emit('update:modelValue', tab.key)">
      <MarketIcon :name="tab.icon" :size="37" />
      <view class="tab-caption"><text>{{ tab.label }}</text><text v-if="tab.count !== undefined" class="tab-count">({{ tab.count }})</text></view>
    </button>
  </view>
</template>

<script setup lang="ts">
import MarketIcon from './MarketIcon.vue'

defineProps<{ label: string; modelValue: string; tabs: { key: string; label: string; icon: string; count?: number }[] }>()
const emit = defineEmits<{ 'update:modelValue': [key: string] }>()
</script>

<style scoped>
.account-tabs { display: grid; grid-template-columns: repeat(var(--tab-count), minmax(0,1fr)); gap: 2px; padding: 4px; border-radius: 16px; background: #fff; box-shadow: 0 4px 14px #213c2810; }
.account-tab { position: relative; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 5px; width: 100%; min-width: 0; min-height: 64px; margin: 0; padding: 6px 1px 10px; border: 0; background: transparent; color: #222c24; font-size: clamp(11px, 2.95vw, 15px); line-height: 1.35; font-weight: 700; }
.account-tab::after { border: 0; }
.tab-caption { display: flex; flex-wrap: wrap; gap: 0 3px; align-items: baseline; justify-content: center; }
.tab-count { font-size: 0.9em; white-space: nowrap; }
.account-tab.active { color: #1c7028; font-weight: 850; }
.account-tab.active::before { position: absolute; bottom: 3px; left: 50%; width: 26px; height: 3px; border-radius: 8px; background: currentColor; transform: translateX(-50%); content: ''; }
</style>
