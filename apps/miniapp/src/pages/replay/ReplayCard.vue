<template>
  <view class="replay-card" :aria-label="'观看回放 ' + entry.title" @tap="open">
    <view class="replay-cover">
      <image class="cover-image" :src="coverSrc" mode="aspectFill" aria-hidden="true" />
      <view class="cover-shade" aria-hidden="true" />
      <view class="cover-label">
        <view class="cover-tv" aria-hidden="true"><view class="cover-tv-tri" /></view>
        <text>直播回放</text>
      </view>
      <view class="cover-play" aria-hidden="true">
        <view class="play-triangle" />
      </view>
      <text class="cover-time">{{ replayDuration(entry.duration_seconds) }}</text>
      <view v-if="progressPercent > 0" class="cover-progress" aria-hidden="true">
        <view class="cover-progress-fill" :style="{ width: progressPercent + '%' }" />
      </view>
    </view>

    <view class="replay-copy">
      <view class="copy-top">
        <text class="card-title">{{ entry.title }}</text>
        <view class="card-meta">
          <image class="meta-leaf" src="/static/storefront/icons/home-leaf-fresh.svg" mode="aspectFit" aria-hidden="true" />
          <text class="meta-store">{{ entry.store_name }}</text>
          <view v-if="shortDate" class="meta-sep" aria-hidden="true" />
          <text v-if="shortDate" class="meta-date">{{ shortDate }}</text>
        </view>
      </view>

      <view class="card-footer">
        <text class="card-pill" :class="{ 'card-pill--watching': isWatching }">
          {{ statusTag }}
        </text>
        <view
          class="card-cta"
          :class="{
            'card-cta--solid': isWatching,
            'card-cta--muted': isFinished,
          }"
        >
          <text>{{ ctaLabel }}</text>
          <view class="cta-chevron" aria-hidden="true" />
        </view>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { imageUrl } from '@/services/api'
import { replayDate, replayDetailUrl, replayDuration, type ReplayEntry, type ReplayWatch } from '@/services/live-replay'

const props = defineProps<{
  entry: ReplayEntry
  watch?: ReplayWatch
  note?: string
  replace?: boolean
  previewSample?: boolean
}>()

const coverSrc = computed(() =>
  props.entry.cover_url.startsWith('/static/') ? props.entry.cover_url : imageUrl(props.entry.cover_url),
)
const isFinished = computed(() => !!props.watch?.finished)
const isWatching = computed(() => !!props.watch && !props.watch.finished && props.watch.seconds > 0)
const progressPercent = computed(() => {
  if (!isWatching.value || !props.entry.duration_seconds) return 0
  return Math.min(100, Math.max(8, Math.round((props.watch!.seconds / props.entry.duration_seconds) * 100)))
})
const shortDate = computed(() => {
  const full = replayDate(props.entry)
  return full.length >= 16 ? full.slice(5, 16) : full
})
const statusTag = computed(() => {
  if (props.note) return props.note
  if (isFinished.value) return '已看完'
  if (isWatching.value) return '已看 ' + replayDuration(props.watch!.seconds)
  return props.entry.topic
})
const ctaLabel = computed(() => (isFinished.value ? '重新观看' : isWatching.value ? '继续观看' : '观看回放'))

function open() {
  if (props.previewSample) {
    uni.showModal({
      title: props.entry.title,
      content: '此条为直播回放界面演示卡片；真实已发布回放点击后将直接进入播放详情页。',
      showCancel: false,
    })
    return
  }
  const url = replayDetailUrl(props.entry.id)
  if (props.replace) uni.redirectTo({ url })
  else uni.navigateTo({ url })
}
</script>

<style scoped>
.replay-card {
  display: flex;
  align-items: stretch;
  gap: 20rpx;
  padding: 18rpx;
  border-radius: 22rpx;
  background: #ffffff;
  box-shadow: 0 2rpx 10rpx rgba(0, 0, 0, 0.02);
  box-sizing: border-box;
}

.replay-cover {
  position: relative;
  width: 264rpx;
  height: 186rpx;
  border-radius: 16rpx;
  overflow: hidden;
  background: #232328;
  flex: none;
}

.cover-image {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  display: block;
}

.cover-shade {
  position: absolute;
  inset: 0;
  background: linear-gradient(180deg, rgba(0, 0, 0, 0.24) 0%, rgba(0, 0, 0, 0) 40%, rgba(0, 0, 0, 0.42) 100%);
  pointer-events: none;
}

.cover-label {
  position: absolute;
  top: 10rpx;
  left: 10rpx;
  z-index: 2;
  display: inline-flex;
  align-items: center;
  gap: 6rpx;
  padding: 5rpx 12rpx;
  border-radius: 10rpx;
  background: rgba(20, 20, 24, 0.62);
  color: #ffffff;
  font-size: 19rpx;
  font-weight: 600;
  line-height: 1.2;
}

.cover-tv {
  width: 20rpx;
  height: 16rpx;
  border: 2rpx solid #ffffff;
  border-radius: 4rpx;
  display: flex;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
}

.cover-tv-tri {
  width: 0;
  height: 0;
  margin-left: 2rpx;
  border-top: 4rpx solid transparent;
  border-bottom: 4rpx solid transparent;
  border-left: 6rpx solid #ffffff;
}

.cover-play {
  position: absolute;
  top: 50%;
  left: 50%;
  z-index: 2;
  width: 62rpx;
  height: 62rpx;
  border-radius: 50%;
  background: rgba(0, 0, 0, 0.42);
  border: 2.5rpx solid rgba(255, 255, 255, 0.9);
  transform: translate(-50%, -50%);
  display: flex;
  align-items: center;
  justify-content: center;
}

.play-triangle {
  width: 0;
  height: 0;
  margin-left: 5rpx;
  border-top: 10rpx solid transparent;
  border-bottom: 10rpx solid transparent;
  border-left: 17rpx solid #ffffff;
}

.cover-time {
  position: absolute;
  right: 10rpx;
  bottom: 14rpx;
  z-index: 2;
  padding: 4rpx 10rpx;
  border-radius: 8rpx;
  background: rgba(18, 18, 22, 0.72);
  color: #ffffff;
  font-size: 20rpx;
  font-weight: 600;
  line-height: 1.15;
  font-variant-numeric: tabular-nums;
}

.cover-progress {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 3;
  height: 7rpx;
  background: rgba(255, 255, 255, 0.42);
}

.cover-progress-fill {
  height: 100%;
  background: #dc2430;
  border-radius: 0 4rpx 4rpx 0;
}

.replay-copy {
  flex: 1;
  min-width: 0;
  min-height: 186rpx;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: 4rpx 0;
}

.copy-top {
  display: flex;
  flex-direction: column;
  gap: 10rpx;
}

.card-title {
  color: #1a1a1a;
  font-size: 28rpx;
  font-weight: 700;
  line-height: 1.32;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.card-meta {
  display: flex;
  align-items: center;
  gap: 8rpx;
  min-width: 0;
}

.meta-leaf {
  width: 24rpx;
  height: 24rpx;
  flex: none;
}

.meta-store {
  color: #666666;
  font-size: 22rpx;
  line-height: 1.2;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.meta-sep {
  width: 1px;
  height: 18rpx;
  background: #dcdce2;
  flex: none;
}

.meta-date {
  color: #8c8c8c;
  font-size: 21rpx;
  line-height: 1.2;
  white-space: nowrap;
  flex: none;
  font-variant-numeric: tabular-nums;
}

.card-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8rpx;
  margin-top: 12rpx;
}

.card-pill {
  padding: 6rpx 14rpx;
  border-radius: 10rpx;
  background: #f2f2f5;
  color: #666666;
  font-size: 21rpx;
  line-height: 1.2;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.card-pill--watching {
  background: #fdecee;
  color: #dc2430;
  font-weight: 500;
}

.card-cta {
  flex: none;
  height: 50rpx;
  padding: 0 20rpx;
  border-radius: 999rpx;
  border: 2rpx solid #dc2430;
  background: #ffffff;
  color: #dc2430;
  font-size: 22rpx;
  font-weight: 600;
  line-height: 1;
  display: inline-flex;
  align-items: center;
  gap: 6rpx;
  box-sizing: border-box;
}

.card-cta--solid {
  border-color: #dc2430;
  background: #dc2430;
  color: #ffffff;
}

.card-cta--muted {
  border-color: #d4d4dc;
  background: #ffffff;
  color: #4a4a4a;
  font-weight: 500;
}

.cta-chevron {
  width: 9rpx;
  height: 9rpx;
  border-top: 2.2rpx solid currentColor;
  border-right: 2.2rpx solid currentColor;
  transform: rotate(45deg);
}

@media (max-width: 340px) {
  .replay-cover {
    width: 210rpx;
    height: 156rpx;
  }

  .replay-copy {
    min-height: 156rpx;
  }

  .card-cta {
    padding: 0 14rpx;
    font-size: 20rpx;
  }
}
</style>
