<template>
  <view class="coupon-page">
    <view class="cpn-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="cpn-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="cpn-nav-back" aria-label="返回" @tap="goBack">
          <view class="cpn-back-chevron" aria-hidden="true" />
        </button>
        <text class="cpn-nav-title" role="heading">优惠券</text>
        <view class="cpn-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="coupon-body">
      <!-- 顶部三栏状态切换卡 -->
      <view class="cpn-tabs" role="tablist" aria-label="优惠券状态">
        <button
          v-for="(tab, idx) in tabs"
          :key="tab.key"
          class="cpn-tab"
          :class="{ active: status === tab.key, 'cpn-tab--sep': idx > 0 }"
          role="tab"
          :aria-selected="status === tab.key"
          @tap="status = tab.key"
        >
          <image
            class="cpn-tab-icon"
            :src="status === tab.key ? tab.activeIcon : tab.idleIcon"
            mode="aspectFit"
            aria-hidden="true"
          />
          <text class="cpn-tab-label">{{ tab.label }} ({{ tab.count }})</text>
          <view v-if="status === tab.key" class="cpn-tab-indicator" aria-hidden="true" />
        </button>
      </view>

      <!-- 我的优惠券 + 领券中心 -->
      <view class="wallet-toolbar">
        <text class="toolbar-title">{{ showDemo ? '演示券包 · 仅供浏览' : '我的优惠券' }}</text>
        <button class="coupon-link center-link" @tap="openCenter">
          <image class="center-gift-icon" src="/static/storefront/icons/coupon-gift-red.svg" mode="aspectFit" aria-hidden="true" />
          <text>领券中心</text>
          <text class="center-arrow" aria-hidden="true">›</text>
        </button>
      </view>

      <!-- 加载 / 失败态 -->
      <view v-if="failure || loading" class="coupon-panel coupon-empty" role="status">
        <image class="coupon-empty-icon" src="/static/storefront/icons/coupon-ticket-gray.svg" mode="aspectFit" aria-hidden="true" />
        <text class="coupon-empty-title">{{ loading ? '正在读取优惠券…' : failure }}</text>
        <button v-if="failure" class="coupon-outline" @tap="load">重新加载</button>
      </view>

      <!-- 优惠券列表 -->
      <view v-else-if="shown.length" class="coupon-stack">
        <CouponTicket
          v-for="coupon in shown"
          :key="coupon.id"
          :coupon="coupon"
          :muted="status !== 'available'"
          :restrained="status === 'available' && held(coupon.id)"
          :benefit="'适用范围 · ' + couponScopes[coupon.scope]"
          :action="held(coupon.id) ? '待付款占用' : status === 'available' ? '查看用券' : (status === 'used' ? '已使用' : '已过期')"
          :disabled="status !== 'available' || held(coupon.id)"
          @action="openCoupon(coupon.id)"
        />
      </view>

      <!-- 空态 / 未登录态 -->
      <view v-else class="coupon-panel coupon-empty">
        <image class="coupon-empty-icon" src="/static/storefront/icons/coupon-ticket-gray.svg" mode="aspectFit" aria-hidden="true" />
        <text class="coupon-empty-title">{{ emptyTitle }}</text>
        <text class="coupon-muted">{{ status === 'available' ? '领券中心有新活动时可以前往查看。' : '活动优惠券可在领券中心查看。' }}</text>
        <view class="coupon-empty-actions">
          <button v-if="!signedIn && !showDemo" class="coupon-primary empty-primary" @tap="login">登录查看券包</button>
          <button class="coupon-outline" @tap="openCenter">前往领券中心</button>
        </view>
      </view>

      <!-- 使用说明 -->
      <view class="coupon-panel instructions">
        <view class="coupon-heading-title">
          <image class="coupon-heading-icon" src="/static/storefront/icons/coupon-info-dark.svg" mode="aspectFit" aria-hidden="true" />
          <text>使用说明</text>
        </view>
        <view class="instruction-list">
          <view v-for="line in instructions" :key="line" class="instruction">
            <view class="instruction-dot" aria-hidden="true" />
            <text class="instruction-text">{{ line }}</text>
          </view>
        </view>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import CouponTicket from '@/components/CouponTicket.vue'
import { isLoggedIn, token } from '@/services/consumer'
import { couponActivityUrl, couponCenterUrl, couponPreview, couponScopes, couponWallet, readCouponClaims, type CouponStatus } from '@/services/coupons-ui'
import { campaignTicket, fetchCouponWallet, type CouponClaim } from '@/services/platform-coupons'

const navTop = ref(0)
const navHeight = ref(44)

function initNavMetrics() {
  try {
    const sys = uni.getSystemInfoSync()
    const statusBar = sys.statusBarHeight || 0
    if (typeof uni.getMenuButtonBoundingClientRect === 'function') {
      const rect = uni.getMenuButtonBoundingClientRect()
      if (rect && rect.top && rect.height) {
        navTop.value = statusBar
        navHeight.value = Math.max(44, rect.height + (rect.top - statusBar) * 2)
        return
      }
    }
    navTop.value = statusBar
    navHeight.value = 44
  } catch {
    navTop.value = 0
    navHeight.value = 44
  }
}
initNavMetrics()

function goBack() {
  const pages = getCurrentPages()
  if (pages.length > 1) {
    uni.navigateBack()
    return
  }
  uni.reLaunch({ url: '/pages/mine/index' })
}

const options = [
  {
    key: 'available',
    label: '可用',
    activeIcon: '/static/storefront/icons/coupon-ticket-red.svg',
    idleIcon: '/static/storefront/icons/coupon-ticket-gray.svg',
    empty: '暂无可用优惠券',
  },
  {
    key: 'used',
    label: '已使用',
    activeIcon: '/static/storefront/icons/coupon-check-red.svg',
    idleIcon: '/static/storefront/icons/coupon-check-gray.svg',
    empty: '暂无已使用优惠券',
  },
  {
    key: 'expired',
    label: '已过期',
    activeIcon: '/static/storefront/icons/coupon-clock-red.svg',
    idleIcon: '/static/storefront/icons/coupon-clock-gray.svg',
    empty: '暂无已过期优惠券',
  },
] as const

const instructions = computed(() => [
  '每张券的有效期、适用范围和使用门槛可在券面或活动详情中查看。',
  showDemo.value
    ? '演示优惠券仅保存在当前设备。结算价格以确认订单页为准。'
    : '每单最多用一张券，与积分二选一。已核销优惠券在退款时不返还。',
])

const status = ref<CouponStatus>('available')
const signedIn = ref(isLoggedIn())
const showDemo = computed(() => couponPreview && !signedIn.value)
const sampleWallet = ref(couponWallet([]))
const claims = ref<CouponClaim[]>([])
const failure = ref('')
const loading = ref(false)
let revision = 0

const wallet = computed(() =>
  showDemo.value
    ? sampleWallet.value
    : {
        available: claims.value
          .filter(row => row.status === 'available' || row.status === 'held')
          .map(row => campaignTicket({ ...row, id: row.campaign_id })),
        used: claims.value
          .filter(row => row.status === 'used')
          .map(row => campaignTicket({ ...row, id: row.campaign_id })),
        expired: claims.value
          .filter(row => row.status === 'expired')
          .map(row => campaignTicket({ ...row, id: row.campaign_id })),
      },
)

const tabs = computed(() => options.map(tab => ({ ...tab, count: wallet.value[tab.key].length })))
const shown = computed(() => wallet.value[status.value] || [])
const emptyTitle = computed(() => options.find(option => option.key === status.value)?.empty || '暂无优惠券')

function openCenter() {
  if (getCurrentPages().slice(-2, -1)[0]?.route === 'pages/coupons/center') return uni.navigateBack()
  uni.navigateTo({ url: couponCenterUrl })
}

function openCoupon(id: string) {
  uni.navigateTo({ url: couponActivityUrl(id) })
}

function held(id: string) {
  return claims.value.some(row => row.campaign_id === id && row.status === 'held')
}

function login() {
  uni.navigateTo({ url: '/pages/auth/login' })
}

async function load() {
  const account = token()
  const current = ++revision
  signedIn.value = !!account
  failure.value = ''
  claims.value = []
  if (!account) {
    sampleWallet.value = showDemo.value ? couponWallet(readCouponClaims()) : couponWallet([])
    loading.value = false
    return
  }
  loading.value = true
  try {
    const rows = await fetchCouponWallet()
    if (account === token() && current === revision) claims.value = rows
  } catch (reason) {
    if (current === revision) failure.value = reason instanceof Error ? reason.message : '优惠券暂不可查看'
  } finally {
    if (current === revision) loading.value = false
  }
}

onShow(() => {
  void load()
})
</script>

<style scoped src="./coupon.css"></style>
<style scoped>
.cpn-tabs {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  padding: 6px 4px;
  border-radius: 16px;
  background: #ffffff;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
}

.cpn-tab {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 5px;
  margin: 0;
  padding: 8px 4px 10px;
  border: 0;
  border-radius: 0;
  background: transparent;
  color: #666666;
  line-height: 1.2;
}

.cpn-tab::after {
  border: 0;
}

.cpn-tab--sep::before {
  content: '';
  position: absolute;
  left: 0;
  top: 22%;
  bottom: 22%;
  width: 1px;
  background: #efeff2;
}

.cpn-tab-icon {
  width: 21px;
  height: 21px;
}

.cpn-tab-label {
  font-size: 13px;
  font-weight: 600;
  color: #666666;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.cpn-tab.active .cpn-tab-label {
  color: #dc2430;
  font-weight: 700;
}

.cpn-tab-indicator {
  position: absolute;
  bottom: 1px;
  left: 50%;
  transform: translateX(-50%);
  width: 34px;
  height: 3px;
  border-radius: 999px;
  background: #dc2430;
}

.wallet-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 4px 2px 0;
}

.toolbar-title {
  color: #666666;
  font-size: 13.5px;
  font-weight: 500;
}

.center-link {
  flex: none;
  gap: 4px;
  font-size: 13.5px;
}

.center-gift-icon {
  width: 16px;
  height: 16px;
}

.center-arrow {
  font-size: 16px;
  line-height: 1;
  font-weight: 500;
}

.empty-primary {
  min-height: 38px;
  font-size: 13.5px;
}

.instructions {
  margin-top: 2px;
}

.instruction-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 12px;
}

.instruction {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.instruction-dot {
  flex: none;
  width: 5px;
  height: 5px;
  margin-top: 7px;
  border-radius: 50%;
  background: #dc2430;
}

.instruction-text {
  flex: 1;
  min-width: 0;
  color: #666666;
  font-size: 13px;
  line-height: 1.55;
}
</style>
