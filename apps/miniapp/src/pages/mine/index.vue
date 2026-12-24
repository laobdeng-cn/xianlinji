<template>
  <view class="mine-page ui-page ui-tab-page">
    <!-- 顶部暖米白标题栏（对应 06-我的.png，微信端自动避让胶囊） -->
    <view class="mine-header" :style="{ paddingTop: navTop + 'px' }">
      <view class="mine-nav-bar" :style="{ height: navHeight + 'px' }">
        <text class="mine-nav-title" role="heading">我的</text>
      </view>
    </view>

    <view class="mine-body">
      <view v-if="session && profileError" class="mine-card notice-bar">
        <text class="notice-text">{{ profileError }}</text>
        <button class="notice-retry" @tap="loadProfile">重新加载</button>
      </view>

      <!-- 深松绿会员身份卡（对应 06-我的.png：头像 + 昵称 + 免费加入状态 + 麦穗金邀亲友按钮） -->
      <view class="identity-card">
        <button class="identity-left" aria-label="查看个人资料" @tap="profileAction">
          <view class="avatar-ring">
            <image
              v-if="profileAvatar || (preview && !session)"
              class="avatar-img"
              :src="profileAvatar || art + 'profile-avatar.jpg'"
              mode="aspectFill"
              aria-hidden="true"
            />
            <image v-else class="avatar-fallback" src="/static/storefront/icons/tab-mine.png" mode="aspectFit" aria-hidden="true" />
          </view>
          <view class="identity-copy">
            <text class="user-name">{{ displayName }}</text>
            <text class="user-status">{{ identityStatusText }}</text>
          </view>
        </button>

        <button class="identity-cta" @tap="identityCtaAction">
          {{ identityCtaLabel }}
        </button>
      </view>

      <!-- 麦穗金「待自提 · 订单已付款」一键亮码卡（严格基于已授权真实订单核验，不造假） -->
      <view v-if="pickupBanner.kind === 'single'" class="pickup-voucher-banner">
        <view class="pickup-kicker-row">
          <image class="pickup-kicker-icon" src="/static/storefront/icons/home-srv-store.png" mode="aspectFit" aria-hidden="true" />
          <text class="pickup-kicker-text">待自提 · 订单已付款</text>
        </view>
        <text class="pickup-point-title">{{ pickupBanner.pointName }}</text>
        <text v-if="pickupBanner.hours" class="pickup-point-hours">取货时间 {{ pickupBanner.hours }}</text>
        <button class="pickup-code-btn" @tap="openSinglePickupOrder(pickupBanner.orderId)">
          {{ pickupBanner.ctaLabel }}
        </button>
      </view>

      <view v-else-if="pickupBanner.kind === 'multiple'" class="pickup-voucher-banner">
        <view class="pickup-kicker-row">
          <image class="pickup-kicker-icon" src="/static/storefront/icons/home-srv-store.png" mode="aspectFit" aria-hidden="true" />
          <text class="pickup-kicker-text">待自提 · {{ pickupBanner.count }} 笔订单已付款</text>
        </view>
        <text class="pickup-point-title">{{ pickupBanner.pointsSummary }}</text>
        <button class="pickup-code-btn" @tap="openOrders('awaiting_fulfillment')">
          {{ pickupBanner.ctaLabel }}
        </button>
      </view>

      <view v-else-if="pickupBanner.kind === 'unverified'" class="mine-card pickup-unverified-card">
        <text class="pickup-unverified-text">待自提订单核对中，请进入订单列表查看最新取货码</text>
        <button class="pickup-unverified-btn" @tap="openOrders('awaiting_fulfillment')">
          {{ pickupBanner.ctaLabel }}
        </button>
      </view>

      <!-- 我的订单白卡：待付款 / 待发货 / 待收货 / 待评价 并排 + 退款与售后独立一行（对应 06-我的.png） -->
      <view class="mine-card orders-card">
        <view class="card-head">
          <view class="card-title-row">
            <text class="card-title">我的订单</text>
            <text v-if="showDemoOrders" class="demo-chip">演示</text>
          </view>
          <button class="card-more" @tap="openOrders('all')">
            <text>全部订单</text>
            <view class="chevron-gray" aria-hidden="true" />
          </button>
        </view>

        <view class="order-grid" aria-label="订单状态">
          <button
            v-for="shortcut in primaryOrderShortcuts"
            :key="shortcut.key"
            class="order-cell"
            @tap="openOrders(shortcut.key)"
          >
            <view class="order-icon-box">
              <image class="order-icon" :src="'/static/storefront/icons/' + shortcut.icon + '.png'" mode="aspectFit" aria-hidden="true" />
              <text v-if="orderCounts[shortcut.key]" class="red-badge order-badge">{{ badgeText(orderCounts[shortcut.key]) }}</text>
            </view>
            <text class="order-label">{{ shortcut.label }}</text>
          </button>
        </view>

        <button class="aftersale-row" @tap="openOrders('after_sale')">
          <view class="list-row-left">
            <image class="list-row-icon" src="/static/storefront/icons/home-srv-shield.png" mode="aspectFit" aria-hidden="true" />
            <text class="list-row-title">退款与售后</text>
          </view>
          <view class="list-row-right">
            <text class="list-row-note">查进度</text>
            <view class="chevron-gray" aria-hidden="true" />
          </view>
        </button>
      </view>

      <!-- 4 行常用功能白卡：预约自提 / 邀请亲友 / 联系客服 / 更多服务（对应 06-我的.png 长图） -->
      <view class="mine-card menu-card">
        <button class="menu-row" @tap="openService('pickup')">
          <view class="list-row-left">
            <image class="list-row-icon" src="/static/storefront/icons/mine-srv-pin.png" mode="aspectFit" aria-hidden="true" />
            <text class="list-row-title">预约自提</text>
          </view>
          <view class="list-row-right">
            <text class="list-row-note">到点付</text>
            <view class="chevron-gray" aria-hidden="true" />
          </view>
        </button>

        <button class="menu-row" @tap="showMembership">
          <view class="list-row-left">
            <image class="list-row-icon" src="/static/storefront/icons/mine-ben-coupon.png" mode="aspectFit" aria-hidden="true" />
            <text class="list-row-title">邀请亲友</text>
          </view>
          <view class="list-row-right">
            <text class="list-row-note">{{ membershipInfo?.status === 'active' ? '享邀友名额' : '免费加入' }}</text>
            <view class="chevron-gray" aria-hidden="true" />
          </view>
        </button>

        <!-- #ifdef MP-WEIXIN -->
        <button class="menu-row" open-type="contact">
          <view class="list-row-left">
            <image class="list-row-icon" src="/static/storefront/icons/mine-srv-headset.png" mode="aspectFit" aria-hidden="true" />
            <text class="list-row-title">联系客服</text>
          </view>
          <view class="list-row-right">
            <view class="chevron-gray" aria-hidden="true" />
          </view>
        </button>
        <!-- #endif -->
        <!-- #ifndef MP-WEIXIN -->
        <button class="menu-row" @tap="openService('contact')">
          <view class="list-row-left">
            <image class="list-row-icon" src="/static/storefront/icons/mine-srv-headset.png" mode="aspectFit" aria-hidden="true" />
            <text class="list-row-title">联系客服</text>
          </view>
          <view class="list-row-right">
            <view class="chevron-gray" aria-hidden="true" />
          </view>
        </button>
        <!-- #endif -->

        <button class="menu-row" :aria-expanded="moreOpen" @tap="moreOpen = !moreOpen">
          <view class="list-row-left">
            <image class="list-row-icon" src="/static/storefront/icons/tab-category.png" mode="aspectFit" aria-hidden="true" />
            <text class="list-row-title">更多服务</text>
          </view>
          <view class="list-row-right">
            <text v-if="activityCount" class="red-pill">{{ badgeText(activityCount) }}条消息</text>
            <text class="list-row-note">{{ moreOpen ? '收起' : '地址 · 券包 · 设置' }}</text>
            <view class="chevron-gray" :class="{ 'chevron-gray--down': moreOpen }" aria-hidden="true" />
          </view>
        </button>

        <!-- 展开的更多服务（完整保留全部既有能力，同时保持主屏像 06-我的.png 一样干净） -->
        <view v-if="moreOpen" class="more-panel">
          <button class="more-item" @tap="openService('addresses')">
            <text class="more-item-title">收货地址</text>
            <text class="more-item-note">管理家庭地址 ›</text>
          </button>
          <button class="more-item" @tap="openBenefit('coupons')">
            <text class="more-item-title">优惠券</text>
            <text class="more-item-note">{{ session && usableCouponCount !== null ? usableCouponCount + ' 张可用 ›' : '查看券包 ›' }}</text>
          </button>
          <button class="more-item" @tap="openBenefit('points')">
            <text class="more-item-title">我的积分</text>
            <text class="more-item-note">{{ session && pointsBalance !== null ? pointsBalance + ' 积分 ›' : '查看积分 ›' }}</text>
          </button>
          <button class="more-item" @tap="openBenefit('wallet')">
            <text class="more-item-title">钱包与提货卡</text>
            <text class="more-item-note">查看余额 ›</text>
          </button>
          <button class="more-item" @tap="openService('favorites')">
            <text class="more-item-title">我的收藏</text>
            <text class="more-item-note">常买商品 ›</text>
          </button>
          <button class="more-item" @tap="openActivity">
            <text class="more-item-title">消息通知</text>
            <text class="more-item-note">{{ activityCount ? activityCount + ' 条未读 ›' : '查看消息 ›' }}</text>
          </button>
          <button class="more-item" @tap="openSettings">
            <text class="more-item-title">账户与安全设置</text>
            <text class="more-item-note">管理设置 ›</text>
          </button>
          <button v-if="!showMerchantShortcutCard" class="more-item" @tap="openMerchantWorkbench">
            <text class="more-item-title">合作商家工作台</text>
            <text class="more-item-note">商家登录 / 入驻 ›</text>
          </button>
        </view>
      </view>

      <!-- 仅对已绑定/已登录商家或员工展示一键工作台入口，不打扰普通 40–70 岁买菜用户 -->
      <view v-if="showMerchantShortcutCard" class="mine-card merchant-portal-card" @tap="openMerchantWorkbench">
        <view class="merchant-left">
          <view class="merchant-portal-title-row">
            <text class="merchant-title">{{ merchantPortalTitle }}</text>
            <text v-if="merchantPortalLinked" class="merchant-portal-tag">{{ merchantPortalRoleLabel }}</text>
          </view>
          <text class="merchant-sub">{{ merchantPortalSub }}</text>
        </view>
        <button
          class="merchant-portal-btn"
          :disabled="merchantEntering"
          @tap.stop="openMerchantWorkbench"
        >
          {{ merchantEntering ? '进入中…' : merchantPortalCta }}
        </button>
      </view>
    </view>

    <BottomNav current="mine" home-style :cart-badge="cartItems" />
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import BottomNav from '@/components/BottomNav.vue'
import { caseUrl } from '@/services/after-sale-ui'
import { cartCount } from '@/services/cart'
import {
  downloadConsumerPhoto,
  fetchMe,
  fetchOrderCounts,
  fetchOrders,
  isLoggedIn,
  token,
  type ConsumerOrder,
  type ConsumerProfile,
} from '@/services/consumer'
import { couponWalletUrl } from '@/services/coupons-ui'
import { fetchMembership, fetchPoints } from '@/services/membership'
import {
  enterLinkedMerchantPortal,
  fetchMerchantPortalStatus,
  hasMerchantSession,
  merchantRoleLabel,
  type MerchantPortalStatus,
} from '@/services/merchant'
import { resolveMinePickupBanner } from '@/services/mine-pickup-helpers'
import { demoInboxEnabled, demoMessages, fetchInbox, readMessageIds } from '@/services/notifications'
import type { OrderFilter } from '@/services/order-list'
import { demoOrderGroups, orderPreviewEnabled } from '@/services/order-list-demo'
import { fetchCouponWallet } from '@/services/platform-coupons'
import { securityHome } from '@/services/security-preview'
import { readPreferences } from '@/services/settings'

const navTop = ref(0)
const navHeight = ref(44)
// #ifdef MP-WEIXIN
function measureHeader() {
  const info = typeof uni.getWindowInfo === 'function' ? uni.getWindowInfo() : uni.getSystemInfoSync()
  const capsule = uni.getMenuButtonBoundingClientRect()
  navTop.value = info.statusBarHeight || 0
  const valid = capsule.width > 0 && capsule.top >= navTop.value
  navHeight.value = valid ? Math.max(44, capsule.height + 2 * (capsule.top - navTop.value)) : 44
}
measureHeader()
onMounted(() => uni.onWindowResize?.(measureHeader))
onUnmounted(() => uni.offWindowResize?.(measureHeader))
// #endif

const art = '/static/storefront/mine/'
const preview = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'
const primaryOrderShortcuts = [
  { key: 'pending_payment', label: '待付款', icon: 'mine-ord-pay' },
  { key: 'awaiting_fulfillment', label: '待发货', icon: 'mine-ord-ship' },
  { key: 'shipped', label: '待收货', icon: 'mine-ord-recv' },
  { key: 'review', label: '待评价', icon: 'mine-ord-rate' },
] as const

const membershipInfo = ref<Awaited<ReturnType<typeof fetchMembership>> | null>(null)
const usableCouponCount = ref<number | null>(null)
const pointsBalance = ref<number | null>(null)
const merchantPortal = ref<MerchantPortalStatus | null>(null)
const merchantSessionReady = ref(false)
const merchantEntering = ref(false)
const moreOpen = ref(false)

const recentOrders = ref<ConsumerOrder[]>([])
const ordersFetchFailed = ref(false)

const merchantPortalLinked = computed(() => Boolean(merchantPortal.value?.linked && merchantPortal.value?.can_enter))
const merchantPortalReady = computed(() => merchantSessionReady.value || merchantPortalLinked.value)
const showMerchantShortcutCard = computed(() => merchantPortalReady.value || Boolean(merchantPortal.value?.linked))
const merchantPortalRoleLabel = computed(() => merchantRoleLabel(merchantPortal.value?.role))
const merchantPortalTitle = computed(() => {
  if (merchantPortal.value?.linked && merchantPortal.value?.business_name) {
    return merchantPortal.value.business_name
  }
  return '商家工作台'
})
const merchantPortalSub = computed(() => {
  if (merchantPortal.value?.linked) {
    if (merchantPortal.value.can_enter) return '手机改价、补库存、直播控场与核销自提'
    return merchantPortal.value.qualification_status === 'pending'
      ? '商家资质审核中，通过后即可进入工作台'
      : '商家账号当前暂不可用，请联系平台'
  }
  return '已登录商家工作台 · 点击进入'
})
const merchantPortalCta = computed(() => {
  if (merchantPortalReady.value) return '进入工作台'
  if (merchantPortal.value?.linked && !merchantPortal.value.can_enter) return '查看状态'
  return '商家登录'
})

const session = ref(false)
const profile = ref<ConsumerProfile | null>(null)
const profileAvatar = ref('')
const profileError = ref('')
const serverUnread = ref(0)
const accountOrderCounts = ref<Awaited<ReturnType<typeof fetchOrderCounts>>>()
const showOrderBadges = ref(true)
const cartItems = ref(0)
let requestVersion = 0

const displayName = computed(() => session.value ? profile.value?.nickname || '自戎贡耕会员' : '点击登录')
const identityStatusText = computed(() => {
  if (!session.value) return '免费邀请制 · 登录后查订单与自提码'
  if (membershipInfo.value?.status === 'active') return '已免费加入'
  if (membershipInfo.value?.status === 'suspended') return '会员资格已暂停'
  return '凭邀请码免费加入'
})
const identityCtaLabel = computed(() => {
  if (!session.value) return '去登录'
  if (membershipInfo.value?.status === 'active') return '邀亲友'
  return '填邀请码'
})

const pickupBanner = computed(() => resolveMinePickupBanner({
  loggedIn: session.value,
  orders: recentOrders.value,
  fetchFailed: ordersFetchFailed.value,
  hasPotentialOrdersHint: Boolean((accountOrderCounts.value?.shipped ?? 0) > 0),
}))

const showDemoOrders = computed(() => orderPreviewEnabled && !session.value)
const orderCounts = computed<Partial<Record<OrderFilter, number>>>(() => {
  if (!showOrderBadges.value) return {}
  if (!showDemoOrders.value) return accountOrderCounts.value ?? {}
  return {
    pending_payment: demoOrderGroups('pending_payment').length,
    shipped: demoOrderGroups('shipped').length,
  }
})
const activityCount = computed(() => {
  if (session.value || !demoInboxEnabled) return serverUnread.value
  const seen = readMessageIds('demo')
  return demoMessages().filter(message => !seen.has(message.id)).length
})

function badgeText(count?: number) { return count && count > 99 ? '99+' : count || 0 }

function resetAccount() {
  profile.value = null
  profileAvatar.value = ''
  profileError.value = ''
  serverUnread.value = 0
  accountOrderCounts.value = undefined
  membershipInfo.value = null
  usableCouponCount.value = null
  pointsBalance.value = null
  merchantPortal.value = null
  recentOrders.value = []
  ordersFetchFailed.value = false
}

async function loadProfile() {
  const version = ++requestVersion
  const access = token()
  session.value = !!access
  resetAccount()
  if (!session.value) return

  try {
    const account = await fetchMe()
    if (version !== requestVersion || access !== token()) return
    profile.value = account
    if (account.avatar_url) void downloadConsumerPhoto(account.avatar_url).then(path => {
      if (version === requestVersion && access === token()) profileAvatar.value = path
    }).catch(() => {})
  } catch {
    if (version !== requestVersion) return
    session.value = isLoggedIn()
    if (!session.value) resetAccount()
    if (session.value) profileError.value = '账户信息暂时无法加载，请检查网络'
    return
  }

  const [inbox, counts, memRes, ptsRes, walletRes, portalRes, ordersRes] = await Promise.allSettled([
    fetchInbox('all', true, 0, 1),
    fetchOrderCounts(),
    fetchMembership(),
    fetchPoints(0),
    fetchCouponWallet(),
    fetchMerchantPortalStatus(),
    fetchOrders(20, 0),
  ])
  if (version !== requestVersion || access !== token()) return
  if (!isLoggedIn()) {
    session.value = false
    resetAccount()
    return
  }
  if (inbox.status === 'fulfilled') serverUnread.value = Object.values(inbox.value.unread).reduce((sum, count) => sum + count, 0)
  if (counts.status === 'fulfilled') accountOrderCounts.value = counts.value
  if (memRes.status === 'fulfilled') membershipInfo.value = memRes.value
  if (ptsRes.status === 'fulfilled') pointsBalance.value = ptsRes.value.balance
  if (walletRes.status === 'fulfilled') {
    const nowMs = Date.now()
    usableCouponCount.value = walletRes.value.filter(c => c.status === 'available' && (!c.ends_at || Date.parse(c.ends_at) > nowMs)).length
  }
  if (portalRes.status === 'fulfilled') merchantPortal.value = portalRes.value
  if (ordersRes.status === 'fulfilled') {
    recentOrders.value = ordersRes.value.items
    ordersFetchFailed.value = false
  } else {
    recentOrders.value = []
    ordersFetchFailed.value = true
  }
}

function login() { uni.navigateTo({ url: '/pages/auth/login' }) }
function goProtected(url: string) {
  if (!isLoggedIn()) return login()
  uni.navigateTo({ url })
}
function openOrders(filter: OrderFilter) {
  if (filter === 'after_sale') return uni.navigateTo({ url: caseUrl() })
  uni.navigateTo({ url: '/pages/orders/index?filter=' + encodeURIComponent(filter) })
}
function openSinglePickupOrder(orderId: string) {
  uni.navigateTo({ url: '/pages/orders/detail?id=' + encodeURIComponent(orderId) })
}
function openActivity() { uni.navigateTo({ url: '/pages/mine/notifications' }) }
function profileAction() {
  if (!isLoggedIn()) return login()
  uni.navigateTo({ url: '/pages/mine/profile' })
}
function identityCtaAction() {
  if (!session.value) return login()
  return showMembership()
}
function openSettings() { uni.navigateTo({ url: '/pages/mine/settings' }) }
function showMembership() { return uni.navigateTo({ url: '/pages/mine/membership' }) }
function openBenefit(key: 'wallet' | 'coupons' | 'points') {
  if (key === 'wallet') return goProtected('/pages/club/wallet?tab=wallet')
  if (key === 'coupons') return uni.navigateTo({ url: couponWalletUrl })
  return goProtected('/pages/mine/membership?focus=points')
}
function openService(key: 'pickup' | 'addresses' | 'favorites' | 'contact' | 'security') {
  switch (key) {
    case 'pickup': return uni.navigateTo({ url: '/pages/club/local?tab=pickup' })
    case 'addresses': return goProtected('/pages/address/index')
    case 'security': return uni.navigateTo({ url: securityHome })
    case 'contact': return uni.navigateTo({ url: '/pages/support/help' })
    case 'favorites': return uni.navigateTo({ url: '/pages/mine/favorites' })
  }
}

async function openMerchantWorkbench() {
  if (merchantEntering.value) return
  if (hasMerchantSession()) {
    uni.navigateTo({ url: '/pages/merchant/index' })
    return
  }
  if (merchantPortal.value?.linked && merchantPortal.value.can_enter) {
    merchantEntering.value = true
    try {
      await enterLinkedMerchantPortal()
      merchantSessionReady.value = true
      uni.navigateTo({ url: '/pages/merchant/index' })
    } catch (e) {
      uni.showToast({ title: e instanceof Error ? e.message : '进入商家工作台失败', icon: 'none' })
      uni.navigateTo({ url: '/pages/merchant/login' })
    } finally {
      merchantEntering.value = false
    }
    return
  }
  uni.navigateTo({ url: '/pages/merchant/login' })
}

onShow(() => {
  cartItems.value = cartCount()
  showOrderBadges.value = readPreferences().orderBadges
  merchantSessionReady.value = hasMerchantSession()
  void loadProfile()
})
</script>

<style scoped src="./mine.css"></style>
