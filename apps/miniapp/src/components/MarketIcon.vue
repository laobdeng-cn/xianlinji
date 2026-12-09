<template>
  <image class="market-icon" :class="{ 'light-green': lightGreen }" :src="'/static/storefront/icons/' + name + '.svg'" mode="aspectFit"
    :style="{ '--icon-mobile': size + 'rpx', '--icon-limit': size * 0.6 + 'px' }" aria-hidden="true" />
</template>

<script setup lang="ts">
withDefaults(defineProps<{ name: string; size?: number; lightGreen?: boolean }>(), { size: 34 })
</script>

<style scoped>
.market-icon { display: block; flex: none; width: min(var(--icon-mobile), var(--icon-limit)); height: min(var(--icon-mobile), var(--icon-limit)); }
.market-icon.light-green { filter: brightness(0) invert(.78) sepia(1) hue-rotate(60deg) saturate(1.7); }
</style>
