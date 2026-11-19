<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import AppIcon from './components/AppIcon.vue'
import { clearAccessToken, merchantApi, merchantSession } from './api/merchant'

const route = useRoute()
const router = useRouter()
const keyword = ref('')
const showMobileMenu = ref(false)
const navigation = [
  { label: '经营', items: [{ label: '工作台', icon: 'grid', path: '/' }] },
  { label: '交易', items: [
    { label: '订单管理', icon: 'bag', path: '/orders' },
    { label: '配送履约', icon: 'truck', path: '/fulfillment' },
  ] },
  { label: '商品', items: [
    { label: '商品管理', icon: 'package', path: '/products' },
    { label: '库存管理', icon: 'chart', path: '/inventory' },
  ] },
  { label: '店铺', items: [
    { label: '店铺信息', icon: 'store', path: '/store' },
    { label: '资质认证', icon: 'check', path: '/qualification' },
  ] },
]
const title = computed(() => route.meta.title ?? '工作台')
const standalone = computed(() => route.name === 'login' || String(route.name).startsWith('platform-'))

function isActive(path: string) {
  return route.path === path || (path === '/orders' && route.path.startsWith('/orders/'))
}
function logout() { clearAccessToken(); void router.replace({ name: 'login' }) }
function onSessionExpired() { void router.replace({ name: 'login' }) }
function search() {
  const q = keyword.value.trim()
  void router.push({ path: '/products', query: q ? { q } : {} })
  showMobileMenu.value = false
}
onMounted(() => {
  window.addEventListener('merchant-auth-expired', onSessionExpired)
  if (merchantSession.token && !merchantSession.profile) {
    void merchantApi.me().then(profile => { merchantSession.profile = profile }).catch(() => {})
  }
})
onUnmounted(() => window.removeEventListener('merchant-auth-expired', onSessionExpired))
</script>

<template>
  <RouterView v-if="standalone" />
  <div v-else class="app-shell">
    <button v-if="showMobileMenu" class="mobile-backdrop" aria-label="关闭导航" type="button" @click="showMobileMenu = false" />
    <aside id="merchant-navigation" class="sidebar" :class="{ 'sidebar--open': showMobileMenu }" @keydown.esc="showMobileMenu = false">
      <RouterLink class="brand" to="/" @click="showMobileMenu = false">
        <span class="brand-icon"><AppIcon name="leaf" :size="23" /></span>
        <span><strong>鲜邻集</strong><small>商家中心</small></span>
      </RouterLink>
      <nav class="sidebar-menu" aria-label="主导航">
        <div v-for="group in navigation" :key="group.label" class="sidebar-group">
          <div class="sidebar-section-label">{{ group.label }}</div>
          <RouterLink v-for="item in group.items" :key="item.path" :to="item.path" class="sidebar-link"
            :class="{ 'sidebar-link--active': isActive(item.path) }" @click="showMobileMenu = false">
            <AppIcon :name="item.icon" :size="18" /><span>{{ item.label }}</span>
          </RouterLink>
        </div>
      </nav>
    </aside>

    <div class="app-body">
      <header class="topbar">
        <div class="topbar-left">
          <button class="mobile-menu-button icon-button" type="button" aria-label="菜单" aria-controls="merchant-navigation"
            :aria-expanded="showMobileMenu" @click="showMobileMenu = !showMobileMenu"><AppIcon name="menu" /></button>
          <span class="breadcrumb-base">商家中心</span><span class="breadcrumb-separator">/</span><strong>{{ title }}</strong>
        </div>
        <div class="topbar-right">
          <form class="global-search" @submit.prevent="search"><AppIcon name="search" :size="17" /><input v-model="keyword" type="search" placeholder="搜索商品…" aria-label="搜索商品" /><kbd>↵</kbd></form>
          <div class="profile-chip"><span class="profile-avatar">{{ merchantSession.profile?.business_name.slice(0, 1) || '商' }}</span><span class="profile-name">{{ merchantSession.profile?.business_name || '商家中心' }}<small>{{ merchantSession.profile?.email || '已登录' }}</small></span></div>
          <button type="button" class="logout-button" @click="logout">退出</button>
        </div>
      </header>
      <main class="page-container"><RouterView /></main>
    </div>
  </div>
</template>
