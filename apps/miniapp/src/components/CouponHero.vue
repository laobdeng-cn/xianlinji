<template>
  <view class="offer-hero">
    <view class="hero-glow" aria-hidden="true" />
    <view class="hero-copy">
      <text class="hero-title">{{ title }}</text>
      <text class="hero-subtitle">{{ subtitle }}</text>
      <view v-if="$slots.default" class="hero-slot">
        <slot />
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
defineProps<{ title: string; subtitle: string }>()
</script>

<style scoped>
.offer-hero {
  position: relative;
  overflow: hidden;
  border-radius: 16px;
  background: linear-gradient(135deg, #ee3b45 0%, #dc2430 56%, #be1523 100%);
  box-shadow: 0 6px 18px rgba(217, 36, 49, 0.22);
}

.hero-glow {
  position: absolute;
  right: -36px;
  bottom: -48px;
  width: 210px;
  height: 170px;
  border-radius: 50%;
  background: radial-gradient(circle, rgba(255, 255, 255, 0.22) 0%, rgba(255, 255, 255, 0) 70%);
  pointer-events: none;
}

.hero-copy {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
  padding: 20px 18px;
  color: #ffffff;
}

.hero-title {
  font-size: 21px;
  font-weight: 800;
  line-height: 1.25;
  letter-spacing: -0.01em;
}

.hero-subtitle {
  color: rgba(255, 255, 255, 0.88);
  font-size: 13px;
  line-height: 1.4;
}

.hero-slot {
  margin-top: 6px;
}
</style>
