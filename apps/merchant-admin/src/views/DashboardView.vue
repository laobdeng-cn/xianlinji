<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { catalogApi, money, type Category } from '../api/catalog'
import { merchantApi, merchantSession, type MerchantProduct, type MerchantStore } from '../api/merchant'
import AppIcon from '../components/AppIcon.vue'
import ProductVisual from '../components/ProductVisual.vue'

const loading = ref(true)
const error = ref('')
const categories = ref<Category[]>([])
const products = ref<MerchantProduct[]>([])
const stores = ref<MerchantStore[]>([])
const onSaleProducts = computed(() => products.value.filter((product) => product.status === 'on_sale'))
const activeStore = computed(() => stores.value[0] ?? null)
const lowStockCount = computed(() => products.value.filter((product) => product.stock_quantity <= 10).length)
const currentDate = new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'long' }).format(new Date())

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [categoryData, productData, profile] = await Promise.all([
      catalogApi.categories(), merchantApi.products(), merchantApi.me(),
    ])
    categories.value = categoryData
    products.value = productData.items
    stores.value = profile.stores
    merchantSession.profile = profile
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '无法加载经营概况。'
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="dashboard page-flow">
    <div class="page-heading">
      <div><span class="eyebrow">OVERVIEW · 经营概况</span><h1>早上好，{{ merchantSession.profile?.business_name || '商家朋友' }} <span class="wave">🌿</span></h1><p>每一份新鲜，都值得被认真对待。{{ currentDate }}，一起看看店铺近况。</p></div>
      <span class="data-badge"><span class="data-indicator" />已连接商家 API</span>
    </div>

    <div v-if="merchantSession.profile && merchantSession.profile.qualification_status !== 'approved'" class="qualification-callout"><strong>店铺资质尚未审核通过</strong><p>当前商家可维护商品与库存，但店铺及商品暂不会在公开商城展示。<RouterLink to="/qualification" class="text-link">前往认证中心 →</RouterLink></p></div>

    <section class="welcome-banner">
      <div class="welcome-banner-content">
        <span class="banner-kicker"><AppIcon name="sparkle" :size="16" /> FRESH FROM THE FARM</span>
        <h2>从田间到餐桌，<br /><em>让每份新鲜都有好归宿。</em></h2>
        <p>鲜邻集商家中心 · 把用心种植的好产品，送到更多邻居手中。</p>
        <RouterLink to="/products" class="banner-button">查看在售商品 <AppIcon name="arrow" :size="17" /></RouterLink>
      </div>
      <div class="banner-art" aria-hidden="true"><div class="banner-sun" /><div class="banner-hill hill-back" /><div class="banner-hill hill-front" /><span class="banner-veggie banner-veggie-one">🥬</span><span class="banner-veggie banner-veggie-two">🥕</span><span class="banner-veggie banner-veggie-three">🍊</span><span class="banner-leaf banner-leaf-one">✦</span><span class="banner-leaf banner-leaf-two">✦</span></div>
    </section>

    <div v-if="error" class="alert-error"><AppIcon name="info" /><span>{{ error }} 请确认 FastAPI 已在 127.0.0.1:8000 启动。</span><button type="button" @click="load">重试</button></div>

    <section class="metric-grid" aria-label="经营数据">
      <article class="metric-card"><span class="metric-icon metric-icon--green"><AppIcon name="package" :size="21" /></span><span class="metric-name">公开在售商品</span><strong>{{ loading ? '—' : merchantSession.profile?.qualification_status === 'approved' ? onSaleProducts.length : 0 }}<small>件</small></strong><p><span class="metric-live">●</span> 已通过资质认证的在售商品</p></article>
      <article class="metric-card"><span class="metric-icon metric-icon--orange"><AppIcon name="store" :size="21" /></span><span class="metric-name">公开展示店铺</span><strong>{{ loading ? '—' : merchantSession.profile?.qualification_status === 'approved' ? stores.filter((store) => store.status === 'active').length : 0 }}<small>家</small></strong><p><span class="metric-live">●</span> 已通过认证的正常营业店铺</p></article>
      <article class="metric-card"><span class="metric-icon metric-icon--blue"><AppIcon name="grid" :size="21" /></span><span class="metric-name">商品分类</span><strong>{{ loading ? '—' : categories.length }}<small>类</small></strong><p><span class="metric-live">●</span> 当前可浏览分类</p></article>
      <article class="metric-card"><span class="metric-icon metric-icon--purple"><AppIcon name="chart" :size="21" /></span><span class="metric-name">低库存商品</span><strong>{{ loading ? '—' : lowStockCount }}<small>件</small></strong><p><span class="metric-muted-dot">●</span> 库存 ≤ 10 件的在售商品</p></article>
    </section>

    <div class="dashboard-columns">
      <div class="dashboard-primary">
        <section class="panel product-panel">
          <div class="panel-header"><div><span class="section-kicker">CATALOG</span><h3>商品速览 <small>当前商家商品</small></h3></div><RouterLink class="text-link" to="/products">查看全部 <AppIcon name="arrow" :size="17" /></RouterLink></div>
          <div v-if="loading" class="state-placeholder">正在加载商品...</div>
          <div v-else-if="products.length === 0" class="state-placeholder">暂无可展示商品，或后端数据尚未初始化。</div>
          <div v-else class="product-preview-list">
            <div v-for="product in products.slice(0, 5)" :key="product.id" class="preview-product">
              <ProductVisual :name="product.name" :image-url="product.image_url" />
              <div class="preview-product-main"><strong>{{ product.name }}</strong><span>{{ product.origin_place || '产地待完善' }} · {{ product.unit }}</span></div>
              <div class="preview-product-price">{{ money(product.price) }}<small>库存 {{ product.stock_quantity }}</small></div>
              <span class="status-pill" :class="{ 'status-pill--muted': product.status !== 'on_sale' }"><span />{{ product.status === 'on_sale' ? '在售' : product.status === 'draft' ? '草稿' : '已下架' }}</span>
            </div>
          </div>
        </section>
        <section class="panel insight-panel">
          <div class="panel-header"><div><span class="section-kicker">BUSINESS INSIGHTS</span><h3>经营趋势</h3></div><span class="coming-soon-chip">数据接入中</span></div>
          <div class="insight-empty"><div class="insight-empty-icon"><AppIcon name="chart" :size="27" /></div><strong>销售趋势即将开放</strong><p>订单、成交金额与趋势图将在订单服务接入后展示。当前不生成模拟营收数据。</p></div>
        </section>
      </div>
      <div class="dashboard-aside">
        <section class="panel farm-panel">
          <div class="panel-header"><div><span class="section-kicker">YOUR FARM</span><h3>我的店铺</h3></div><RouterLink to="/store" class="icon-link" aria-label="查看店铺信息"><AppIcon name="arrow" :size="18" /></RouterLink></div>
          <div class="farm-cover"><div class="farm-cover-sun" /><span>🌱</span><div class="farm-cover-hill" /></div>
          <div v-if="activeStore" class="farm-summary"><div class="farm-title-row"><div class="farm-identity"><span class="farm-logo">青</span><div><strong>{{ activeStore.name }}</strong><small>{{ activeStore.city || '本地农场' }} · 优选农产品</small></div></div><span class="status-pill" :class="{ 'status-pill--muted': activeStore.status !== 'active' }"><span />{{ activeStore.status === 'active' ? '营业中' : '未营业' }}</span></div><p>{{ activeStore.description || '用心挑选每一份新鲜。' }}</p><div class="farm-location"><AppIcon name="location" :size="16" />{{ [activeStore.city, activeStore.district].filter(Boolean).join(' · ') || '地址待完善' }}</div></div>
          <div v-else class="state-placeholder">{{ loading ? '正在加载店铺...' : '暂无可展示店铺' }}</div>
          <RouterLink to="/store" class="farm-detail-button">查看店铺资料 <AppIcon name="chevron" :size="16" /></RouterLink>
        </section>
        <section class="panel todo-panel"><div class="panel-header"><div><span class="section-kicker">GET STARTED</span><h3>店铺运营小贴士</h3></div></div><ul class="todo-list"><li><span class="todo-check"><AppIcon name="check" :size="14" /></span><div><strong>完成商家基础数据</strong><small>商品、分类和店铺已可通过 API 查看</small></div></li><li><span class="todo-next">02</span><div><strong>接入商家身份认证</strong><small>后续开放商品编辑与库存管理</small></div></li><li><span class="todo-next">03</span><div><strong>开通订单与配送</strong><small>启用订单、履约与经营统计</small></div></li></ul></section>
      </div>
    </div>
    <p class="page-footnote">商家商品与店铺数据来自受保护的管理 API；订单与销售流水将在后续阶段接入。</p>
  </div>
</template>
