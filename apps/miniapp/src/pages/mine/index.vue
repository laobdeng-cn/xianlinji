<template>
  <view class="page-root mine-page">
    <view class="page-intro">
      <view>
        <text class="eyebrow">MY FRESH LIFE · 鲜邻日常</text>
        <text class="page-heading">我的鲜邻集</text>
      </view>
      <view class="intro-leaf">❧</view>
    </view>

    <view class="profile-card">
      <view class="profile-decoration decor-one"></view>
      <view class="profile-decoration decor-two"></view>
      <view class="profile-main">
        <view class="avatar">{{ session && profile?.nickname ? profile.nickname.slice(0, 1) : '🌿' }}</view>
        <view class="profile-copy">
          <text class="profile-label">{{ session ? 'FRESH MEMBER' : 'WELCOME TO XIANLINJI' }}</text>
          <text class="profile-name">{{ session ? (profile?.nickname || (profileLoading ? '正在读取账户…' : '鲜邻集用户')) : '欢迎来到鲜邻集' }}</text>
          <text class="profile-desc">{{ session ? '好物不远，每一份新鲜都有迹可循' : '登录后，收藏你与本地农场的每次相遇' }}</text>
        </view>
      </view>
      <view class="profile-bottom">
        <view class="profile-benefit"><text class="benefit-icon">✓</text><text>{{ session ? '消费者账号已登录' : '本地鲜选 · 安心购物' }}</text></view>
        <view class="profile-action" @tap="session ? openOrders('all') : login()">
          <text>{{ session ? '我的订单' : '登录 / 注册' }}</text>
          <text>›</text>
        </view>
      </view>
    </view>

    <view v-if="session && profileError" class="account-notice">
      <text>{{ profileError }}</text><text class="notice-action" @tap="loadProfile">重新加载 ›</text>
    </view>

    <view class="orders-panel surface">
      <view class="panel-title" @tap="openOrders('all')">
        <view class="panel-title-left"><text class="title-accent"></text><text class="section-title">我的订单</text></view>
        <view class="panel-link"><text>查看全部</text><text class="link-chevron">›</text></view>
      </view>
      <view class="order-shortcuts">
        <view class="order-shortcut" @tap="openOrders('pending_payment')">
          <view class="shortcut-icon pay-icon">¥</view><text class="shortcut-name">待付款</text>
        </view>
        <view class="order-shortcut" @tap="openOrders('awaiting_fulfillment')">
          <view class="shortcut-icon pack-icon">▣</view><text class="shortcut-name">待发货</text>
        </view>
        <view class="order-shortcut" @tap="openOrders('shipped')">
          <view class="shortcut-icon ship-icon">⇢</view><text class="shortcut-name">待收货</text>
        </view>
        <view class="order-shortcut" @tap="openOrders('after_sale')">
          <view class="shortcut-icon sale-icon">↺</view><text class="shortcut-name">退款售后</text>
        </view>
      </view>
      <view v-if="session" class="recent-area">
        <view v-if="recentLoading" class="recent-placeholder"><view class="recent-shimmer"></view><text>正在同步最近订单…</text></view>
        <view v-else-if="recentOrder" class="recent-order" @tap="openDetail(recentOrder.id)">
          <view class="recent-order-icon">📦</view>
          <view class="recent-order-info">
            <text class="recent-eyebrow">最近一笔订单</text>
            <text class="recent-summary">{{ recentOrder.stores[0]?.store_name || '鲜邻集订单' }} · {{ orderState(recentOrder.status) }}</text>
          </view>
          <view class="recent-order-right"><text class="recent-price">¥{{ yuan(recentOrder.total_amount) }}</text><text class="recent-link">查看详情 ›</text></view>
        </view>
        <view v-else class="recent-empty" @tap="openCart"><text>还没有订单记录，去挑选一些当季好物吧</text><text>去逛逛 ›</text></view>
      </view>
    </view>

    <view class="section-heading"><text class="section-title">常用服务</text><text class="section-subtitle">让每次选购更省心</text></view>
    <view class="services surface">
      <view class="service-row" @tap="addresses">
        <view class="service-icon location-icon">⌖</view>
        <view class="service-copy"><text class="service-name">收货地址</text><text class="service-desc">管理常用配送地址</text></view>
        <text class="service-arrow">›</text>
      </view>
      <view class="service-row" @tap="openCart">
        <view class="service-icon cart-icon">🛒</view>
        <view class="service-copy"><text class="service-name">我的购物车</text><text class="service-desc">接着挑选心仪的农场好物</text></view>
        <text class="service-arrow">›</text>
      </view>
      <view class="service-row" @tap="openOrders('after_sale')">
        <view class="service-icon support-icon">◎</view>
        <view class="service-copy"><text class="service-name">售后记录</text><text class="service-desc">查询已申请订单的审核进度</text></view>
        <text class="service-arrow">›</text>
      </view>
      <view class="service-row last-row" @tap="about">
        <view class="service-icon info-icon">i</view>
        <view class="service-copy"><text class="service-name">关于鲜邻集</text><text class="service-desc">平台说明与功能开放状态</text></view>
        <text class="service-arrow">›</text>
      </view>
    </view>

    <view class="assurance">
      <view class="assurance-mark">✳</view>
      <view class="assurance-copy">
        <text class="assurance-title">新鲜有迹可循，放心每一程</text>
        <text class="assurance-desc">订单状态由服务端记录；物流为商家录入信息，售后审核不等于退款到账。</text>
      </view>
    </view>

    <view v-if="session" class="logout" @tap="signOut">退出当前消费者账号</view>
    <view class="build">鲜邻集 · 本地农产品多商家集市</view>
    <BottomNav current="mine"/>
  </view>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import BottomNav from '@/components/BottomNav.vue'
import { yuan } from '@/services/api'
import { fetchMe, fetchOrders, isLoggedIn, logout, type ConsumerOrder, type ConsumerProfile } from '@/services/consumer'

const session = ref(false)
const profile = ref<ConsumerProfile | null>(null)
const profileError = ref('')
const profileLoading = ref(false)
const recentLoading = ref(false)
const recentOrder = ref<ConsumerOrder | null>(null)
let requestVersion = 0

const stateLabels: Record<string, string> = {
  pending_payment: '待付款',
  cancelled: '已取消',
  expired: '已超时',
  paid: '已支付',
}
function orderState(state: string) { return stateLabels[state] || state }

async function loadProfile() {
  const version = ++requestVersion
  session.value = isLoggedIn()
  profile.value = null
  recentOrder.value = null
  profileError.value = ''
  if (!session.value) { profileLoading.value = false; recentLoading.value = false; return }
  profileLoading.value = true
  recentLoading.value = true
  try {
    const account = await fetchMe()
    if (version !== requestVersion) return
    profile.value = account
  } catch {
    if (version !== requestVersion) return
    session.value = isLoggedIn()
    profileError.value = session.value ? '账户信息暂时无法加载，请检查网络' : ''
    if (!session.value) { recentLoading.value = false; return }
  } finally {
    if (version === requestVersion) profileLoading.value = false
  }
  if (version !== requestVersion || !session.value) return
  try {
    const data = await fetchOrders(1)
    if (version === requestVersion) recentOrder.value = data.items[0] || null
  } catch {
    // Account and navigation remain usable if the recent order preview is unavailable.
  } finally {
    if (version === requestVersion) recentLoading.value = false
  }
}

onShow(() => { void loadProfile() })

function login() { uni.navigateTo({ url: '/pages/auth/login' }) }
function goProtected(url: string) {
  if (!isLoggedIn()) return login()
  uni.navigateTo({ url })
}
function openOrders(filter: string) {
  goProtected('/pages/orders/index?filter=' + encodeURIComponent(filter))
}
function openDetail(id: string) {
  goProtected('/pages/orders/detail?id=' + encodeURIComponent(id))
}
function openCart() { uni.reLaunch({ url: '/pages/cart/index' }) }
function addresses() { goProtected('/pages/address/index') }
function about() {
  uni.showModal({
    title: '关于鲜邻集',
    content: '鲜邻集正在完善消费者订单、商家履约和售后功能。支付能力以实际商户配置为准；物流节点由商家记录，售后审核不代表退款到账。',
    showCancel: false,
  })
}
function signOut() {
  uni.showModal({
    title: '退出登录',
    content: '退出后本地购物车仍会保留，确认退出消费者账号？',
    success(result) {
      if (result.confirm) {
        ++requestVersion
        logout()
        session.value = false
        profile.value = null
        recentOrder.value = null
        profileError.value = ''
        recentLoading.value = false
      }
    },
  })
}
</script>

<style scoped>
.mine-page{padding-bottom:calc(180rpx + env(safe-area-inset-bottom))}
.page-intro{display:flex;align-items:flex-end;justify-content:space-between;padding:15rpx 5rpx 25rpx}
.eyebrow{display:block;color:#78a187;font-size:18rpx;font-weight:700;letter-spacing:2.5rpx}
.page-heading{display:block;font-size:45rpx;font-weight:900;letter-spacing:1rpx;color:#163c28;margin-top:11rpx}
.intro-leaf{font-size:60rpx;color:#9ccca3;line-height:1}
.profile-card{position:relative;overflow:hidden;background:linear-gradient(116deg,#095c35 0%,#0d8247 58%,#21a366 100%);border-radius:30rpx;color:#fff;box-shadow:0 17rpx 35rpx rgba(13,93,48,.12)}
.profile-decoration{position:absolute;border:1rpx solid rgba(255,255,255,.15);border-radius:50%;pointer-events:none}
.decor-one{width:410rpx;height:410rpx;right:-165rpx;top:-210rpx}.decor-two{width:285rpx;height:285rpx;right:-80rpx;bottom:-200rpx}
.profile-main{position:relative;display:flex;gap:22rpx;align-items:center;padding:40rpx 30rpx 31rpx}
.avatar{width:105rpx;height:105rpx;border-radius:33rpx;background:rgba(255,255,255,.19);border:1rpx solid rgba(255,255,255,.25);flex-shrink:0;display:flex;align-items:center;justify-content:center;color:#fff;font-size:51rpx;font-weight:800}
.profile-copy{flex:1;min-width:0}
.profile-label{display:block;color:#bcf2cd;font-size:18rpx;font-weight:700;letter-spacing:2rpx}
.profile-name{display:block;font-size:34rpx;line-height:1.4;font-weight:900;margin:9rpx 0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.profile-desc{display:block;color:#d8f2e2;font-size:21rpx;line-height:1.5}
.profile-bottom{position:relative;display:flex;align-items:center;justify-content:space-between;gap:18rpx;background:rgba(0,50,24,.16);padding:20rpx 30rpx}
.profile-benefit{display:flex;align-items:center;gap:10rpx;font-size:21rpx;color:#daefe1}
.benefit-icon{display:inline-block;font-size:18rpx;color:#fff;border:1rpx solid #b1e6c1;width:29rpx;height:29rpx;line-height:28rpx;text-align:center;border-radius:50%}
.profile-action{display:flex;align-items:center;gap:11rpx;font-size:23rpx;font-weight:700}
.profile-action text:last-child{font-size:35rpx;line-height:24rpx}
.account-notice{display:flex;justify-content:space-between;align-items:center;gap:10rpx;color:#9d662a;background:#fff4dd;font-size:21rpx;border-radius:15rpx;margin:18rpx 0;padding:18rpx}
.notice-action{color:#0b7c44;font-weight:700}
.orders-panel{padding:27rpx 25rpx 21rpx;margin-top:26rpx}
.panel-title{display:flex;justify-content:space-between;align-items:center}
.panel-title-left{display:flex;align-items:center;gap:12rpx}
.title-accent{width:7rpx;height:29rpx;background:#13854b;border-radius:10rpx}
.section-title{font-size:31rpx;font-weight:850;color:#213e2a}
.panel-link{display:flex;align-items:center;gap:9rpx;color:#809584;font-size:22rpx}
.link-chevron{font-size:34rpx}
.order-shortcuts{display:flex;justify-content:space-between;gap:8rpx;margin:27rpx 0 19rpx}
.order-shortcut{width:25%;display:flex;align-items:center;flex-direction:column;gap:12rpx}
.shortcut-icon{display:flex;align-items:center;justify-content:center;width:84rpx;height:84rpx;border-radius:27rpx;font-size:40rpx;font-weight:800}
.pay-icon{color:#df812b;background:#fff3e4}.pack-icon{color:#398b59;background:#eaf6ea}.ship-icon{color:#3883a3;background:#eaf4f8}.sale-icon{color:#9f72a1;background:#f6ecf7}
.shortcut-name{font-size:22rpx;color:#47624c;font-weight:600}
.recent-area{padding-top:18rpx;border-top:1rpx solid #edf2ed}
.recent-order{display:flex;align-items:center;gap:14rpx;background:#f5faf5;padding:15rpx;border-radius:18rpx}
.recent-order-icon{display:flex;align-items:center;justify-content:center;width:66rpx;height:66rpx;border-radius:17rpx;background:#e6f2df;font-size:36rpx}
.recent-order-info{flex:1;min-width:0}
.recent-eyebrow{display:block;color:#829989;font-size:19rpx}
.recent-summary{display:block;color:#28593c;font-weight:750;font-size:23rpx;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;margin-top:5rpx}
.recent-order-right{text-align:right;display:flex;flex-direction:column;gap:6rpx}
.recent-price{font-size:27rpx;color:#e56b2a;font-weight:900}
.recent-link{color:#29804d;font-size:19rpx}
.recent-placeholder{display:flex;gap:13rpx;align-items:center;padding:16rpx 0;color:#92a397;font-size:21rpx}
.recent-shimmer{height:37rpx;width:40rpx;border-radius:12rpx;background:#edf4ec}
.recent-empty{display:flex;align-items:center;justify-content:space-between;gap:12rpx;color:#849788;font-size:20rpx;padding:13rpx 4rpx}
.recent-empty text:last-child{color:#18804a;font-weight:700;white-space:nowrap}
.section-heading{display:flex;align-items:center;justify-content:space-between;padding:36rpx 5rpx 18rpx}
.section-subtitle{font-size:21rpx;color:#a0b0a2}
.services{padding:5rpx 23rpx}
.service-row{display:flex;align-items:center;gap:18rpx;padding:21rpx 3rpx;border-bottom:1rpx solid #eef2ee;min-height:92rpx}
.service-row.last-row{border-bottom:0}
.service-icon{width:75rpx;height:75rpx;border-radius:22rpx;flex-shrink:0;display:flex;align-items:center;justify-content:center;font-size:36rpx;font-weight:750}
.location-icon{background:#eaf4eb;color:#3b9363}.cart-icon{background:#fff1e4;font-size:32rpx}.support-icon{background:#e9f3f5;color:#3a8a9c}.info-icon{background:#f2eff8;color:#8a77ae;font-family:serif}
.service-copy{flex:1;min-width:0}
.service-name{display:block;color:#2c4e36;font-size:25rpx;font-weight:800}
.service-desc{display:block;color:#98a89b;font-size:20rpx;margin-top:7rpx}
.service-arrow{color:#a0b5a4;font-size:38rpx}
.assurance{display:flex;align-items:center;gap:21rpx;background:linear-gradient(125deg,#e8f5e8,#f6faf3);padding:27rpx 25rpx;border-radius:25rpx;margin-top:25rpx}
.assurance-mark{width:73rpx;height:73rpx;display:flex;align-items:center;justify-content:center;border-radius:24rpx;background:#d7efdb;color:#1b864c;font-size:46rpx;flex-shrink:0}
.assurance-copy{flex:1}
.assurance-title{display:block;font-size:25rpx;font-weight:850;color:#235c36}
.assurance-desc{display:block;font-size:21rpx;line-height:1.6;margin-top:9rpx;color:#6f9275}
.logout{text-align:center;color:#9d8175;font-size:22rpx;padding:31rpx 0 5rpx}
.build{color:#aabaaa;text-align:center;font-size:20rpx;padding:22rpx 0}
</style>
