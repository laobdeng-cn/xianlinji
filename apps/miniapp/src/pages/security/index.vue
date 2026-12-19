<template>
  <view class="security-page">
    <view class="sec-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="sec-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="sec-nav-back" aria-label="返回" @tap="goBack">
          <view class="sec-back-chevron" aria-hidden="true" />
        </button>
        <text class="sec-nav-title" role="heading">账号与安全</text>
        <view class="sec-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="security-content">
      <!-- 顶部安全盾牌视觉区 -->
      <view class="security-intro">
        <view class="security-emblem" aria-hidden="true">
          <view class="security-emblem-core">
            <image class="hero-shield-svg" src="/static/storefront/icons/sec-shield-hero.png" mode="aspectFit" />
          </view>
        </view>
        <text class="security-heading">{{ signedIn || accountPreview ? '账号安全保护中' : '保护你的账号' }}</text>
        <text class="security-note">管理与当前账号关联的登录方式与会话安全</text>
      </view>

      <!-- 分组卡片 1：登录与认证 -->
      <view class="security-card">
        <button class="security-row" @tap="openPhone">
          <view class="row-icon-wrap row-icon-wrap--blush" aria-hidden="true">
            <image class="row-icon" src="/static/storefront/icons/sec-phone-red.png" mode="aspectFit" />
          </view>
          <text class="row-label">手机号</text>
          <text class="row-value" :class="{ 'row-value--accent': shouldBindPhone }">{{ phoneLabel }}</text>
          <text class="row-chevron" aria-hidden="true">›</text>
        </button>

        <button class="security-row divided" @tap="openPassword">
          <view class="row-icon-wrap row-icon-wrap--gray" aria-hidden="true">
            <image class="row-icon" src="/static/storefront/icons/sec-lock-dark.png" mode="aspectFit" />
          </view>
          <text class="row-label">登录密码</text>
          <text class="row-value">微信登录</text>
          <text class="row-chevron" aria-hidden="true">›</text>
        </button>

        <button class="security-row divided" @tap="openIdentity">
          <view class="row-icon-wrap row-icon-wrap--gray" aria-hidden="true">
            <image class="row-icon" src="/static/storefront/icons/sec-shield-dark.png" mode="aspectFit" />
          </view>
          <text class="row-label">实名认证</text>
          <text class="row-value">暂未开放</text>
          <text class="row-chevron" aria-hidden="true">›</text>
        </button>
      </view>

      <!-- 分组卡片 2：设备与安全记录 -->
      <view class="security-card">
        <button class="security-row" @tap="openDevices">
          <view class="row-icon-wrap row-icon-wrap--gray" aria-hidden="true">
            <image class="row-icon" src="/static/storefront/icons/sec-device-dark.png" mode="aspectFit" />
          </view>
          <text class="row-label">登录设备管理</text>
          <text class="row-value">{{ deviceSummary }}</text>
          <text class="row-chevron" aria-hidden="true">›</text>
        </button>

        <button class="security-row divided" @tap="openHistory">
          <view class="row-icon-wrap row-icon-wrap--gray" aria-hidden="true">
            <image class="row-icon" src="/static/storefront/icons/sec-clock-dark.png" mode="aspectFit" />
          </view>
          <text class="row-label">账号安全记录</text>
          <text class="row-value">{{ historySummary }}</text>
          <text class="row-chevron" aria-hidden="true">›</text>
        </button>
      </view>

      <!-- 底部退出登录 / 去登录 -->
      <button v-if="signedIn" class="security-card-btn action-gap" @tap="confirmLogout">退出登录</button>
      <button v-else class="security-primary action-gap" @tap="openLogin">登录自戎贡耕</button>
    </view>

    <!-- 底部抽屉：登录设备管理 -->
    <view v-if="activeSheet === 'devices'" class="sec-sheet-mask" @tap.self="closeSheet">
      <view class="sec-sheet" role="dialog" aria-label="登录设备管理">
        <view class="sec-sheet-head">
          <text class="sec-sheet-title">登录设备管理</text>
          <button class="sec-sheet-close" aria-label="关闭" @tap="closeSheet">×</button>
        </view>
        <text class="sec-sheet-sub">支持查看近期登录会话，发现陌生设备可立即下线。</text>

        <view v-if="loadingSessions" class="sec-sheet-empty">正在加载登录设备…</view>
        <view v-else-if="sheetError" class="sec-sheet-empty sec-sheet-error">{{ sheetError }}</view>
        <view v-else-if="!sessions.length" class="sec-sheet-empty">暂无设备会话记录，重新登录后将自动记录。</view>
        <scroll-view v-else class="sec-sheet-list" scroll-y>
          <view v-for="item in sessions" :key="item.token_id" class="sec-item-card">
            <view class="sec-item-main">
              <view class="sec-item-top">
                <text class="sec-item-name">{{ item.device_label }}</text>
                <text v-if="item.is_current" class="sec-pill sec-pill--current">当前设备</text>
                <text v-else-if="item.is_active" class="sec-pill sec-pill--active">在线</text>
                <text v-else class="sec-pill sec-pill--revoked">已失效</text>
              </view>
              <text class="sec-item-meta">
                {{ providerLabels[item.provider] || item.provider }} · {{ formatBeijingTime(item.created_at) }}
              </text>
              <text v-if="item.ip_hint" class="sec-item-meta">网络来源：{{ item.ip_hint }}</text>
            </view>
            <button
              v-if="item.is_active && !item.is_current"
              class="sec-kick-btn"
              :disabled="busyTokenId === item.token_id || revokingOthers"
              @tap="kickSession(item)"
            >
              下线
            </button>
          </view>
        </scroll-view>

        <button
          v-if="signedIn && otherActiveCount > 0"
          class="security-primary sec-sheet-cta"
          :disabled="revokingOthers"
          @tap="confirmRevokeOthers"
        >
          {{ revokingOthers ? '正在处理…' : `一键下线其他设备（${otherActiveCount} 台）` }}
        </button>
      </view>
    </view>

    <!-- 底部抽屉：账号安全记录 -->
    <view v-if="activeSheet === 'history'" class="sec-sheet-mask" @tap.self="closeSheet">
      <view class="sec-sheet" role="dialog" aria-label="账号安全记录">
        <view class="sec-sheet-head">
          <text class="sec-sheet-title">账号安全记录</text>
          <button class="sec-sheet-close" aria-label="关闭" @tap="closeSheet">×</button>
        </view>
        <text class="sec-sheet-sub">按时间倒序展示登录、设备下线及手机号变更审计记录。</text>

        <view v-if="loadingEvents" class="sec-sheet-empty">正在加载安全记录…</view>
        <view v-else-if="sheetError" class="sec-sheet-empty sec-sheet-error">{{ sheetError }}</view>
        <view v-else-if="!events.length" class="sec-sheet-empty">暂无账号安全记录。</view>
        <scroll-view v-else class="sec-sheet-list" scroll-y>
          <view v-for="ev in events" :key="ev.id" class="sec-event-row">
            <view class="sec-event-head">
              <text class="sec-event-type">{{ securityEventLabels[ev.event_type] || ev.event_type }}</text>
              <text class="sec-event-time">{{ formatBeijingTime(ev.created_at) }}</text>
            </view>
            <text class="sec-event-detail">{{ ev.detail }}</text>
            <text v-if="ev.ip_hint" class="sec-item-meta">来源：{{ ev.ip_hint }}</text>
          </view>
        </scroll-view>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { accountPreview } from '@/services/account-preview'
import { fetchConsumerPhone, isLoggedIn, logout, token, type ConsumerPhoneStatus } from '@/services/consumer'
import {
  fetchConsumerSessions,
  fetchSecurityEvents,
  formatBeijingTime,
  providerLabels,
  revokeConsumerSession,
  revokeOtherConsumerSessions,
  securityEventLabels,
  type ConsumerSecurityEventItem,
  type ConsumerSessionItem,
} from '@/services/consumer-security'
import { securityPhone } from '@/services/security-preview'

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
  uni.reLaunch({ url: '/pages/mine/settings' })
}

const signedIn = ref(false)
const phone = ref<ConsumerPhoneStatus>()
const sessions = ref<ConsumerSessionItem[]>([])
const events = ref<ConsumerSecurityEventItem[]>([])
const activeSheet = ref<'devices' | 'history' | null>(null)
const loadingSessions = ref(false)
const loadingEvents = ref(false)
const sheetError = ref('')
const busyTokenId = ref('')
const revokingOthers = ref(false)

const shouldBindPhone = computed(() => signedIn.value && !phone.value?.phone && !!phone.value?.enabled)
const phoneLabel = computed(() => {
  if (!signedIn.value) return '请先登录'
  return phone.value?.phone || (phone.value?.enabled ? '去绑定' : phone.value ? '暂未开放' : '查看')
})
const activeSessionsCount = computed(() => sessions.value.filter(item => item.is_active).length)
const otherActiveCount = computed(() => sessions.value.filter(item => item.is_active && !item.is_current).length)
const deviceSummary = computed(() => {
  if (!signedIn.value) return '请先登录'
  return activeSessionsCount.value > 0 ? `${activeSessionsCount.value} 台在线` : '查看'
})
const historySummary = computed(() => {
  if (!signedIn.value) return '请先登录'
  return events.value.length > 0 ? `${events.value.length} 条记录` : '查看'
})

function notice(title: string, content: string) {
  uni.showModal({ title, content, showCancel: false, confirmColor: '#DC2430' })
}

function openPhone() {
  uni.navigateTo({ url: securityPhone })
}

function openPassword() {
  notice('登录密码', '可使用微信或已绑定手机号登录。')
}

function openIdentity() {
  notice('实名认证', '消费者实名认证暂未开放。')
}

async function loadSessions() {
  loadingSessions.value = true
  sheetError.value = ''
  try {
    const res = await fetchConsumerSessions(20)
    sessions.value = res.items
  } catch (err) {
    sheetError.value = err instanceof Error ? err.message : '加载设备列表失败'
    signedIn.value = isLoggedIn()
  } finally {
    loadingSessions.value = false
  }
}

async function loadEvents() {
  loadingEvents.value = true
  sheetError.value = ''
  try {
    const res = await fetchSecurityEvents(20, 0)
    events.value = res.items
  } catch (err) {
    sheetError.value = err instanceof Error ? err.message : '加载安全记录失败'
    signedIn.value = isLoggedIn()
  } finally {
    loadingEvents.value = false
  }
}

function openDevices() {
  if (!signedIn.value) return openLogin()
  activeSheet.value = 'devices'
  void loadSessions()
}

function openHistory() {
  if (!signedIn.value) return openLogin()
  activeSheet.value = 'history'
  void loadEvents()
}

function closeSheet() {
  if (revokingOthers.value) return
  activeSheet.value = null
  sheetError.value = ''
}

function kickSession(item: ConsumerSessionItem) {
  uni.showModal({
    title: '下线该设备',
    content: `确认强制下线“${item.device_label}”？下线后该设备需重新登录。`,
    confirmColor: '#DC2430',
    async success(res) {
      if (!res.confirm) return
      busyTokenId.value = item.token_id
      try {
        await revokeConsumerSession(item.token_id)
        uni.showToast({ title: '已下线该设备', icon: 'success' })
        await Promise.all([loadSessions(), loadEvents()])
      } catch (err) {
        uni.showToast({ title: err instanceof Error ? err.message : '下线失败', icon: 'none' })
      } finally {
        busyTokenId.value = ''
      }
    },
  })
}

function confirmRevokeOthers() {
  uni.showModal({
    title: '下线其他设备',
    content: '将立即注销除本机外的全部登录会话并刷新当前令牌，是否继续？',
    confirmColor: '#DC2430',
    async success(res) {
      if (!res.confirm) return
      revokingOthers.value = true
      try {
        const result = await revokeOtherConsumerSessions()
        uni.showToast({ title: `已下线 ${result.revoked_count} 台其他设备`, icon: 'success' })
        await Promise.all([loadSessions(), loadEvents()])
      } catch (err) {
        uni.showToast({ title: err instanceof Error ? err.message : '操作失败，请重试', icon: 'none' })
      } finally {
        revokingOthers.value = false
      }
    },
  })
}

function openLogin() {
  uni.navigateTo({ url: '/pages/auth/login' })
}

function confirmLogout() {
  uni.showModal({
    title: '退出登录',
    content: '确认退出当前消费者账号？',
    confirmColor: '#DC2430',
    async success(result) {
      if (!result.confirm) return
      try {
        await logout()
        signedIn.value = false
        phone.value = undefined
        sessions.value = []
        events.value = []
        activeSheet.value = null
        uni.showToast({ title: '已退出登录', icon: 'success' })
      } catch {
        uni.showToast({ title: '退出失败，请重试', icon: 'none' })
      }
    },
  })
}

onShow(async () => {
  const access = token()
  signedIn.value = !!access
  phone.value = undefined
  if (!access) {
    sessions.value = []
    events.value = []
    return
  }
  const [phoneRes, sessRes, eventRes] = await Promise.allSettled([
    fetchConsumerPhone(),
    fetchConsumerSessions(20),
    fetchSecurityEvents(20, 0),
  ])
  if (token() !== access) return
  if (phoneRes.status === 'fulfilled') phone.value = phoneRes.value
  if (sessRes.status === 'fulfilled') sessions.value = sessRes.value.items
  if (eventRes.status === 'fulfilled') events.value = eventRes.value.items
  signedIn.value = isLoggedIn()
})
</script>

<style scoped src="./security.css"></style>
<style scoped>
.security-intro {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 20px 12px 26px;
  text-align: center;
}

.security-intro .security-heading {
  margin-top: 10px;
}

.hero-shield-svg {
  width: 46px;
  height: 46px;
}

.security-card {
  margin-bottom: 12px;
  padding: 2px 14px;
  border-radius: 16px;
  background: #ffffff;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
}

.security-row {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-height: 56px;
  margin: 0;
  padding: 10px 2px;
  border: 0;
  border-radius: 0;
  background: transparent;
  text-align: left;
  line-height: 1.3;
}

.security-row::after,
.sec-sheet-close::after,
.sec-kick-btn::after {
  border: 0;
}

.security-row.divided {
  border-top: 1px solid #f2f2f5;
}

.row-icon-wrap {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  border-radius: 50%;
}

.row-icon-wrap--blush {
  background: #fff2f3;
}

.row-icon-wrap--gray {
  background: #f2f3f5;
}

.row-icon {
  width: 18px;
  height: 18px;
}

.row-label {
  flex: 1;
  min-width: 0;
  color: #1a1a1a;
  font-size: 15.5px;
  font-weight: 600;
}

.row-value {
  flex: none;
  color: #666666;
  font-size: 14px;
  font-variant-numeric: tabular-nums;
}

.row-value--accent {
  color: #dc2430;
  font-weight: 600;
}

.row-chevron {
  flex: none;
  color: #b8b8c0;
  font-size: 18px;
  line-height: 1;
  margin-left: 2px;
}

.action-gap {
  margin-top: 18px;
}

/* 底部安全抽屉 */
.sec-sheet-mask {
  position: fixed;
  inset: 0;
  z-index: 60;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  background: rgba(15, 23, 42, 0.44);
}

.sec-sheet {
  box-sizing: border-box;
  width: min(100%, 560px);
  max-height: 78vh;
  display: flex;
  flex-direction: column;
  padding: 18px 16px calc(20px + env(safe-area-inset-bottom, 0px));
  border-radius: 20px 20px 0 0;
  background: #ffffff;
}

.sec-sheet-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.sec-sheet-title {
  color: #1a1a1a;
  font-size: 17px;
  font-weight: 700;
}

.sec-sheet-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  margin: 0;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: #f2f3f5;
  color: #666666;
  font-size: 18px;
  line-height: 1;
}

.sec-sheet-sub {
  display: block;
  margin-top: 6px;
  color: #8c8c8c;
  font-size: 12.5px;
  line-height: 1.45;
}

.sec-sheet-empty {
  padding: 28px 12px;
  text-align: center;
  color: #8c8c8c;
  font-size: 13.5px;
}

.sec-sheet-error {
  color: #dc2430;
}

.sec-sheet-list {
  max-height: 48vh;
  margin-top: 12px;
}

.sec-item-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px;
  margin-bottom: 10px;
  border-radius: 12px;
  background: #f7f7f9;
}

.sec-item-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.sec-item-top {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.sec-item-name {
  color: #1a1a1a;
  font-size: 14px;
  font-weight: 600;
}

.sec-pill {
  padding: 2px 7px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.3;
}

.sec-pill--current {
  background: #fff2f3;
  color: #dc2430;
}

.sec-pill--active {
  background: #ebf9f1;
  color: #15803d;
}

.sec-pill--revoked {
  background: #e9eaee;
  color: #777777;
}

.sec-item-meta {
  color: #8c8c8c;
  font-size: 12px;
  line-height: 1.35;
}

.sec-kick-btn {
  flex: none;
  height: 30px;
  margin: 0;
  padding: 0 12px;
  border-radius: 999px;
  background: #ffffff;
  border: 1px solid #f0c2c6;
  color: #dc2430;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 28px;
}

.sec-sheet-cta {
  margin-top: 12px;
  height: 44px;
  font-size: 14.5px;
}

.sec-event-row {
  padding: 11px 2px;
  border-top: 1px solid #f2f2f5;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.sec-event-row:first-child {
  border-top: 0;
}

.sec-event-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.sec-event-type {
  color: #1a1a1a;
  font-size: 14px;
  font-weight: 600;
}

.sec-event-time {
  color: #999999;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.sec-event-detail {
  color: #555555;
  font-size: 13px;
  line-height: 1.45;
}
</style>
