<template>
  <view class="member-page">
    <view class="mem-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="mem-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="mem-nav-back" aria-label="返回" @tap="goBack">
          <view class="mem-back-chevron" aria-hidden="true" />
        </button>
        <text class="mem-nav-title" role="heading">会员与积分</text>
        <view class="mem-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="member-body">
      <!-- 加载 / 未登录 / 失败态 -->
      <view v-if="!membership" class="mem-card mem-empty" role="status">
        <view class="empty-crown-wrap" aria-hidden="true">
          <image class="empty-crown-icon" src="/static/storefront/icons/member-crown-gold.svg" mode="aspectFit" />
        </view>
        <text class="empty-title">{{ loading ? '正在加载会员信息…' : error || '登录后查看会员和积分' }}</text>
        <text v-if="!loading && !error" class="empty-desc">开通鲜邻集会员即可享消费得积分与下单抵扣权益</text>
        <button v-if="!loading" class="mem-primary empty-cta" @tap="signedIn ? load() : libraryLogin()">
          {{ signedIn ? '重新加载' : '去登录' }}
        </button>
      </view>

      <template v-else>
        <!-- 卡片 1：黑金鲜邻集会员主卡 -->
        <view class="member-hero">
          <view class="hero-sheen" aria-hidden="true" />
          <view class="hero-arc" aria-hidden="true" />

          <view class="hero-top">
            <view class="hero-badge-circle" aria-hidden="true">
              <image class="hero-crown-icon" src="/static/storefront/icons/member-crown-gold.svg" mode="aspectFit" />
            </view>

            <view class="hero-copy">
              <view class="hero-title-row">
                <text class="hero-name">鲜邻集会员</text>
                <text class="hero-status" :class="{ 'hero-status--active': membership.status === 'active' }">
                  {{ membershipLabel }}
                </text>
              </view>
              <text class="hero-expiry">
                {{
                  membership.expires_at
                    ? '会员有效期至 ' + date(membership.expires_at)
                    : membership.can_activate
                      ? '开通后有效 ' + membership.term_days + ' 天'
                      : '会员资格与有效期可在此查看'
                }}
              </text>
            </view>

            <button
              v-if="membership.can_activate"
              class="hero-activate"
              :disabled="activating"
              @tap="activate"
            >
              {{ activating ? '开通中…' : '免费开通' }}
            </button>
          </view>

          <view class="hero-divider" aria-hidden="true" />

          <view v-if="membership.points_enabled" class="hero-perks">
            <view class="hero-perk">
              <image class="perk-icon" src="/static/storefront/icons/member-coins-gold.svg" mode="aspectFit" aria-hidden="true" />
              <view class="perk-copy">
                <text class="perk-title">消费得积分</text>
                <text class="perk-desc">确认收货每满 ¥1 得 1 积分</text>
              </view>
            </view>
            <view class="hero-perk hero-perk--sep">
              <image class="perk-icon" src="/static/storefront/icons/member-tag-gold.svg" mode="aspectFit" aria-hidden="true" />
              <view class="perk-copy">
                <text class="perk-title">下单抵现金</text>
                <text class="perk-desc">每单最高抵扣商品金额 10%</text>
              </view>
            </view>
          </view>
          <text v-else class="hero-closed-note">积分权益暂未开放，会员资格和有效期可在此查看。</text>
        </view>

        <!-- 卡片 2：我的积分 -->
        <view id="member-points" class="mem-card points-card">
          <view class="card-head">
            <text class="card-title">我的积分</text>
            <view v-if="wallet?.next_expiry" class="expiry-pill">
              <text>最近到期 {{ date(wallet.next_expiry) }}</text>
            </view>
          </view>

          <template v-if="wallet">
            <view class="balance-row">
              <text class="balance-num">{{ formatPoints(wallet.balance) }}</text>
              <text class="balance-unit">可用积分</text>
            </view>

            <view class="points-rules">
              <text class="rules-text">
                {{
                  wallet.enabled
                    ? `${wallet.points_per_yuan} 积分可抵 ¥1，积分自获得起有效 ${wallet.expiry_days} 天。每单最多抵扣商品金额的 10%，且最多使用 ${wallet.order_cap} 积分。`
                    : '积分抵扣暂未开放，当前积分余额与历史记录将为您保留。'
                }}
              </text>
            </view>

            <button v-if="wallet.enabled && wallet.balance > 0" class="mem-primary points-cta" @tap="browse">
              选购商品，到结算页兑换抵扣
            </button>
            <button v-else-if="wallet.enabled" class="mem-outline points-cta" @tap="browse">
              去逛逛，下单赚积分
            </button>
          </template>

          <view v-if="error" class="points-error" role="alert">
            <text class="error-text">{{ error }}</text>
            <button class="mem-outline retry-btn" :disabled="loading" @tap="loadPoints()">重新加载积分</button>
          </view>
        </view>

        <!-- 卡片 3：积分流水 -->
        <view v-if="wallet" class="mem-card ledger-card">
          <view class="card-head">
            <text class="card-title">积分流水</text>
          </view>

          <view v-if="!wallet.items.length" class="ledger-empty">
            <image class="ledger-empty-icon" src="/static/storefront/icons/member-clock-gray.svg" mode="aspectFit" aria-hidden="true" />
            <text class="ledger-empty-title">暂无积分记录</text>
            <text class="ledger-empty-desc">有效会员确认收货后，积分变动将记录在这里。</text>
          </view>

          <view v-else class="ledger-list">
            <view
              v-for="entry in wallet.items"
              :key="entry.id"
              class="point-row"
              :class="{ 'point-row--link': !!entry.order_id }"
              @tap="openOrder(entry.order_id)"
            >
              <view class="point-icon-wrap" :class="rowIconTone(entry.kind)" aria-hidden="true">
                <image class="point-icon" :src="rowIconSrc(entry.kind)" mode="aspectFit" />
              </view>

              <view class="point-info">
                <text class="point-title">{{ eventLabels[entry.kind] || '积分调整' }}</text>
                <text class="point-date">{{ date(entry.created_at) }}</text>
              </view>

              <view class="point-right">
                <text class="point-delta" :class="{ 'point-delta--plus': entry.delta > 0, 'point-delta--muted': entry.kind === 'expire' }">
                  {{ entry.delta > 0 ? '+' : '' }}{{ entry.delta || '—' }}
                </text>
                <text v-if="entry.order_id" class="point-chevron" aria-hidden="true">›</text>
              </view>
            </view>

            <button v-if="wallet.has_more" class="mem-outline load-more-btn" :disabled="loading" @tap="loadPoints(true)">
              {{ loading ? '加载中…' : '加载更多' }}
            </button>
          </view>
        </view>
      </template>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { isLoggedIn, token } from '@/services/consumer'
import { libraryError, libraryLogin } from '@/services/consumer-library'
import { activateMembership, fetchMembership, fetchPoints, type Membership, type PointsWallet } from '@/services/membership'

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

const membership = ref<Membership>()
const wallet = ref<PointsWallet>()
const signedIn = ref(false)
const error = ref('')
const loading = ref(false)
const activating = ref(false)
let focusPoints = false

const eventLabels: Record<string, string> = {
  earn: '确认收货获得积分',
  hold: '订单积分占用',
  redeem: '支付核销积分',
  release: '订单关闭返还积分',
  refund_return: '退款返还抵扣积分',
  refund_reversal: '退款扣回赠送积分',
  expire: '积分到期',
}

const membershipLabel = computed(() =>
  membership.value?.status === 'active'
    ? '权益生效中'
    : membership.value?.status === 'expired'
      ? '会员已到期'
      : '尚未开通',
)

function date(value: string) {
  return new Date(Date.parse(value) + 28800000).toISOString().slice(0, 10)
}

function formatPoints(value: number) {
  return Number(value || 0).toLocaleString('en-US')
}

function rowIconSrc(kind: string) {
  if (kind === 'earn') return '/static/storefront/icons/member-star-red.svg'
  if (kind === 'release' || kind === 'refund_return') return '/static/storefront/icons/member-return-red.svg'
  if (kind === 'hold' || kind === 'redeem') return '/static/storefront/icons/member-ticket-dark.svg'
  return '/static/storefront/icons/member-clock-gray.svg'
}

function rowIconTone(kind: string) {
  if (kind === 'earn' || kind === 'release' || kind === 'refund_return') return 'point-icon-wrap--blush'
  return 'point-icon-wrap--gray'
}

function browse() {
  uni.reLaunch({ url: '/pages/index/index' })
}

function openOrder(id: string | null) {
  if (id) uni.navigateTo({ url: '/pages/orders/detail?id=' + encodeURIComponent(id) })
}

async function loadPoints(append = false) {
  const access = token()
  if (!access || loading.value) return
  loading.value = true
  error.value = ''
  try {
    const previous = append ? wallet.value?.items || [] : []
    const result = await fetchPoints(previous.length)
    if (access === token()) wallet.value = { ...result, items: [...previous, ...result.items] }
  } catch (reason) {
    if (access === token()) error.value = libraryError(reason)
  } finally {
    loading.value = false
  }
}

async function load() {
  const access = token()
  signedIn.value = isLoggedIn()
  membership.value = undefined
  wallet.value = undefined
  error.value = ''
  if (!access) return
  loading.value = true
  try {
    const result = await fetchMembership()
    if (access === token()) membership.value = result
  } catch (reason) {
    if (access === token()) error.value = libraryError(reason)
  } finally {
    loading.value = false
  }
  if (!membership.value || access !== token()) return
  await loadPoints()
  if (focusPoints) {
    focusPoints = false
    await nextTick()
    uni.pageScrollTo({ selector: '#member-points', duration: 200 })
  }
}

async function activate() {
  if (activating.value || !membership.value?.can_activate) return
  const access = token()
  activating.value = true
  try {
    const result = await activateMembership()
    if (access === token()) {
      membership.value = result
      uni.showToast({ title: '鲜邻集会员已开通', icon: 'success' })
    }
  } catch (reason) {
    uni.showToast({ title: libraryError(reason), icon: 'none' })
  } finally {
    activating.value = false
  }
}

onLoad(params => {
  focusPoints = params?.focus === 'points'
})
onShow(() => {
  void load()
})
</script>

<style scoped src="./membership.css"></style>
