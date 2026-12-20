<template>
  <view class="inbox-page ui-page">
    <AccountPageHeader title="消息通知" />
    <view class="inbox-hero">
      <image class="hero-landscape" src="/static/storefront/mine/rural-landscape.jpg" mode="aspectFill" aria-hidden="true" />
      <view class="hero-fade" />
      <view class="inbox-brand">
        <view class="brand-mark"><MarketIcon name="leaf-white" :size="38" /></view>
        <view class="brand-copy">
          <text class="brand-name">自戎贡耕</text>
          <text class="brand-note">本地农产 · 直播带货</text>
        </view>
        <text v-if="demo" class="demo-tag">演示消息</text>
      </view>

      <view class="inbox-categories" aria-label="消息分类">
        <button v-for="item in categories" :key="item.key" class="category-tile"
          :class="[item.key, { selected: category === item.key || (category === 'all' && item.key === 'order') }]"
          :aria-pressed="category === item.key" @tap="category = item.key">
          <view class="category-symbol">
            <MarketIcon :name="item.icon" :size="43" />
            <text v-if="unreadCounts[item.key]" class="tile-badge">{{ badgeText(unreadCounts[item.key]) }}</text>
          </view>
          <text class="category-title">{{ item.label }}</text>
          <text class="category-note">{{ item.description }}</text>
        </button>
      </view>
    </view>

    <view class="inbox-filters">
      <view class="filter-tabs" role="tablist" aria-label="筛选消息">
        <button v-for="tab in tabs" :key="tab.key" class="filter-tab" :class="{ active: category === tab.key }"
          role="tab" :aria-selected="category === tab.key" @tap="category = tab.key">{{ tab.label }}</button>
      </view>
      <view class="filter-actions">
        <button v-if="activeUnreadTotal > 0" class="read-all-btn" :disabled="markingAll" @tap="readAll">
          {{ markingAll ? '处理中…' : '全部已读' }}
        </button>
        <button class="unread-filter" :class="{ active: onlyUnread }" :aria-pressed="onlyUnread" @tap="onlyUnread = !onlyUnread">
          <view class="filter-tick"><MarketIcon v-if="onlyUnread" name="inbox-check" :size="22" /></view>
          仅看未读
        </button>
      </view>
    </view>

    <view class="inbox-feed">
      <view v-if="failed && groups.length" class="load-error" role="status">
        <text>部分消息加载失败</text><button @tap="loadInbox">重新加载</button>
      </view>

      <view v-for="group in groups" :key="group.label" class="date-group">
        <text class="date-title">{{ group.label }}</text>
        <view class="message-card">
          <template v-for="message in group.items" :key="message.id">
          <button class="message-row" :class="message.category" :disabled="opening === message.id"
            :aria-label="(seen.has(message.id) ? '' : '未读，') + message.title" @tap="openMessage(message)">
            <view class="message-symbol">
              <MarketIcon :name="message.icon" :size="44" />
              <view v-if="!seen.has(message.id)" class="unread-dot" />
            </view>
            <view class="message-main">
              <view class="message-heading">
                <text class="message-title">{{ message.title }}</text>
                <text class="message-date">{{ displayTime(message.time, group.label) }}</text>
              </view>
              <view class="message-copy">
                <text class="message-body">{{ message.body }}</text>
                <text v-if="message.action" class="message-action">{{ message.action }}</text>
                <MarketIcon v-else name="chevron" :size="21" />
              </view>
              <view v-if="message.product" class="message-product">
                <image v-if="message.product.photo" class="product-thumb" :src="message.product.photo" mode="aspectFill" aria-hidden="true" />
                <text class="product-title">{{ message.product.title }}</text>
              </view>
            </view>
          </button>
          <view v-if="failedLinkId === message.id" class="message-fallback" role="alert">
            <text>暂时无法打开这条消息。</text>
            <view class="recovery-actions">
              <button class="empty-action" @tap="openMessage(message)">重新打开</button>
              <button v-if="message.category === 'order'" class="empty-action" @tap="openOrders">查看订单列表</button>
              <button v-else class="empty-action" @tap="loadInbox()">刷新消息</button>
            </view>
          </view>
          </template>
        </view>
      </view>

      <view v-if="!groups.length" class="empty-inbox" role="status">
        <MarketIcon name="mine-bell" :size="47" />
        <text class="empty-title">{{ emptyTitle }}</text>
        <text v-if="needsLogin && !loading" class="empty-note">登录后查看订单、物流和售后进度</text>
        <view v-if="!loading" class="recovery-actions">
          <button v-if="needsLogin" class="empty-action" @tap="login">去登录</button>
          <template v-else>
            <button v-if="onlyUnread" class="empty-action" @tap="onlyUnread = false">查看全部消息</button>
            <button v-if="category === 'order' && signedIn" class="empty-action" @tap="openOrders">查看订单列表</button>
            <button class="empty-action" @tap="loadInbox()">刷新消息</button>
          </template>
        </view>
      </view>
      <view v-if="hasMore" class="recovery-actions">
        <button class="empty-action" :disabled="loading" @tap="loadInbox(true)">{{ loading ? '正在加载…' : '加载更多消息' }}</button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { onPullDownRefresh, onShow } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import MarketIcon from '@/components/MarketIcon.vue'
import { isLoggedIn, token } from '@/services/consumer'
import {
  demoInboxEnabled, demoMessages, emptyUnread, fetchInbox, marketDate, marketDay, markAllInboxRead, markInboxRead, markMessageRead,
  readMessageIds, toInboxMessage, type InboxMessage, type MessageCategory,
} from '@/services/notifications'

const categories = [
  { key: 'order', label: '订单消息', description: '下单、发货、售后', icon: 'mine-orders' },
  { key: 'offers', label: '优惠活动', description: '优惠券、促销', icon: 'inbox-ticket' },
  { key: 'live', label: '直播动态', description: '开播、场次', icon: 'inbox-video' },
  { key: 'system', label: '系统通知', description: '公告、更新、服务', icon: 'inbox-megaphone' },
] as const
const tabs = [
  { key: 'all', label: '全部' }, { key: 'order', label: '订单' }, { key: 'offers', label: '活动' },
  { key: 'live', label: '直播' }, { key: 'system', label: '系统' },
] as const
const category = ref<MessageCategory | 'all'>('all')
const onlyUnread = ref(false)
const signedIn = ref(false)
const loading = ref(true)
const failed = ref(false)
const demo = ref(false)
const now = ref(Date.now())
const seen = ref<Set<string>>(new Set())
const messages = ref<InboxMessage[]>([])
const accountUnread = ref({ ...emptyUnread })
const hasMore = ref(false)
let offset = 0
const opening = ref('')
const markingAll = ref(false)
const failedLinkId = ref('')
let requestVersion = 0

const unreadCounts = computed(() => {
  if (!demo.value) return accountUnread.value
  const counts: Record<MessageCategory, number> = { order: 0, offers: 0, live: 0, system: 0 }
  for (const item of messages.value) if (!seen.value.has(item.id)) counts[item.category]++
  return counts
})
const activeUnreadTotal = computed(() => {
  if (category.value !== 'all') return unreadCounts.value[category.value] || 0
  return Object.values(unreadCounts.value).reduce((sum, value) => sum + value, 0)
})
const needsLogin = computed(() => !demo.value && !signedIn.value)
const emptyTitle = computed(() => {
  if (loading.value) return '正在加载消息…'
  if (needsLogin.value) return '登录后查看消息'
  if (failed.value) return '消息暂未加载'
  return onlyUnread.value ? '暂无未读消息' : '暂无消息'
})
const groups = computed(() => {
  const today = marketDate(now.value).slice(0, 10)
  const yesterday = marketDate(now.value - marketDay).slice(0, 10)
  const groups = [
    { label: '今天', items: [] as InboxMessage[] },
    { label: '昨天', items: [] as InboxMessage[] },
    { label: '更早', items: [] as InboxMessage[] },
  ]
  const sorted = [...messages.value].sort((a, b) => b.time - a.time)
  for (const item of sorted) {
    if (category.value !== 'all' && item.category !== category.value) continue
    if (onlyUnread.value && seen.value.has(item.id)) continue
    const day = marketDate(item.time).slice(0, 10)
    groups[day === today ? 0 : day === yesterday ? 1 : 2].items.push(item)
  }
  return groups.filter(group => group.items.length)
})

function displayTime(time: number, group: string) {
  const date = marketDate(time)
  if (group === '今天') return date.slice(11, 16)
  if (group === '昨天') return '昨天 ' + date.slice(11, 16)
  return date.slice(5, 10) + ' ' + date.slice(11, 16)
}

function badgeText(count: number) { return count > 99 ? '99+' : count }
function login() { uni.navigateTo({ url: '/pages/auth/login' }) }
function openOrders() { uni.navigateTo({ url:'/pages/orders/index' + (demo.value ? '?preview=1' : '') }) }

async function loadInbox(append = false) {
  if (append && loading.value) return
  const version = ++requestVersion
  const account = token()
  const wasSignedIn = !!account
  const useDemo = demoInboxEnabled && !wasSignedIn
  now.value = Date.now()
  signedIn.value = wasSignedIn
  demo.value = useDemo
  failed.value = false
  failedLinkId.value = ''
  if (!append) {
    messages.value = []
    seen.value = new Set()
    accountUnread.value = { ...emptyUnread }
    hasMore.value = false
    offset = 0
  }
  if (useDemo) {
    seen.value = readMessageIds('demo')
    messages.value = demoMessages(now.value)
    loading.value = false
    return
  }
  if (!account) { loading.value = false; return }

  loading.value = true
  try {
    const page = await fetchInbox(category.value, onlyUnread.value, offset)
    if (version !== requestVersion || account !== token()) return
    const known = new Set(messages.value.map(message => message.id))
    messages.value = [...messages.value, ...page.items.filter(row => !known.has(row.id)).map(toInboxMessage)]
    seen.value = new Set([...seen.value, ...page.items.filter(row => row.read_at).map(row => row.id)])
    accountUnread.value = page.unread
    hasMore.value = page.has_more
    offset += page.items.length
  } catch {
    if (version === requestVersion) { signedIn.value = isLoggedIn(); failed.value = true }
  } finally { if (version === requestVersion) loading.value = false }
}

async function readMessage(message: InboxMessage) {
  if (seen.value.has(message.id)) return
  const account = token()
  const version = requestVersion
  try {
    if (demo.value) { seen.value = markMessageRead('demo', message.id); return }
    await markInboxRead(message.id)
    if (account !== token() || version !== requestVersion || seen.value.has(message.id)) return
    seen.value = new Set([...seen.value, message.id])
    accountUnread.value[message.category] = Math.max(0, accountUnread.value[message.category] - 1)
    if (onlyUnread.value) offset = Math.max(0, offset - 1)
  } catch { uni.showToast({ title: '已读状态保存失败', icon: 'none' }) }
}

async function readAll() {
  if (markingAll.value || activeUnreadTotal.value <= 0) return
  markingAll.value = true
  try {
    if (demo.value) {
      const next = new Set(seen.value)
      for (const item of messages.value) {
        if (category.value === 'all' || item.category === category.value) {
          markMessageRead('demo', item.id)
          next.add(item.id)
        }
      }
      seen.value = next
      uni.showToast({ title: '已全部标为已读', icon: 'success' })
      return
    }
    const res = await markAllInboxRead(category.value)
    accountUnread.value = { ...emptyUnread, ...res.unread }
    const next = new Set(seen.value)
    for (const item of messages.value) {
      if (category.value === 'all' || item.category === category.value) next.add(item.id)
    }
    seen.value = next
    if (onlyUnread.value) void loadInbox()
    uni.showToast({ title: '已全部标为已读', icon: 'success' })
  } catch {
    uni.showToast({ title: '操作失败，请稍后重试', icon: 'none' })
  } finally {
    markingAll.value = false
  }
}

function normalizeInboxUrl(rawUrl: string): string {
  const trimmed = rawUrl.trim()
  if (trimmed === '/pages/support/onboarding' || trimmed.startsWith('/pages/support/onboarding?')) {
    return trimmed.replace('/pages/support/onboarding', '/pages/merchant/onboarding')
  }
  return trimmed
}

function openMessage(message: InboxMessage) {
  if (opening.value) return
  if (message.url) {
    if (message.category === 'order' && !demo.value && !isLoggedIn()) return login()
    opening.value = message.id
    failedLinkId.value = ''
    const reader = token()
    const targetUrl = normalizeInboxUrl(message.url)
    uni.navigateTo({
      url: targetUrl + (targetUrl.includes('?') ? '&' : '?') + 'from=inbox',
      success: () => { if (reader === token()) void readMessage(message) },
      fail: () => { failedLinkId.value = message.id },
      complete: () => { opening.value = '' },
    })
    return
  }
  void readMessage(message)
  uni.showModal({ title: message.title, content: message.body, showCancel: false })
}

onShow(() => { void loadInbox() })
watch([category, onlyUnread], () => { void loadInbox() })
onPullDownRefresh(async () => {
  try { await loadInbox() } finally { uni.stopPullDownRefresh() }
})
</script>

<style scoped>
.inbox-page { min-height: 100vh; background: linear-gradient(180deg,#f5f5f5 72%,#fafafa); color: #161b17; }
.inbox-page button { margin: 0; padding: 0; border: 0; background: none; color: inherit; line-height: inherit; }
.inbox-page button::after { border: 0; }
.inbox-hero { position: relative; overflow: hidden; padding: 0 13rpx 8rpx; }
.hero-landscape, .hero-fade { position: absolute; inset: 0; width: 100%; height: 190rpx; pointer-events: none; }
.hero-fade { background: linear-gradient(180deg,transparent 48%,#f5f5f5 98%),linear-gradient(90deg,#fffffff0,#ffffff58 45%,transparent 77%); }
.inbox-brand { position: relative; display: flex; align-items: center; gap: 14rpx; padding: 0 22rpx; }
.brand-mark { display: flex; flex: none; align-items: center; justify-content: center; width: 60rpx; height: 60rpx; border-radius: 50%; background: linear-gradient(149deg,#8ebe29,#2a7620 72%); }
.brand-copy { flex: 1; min-width: 0; }
.brand-name,.brand-note { display: block; color: #155c1a; }
.brand-name { font-weight: 900; line-height: 1.06; }
.brand-note { margin-top: 5rpx; color: #264924; }
.demo-tag { align-self: flex-start; flex: none; margin: 9rpx -11rpx 0 0; padding: 3rpx 9rpx; border-radius: 20rpx; background: #ffffffe8; color: #48623d; font-size: 16rpx; }
.inbox-categories { position: relative; display: grid; grid-template-columns: repeat(4,minmax(0,1fr)); border-radius: 25rpx; background: #fff; box-shadow: 0 6rpx 18rpx #23332608; }
.order { --symbol-bg: #edf7e9; --symbol-strong: #e4f5df; }
.offers { --symbol-bg: #fff3e6; --symbol-strong: #fff0df; }
.live { --symbol-bg: #f4edff; --symbol-strong: #eee5fd; }
.system { --symbol-bg: #eaf3ff; --symbol-strong: #e6f0ff; }
.inbox-page .category-tile { display: flex; flex-direction: column; align-items: center; border-radius: 23rpx; }
.inbox-page .category-tile.selected { background: linear-gradient(144deg,var(--symbol-bg),var(--symbol-strong)); }
.category-symbol,.message-symbol { position: relative; display: flex; align-items: center; justify-content: center; flex: none; width: 72rpx; height: 67rpx; border-radius: 21rpx; background: var(--symbol-bg); }
.category-symbol { background: var(--symbol-strong); }
.category-title { display: block; margin-top: 9rpx; font-weight: 780; line-height: 1.1; white-space: nowrap; }
.category-note { display: block; margin-top: 7rpx; color: #4f5462; }
.tile-badge { position: absolute; padding: 0 2rpx; border: 2rpx solid #fff; border-radius: 28rpx; background: #f51320; color: white; text-align: center; }
.inbox-filters { display: flex; align-items: center; border-radius: 23rpx; background: #fff; }
.filter-tabs { display: grid; grid-template-columns: repeat(5,minmax(0,1fr)); flex: 1; }
.inbox-page .filter-tab { position: relative; display: flex; align-items: center; justify-content: center; min-width: 0; white-space: nowrap; }
.inbox-page .filter-tab.active { color: #15661b; font-weight: 800; }
.inbox-page .filter-tab.active::before { position: absolute; bottom: 7rpx; left: 50%; width: 35rpx; height: 4rpx; border-radius: 4rpx; background: #16701f; transform: translateX(-50%); content: ''; }
.inbox-page .unread-filter { display: flex; align-items: center; justify-content: center; flex: none; gap: 6rpx; padding: 0 13rpx; border: 1rpx solid #d8e3d5; border-radius: 25rpx; background: #f5f8f3; color: #246723; white-space: nowrap; }
.inbox-page .unread-filter.active { background: #e8f4e2; border-color: #88b783; }
.filter-tick { display: flex; align-items: center; justify-content: center; flex: none; width: 19rpx; height: 19rpx; border: 2rpx solid #9aaa9a; border-radius: 50%; }
.unread-filter.active .filter-tick { border-color: transparent; }
.date-title { display: block; padding: 0 17rpx; color: #45495c; font-weight: 700; }
.message-card { overflow: hidden; padding: 0 21rpx; border-radius: 24rpx; background: #fff; }
.inbox-page .message-row { display: flex; align-items: flex-start; width: 100%; padding: 20rpx 0; color: #171d18; text-align: left; }
.unread-dot { position: absolute; top: -4rpx; right: -6rpx; width: 15rpx; height: 15rpx; border: 2rpx solid white; border-radius: 50%; background: #fc1420; }
.message-main { flex: 1; min-width: 0; }
.message-heading,.message-copy { display: flex; align-items: center; gap: 9rpx; }
.message-heading { justify-content: space-between; align-items: flex-start; }
.message-title { flex: 1; min-width: 0; font-weight: 850; line-height: 1.23; }
.message-date { flex: none; padding-top: 2rpx; color: #4a4e61; font-size: 18rpx; line-height: 1.3; }
.message-body { flex: 1; min-width: 0; color: #414658; }
.message-action { flex: none; padding: 6rpx 13rpx; border: 1rpx solid #2b7b31; border-radius: 24rpx; color: #1d6f24; font-size: 18rpx; line-height: 1.3; white-space: nowrap; }
.message-product { display: flex; align-items: center; gap: 12rpx; overflow: hidden; margin-top: 9rpx; border-radius: 12rpx; background: #eef6ec; }
.product-thumb { flex: none; border-radius: 10rpx; }
.product-title { overflow: hidden; color: #2b332d; white-space: nowrap; text-overflow: ellipsis; }
.empty-inbox { display: flex; flex-direction: column; align-items: center; gap: 12rpx; min-height: 220rpx; margin-top: 16rpx; padding: 49rpx 15rpx 20rpx; border-radius: 24rpx; background: #fff; text-align: center; }
.empty-title { color: #335739; font-size: 26rpx; font-weight: 750; }
.empty-note,.load-error { color: #535b56; font-size: 21rpx; }
.inbox-page .empty-action,.inbox-page .load-error button {
  display: flex; align-items: center; justify-content: center; min-height: var(--ui-tap);
  padding: 5px 11px; border: 1px solid #adcaab; border-radius: 24px;
  background: #fff; color: #1d6f24; font-size: 13px; font-weight: 740;
}
.recovery-actions { display: flex; flex-wrap: wrap; justify-content: center; gap: 7px; }
.message-fallback { padding: 9px 11px; margin-bottom: 7px; border-radius: 10px; color: #76512d; background: #fff4e6; font-size: 13px; overflow-wrap: anywhere; }
.message-fallback .recovery-actions { justify-content: flex-start; margin-top: 6px; }
.message-card .message-row:not(:first-child) { border-top: 1px solid #eceeee; border-radius: 0; }
.load-error { display: flex; align-items: center; justify-content: space-between; gap: 12rpx; margin-top: 14rpx; padding: 10rpx 15rpx; border-radius: 13rpx; background: #fff4e7; }

.inbox-hero { padding-inline: var(--ui-gutter); }
.inbox-brand { min-height: 64px; padding-inline: 4px; }
.brand-name { font-size: 21px; }
.brand-note { font-size: 12px; }
.inbox-categories { gap: 5px; padding: 6px; }
.inbox-page .category-tile { min-width: 0; min-height: 88px; padding: 6px 2px; }
.category-symbol { width: 38px; height: 38px; }
.category-title { font-size: 14px; }
.category-note { font-size: 11px; white-space: normal; line-height: 1.35; }
.tile-badge { top: -4px; right: -5px; min-width: 15px; font-size: 10px; line-height: 14px; }
.inbox-filters { flex-wrap: wrap; min-height: 48px; gap: 4px 10px; margin: var(--ui-section-gap) var(--ui-gutter) 0; padding: 3px 8px; }
.filter-tabs { min-width: 188px; }
.inbox-page .filter-tab { min-height: var(--ui-tap); font-size: 14px; }
.inbox-page .unread-filter { min-height: 34px; font-size: 12px; }
.filter-actions { display: flex; align-items: center; gap: 8px; margin-left: auto; }
.inbox-page .read-all-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 34px;
  padding: 0 12px;
  border-radius: 999px;
  border: 1px solid #f7c6ca;
  background: #fff2f3;
  color: #dc2430;
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}
.inbox-page .read-all-btn[disabled] { opacity: 0.5; }
.inbox-feed { padding: 0 var(--ui-gutter) calc(var(--ui-section-gap) + var(--ui-safe-bottom)); }
.date-title { min-height: 40px; line-height: 40px; font-size: 14px; }
.message-card { padding-inline: var(--ui-card-pad); }
.inbox-page .message-row { gap: 10px; padding-block: 13px; }
.message-symbol { width: 38px; height: 38px; }
.message-heading { flex-wrap: wrap; column-gap: 8px; }
.message-title { font-size: 15px; }
.message-date, .message-action { font-size: 12px; }
.message-copy { gap: 6px 8px; margin-top: 7px; }
.message-body { line-height: 1.55; font-size: 13px; overflow-wrap: anywhere; }
.message-action { min-height: 30px; }
.message-product { min-height: 34px; padding: 0 7px; }
.product-thumb { width: 40px; height: 34px; margin-left: -7px; }
.product-title { font-size: 12px; }
@media (max-width: 374px) {
  .inbox-categories { grid-template-columns: repeat(2,minmax(0,1fr)); }
  .filter-tabs { flex: 1 0 100%; }
  .message-heading, .message-copy { flex-wrap: wrap; }
  .message-title, .message-body { flex-basis: 100%; }
}
</style>
