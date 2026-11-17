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
  { label: '工作台', icon: 'grid', path: '/' },
  { label: '订单管理', icon: 'bag', path: '/orders' },
  { label: '商品管理', icon: 'package', path: '/products' },
  { label: '库存管理', icon: 'chart', path: '/inventory' },
  { label: '配送履约', icon: 'truck', path: '/fulfillment' },
  { label: '营销中心', icon: 'tag' },
  { label: '数据分析', icon: 'chart' },
  { label: '店铺信息', icon: 'store', path: '/store' },
  { label: '资质认证', icon: 'check', path: '/qualification' },
  { label: '客户管理', icon: 'users' },
  { label: '财务结算', icon: 'wallet' },
]
const title = computed(() => route.meta.title ?? '工作台')
const isLogin = computed(() => route.name === 'login' || route.name === 'platform-review' || route.name === 'platform-payments' || route.name === 'platform-refunds' || route.name === 'platform-analytics')
function logout() { clearAccessToken(); void router.replace({ name: 'login' }) }
function onSessionExpired() { void router.replace({ name: 'login' }) }
onMounted(() => {
  window.addEventListener('merchant-auth-expired', onSessionExpired)
  if (merchantSession.token) {
    void merchantApi.me().then((profile) => { merchantSession.profile = profile }).catch(() => {})
  }
})
onUnmounted(() => window.removeEventListener('merchant-auth-expired', onSessionExpired))
function search() {
  void router.push({ path: '/products', query: keyword.value.trim() ? { q: keyword.value.trim() } : {} })
  showMobileMenu.value = false
}
</script>
<template>
  <RouterView v-if="isLogin" />
  <div v-else class="app-shell">
    <div v-if="showMobileMenu" class="mobile-backdrop" @click="showMobileMenu = false" />
    <aside class="sidebar" :class="{ 'sidebar--open': showMobileMenu }">
      <RouterLink class="brand" to="/" @click="showMobileMenu = false">
        <span class="brand-icon"><AppIcon name="leaf" :size="27" /></span>
        <span><strong>鲜邻集</strong><small>商家管理中心</small></span>
      </RouterLink>
      <div class="sidebar-section-label">工作空间</div>
      <nav class="sidebar-menu" aria-label="主导航">
        <template v-for="item in navigation" :key="item.label">
          <RouterLink v-if="item.path" :to="item.path" class="sidebar-link" :class="{ 'sidebar-link--active': route.path === item.path }" @click="showMobileMenu = false">
            <AppIcon :name="item.icon" :size="19" /><span>{{ item.label }}</span><AppIcon v-if="route.path === item.path" name="chevron" :size="15" />
          </RouterLink>
          <div v-else class="sidebar-link sidebar-link--disabled" :title="`${item.label}将在后续版本开放`">
            <AppIcon :name="item.icon" :size="19" /><span>{{ item.label }}</span><small>即将上线</small>
          </div>
        </template>
      </nav>
      <div class="sidebar-bottom">
        <div class="sidebar-help"><div class="help-mark"><AppIcon name="sparkle" :size="20" /></div><strong>让好农品走得更远</strong><p>鲜邻集 · 本地农产品多商家平台</p></div>
        <div class="sidebar-version">演示管理台 <span>v0.1.0</span></div>
      </div>
    </aside>
    <div class="app-body">
      <header class="topbar">
        <div class="topbar-left"><button class="mobile-menu-button icon-button" type="button" aria-label="打开菜单" @click="showMobileMenu = true"><AppIcon name="menu" /></button><span class="breadcrumb-base">商家中心</span><span class="breadcrumb-separator">/</span><strong>{{ title }}</strong></div>
        <div class="topbar-right">
          <form class="global-search" @submit.prevent="search"><AppIcon name="search" :size="17" /><input v-model="keyword" type="search" placeholder="搜索商品名称..." aria-label="搜索商品" /><kbd>↵</kbd></form>
          <span class="demo-chip"><span class="demo-dot" />演示环境</span>
          <div class="profile-chip"><span class="profile-avatar">{{ merchantSession.profile?.business_name.slice(0, 1) || '商' }}</span><span class="profile-name">{{ merchantSession.profile?.business_name || '商家中心' }}<small>{{ merchantSession.profile?.email || '已登录' }}</small></span></div>
          <button type="button" class="logout-button" @click="logout">退出</button>
        </div>
      </header>
      <main class="page-container"><RouterView /></main>
    </div>
  </div>
</template>
