<template>
  <view class="coupon-page">
    <view class="cpn-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="cpn-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="cpn-nav-back" aria-label="返回" @tap="goBack">
          <view class="cpn-back-chevron" aria-hidden="true" />
        </button>
        <text class="cpn-nav-title" role="heading">领券中心</text>
        <view class="cpn-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="coupon-body">
      <template v-if="allCoupons.length">
        <CouponHero title="领券购物 更划算" :subtitle="showDemo ? '本地优质农产 · 优惠活动预览' : '本地优质农产 · 限时满减'">
          <button class="hero-cta" @tap="openActivity(allCoupons[0]?.id)">
            <text>查看满减活动</text>
            <text class="hero-cta-arrow" aria-hidden="true">›</text>
          </button>
        </CouponHero>

        <view class="center-tools">
          <view class="coupon-filters" role="tablist" aria-label="领券分类">
            <button
              v-for="item in (showDemo ? couponFilters : couponFilters.slice(0, 2))"
              :key="item.key"
              class="coupon-filter"
              :class="{ selected: filter === item.key }"
              role="tab"
              :aria-selected="filter === item.key"
              @tap="filter = item.key"
            >
              {{ item.label }}
            </button>
          </view>
        </view>

        <view v-if="visible.length" class="coupon-stack">
          <CouponTicket
            v-for="coupon in visible"
            :key="coupon.id"
            :coupon="coupon"
            :benefit="couponBenefit(coupon)"
            :muted="!claimed.includes(coupon.id) && !isOpen(coupon)"
            :restrained="claimed.includes(coupon.id)"
            :disabled="!claimed.includes(coupon.id) && !isOpen(coupon)"
            :action="claimed.includes(coupon.id) ? '✓ 已领取' : isOpen(coupon) ? '立即领取' : '暂不可领'"
            show-tags
            @action="handleAction(coupon.id)"
          />
        </view>
        <view v-else class="coupon-panel coupon-empty">
          <text class="coupon-empty-title">这个分类暂无优惠券</text>
          <button class="coupon-outline" @tap="filter = 'all'">查看全部</button>
        </view>

        <button v-if="hasMore && !showDemo" class="coupon-outline center-more" :disabled="loading" @tap="load(true)">
          加载更多
        </button>
      </template>

      <view v-else-if="loading" aria-label="正在加载优惠券" role="status">
        <view class="skeleton" style="height: 190rpx; border-radius: 14px;" />
        <view class="skeleton" style="height: 190rpx; border-radius: 14px;" />
        <view class="skeleton" style="height: 190rpx; border-radius: 14px;" />
      </view>

      <view v-else class="coupon-panel coupon-empty" role="status">
        <image class="coupon-empty-icon" src="/static/storefront/icons/coupon-ticket-gray.svg" mode="aspectFit" aria-hidden="true" />
        <text class="coupon-empty-title">{{ failure || '暂无可领取优惠券' }}</text>
        <button v-if="failure" class="coupon-outline" @tap="load()">重新加载</button>
      </view>

      <button class="coupon-outline wallet-action" @tap="openWallet">查看我的优惠券</button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import CouponHero from '@/components/CouponHero.vue'
import CouponTicket from '@/components/CouponTicket.vue'
import { isLoggedIn, token } from '@/services/consumer'
import {
  claimCoupon,
  claimIsOpen,
  claimableCoupons,
  couponActivityUrl,
  couponBenefit,
  couponFilters,
  couponPreview,
  couponWalletUrl,
  readCouponClaims,
  type Coupon,
} from '@/services/coupons-ui'
import { campaignTicket, claimCampaign, fetchCampaigns, fetchCouponWallet, type CouponCampaign } from '@/services/platform-coupons'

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
  uni.reLaunch({ url: '/pages/coupons/index' })
}

const filter = ref<typeof couponFilters[number]['key']>('all')
const claimed = ref<string[]>([])
const now = ref(Date.now())
const campaigns = ref<CouponCampaign[]>([])
const loading = ref(false)
const failure = ref('')
const hasMore = ref(false)
const beenLoaded = ref(false)
const signedIn = ref(isLoggedIn())
const claiming = ref('')
let revision = 0

const showDemo = computed(() => couponPreview && beenLoaded.value && !signedIn.value && !campaigns.value.length && !failure.value)
const allCoupons = computed(() => (showDemo.value ? claimableCoupons : campaigns.value.map(campaignTicket)))
const visible = computed(() => allCoupons.value.filter(coupon => filter.value === 'all' || coupon.kind === filter.value))

function openActivity(id?: string) {
  uni.navigateTo({ url: couponActivityUrl(id) })
}

function openWallet() {
  if (getCurrentPages().slice(-2, -1)[0]?.route === 'pages/coupons/index') return uni.navigateBack()
  uni.navigateTo({ url: couponWalletUrl })
}

function isOpen(coupon: Coupon) {
  return showDemo.value
    ? claimIsOpen(coupon, now.value)
    : !!campaigns.value.find(row => row.id === coupon.id && row.remaining > 0 && Date.parse(row.ends_at) > now.value)
}

async function handleAction(id: string) {
  if (claimed.value.includes(id)) return openActivity(id)
  if (claiming.value) return
  if (!showDemo.value && !isLoggedIn()) return uni.navigateTo({ url: '/pages/auth/login' })
  const account = token()
  claiming.value = id
  try {
    if (showDemo.value) {
      claimed.value = claimCoupon(id)
    } else {
      await claimCampaign(id)
      if (account !== token()) return
      claimed.value = [...claimed.value, id]
    }
    uni.showToast({ title: showDemo.value ? '已领取演示券' : '优惠券已领取', icon: 'success' })
  } catch (reason) {
    now.value = Date.now()
    uni.showToast({ title: reason instanceof Error ? reason.message : '领取失败，请重试', icon: 'none' })
  } finally {
    claiming.value = ''
  }
}

async function load(append = false) {
  if (append && loading.value) return
  const account = token()
  const current = ++revision
  now.value = Date.now()
  signedIn.value = !!account
  loading.value = true
  failure.value = ''
  if (!append) claimed.value = []
  try {
    const [page, wallet] = await Promise.all([
      fetchCampaigns(append ? campaigns.value.length : 0),
      account && !append ? fetchCouponWallet() : Promise.resolve(undefined),
    ])
    if (current !== revision || token() !== account) return
    campaigns.value = append ? [...campaigns.value, ...page.items] : page.items
    hasMore.value = page.has_more
    if (wallet) claimed.value = wallet.map(row => row.campaign_id)
    beenLoaded.value = true
    if (showDemo.value) claimed.value = readCouponClaims()
    else if (filter.value !== 'all' && filter.value !== 'reduction') filter.value = 'all'
  } catch (reason) {
    if (current === revision) failure.value = reason instanceof Error ? reason.message : '活动加载失败'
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
.hero-cta {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  height: 30px;
  margin: 0;
  padding: 0 13px;
  border: 0;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.94);
  color: #dc2430;
  font-size: 12.5px;
  font-weight: 700;
  line-height: 1;
}

.hero-cta::after {
  border: 0;
}

.hero-cta-arrow {
  font-size: 15px;
  line-height: 1;
}

.center-tools {
  padding: 2px 0;
}

.coupon-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.coupon-filter {
  flex: none;
  height: 32px;
  margin: 0;
  padding: 0 14px;
  border: 1px solid #e7e7ec;
  border-radius: 999px;
  background: #ffffff;
  color: #555555;
  font-size: 13px;
  font-weight: 600;
  line-height: 1;
  white-space: nowrap;
}

.coupon-filter::after {
  border: 0;
}

.coupon-filter.selected {
  border-color: #f3c1c6;
  background: #fff2f3;
  color: #dc2430;
  font-weight: 700;
}

.center-more,
.wallet-action {
  align-self: center;
  margin-top: 4px;
}
</style>
