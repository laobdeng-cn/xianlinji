<template>
  <view class="bottom-nav" aria-label="主导航">
    <view v-for="tab in tabs" :key="tab.key" class="bottom-nav-item" :class="{ chosen: current === tab.key }" @tap="go(tab.url, tab.key)">
      <view class="nav-icon-wrap"><view :class="['nav-icon', tab.key]" /></view>
      <text>{{ tab.label }}</text>
    </view>
  </view>
</template>

<script setup lang="ts">
const props = defineProps<{ current: string }>()
const tabs = [
  { key: 'home', label: '首页', url: '/pages/index/index' },
  { key: 'category', label: '分类', url: '/pages/category/index' },
  { key: 'nearby', label: '附近', url: '/pages/nearby/index' },
  { key: 'cart', label: '购物车', url: '/pages/cart/index' },
  { key: 'mine', label: '我的', url: '/pages/mine/index' },
]
function go(url: string, key: string) {
  if (key !== props.current) uni.reLaunch({ url })
}
</script>

<style scoped>
.bottom-nav { position:fixed; bottom:0; left:0; right:0; z-index:20; display:flex; justify-content:space-around; background:#fff; border-top:1rpx solid #dde6df; padding:8rpx 0 calc(8rpx + env(safe-area-inset-bottom)); }
.bottom-nav-item { flex:1; min-height:82rpx; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:3rpx; color:#53655a; font-size:20rpx; }
.bottom-nav-item.chosen { color:#145e43; font-weight:750; }
.nav-icon-wrap { width:66rpx; height:40rpx; border-radius:20rpx; display:flex; align-items:center; justify-content:center; }
.chosen .nav-icon-wrap { background:#e5f1e8; }
.nav-icon { position:relative; width:32rpx; height:31rpx; }
.nav-icon::before,.nav-icon::after { content:''; display:block; position:absolute; box-sizing:border-box; }
.home::before { top:3rpx; left:6rpx; width:20rpx; height:20rpx; transform:rotate(45deg); border-top:3rpx solid currentColor; border-left:3rpx solid currentColor; border-radius:2rpx; }
.home::after { bottom:3rpx; left:5rpx; width:22rpx; height:15rpx; border:3rpx solid currentColor; border-top:0; border-radius:0 0 3rpx 3rpx; }
.category::before { top:4rpx; left:5rpx; width:9rpx; height:9rpx; border-radius:2rpx; background:currentColor; box-shadow:13rpx 0 currentColor,0 13rpx currentColor,13rpx 13rpx currentColor; }
.nearby::before { top:3rpx; left:6rpx; width:20rpx; height:20rpx; border:3rpx solid currentColor; border-radius:50% 50% 50% 2rpx; transform:rotate(-45deg); }
.nearby::after { top:9rpx; left:13rpx; width:6rpx; height:6rpx; border-radius:50%; background:currentColor; }
.cart::before { top:5rpx; left:4rpx; width:25rpx; height:17rpx; transform:skew(-9deg); border:3rpx solid currentColor; border-radius:3rpx 4rpx 6rpx 3rpx; }
.cart::after { bottom:2rpx; left:8rpx; width:5rpx; height:5rpx; border-radius:50%; background:currentColor; box-shadow:12rpx 0 currentColor; }
.mine::before { top:2rpx; left:10rpx; width:12rpx; height:12rpx; border:3rpx solid currentColor; border-radius:50%; }
.mine::after { bottom:2rpx; left:5rpx; width:22rpx; height:11rpx; border:3rpx solid currentColor; border-radius:11rpx 11rpx 2rpx 2rpx; }
</style>
