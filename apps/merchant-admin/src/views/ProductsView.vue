<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { catalogApi, money, type Category, type Product } from '../api/catalog'
import AppIcon from '../components/AppIcon.vue'
import ProductVisual from '../components/ProductVisual.vue'

const route = useRoute()
const loading = ref(true)
const error = ref('')
const products = ref<Product[]>([])
const categories = ref<Category[]>([])
const searchTerm = ref(typeof route.query.q === 'string' ? route.query.q : '')
const selectedCategory = ref('')
const stockFilter = ref('all')
const page = ref(1)
const pageSize = 8

const categoryNameById = computed(() => new Map(categories.value.map((category) => [category.id, category.name])))
const filteredProducts = computed(() => products.value.filter((product) => {
  if (searchTerm.value.trim() && !product.name.toLowerCase().includes(searchTerm.value.trim().toLowerCase())) return false
  if (selectedCategory.value && product.category_id !== selectedCategory.value) return false
  if (stockFilter.value === 'low' && product.stock_quantity > 10) return false
  if (stockFilter.value === 'normal' && product.stock_quantity <= 10) return false
  return true
}))
const totalPages = computed(() => Math.max(1, Math.ceil(filteredProducts.value.length / pageSize)))
const visibleProducts = computed(() => filteredProducts.value.slice((page.value - 1) * pageSize, page.value * pageSize))

watch([searchTerm, selectedCategory, stockFilter], () => { page.value = 1 })
watch(() => route.query.q, (query) => { searchTerm.value = typeof query === 'string' ? query : '' })

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [productData, categoryData] = await Promise.all([catalogApi.products(), catalogApi.categories()])
    products.value = productData.items
    categories.value = categoryData
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '商品数据加载失败。'
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page-flow">
    <div class="page-heading"><div><span class="eyebrow">PRODUCTS · 商品中心</span><h1>商品管理</h1><p>集中查看商品信息、分类与库存，轻松掌握在售商品概况。</p></div><span class="data-badge"><span class="data-indicator" />公开 API · 只读演示</span></div>
    <div class="page-explainer"><AppIcon name="info" :size="19" /><span>当前展示的是公开接口返回的<strong>在售商品</strong>。新增、下架、修改价格与库存等功能将在商家认证及管理接口完成后开放。</span></div>
    <section class="panel listing-panel">
      <div class="listing-header"><div><span class="section-kicker">PRODUCT CATALOG</span><h3>在售商品 <span class="count-label">{{ products.length }}</span></h3></div><button class="outline-button" type="button" :disabled="loading" @click="load"><AppIcon name="refresh" :size="17" />刷新数据</button></div>
      <div class="filter-bar"><label class="filter-search"><AppIcon name="search" :size="18" /><input v-model="searchTerm" type="search" placeholder="搜索商品名称" /></label><label class="select-wrap"><span class="sr-only">分类筛选</span><select v-model="selectedCategory"><option value="">全部商品分类</option><option v-for="category in categories" :key="category.id" :value="category.id">{{ category.name }}</option></select></label><label class="select-wrap"><span class="sr-only">库存筛选</span><select v-model="stockFilter"><option value="all">全部库存状态</option><option value="normal">库存充足（＞10）</option><option value="low">低库存（≤10）</option></select></label></div>
      <div v-if="error" class="alert-error inside-alert"><AppIcon name="info" /><span>{{ error }}</span><button @click="load">重试</button></div>
      <div class="table-scroller"><table class="data-table"><thead><tr><th>商品信息</th><th>所属分类</th><th>销售价格</th><th>库存</th><th>产地</th><th>状态</th></tr></thead><tbody>
        <tr v-for="product in visibleProducts" :key="product.id"><td><div class="table-product"><ProductVisual :name="product.name" :image-url="product.image_url" /><div><strong>{{ product.name }}</strong><small>规格：{{ product.unit }}</small></div></div></td><td><span class="category-chip">{{ categoryNameById.get(product.category_id) ?? '未分类' }}</span></td><td><strong class="table-price">{{ money(product.price) }}</strong><small v-if="product.list_price" class="list-price">{{ money(product.list_price) }}</small></td><td><span :class="product.stock_quantity <= 10 ? 'stock-low' : 'stock-normal'">{{ product.stock_quantity }} 件</span></td><td>{{ product.origin_place || '—' }}</td><td><span class="status-pill"><span />在售</span></td></tr>
        <tr v-if="!loading && visibleProducts.length === 0"><td colspan="6" class="table-empty">{{ error ? '无法显示商品，请重试' : '没有符合条件的商品，试着调整筛选条件。' }}</td></tr>
        <tr v-if="loading"><td colspan="6" class="table-empty">正在读取商品数据...</td></tr>
      </tbody></table></div>
      <div class="table-footer"><span>共 {{ filteredProducts.length }} 件商品 · 第 {{ page }} / {{ totalPages }} 页</span><div class="page-actions"><button type="button" :disabled="page <= 1 || loading" @click="page--">上一页</button><button type="button" :disabled="page >= totalPages || loading" @click="page++">下一页</button></div></div>
    </section>
    <p class="page-footnote">说明：分页与筛选在当前已加载商品内执行，正式商家商品库接入后将切换为服务端分页与权限过滤。</p>
  </div>
</template>
