<template>
  <view class="page-root">
    <view class="welcome"><text class="welcome-icon">🌿</text><text class="welcome-title">欢迎加入鲜邻集</text><text class="welcome-desc">登录后可以管理地址、创建订单和查看订单状态</text></view>
    <view class="surface auth-panel">
      <view class="primary-button" :class="{muted:busy}" @tap="wechat">微信授权登录</view>
      <view class="divider">或使用本机开发测试账号</view>
      <input v-model="email" class="field" placeholder="测试消费者邮箱" type="text" />
      <input v-model="password" class="field" type="password" password placeholder="测试消费者密码" />
      <view class="ghost-button" @tap="dev">开发环境登录</view>
      <text class="warning">开发账号仅限 Mac 本地运行，需在后端明确开启 CONSUMER_DEV_AUTH_ENABLED。正式版本使用微信 code2session。</text>
    </view>
    <view class="back" @tap="home">暂不登录，继续浏览 ›</view>
  </view>
</template>
<script setup lang="ts">
import { ref } from 'vue'
import { loginDeveloper, loginWechat } from '@/services/consumer'
const email=ref(''),password=ref(''),busy=ref(false)
function afterLogin(){uni.showToast({title:'登录成功',icon:'success'});setTimeout(()=>uni.navigateBack({delta:1,fail:()=>uni.reLaunch({url:'/pages/mine/index'})}),350)}
function fail(e:unknown){uni.showToast({title:e instanceof Error?e.message:'登录失败',icon:'none',duration:3000})}
async function wechat(){if(busy.value)return;busy.value=true;try{await loginWechat();afterLogin()}catch(e){fail(e)}finally{busy.value=false}}
async function dev(){if(busy.value)return;busy.value=true;try{await loginDeveloper(email.value.trim(),password.value);afterLogin()}catch(e){fail(e)}finally{busy.value=false}}
function home(){uni.reLaunch({url:'/pages/index/index'})}
</script>
<style scoped>
.welcome{margin:75rpx auto 55rpx;text-align:center;display:flex;flex-direction:column;gap:18rpx}
.welcome-icon{font-size:83rpx}.welcome-title{font-size:43rpx;font-weight:900;color:#155b32}.welcome-desc{font-size:24rpx;color:#7e9383}
.auth-panel{padding:29rpx}
.divider{font-size:23rpx;text-align:center;color:#a1afa4;margin:35rpx 0}
.field{height:87rpx;background:#f7faf5;margin-bottom:17rpx;padding:0 22rpx;border:1rpx solid #e3e9e1;border-radius:19rpx;font-size:25rpx}
.warning{display:block;margin-top:25rpx;font-size:20rpx;line-height:1.8;color:#89988b}
.muted{opacity:.6}.back{color:#557a5d;text-align:center;font-size:24rpx;margin-top:35rpx}
</style>
