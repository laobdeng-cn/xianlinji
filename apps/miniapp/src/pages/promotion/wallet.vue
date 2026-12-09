<template>
  <view class="wallet-page">
    <view class="wal-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="wal-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="wal-nav-back" aria-label="返回" @tap="goBack">
          <view class="wal-back-chevron" aria-hidden="true" />
        </button>
        <text class="wal-nav-title" role="heading">佣金账户</text>
        <view class="wal-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="wallet-body">
      <view v-if="error" class="wallet-alert wallet-alert--error" role="alert">{{ error }}</view>
      <view v-if="notice" class="wallet-alert wallet-alert--notice">{{ notice }}</view>

      <!-- 卡片 1：佣金资产主卡 -->
      <view v-if="wallet" class="wallet-hero">
        <view class="hero-glow" aria-hidden="true" />
        <view class="hero-inner">
          <view class="wallet-caption">
            <image class="caption-icon" src="/static/storefront/icons/wallet-white.svg" mode="aspectFit" aria-hidden="true" />
            <text class="caption-text">可提现余额</text>
          </view>
          <view class="hero-balance">
            <text class="hero-symbol">¥</text>
            <text class="hero-amount">{{ wallet.available_amount }}</text>
          </view>

          <view class="wallet-grid">
            <view class="grid-cell grid-cell--left">
              <text class="grid-label">待结算</text>
              <text class="grid-value">¥{{ wallet.pending_amount }}</text>
            </view>
            <view class="grid-cell">
              <text class="grid-label">售后冻结</text>
              <text class="grid-value">¥{{ wallet.held_amount }}</text>
            </view>
            <view class="grid-cell grid-cell--left">
              <text class="grid-label">提现预留</text>
              <text class="grid-value">¥{{ wallet.reserved_amount }}</text>
            </view>
            <view class="grid-cell">
              <text class="grid-label">已登记打款</text>
              <text class="grid-value">¥{{ wallet.paid_amount }}</text>
            </view>
          </view>
        </view>
      </view>

      <view v-if="wallet && Number(wallet.shortfall_amount) > 0" class="wallet-alert wallet-alert--error">
        已打款佣金冲回 ¥{{ wallet.shortfall_amount }}，将从后续可结算佣金抵扣。
      </view>

      <!-- 卡片 2：申请提现卡片 -->
      <view v-if="wallet" class="wal-card apply-card">
        <text class="card-title">申请提现</text>
        <text class="wallet-hint">确认收货满 {{ wallet.settlement_days }} 天且无待处理售后后，可申请提现。</text>

        <view class="amount-box">
          <text class="amount-prefix">¥</text>
          <input
            v-model.trim="amount"
            class="amount-input"
            type="digit"
            maxlength="13"
            placeholder="输入提现金额"
            placeholder-class="amount-placeholder"
            :disabled="busy"
          />
          <button class="fill-all-btn" :disabled="busy" @tap="fillAll">全部</button>
        </view>
        <text v-if="exceedsBalance" class="inline-warn">超出当前可提现余额（¥{{ wallet.available_amount }}）</text>

        <button
          class="wallet-submit"
          :class="{ 'is-disabled': busy || !canApply }"
          :disabled="busy || !canApply"
          @tap="submit"
        >
          <text class="wallet-submit-text">{{ busy ? '提交中…' : '提交提现申请' }}</text>
        </button>
      </view>

      <!-- 卡片 3：提现记录区 -->
      <view class="records-section">
        <view class="section-header">
          <text class="section-title">提现记录</text>
          <button class="refresh-btn" :disabled="busy" @tap="load()">
            <image class="refresh-icon" src="/static/storefront/icons/wallet-refresh-red.svg" mode="aspectFit" aria-hidden="true" />
            <text class="refresh-text">刷新</text>
          </button>
        </view>

        <view v-if="!items.length" class="wal-card empty-panel">
          <view class="empty-circle">
            <image class="empty-icon" src="/static/storefront/icons/wallet-red.svg" mode="aspectFit" aria-hidden="true" />
          </view>
          <text class="empty-title">{{ busy ? '正在读取…' : '暂无提现记录' }}</text>
          <text v-if="!busy" class="empty-sub">提交提现申请后，进度与打款凭证将在此展示</text>
        </view>

        <view v-else class="wal-card records-card">
          <button
            v-for="(row, idx) in items"
            :key="row.id"
            class="record-row"
            :class="{ 'record-row--last': idx === items.length - 1 }"
            @tap="open(row.id)"
          >
            <view class="record-badge" :class="rowTone(row)">
              <image class="record-icon" :src="rowIcon(row)" mode="aspectFit" aria-hidden="true" />
            </view>
            <view class="record-copy">
              <text class="row-amount">¥{{ row.amount }}</text>
              <text class="row-time">{{ timestamp(row.created_at) }}</text>
            </view>
            <view class="record-right">
              <text class="row-status" :class="rowTone(row)">{{ withdrawalLabel(row) }}</text>
              <view class="row-chevron" aria-hidden="true" />
            </view>
          </button>
        </view>

        <button v-if="items.length < total" class="load-more-btn" :disabled="busy" @tap="load(true)">
          {{ busy ? '加载中…' : '加载更多记录' }}
        </button>
      </view>
    </view>

    <!-- 提现详情底部抽屉 -->
    <view v-if="detail" class="drawer-mask" @tap="detail = null">
      <view class="drawer-sheet" @tap.stop>
        <view class="drawer-head">
          <text class="drawer-title">提现详情</text>
          <button class="drawer-close" aria-label="关闭" @tap="detail = null">×</button>
        </view>

        <view class="drawer-summary">
          <view class="drawer-summary-top">
            <text class="drawer-status" :class="rowTone(detail)">{{ withdrawalLabel(detail) }}</text>
            <text class="drawer-amount">¥{{ detail.amount }}</text>
          </view>
          <text v-if="detail.status === 'payout_pending'" class="drawer-note">出款结果正在核查，这笔金额仍在预留。</text>
          <view v-if="detail.payout_reference" class="drawer-ref">
            <text class="ref-text">
              {{ detail.payout_mode === 'sandbox' ? '模拟凭证号' : detail.payout_mode === 'wechat_transfer' ? '平台出款凭证' : '外部凭证号' }}：{{ detail.payout_reference }}
            </text>
            <button class="copy-pill" @tap="copyRef(detail.payout_reference)">复制</button>
          </view>
        </view>

        <view v-if="detail.events.length" class="drawer-timeline">
          <view v-for="(event, i) in detail.events" :key="event.id" class="drawer-event" :class="{ latest: i === 0 }">
            <view class="event-axis">
              <view class="event-dot" />
              <view v-if="i < detail.events.length - 1" class="event-line" />
            </view>
            <view class="event-copy">
              <view class="event-head">
                <text class="event-title">{{ actions[event.action] || event.action }}</text>
                <text class="event-time">{{ timestamp(event.created_at) }}</text>
              </view>
              <text v-if="event.note" class="event-note">{{ event.note }}</text>
            </view>
          </view>
        </view>

        <button v-if="detail.status === 'requested'" class="cancel-apply-btn" :disabled="busy" @tap="cancel(detail.id)">
          撤销申请
        </button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import {
  applyWithdrawal, cancelWithdrawal, ConsumerApiError, fetchCommissionBalance, fetchMe, fetchWithdrawal, fetchWithdrawals,
  isLoggedIn, newRequestId, type CommissionBalance, type Withdrawal, type WithdrawalDetail, type WithdrawalStatus,
} from '@/services/consumer'

const navTop = ref(0)
const navHeight = ref(44)
// #ifdef MP-WEIXIN
function measureNav() {
  const info = typeof uni.getWindowInfo === 'function' ? uni.getWindowInfo() : uni.getSystemInfoSync()
  const capsule = uni.getMenuButtonBoundingClientRect()
  navTop.value = info.statusBarHeight || 0
  const valid = capsule.width > 0 && capsule.top >= navTop.value
  navHeight.value = valid ? Math.max(44, capsule.height + 2 * (capsule.top - navTop.value)) : 44
}
measureNav()
onMounted(() => uni.onWindowResize?.(measureNav))
onUnmounted(() => uni.offWindowResize?.(measureNav))
// #endif

const labels: Record<WithdrawalStatus, string> = {
  requested: '待审核',
  approved: '待打款',
  processing: '打款处理中',
  payout_pending: '出款结果待确认',
  paid: '已登记打款',
  rejected: '已驳回',
  cancelled: '已撤销',
}

const actions: Record<string, string> = {
  apply: '申请提现',
  cancel: '撤销申请',
  approve: '审核通过',
  reject: '审核驳回',
  begin: '进入打款处理',
  return_approved: '退回待打款',
  record_paid: '登记外部打款凭证',
  payout_start: '开始模拟出款',
  payout_timeout: '出款结果待确认',
  payout_paid: '模拟出款成功',
  payout_failed: '出款失败，等待后续处理',
}

const wallet = ref<CommissionBalance | null>(null)
const items = ref<Withdrawal[]>([])
const detail = ref<WithdrawalDetail | null>(null)
const total = ref(0)
const amount = ref('')
const busy = ref(false)
const error = ref('')
const notice = ref('')
let owner = ''

const normalized = computed(() => (/^\d{1,10}(\.\d{1,2})?$/.test(amount.value.trim())
  ? Number(amount.value.trim()).toFixed(2) : ''))
const exceedsBalance = computed(() => !!normalized.value && !!wallet.value
  && Number(normalized.value) > Number(wallet.value.available_amount ?? 0))
const canApply = computed(() => !!normalized.value && Number(normalized.value) > 0
  && Number(normalized.value) <= Number(wallet.value?.available_amount ?? 0))

function goBack() {
  if (getCurrentPages().length > 1) uni.navigateBack()
  else uni.reLaunch({ url: '/pages/mine/index' })
}

function fillAll() {
  if (!wallet.value) return
  amount.value = wallet.value.available_amount
}

function copyRef(value: string) {
  uni.setClipboardData({ data: value })
}

function withdrawalLabel(row: Withdrawal) {
  return row.status === 'paid' && row.payout_mode === 'sandbox' ? '模拟出款成功' : labels[row.status]
}

function rowTone(row: Withdrawal): 'accent' | 'warm' | 'muted' {
  if (row.status === 'requested' || row.status === 'approved') return 'accent'
  if (row.status === 'processing' || row.status === 'payout_pending') return 'warm'
  return 'muted'
}

function rowIcon(row: Withdrawal) {
  if (row.status === 'requested' || row.status === 'approved') return '/static/storefront/icons/wallet-red.svg'
  if (row.status === 'processing' || row.status === 'payout_pending') return '/static/storefront/icons/wallet-gray.svg'
  return '/static/storefront/icons/set-shield.svg'
}

function showError(reason: unknown) {
  error.value = reason instanceof Error ? reason.message : '暂时无法处理，请稍后重试'
}

function timestamp(value: string) {
  return new Date(Date.parse(value) + 8 * 60 * 60 * 1000).toISOString().slice(0, 16).replace('T', ' ')
}

async function refresh(append = false) {
  const [balance, page] = await Promise.all([fetchCommissionBalance(), fetchWithdrawals(append ? items.value.length : 0)])
  wallet.value = balance
  items.value = append ? [...items.value, ...page.items] : page.items
  total.value = page.total
}

async function load(append = false) {
  if (busy.value) return
  if (!isLoggedIn()) {
    uni.navigateTo({ url: '/pages/auth/login' })
    return
  }
  busy.value = true
  error.value = ''
  try {
    if (!append) owner = (await fetchMe()).id
    await refresh(append)
    if (!append && detail.value) detail.value = await fetchWithdrawal(detail.value.id)
  } catch (reason) {
    showError(reason)
  } finally {
    busy.value = false
  }
}

async function submit() {
  if (busy.value || !canApply.value || !owner) return
  busy.value = true
  error.value = notice.value = ''
  const key = 'xianlinji:withdrawal-request:' + owner
  const value = normalized.value
  try {
    const previous = uni.getStorageSync(key) as { amount?: string; id?: string } | undefined
    const id = previous?.amount === value && previous.id ? previous.id : newRequestId()
    uni.setStorageSync(key, { amount: value, id })
    const result = await applyWithdrawal(value, id)
    uni.removeStorageSync(key)
    amount.value = ''
    notice.value = '申请已提交，当前状态为' + labels[result.status] + '。'
    await refresh()
    detail.value = await fetchWithdrawal(result.id)
  } catch (reason) {
    if (reason instanceof ConsumerApiError && [409, 422].includes(reason.status)) {
      uni.removeStorageSync(key)
      await refresh().catch(() => {})
    }
    showError(reason)
  } finally {
    busy.value = false
  }
}

async function open(id: string) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    detail.value = await fetchWithdrawal(id)
  } catch (reason) {
    showError(reason)
  } finally {
    busy.value = false
  }
}

function cancel(id: string) {
  if (busy.value) return
  uni.showModal({
    title: '撤销申请',
    content: '撤销后会释放该笔申请预留的余额。',
    async success(result) {
      if (!result.confirm || busy.value) return
      busy.value = true
      error.value = notice.value = ''
      try {
        await cancelWithdrawal(id)
        notice.value = '申请已撤销。'
        await refresh()
        detail.value = await fetchWithdrawal(id)
      } catch (reason) {
        showError(reason)
      } finally {
        busy.value = false
      }
    },
  })
}

onShow(() => { void load() })
</script>

<style scoped src="./wallet.css"></style>
