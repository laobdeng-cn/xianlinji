<template>
  <view class="timeline">
    <view v-for="entry in entries" :key="entry.id" class="timeline-row" :class="entry.tone">
      <view class="rail">
        <view class="point"><text v-if="entry.tone === 'complete'">✓</text></view>
      </view>
      <view class="timeline-copy">
        <text class="event-title">{{ entry.title }}</text>
        <text v-if="entry.note" class="event-note">{{ entry.note }}</text>
        <text v-if="entry.at" class="event-time">{{ displaySaleTime(entry.at) }}</text>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { displaySaleTime, type SaleTimelineEntry } from '@/services/after-sale-ui'
defineProps<{ entries: SaleTimelineEntry[] }>()
</script>

<style scoped>
.timeline {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.timeline-row {
  position: relative;
  display: grid;
  grid-template-columns: 18px minmax(0, 1fr);
  gap: 10px;
  min-height: 40px;
  padding: 8px 10px;
  border-radius: 10px;
}

.timeline-row.active {
  background: #fff5f6;
}

.rail {
  position: relative;
  display: flex;
  justify-content: center;
}

.timeline-row:not(:last-child) .rail::after {
  position: absolute;
  top: 16px;
  bottom: -16px;
  width: 1.5px;
  background: #e5e6eb;
  content: '';
}

.point {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 14px;
  height: 14px;
  margin-top: 3px;
  border: 1.5px solid #c6c6ce;
  border-radius: 50%;
  background: #ffffff;
  color: #ffffff;
  font-size: 9px;
  font-weight: 700;
  line-height: 1;
  box-sizing: border-box;
}

.complete .point,
.active .point {
  background: #dc2430;
  border-color: #dc2430;
}

.active .point {
  box-shadow: 0 0 0 3px rgba(220, 36, 48, 0.16);
}

.issue .point {
  background: #d96b1f;
  border-color: #d96b1f;
}

.timeline-copy text {
  display: block;
  overflow-wrap: anywhere;
}

.event-title {
  color: #1a1a1a;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.4;
}

.active .event-title {
  color: #dc2430;
  font-weight: 700;
}

.pending .event-title {
  color: #8c8c8c;
}

.event-note,
.event-time {
  margin-top: 2px;
  color: #8c8c8c;
  font-size: 12px;
  line-height: 1.45;
  font-variant-numeric: tabular-nums;
}
</style>
