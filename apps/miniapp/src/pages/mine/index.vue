<template>
  <view class="mine-page ui-page ui-tab-page">
    <!-- 顶部浅灰无缝工具栏 + 个人信息行 -->
    <view class="mine-top" :style="{ paddingTop: navTop + 'px' }">
      <view class="mine-tools-bar" :style="{ minHeight: navHeight + 'px', paddingRight: capsuleSpace + 'px' }">
        <view class="mine-tools">
          <button
            class="tool-btn"
            :aria-label="activityCount ? '消息通知，' + activityCount + '条未读' : '消息通知'"
            @tap="openActivity"
          >
            <image class="tool-icon" src="/static/storefront/icons/mine-bell-dark.svg" mode="aspectFit" aria-hidden="true" />
            <text v-if="activityCount" class="red-badge tool-badge">{{ badgeText(activityCount) }}</text>
          </button>
          <button class="tool-btn" aria-label="账户设置" @tap="openSettings">
            <image class="tool-icon" src="/static/storefront/icons/mine-gear-dark.svg" mode="aspectFit" aria-hidden="true" />
          </button>
        </view>
      </view>

      <view class="profile-row">
        <button class="avatar-btn" aria-label="查看个人资料" @tap="profileAction">
          <image
            v-if="profileAvatar || (preview && !session)"
            class="avatar-img"
            :src="profileAvatar || art + 'profile-avatar.jpg'"
            mode="aspectFill"
            aria-hidden="true"
          />
          <image v-else class="avatar-fallback" src="/static/storefront/icons/tab-mine.svg" mode="aspectFit" aria-hidden="true" />
        </button>

        <view class="profile-info" @tap="profileAction">
          <view class="name-line">
            <text class="user-name">{{ displayName }}</text>
            <text v-if="profile || preview" class="role-tag">消费者</text>
          </view>
          <text class="user-sub">{{ profileSubtitle }}</text>
        </view>

        <button class="profile-pill" :class="{ 'profile-pill--login': !session }" @tap="profileAction">
          <text>{{ session ? '个人资料' : '去登录' }}</text>
          <view class="chevron-xs" aria-hidden="true" />
        </button>
      </view>
    </view>

    <view class="mine-body">
      <view v-if="session && profileError" class="mine-card notice-bar">
        <text class="notice-text">{{ profileError }}</text>
        <button class="notice-retry" @tap="loadProfile">重新加载 ›</button>
      </view>

      <!-- 黑金会员横卡 -->
      <view class="member-card" @tap="showMembership">
        <view class="member-left">
          <image class="member-crown" src="/static/storefront/icons/home-perk-crown.svg" mode="aspectFit" aria-hidden="true" />
          <view class="member-copy">
            <text class="member-title">{{ memberBannerTitle }}</text>
            <text class="member-sub">{{ memberBannerSub }}</text>
          </view>
        </view>
        <button class="member-btn" @tap.stop="showMembership">
          <text>{{ memberBannerCta }}</text>
          <view class="chevron-dark" aria-hidden="true" />
        </button>
      </view>

      <!-- 我的订单白卡 -->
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
            v-for="shortcut in orderShortcuts"
            :key="shortcut.key"
            class="order-cell"
            @tap="openOrders(shortcut.key)"
          >
            <view class="order-icon-box">
              <image class="order-icon" :src="'/static/storefront/icons/' + shortcut.icon + '.svg'" mode="aspectFit" aria-hidden="true" />
              <text v-if="orderCounts[shortcut.key]" class="red-badge order-badge">{{ badgeText(orderCounts[shortcut.key]) }}</text>
            </view>
            <text class="order-label">{{ shortcut.label }}</text>
          </button>
        </view>
      </view>

      <!-- 账户权益三栏白卡 -->
      <view class="mine-card benefit-card" aria-label="账户权益">
        <button
          v-for="(benefit, idx) in benefits"
          :key="benefit.key"
          class="benefit-cell"
          :class="{ 'benefit-cell--sep': idx > 0 }"
          @tap="openBenefit(benefit.key)"
        >
          <image class="benefit-icon" :src="'/static/storefront/icons/' + benefit.icon + '.svg'" mode="aspectFit" aria-hidden="true" />
          <view class="benefit-copy">
            <text class="benefit-title">{{ benefit.label }}</text>
            <view class="benefit-sub-row">
              <text class="benefit-note">{{ benefit.note }}</text>
              <view class="chevron-xs chevron-xs--muted" aria-hidden="true" />
            </view>
          </view>
        </button>
      </view>

      <!-- 关注直播间白卡 -->
      <view class="mine-card live-card" @tap="openLive">
        <view class="live-copy">
          <text class="live-title">关注直播间</text>
          <text class="live-sub">走进产地 · 发现当季好物</text>
          <button class="live-btn" @tap.stop="openLive">
            <view class="play-tri" aria-hidden="true" />
            <text>{{ live ? '立即观看' : '查看场次' }}</text>
            <view class="chevron-white" aria-hidden="true" />
          </button>
        </view>
        <view class="live-thumb">
          <ProductCover class="cover-fill" :src="livePhoto" name="农场直播" :emoji-size="48" />
          <view class="live-pill" :class="{ 'live-pill--on': !!live }">
            <view v-if="live" class="live-dot" aria-hidden="true" />
            <text>{{ live ? '直播中' : '直播精选' }}</text>
          </view>
        </view>
      </view>

      <!-- 常用服务 2x5 白卡 -->
      <view class="mine-card services-card">
        <text class="card-title services-title">常用服务</text>
        <view class="service-grid" aria-label="常用服务">
          <template v-for="service in services" :key="service.key">
            <!-- #ifdef MP-WEIXIN -->
            <button v-if="service.key === 'contact'" class="service-cell" open-type="contact">
              <image class="service-icon" :src="'/static/storefront/icons/' + service.icon + '.svg'" mode="aspectFit" aria-hidden="true" />
              <text class="service-label">{{ service.label }}</text>
            </button>
            <button v-else class="service-cell" @tap="openService(service.key)">
              <image class="service-icon" :src="'/static/storefront/icons/' + service.icon + '.svg'" mode="aspectFit" aria-hidden="true" />
              <text class="service-label">{{ service.label }}</text>
            </button>
            <!-- #endif -->
            <!-- #ifndef MP-WEIXIN -->
            <button class="service-cell" @tap="openService(service.key)">
              <image class="service-icon" :src="'/static/storefront/icons/' + service.icon + '.svg'" mode="aspectFit" aria-hidden="true" />
              <text class="service-label">{{ service.label }}</text>
            </button>
            <!-- #endif -->
          </template>
        </view>
      </view>

      <!-- 专属会员管家白卡（私域1对1服务） -->
      <view class="mine-card merchant-card" @tap="conciergeOpen = true">
        <view class="merchant-left">
          <image class="merchant-icon" src="/static/storefront/icons/mine-srv-headset.svg" mode="aspectFit" aria-hidden="true" />
          <view class="merchant-copy">
            <text class="merchant-title">专属会员管家</text>
            <text class="merchant-sub">1对1选品顾问 · 礼盒定制与售后直通</text>
          </view>
        </view>
        <button class="merchant-btn" @tap.stop="conciergeOpen = true">
          <text>联系管家</text>
          <view class="chevron-red" aria-hidden="true" />
        </button>
      </view>

      <!-- 合作商家工作台独立入口 -->
      <view class="mine-card merchant-portal-card" @tap="openMerchantWorkbench">
        <view class="merchant-left">
          <view class="merchant-portal-badge" aria-hidden="true">商</view>
          <view class="merchant-copy">
            <view class="merchant-portal-title-row">
              <text class="merchant-title">{{ merchantPortalTitle }}</text>
              <text v-if="merchantPortalLinked" class="merchant-portal-tag">{{ merchantPortalRoleLabel }}</text>
            </view>
            <text class="merchant-sub">{{ merchantPortalSub }}</text>
          </view>
        </view>
        <button
          class="merchant-portal-btn"
          :class="{ 'merchant-portal-btn--active': merchantPortalReady }"
          :disabled="merchantEntering"
          @tap.stop="openMerchantWorkbench"
        >
          <text>{{ merchantEntering ? '进入中…' : merchantPortalCta }}</text>
          <view :class="merchantPortalReady ? 'chevron-white' : 'chevron-green'" aria-hidden="true" />
        </button>
      </view>

      <!-- 助农好物底部入口 -->
      <view class="mine-card farm-card" @tap="openFarms">
        <view class="farm-copy">
          <text class="farm-title">乡村好物 · 助农惠农</text>
          <view class="farm-tags">
            <text class="farm-tag">产地直供</text>
            <text class="farm-tag">新鲜直达</text>
            <text class="farm-tag">本地农场</text>
          </view>
        </view>
        <view class="chevron-gray" aria-hidden="true" />
      </view>
    </view>

    <BottomNav current="mine" home-style :cart-badge="cartItems" />
    <ConciergeSheet :open="conciergeOpen" @close="conciergeOpen = false" />
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import BottomNav from '@/components/BottomNav.vue'
import ConciergeSheet from '@/components/ConciergeSheet.vue'
import ProductCover from '@/components/ProductCover.vue'
import { fetchStore } from '@/services/api'
import { caseUrl } from '@/services/after-sale-ui'
import { cartCount } from '@/services/cart'
import { downloadConsumerPhoto, fetchMe, fetchOrderCounts, isLoggedIn, token, type ConsumerProfile } from '@/services/consumer'
import { couponWalletUrl } from '@/services/coupons-ui'
import { fetchLiveSessions, type LiveSession } from '@/services/live'
import { fetchMembership, fetchPoints } from '@/services/membership'
import {
  enterLinkedMerchantPortal,
  fetchMerchantPortalStatus,
  hasMerchantSession,
  merchantRoleLabel,
  type MerchantPortalStatus,
} from '@/services/merchant'
import { demoInboxEnabled, demoMessages, fetchInbox, readMessageIds } from '@/services/notifications'
import type { OrderFilter } from '@/services/order-list'
import { demoOrderGroups, orderPreviewEnabled } from '@/services/order-list-demo'
import { fetchCouponWallet } from '@/services/platform-coupons'
import { securityHome } from '@/services/security-preview'
import { readPreferences } from '@/services/settings'
import { marketHero, storefrontCover } from '@/services/storefront-media'

const navTop = ref(0)
const conciergeOpen = ref(false)
const navHeight = ref(44)
const capsuleSpace = ref(16)
// #ifdef MP-WEIXIN
function measureHeader() {
  const info = typeof uni.getWindowInfo === 'function' ? uni.getWindowInfo() : uni.getSystemInfoSync()
  const capsule = uni.getMenuButtonBoundingClientRect()
  navTop.value = info.statusBarHeight || 0
  const valid = capsule.width > 0 && capsule.top >= navTop.value
  navHeight.value = valid ? Math.max(44, capsule.height + 2 * (capsule.top - navTop.value)) : 44
  capsuleSpace.value = valid ? Math.max(16, info.windowWidth - capsule.left + 12) : 16
}
measureHeader()
onMounted(() => uni.onWindowResize?.(measureHeader))
onUnmounted(() => uni.offWindowResize?.(measureHeader))
// #endif

const art = '/static/storefront/mine/'
const preview = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'
const orderShortcuts = [
  { key: 'pending_payment', label: '待付款', icon: 'mine-ord-pay' },
  { key: 'awaiting_fulfillment', label: '待发货', icon: 'mine-ord-ship' },
  { key: 'shipped', label: '待收货', icon: 'mine-ord-recv' },
  { key: 'review', label: '待评价', icon: 'mine-ord-rate' },
  { key: 'after_sale', label: '退款/售后', icon: 'mine-ord-refund' },
] as const
const membershipInfo = ref<Awaited<ReturnType<typeof fetchMembership>> | null>(null)
const usableCouponCount = ref<number | null>(null)
const pointsBalance = ref<number | null>(null)
const merchantPortal = ref<MerchantPortalStatus | null>(null)
const merchantSessionReady = ref(false)
const merchantEntering = ref(false)

const merchantPortalLinked = computed(() => Boolean(merchantPortal.value?.linked && merchantPortal.value?.can_enter))
const merchantPortalReady = computed(() => merchantSessionReady.value || merchantPortalLinked.value)
const merchantPortalRoleLabel = computed(() => merchantRoleLabel(merchantPortal.value?.role))
const merchantPortalTitle = computed(() => {
  if (merchantPortal.value?.linked && merchantPortal.value?.business_name) {
    return merchantPortal.value.business_name
  }
  return '商家工作台'
})
const merchantPortalSub = computed(() => {
  if (merchantPortal.value?.linked) {
    if (merchantPortal.value.can_enter) {
      return '已绑定商家身份 · 手机随时改价、补库存与核销自提'
    }
    return merchantPortal.value.qualification_status === 'pending'
      ? '商家资质审核中，通过后即可进入工作台'
      : '商家账号当前暂不可用，请联系平台'
  }
  if (merchantSessionReady.value) {
    return '已登录商家工作台 · 点击快速切换进入'
  }
  return '合作农户 / 商家专属 · 手机管货改价与扫码核销'
})
const merchantPortalCta = computed(() => {
  if (merchantPortalReady.value) return '进入工作台'
  if (merchantPortal.value?.linked && !merchantPortal.value.can_enter) return '查看状态'
  return '商家登录'
})

const benefits = computed(() => [
  { key: 'wallet' as const, label: '会员储值', icon: 'mine-ben-wallet', note: '充赠通用' },
  {
    key: 'coupons' as const,
    label: '优惠券',
    icon: 'mine-ben-coupon',
    note: session.value && usableCouponCount.value !== null ? `${usableCouponCount.value} 张可用` : '查看券包',
  },
  {
    key: 'points' as const,
    label: '我的积分',
    icon: 'mine-ben-coins',
    note: session.value && pointsBalance.value !== null ? `${pointsBalance.value} 积分` : '查看积分',
  },
])

const memberBannerTitle = computed(() =>
  membershipInfo.value?.status === 'active' ? '自戎贡耕私域会员 · 生效中' : '自戎贡耕会员',
)
const memberBannerSub = computed(() => {
  const m = membershipInfo.value
  if (m?.status === 'active') {
    const exp = m.expires_at ? m.expires_at.slice(0, 10) : ''
    return exp ? `有效期至 ${exp} · 享邀请名额` : '受邀权益已生效 · 享邀请名额'
  }
  if (session.value) return '凭邀请码立即开通 · 赠积分与无门槛礼券'
  return '会员推荐邀请制 · 会员权益与积分记录'
})
const memberBannerCta = computed(() => {
  if (membershipInfo.value?.status === 'active') return '我的邀请函'
  return session.value ? '去开通' : '了解会员'
})
const services = [
  { key: 'pickup', label: '定点自提', icon: 'mine-srv-pin' },
  { key: 'group', label: '单位集采', icon: 'mine-srv-promo' },
  { key: 'subs', label: '周期购', icon: 'mine-srv-clock' },
  { key: 'card', label: '提货卡', icon: 'mine-srv-invoice' },
  { key: 'referral', label: '老带新榜', icon: 'mine-srv-follow' },
  { key: 'addresses', label: '收货地址', icon: 'mine-srv-pin' },
  { key: 'favorites', label: '我的收藏', icon: 'mine-srv-heart' },
  { key: 'contact', label: '专属管家', icon: 'mine-srv-headset' },
  { key: 'security', label: '账号与安全', icon: 'mine-srv-shield' },
  { key: 'help', label: '帮助中心', icon: 'mine-srv-help' },
] as const

type Benefit = 'wallet' | 'coupons' | 'points'
type Service = typeof services[number]['key']

const session = ref(false)
const profile = ref<ConsumerProfile | null>(null)
const profileAvatar = ref('')
const profileError = ref('')
const serverUnread = ref(0)
const accountOrderCounts = ref<Awaited<ReturnType<typeof fetchOrderCounts>>>()
const showOrderBadges = ref(true)
const cartItems = ref(0)
const live = ref<LiveSession>()
const liveCover = ref('')
let liveVersion = 0
let requestVersion = 0

const displayName = computed(() => session.value ? profile.value?.nickname || '自戎贡耕用户' : '登录自戎贡耕')
const profileSubtitle = computed(() => {
  if (session.value) {
    if (profile.value) return '自戎贡耕消费者账号 · 已登录'
    if (profileError.value) return '自戎贡耕消费者账号 · 待同步'
    return '自戎贡耕消费者账号 · 同步中'
  }
  return '登录后查看订单和收货地址'
})
const livePhoto = computed(() => preview ? '/static/storefront/home/strawberry-live.jpg' : liveCover.value || marketHero)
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

  const [inbox, counts, memRes, ptsRes, walletRes, portalRes] = await Promise.allSettled([
    fetchInbox('all', true, 0, 1),
    fetchOrderCounts(),
    fetchMembership(),
    fetchPoints(0),
    fetchCouponWallet(),
    fetchMerchantPortalStatus(),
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
  if (portalRes.status === 'fulfilled') {
    merchantPortal.value = portalRes.value
  }
}

async function loadLive() {
  const version = ++liveVersion
  const { items } = await fetchLiveSessions()
  if (version !== liveVersion) return
  const next = items.find(item => item.status === 'live')
  if (next?.id !== live.value?.id) liveCover.value = ''
  live.value = next
  if (!next || preview || liveCover.value) return
  const store = await fetchStore(next.store_id)
  if (version === liveVersion) liveCover.value = storefrontCover(store)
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
function openActivity() { uni.navigateTo({ url: '/pages/mine/notifications' }) }
function notice(title: string, content: string) { uni.showModal({ title, content, showCancel: false }) }
function profileAction() {
  if (!isLoggedIn()) return login()
  uni.navigateTo({ url: '/pages/mine/profile' })
}
function openSettings() { uni.navigateTo({ url: '/pages/mine/settings' }) }
function showMembership() { return goProtected('/pages/mine/membership') }
function openBenefit(key: Benefit) {
  if (key === 'wallet') return goProtected('/pages/club/wallet?tab=wallet')
  if (key === 'coupons') return uni.navigateTo({ url: couponWalletUrl })
  return goProtected('/pages/mine/membership?focus=points')
}
function openLive() {
  const url = live.value ? '/pages/live/detail?id=' + encodeURIComponent(live.value.id) : '/pages/live/index'
  uni.navigateTo({ url })
}
function openService(key: Service) {
  switch (key) {
    case 'pickup': return uni.navigateTo({ url: '/pages/club/local?tab=pickup' })
    case 'group': return uni.navigateTo({ url: '/pages/club/local?tab=group' })
    case 'referral': return uni.navigateTo({ url: '/pages/club/local?tab=referral' })
    case 'subs': return uni.navigateTo({ url: '/pages/club/wallet?tab=subs' })
    case 'card': return uni.navigateTo({ url: '/pages/club/wallet?tab=card' })
    case 'addresses': return goProtected('/pages/address/index')
    case 'security': return uni.navigateTo({ url: securityHome })
    case 'contact': conciergeOpen.value = true; return
    case 'favorites': return uni.navigateTo({ url: '/pages/mine/favorites' })
    case 'help': return uni.navigateTo({ url: '/pages/support/help' })
  }
}
function openFarms() { uni.navigateTo({ url: '/pages/nearby/index' }) }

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
  void loadLive().catch(() => {})
})
</script>

<style scoped src="./mine.css"></style>
