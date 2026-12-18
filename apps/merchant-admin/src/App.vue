<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import AppIcon from './components/AppIcon.vue'
import ToastHost from './components/ToastHost.vue'
import { clearAccessToken, merchantApi, merchantSession } from './api/merchant'
import { clearPlatformToken, platformSession } from './api/qualification'
import { pushToast } from './utils/toast'

const route = useRoute()
const router = useRouter()
const keyword = ref('')
const searchInput = ref<HTMLInputElement>()
const showMobileMenu = ref(false)
const mobileTrigger = ref<HTMLButtonElement>()
const mobileClose = ref<HTMLButtonElement>()
const systemHealth = ref<'checking' | 'ok' | 'degraded'>('checking')
let healthTimer: number | undefined

const showWechatShopNav = import.meta.env.VITE_ENABLE_WECHAT_SHOP_NAV === '1'

const merchantNavigation = [
  { label: '经营', items: [{ label: '工作台', icon: 'home', path: '/' }] },
  { label: '订单与履约', items: [
    { label: '订单管理', icon: 'bag', path: '/orders' },
    { label: '配送履约', icon: 'truck', path: '/fulfillment' },
    { label: '配送设置', icon: 'location', path: '/delivery-settings' },
    { label: '订单开票', icon: 'receipt', path: '/order-invoices' },
  ] },
  { label: '商品', items: [
    { label: '商品管理', icon: 'package', path: '/products' },
    { label: '消费者评价', icon: 'star', path: '/consumer-reviews' },
    { label: '库存管理', icon: 'chart', path: '/inventory' },
  ] },
  { label: '直播与推广', items: [
    { label: '直播带货', icon: 'video', path: '/live' },
    { label: '商品推广', icon: 'tag', path: '/affiliate' },
    { label: '店铺优惠券', icon: 'ticket', path: '/coupons' },
  ] },
  ...(showWechatShopNav ? [{ label: '微信小店', items: [
    { label: '小店试运营', icon: 'store', path: '/wechat-shop-operations' },
    { label: '微信小店订单', icon: 'bag', path: '/wechat-shop-orders' },
    { label: '小店结算对账', icon: 'wallet', path: '/wechat-shop-settlement' },
    { label: '小店账期汇总', icon: 'fileText', path: '/wechat-shop-fund-periods' },
  ] }] : []),
  { label: '店铺设置', items: [
    { label: '店铺装修', icon: 'store', path: '/store' },
    { label: '资质认证', icon: 'shield', path: '/qualification' },
  ] },
]
const platformNavigation = [
  { label: '经营与私域', items: [
    { label: '运营总览', icon: 'chart', path: '/platform-analytics' },
    { label: '私域会员与邀请', icon: 'award', path: '/platform-membership' },
    { label: '首页运营与自检', icon: 'megaphone', path: '/platform-storefront' },
    { label: '直播场次报表', icon: 'video', path: '/platform-live' },
    ...(showWechatShopNav ? [{ label: '小店试运营', icon: 'store', path: '/platform-wechat-shop-operations' }] : []),
  ] },
  { label: '审核与履约', items: [
    { label: '平台审核', icon: 'shield', path: '/platform-review' },
    { label: '产地批次审核', icon: 'package', path: '/platform-product-batches' },
    { label: '站内公告', icon: 'megaphone', path: '/platform-announcements' },
    { label: '平台优惠券', icon: 'ticket', path: '/platform-coupons' },
    { label: '消费者反馈工单', icon: 'headset', path: '/platform-feedback' },
    { label: '消费者评价审核', icon: 'star', path: '/platform-consumer-reviews' },
    { label: '退款售后', icon: 'refresh', path: '/platform-refunds' },
    ...(showWechatShopNav ? [{ label: '微信小店订单', icon: 'bag', path: '/platform-wechat-shop-orders' }] : []),
    { label: '支付异常核查', icon: 'warning', path: '/platform-payments' },
    { label: '微信发货同步', icon: 'truck', path: '/platform-wechat-shipping' },
  ] },
  { label: '分销与结算', items: [
    { label: '交易账单对账', icon: 'fileText', path: '/platform-trade-bills' },
    { label: '资金账单对账', icon: 'receipt', path: '/platform-fund-bills' },
    ...(showWechatShopNav ? [
      { label: '小店结算对账', icon: 'wallet', path: '/platform-wechat-shop-settlement' },
      { label: '小店账期汇总', icon: 'chart', path: '/platform-wechat-shop-fund-periods' },
    ] : []),
    { label: '分销管理', icon: 'users', path: '/platform-affiliate' },
    { label: '佣金提现审核', icon: 'award', path: '/platform-withdrawals' },
  ] },
]
const isPlatform = computed(() => String(route.name).startsWith('platform-'))
const standalone = computed(() => route.name === 'login' || (isPlatform.value && !platformSession.token))
const navigation = computed(() => isPlatform.value ? platformNavigation : merchantNavigation)
const title = computed(() => route.name === 'platform-analytics' ? '运营总览' : route.meta.title ?? '工作台')
const workspaceName = computed(() => isPlatform.value ? '平台运营中心' : '商家中心')
const workspaceHome = computed(() => isPlatform.value ? '/platform-analytics' : '/')
const profileName = computed(() => isPlatform.value ? '平台审核员' : merchantSession.profile?.business_name || '商家账户')

function isActive(path: string) {
  return route.path === path || (['/orders', '/live', '/platform-live', '/wechat-shop-operations',
    '/platform-wechat-shop-operations'].includes(path) && route.path.startsWith(path + '/'))
}

function logout() {
  if (isPlatform.value) {
    clearPlatformToken()
    void router.replace({ name: 'platform-review' })
  } else {
    clearAccessToken()
    void router.replace({ name: 'login' })
  }
}

function onSessionExpired() {
  if (!isPlatform.value) {
    pushToast('商家登录已过期，请重新登录', 'error')
    void router.replace({ name: 'login' })
  }
}

function onPlatformSessionExpired() {
  if (isPlatform.value) {
    pushToast('平台登录已过期，请重新登录', 'error')
    void router.replace({ name: 'platform-review' })
  }
}

function isOrderQuery(value: string) {
  return /^(?:xlj|ord)/i.test(value) || /^\d{8,}$/.test(value) || /^[0-9a-f]{8}-[0-9a-f]{4}-/i.test(value)
}

function search() {
  const q = keyword.value.trim()
  if (!q) {
    void router.push({ path: '/products' })
    return
  }
  const target = isOrderQuery(q) ? '/orders' : '/products'
  void router.push({ path: target, query: { q } })
}

async function checkSystemHealth(notify = false) {
  systemHealth.value = 'checking'
  try {
    const res = await fetch('/health/dependencies', { cache: 'no-store' })
    systemHealth.value = res.ok ? 'ok' : 'degraded'
    if (notify) pushToast(res.ok ? '服务与数据库依赖均正常' : `服务状态异常（HTTP ${res.status}）`, res.ok ? 'success' : 'error')
  } catch {
    systemHealth.value = 'degraded'
    if (notify) pushToast('无法连接后端健康检查接口', 'error')
  }
}

function onGlobalKeydown(event: KeyboardEvent) {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k' && !isPlatform.value && !standalone.value) {
    event.preventDefault()
    searchInput.value?.focus()
    searchInput.value?.select()
  }
}

async function toggleMenu(open: boolean) {
  showMobileMenu.value = open
  await nextTick()
  if (open) mobileClose.value?.focus()
  else mobileTrigger.value?.focus()
}

watch(() => route.path, () => { showMobileMenu.value = false })
onMounted(() => {
  window.addEventListener('merchant-auth-expired', onSessionExpired)
  window.addEventListener('platform-auth-expired', onPlatformSessionExpired)
  window.addEventListener('keydown', onGlobalKeydown)
  if (!isPlatform.value && merchantSession.token && !merchantSession.profile) {
    void merchantApi.me().then(profile => { merchantSession.profile = profile }).catch(() => {})
  }
  if (isPlatform.value && platformSession.token) {
    void checkSystemHealth()
  }
  healthTimer = window.setInterval(() => {
    if (isPlatform.value && platformSession.token) void checkSystemHealth()
  }, 60000)
})
onUnmounted(() => {
  window.removeEventListener('merchant-auth-expired', onSessionExpired)
  window.removeEventListener('platform-auth-expired', onPlatformSessionExpired)
  window.removeEventListener('keydown', onGlobalKeydown)
  if (healthTimer) clearInterval(healthTimer)
})
</script>

<template>
  <div :class="standalone ? undefined : ['app-shell', isPlatform ? 'platform-shell' : 'merchant-shell']">
    <a v-if="!standalone" class="skip-content" href="#workspace-content">跳到页面内容</a>
    <button v-if="!standalone && showMobileMenu" class="mobile-backdrop" tabindex="-1" aria-label="关闭导航" type="button" @click="toggleMenu(false)" />
    <aside v-if="!standalone" id="workspace-navigation" class="sidebar" :class="{ 'sidebar--open': showMobileMenu }" @keydown.esc="showMobileMenu && toggleMenu(false)">
      <div class="workspace-brand">
        <RouterLink class="brand" :to="workspaceHome" @click="showMobileMenu = false">
          <span class="brand-icon"><AppIcon name="basket" :size="20" /></span>
          <span><strong>自戎贡耕</strong><small>{{ workspaceName }}</small></span>
        </RouterLink>
        <button ref="mobileClose" class="sidebar-close" type="button" aria-label="关闭导航" @click="toggleMenu(false)">×</button>
      </div>
      <nav class="sidebar-menu" aria-label="工作区导航">
        <div v-for="group in navigation" :key="group.label" class="sidebar-group">
          <div class="sidebar-section-label">{{ group.label }}</div>
          <RouterLink v-for="item in group.items" :key="item.path" :to="item.path" class="sidebar-link"
            :class="{ 'sidebar-link--active': isActive(item.path) }" :aria-current="isActive(item.path) ? 'page' : undefined"
            @click="showMobileMenu = false">
            <AppIcon :name="item.icon" :size="18" /><span>{{ item.label }}</span>
            <AppIcon v-if="isActive(item.path)" class="link-indicator" name="chevron" :size="13" />
          </RouterLink>
        </div>
      </nav>
    </aside>

    <div :class="{ 'app-body': !standalone }">
      <header v-if="!standalone" class="topbar">
        <div class="topbar-left">
          <button ref="mobileTrigger" class="mobile-menu-button icon-button" type="button" aria-label="打开导航" aria-controls="workspace-navigation"
            :aria-expanded="showMobileMenu" @click="toggleMenu(!showMobileMenu)"><AppIcon name="menu" /></button>
          <RouterLink v-if="!isPlatform" class="breadcrumb-base" :to="workspaceHome">{{ workspaceName }}</RouterLink>
          <span v-else class="breadcrumb-base">{{ workspaceName }}</span>
          <span class="breadcrumb-separator">/</span><strong>{{ title }}</strong>
        </div>
        <div class="topbar-right">
          <form v-if="!isPlatform" class="global-search" @submit.prevent="search">
            <AppIcon name="search" :size="16" /><input ref="searchInput" v-model="keyword" type="search" placeholder="搜商品名或订单号…" aria-label="搜索商品或订单" /><kbd>⌘K</kbd>
          </form>
          <button
            v-else
            type="button"
            class="system-status-pill"
            :class="systemHealth"
            aria-label="检查系统运行状态"
            @click="checkSystemHealth(true)"
          >
            <i />{{ systemHealth === 'ok' ? '系统运行正常' : systemHealth === 'checking' ? '状态检测中…' : '依赖异常 · 点击重检' }}
          </button>
          <div class="profile-chip"><span class="profile-avatar">{{ profileName.slice(0, 1) }}</span><span class="profile-name">{{ profileName }}</span></div>
          <button type="button" class="logout-button" aria-label="退出当前账户" @click="logout"><AppIcon name="logout" :size="16" /><span>退出</span></button>
        </div>
      </header>
      <div :id="standalone ? undefined : 'workspace-content'" :tabindex="standalone ? undefined : -1" :class="{ 'page-container': !standalone }"><RouterView /></div>
    </div>
    <ToastHost />
  </div>
</template>
