<template>
  <view class="page-root">
    <view class="profile">
      <view class="avatar">🌿</view>
      <view><text class="profile-name">欢迎来到鲜邻集</text><text class="profile-desc">本地好物，鲜在身边</text></view>
    </view>
    <view class="section-header"><text class="section-name">我的服务</text></view>
    <view class="service surface">
      <view class="service-item" @tap="openCart"><text>🛒</text><text>购物车</text></view>
      <view class="service-item" @tap="coming"><text>📦</text><text>我的订单</text></view>
      <view class="service-item" @tap="coming"><text>📍</text><text>收货地址</text></view>
      <view class="service-item" @tap="coming"><text>🎟️</text><text>优惠券</text></view>
    </view>
    <view class="about surface">
      <text class="about-title">每一份新鲜，都来自认真经营的本地农场</text>
      <text class="about-text">商品与商家通过平台审核后才能公开展示。当前为 C 端开发预览版，尚未开放消费者登录、下单、支付与售后服务。</text>
    </view>
    <view class="build">鲜邻集 · Phase 5 消费者端预览</view>
    <BottomNav current="mine" />
  </view>
</template>
<script setup lang="ts">
import BottomNav from '@/components/BottomNav.vue'
function openCart(){uni.reLaunch({url:'/pages/cart/index'})}
function coming(){uni.showToast({title:'功能正在开发中',icon:'none'})}
</script>
<style scoped>
.profile{display:flex;align-items:center;background:linear-gradient(110deg,#0c6b37,#24934e);padding:53rpx 31rpx;border-radius:29rpx;color:#fff;gap:22rpx;margin:16rpx 0 35rpx}
.avatar{width:104rpx;height:104rpx;border-radius:50%;display:flex;align-items:center;justify-content:center;background:#ffffff29;font-size:54rpx}
.profile-name{display:block;font-size:32rpx;font-weight:900}.profile-desc{display:block;font-size:23rpx;color:#d4eddb;margin-top:12rpx}
.service{display:flex;justify-content:space-around;padding:33rpx 10rpx}
.service-item{display:flex;flex-direction:column;align-items:center;gap:13rpx;color:#3b5b43;font-size:22rpx}
.service-item text:first-child{font-size:50rpx}
.about{margin-top:40rpx;padding:30rpx;background:linear-gradient(135deg,#e7f5e5,#fff)}
.about-title{display:block;color:#245b35;font-size:30rpx;line-height:1.5;font-weight:900}
.about-text{display:block;color:#738878;font-size:23rpx;line-height:1.8;margin-top:16rpx}
.build{text-align:center;font-size:21rpx;color:#b1bcb2;padding-top:45rpx}
</style>
