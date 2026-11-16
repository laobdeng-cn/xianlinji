<template>
  <view class="page-root">
    <view class="profile">
      <view class="avatar">🌿</view>
      <view><text class="profile-name">{{profile?.nickname || '欢迎来到鲜邻集'}}</text><text class="profile-desc">{{profile?'消费者账号已登录':'登录后可管理地址和查看订单'}}</text></view>
    </view>
    <view v-if="!profile" class="primary-button login" @tap="login">消费者登录</view>
    <view class="section-header"><text class="section-name">我的服务</text></view>
    <view class="service surface">
      <view class="service-item" @tap="openCart"><text>🛒</text><text>购物车</text></view>
      <view class="service-item" @tap="orders"><text>📦</text><text>我的订单</text></view>
      <view class="service-item" @tap="addresses"><text>📍</text><text>收货地址</text></view>
      <view class="service-item" @tap="coming"><text>🎟️</text><text>优惠券</text></view>
    </view>
    <view class="about surface">
      <text class="about-title">新鲜有保障，本地农场安心购</text>
      <text class="about-text">已支持消费者登录、地址管理、创建待支付订单及取消订单。微信支付、配送履约和售后将在后续阶段接入，当前不能完成真实交易。</text>
    </view>
    <view v-if="profile" class="logout" @tap="signOut">退出当前消费者账号</view>
    <view class="build">鲜邻集 · Phase 6 订单基础版</view>
    <BottomNav current="mine"/>
  </view>
</template>
<script setup lang="ts">
import {ref} from 'vue'
import {onShow} from '@dcloudio/uni-app'
import BottomNav from '@/components/BottomNav.vue'
import {fetchMe,logout,isLoggedIn,type ConsumerProfile} from '@/services/consumer'
const profile=ref<ConsumerProfile|null>(null)
onShow(async()=>{profile.value=null;if(!isLoggedIn())return;try{profile.value=await fetchMe()}catch{logout()}})
function login(){uni.navigateTo({url:'/pages/auth/login'})}
function goProtected(url:string){if(!isLoggedIn())return login();uni.navigateTo({url})}
function openCart(){uni.reLaunch({url:'/pages/cart/index'})}
function orders(){goProtected('/pages/orders/index')}
function addresses(){goProtected('/pages/address/index')}
function coming(){uni.showToast({title:'功能正在开发中',icon:'none'})}
function signOut(){uni.showModal({title:'退出登录',content:'本地购物车仍保留。确认退出消费者账号？',success:r=>{if(r.confirm){logout();profile.value=null}}})}
</script>
<style scoped>
.profile{display:flex;align-items:center;background:linear-gradient(110deg,#0c6b37,#24934e);padding:53rpx 31rpx;border-radius:29rpx;color:#fff;gap:22rpx;margin:16rpx 0 30rpx}
.avatar{width:104rpx;height:104rpx;border-radius:50%;display:flex;align-items:center;justify-content:center;background:#ffffff29;font-size:54rpx}
.profile-name{display:block;font-size:32rpx;font-weight:900}.profile-desc{display:block;font-size:23rpx;color:#d4eddb;margin-top:12rpx}
.login{margin-bottom:22rpx}
.service{display:flex;justify-content:space-around;padding:33rpx 10rpx}
.service-item{display:flex;flex-direction:column;align-items:center;gap:13rpx;color:#3b5b43;font-size:22rpx}
.service-item text:first-child{font-size:50rpx}
.about{margin-top:40rpx;padding:30rpx;background:linear-gradient(135deg,#e7f5e5,#fff)}
.about-title{display:block;color:#245b35;font-size:30rpx;line-height:1.5;font-weight:900}
.about-text{display:block;color:#738878;font-size:23rpx;line-height:1.8;margin-top:16rpx}
.logout{margin:29rpx auto;color:#9a675a;text-align:center;font-size:23rpx}.build{text-align:center;font-size:21rpx;color:#b1bcb2;padding-top:25rpx}
</style>
