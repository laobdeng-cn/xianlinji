<template>
  <view class="bottom-nav">
    <view v-for="tab in tabs" :key="tab.url" class="bottom-nav-item" :class="{ chosen: current === tab.key }" @tap="go(tab.url, tab.key)">
      <text class="bottom-nav-icon">{{ tab.icon }}</text>
      <text>{{ tab.label }}</text>
    </view>
  </view>
</template>

<script setup lang="ts">
defineProps<{ current: string }>()
const tabs = [
  { key: 'home', label: '首页', icon: '⌂', url: '/pages/index/index' },
  { key: 'category', label: '分类', icon: '▦', url: '/pages/category/index' },
  { key: 'nearby', label: '附近', icon: '◎', url: '/pages/nearby/index' },
  { key: 'cart', label: '购物车', icon: '🛒', url: '/pages/cart/index' },
  { key: 'mine', label: '我的', icon: '♙', url: '/pages/mine/index' }
]
function go(url: string, key: string) {
  if (key === (getCurrentPages().slice(-1)[0]?.route || '').split('/')[1]) return
  uni.reLaunch({ url })
}
</script>
<style scoped>
.bottom-nav{position:fixed;bottom:0;left:0;right:0;z-index:20;display:flex;justify-content:space-around;background:#fff;border-top:1rpx solid #e8eee5;padding:12rpx 0 calc(10rpx + env(safe-area-inset-bottom));box-shadow:0 -6rpx 22rpx rgba(19,60,29,.035)}
.bottom-nav-item{width:20%;display:flex;flex-direction:column;align-items:center;gap:3rpx;color:#899488;font-size:21rpx}
.bottom-nav-item.chosen{color:#0b7138;font-weight:700}
.bottom-nav-icon{font-size:39rpx;height:47rpx;line-height:47rpx}
</style>
