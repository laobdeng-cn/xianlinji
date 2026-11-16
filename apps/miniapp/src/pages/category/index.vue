<template>
  <view class="page-root">
    <view class="heading"><text class="page-title">鲜货分类</text><text class="muted">应季而食，发现本地好物</text></view>
    <view class="search surface">
      <text class="search-icon">⌕</text>
      <input v-model="keyword" class="search-input" placeholder="搜索农产品" confirm-type="search" @confirm="reload" />
      <text class="search-action" @tap="reload">搜索</text>
    </view>
    <view class="filters">
      <scroll-view scroll-x class="chips">
        <view class="chip-track">
          <view class="chip" :class="{active: !categoryId}" @tap="choose('')">全部好物</view>
          <view v-for="category in categories" :key="category.id" class="chip" :class="{active: categoryId === category.id}" @tap="choose(category.id)">{{category.name}}</view>
        </view>
      </scroll-view>
    </view>
    <view class="section-header"><text class="section-name">{{ selectedName }}</text><text class="section-more">共 {{ total }} 件</text></view>
    <view v-if="loading"><view class="skeleton"/><view class="skeleton"/></view>
    <view v-else-if="error" class="empty-panel"><text class="empty-title">加载失败</text><text class="empty-note">{{error}}</text><view class="retry" @tap="reload">重试</view></view>
    <view v-else-if="items.length" class="product-grid">
      <ProductTile v-for="product in items" :key="product.id" :product="product" class="product-col"/>
    </view>
    <view v-else class="empty-panel"><text class="empty-icon">🥬</text><text class="empty-title">暂无符合条件的商品</text><text class="empty-note">试试其他分类或关键词</text></view>
    <view v-if="!loading && items.length < total" class="load-more" @tap="nextPage">加载更多</view>
    <BottomNav current="category"/>
  </view>
</template>
<script setup lang="ts">
import { ref, computed } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import ProductTile from '@/components/ProductTile.vue'
import BottomNav from '@/components/BottomNav.vue'
import { fetchCategories, fetchProducts, type Category, type Product } from '@/services/api'

const categories = ref<Category[]>([])
const items = ref<Product[]>([])
const categoryId = ref('')
const keyword = ref('')
const loading = ref(true)
const error = ref('')
const total = ref(0)
const selectedName = computed(() => categories.value.find(x => x.id === categoryId.value)?.name || '精选好物')
let requestId = 0
async function reload() {
  const id = ++requestId
  loading.value = true; error.value = ''
  try {
    const result = await fetchProducts({ category_id: categoryId.value || undefined, q: keyword.value.trim() || undefined, limit: 20 })
    if (id !== requestId) return
    items.value = result.items; total.value = result.total
  } catch (e) { if (id === requestId) error.value = e instanceof Error ? e.message : '网络异常' }
  finally { if (id === requestId) loading.value = false }
}
async function nextPage() {
  if (loading.value || items.value.length >= total.value) return
  loading.value = true
  try {
    const result = await fetchProducts({ category_id: categoryId.value || undefined, q: keyword.value.trim() || undefined, limit: 20, offset: items.value.length })
    items.value.push(...result.items); total.value = result.total
  } catch { uni.showToast({title:'加载失败，请重试',icon:'none'}) }
  finally { loading.value = false }
}
function choose(id: string) { categoryId.value = id; reload() }
onLoad(async (params) => {
  categoryId.value = typeof params?.categoryId === 'string' ? params.categoryId : ''
  keyword.value = typeof params?.keyword === 'string' ? decodeURIComponent(params.keyword) : ''
  try { categories.value = await fetchCategories() } catch { /* products still load */ }
  await reload()
})
</script>
<style scoped>
.heading{display:flex;flex-direction:column;gap:6rpx;margin:13rpx 0 23rpx}
.search{display:flex;align-items:center;height:82rpx;padding:0 20rpx}
.search-icon{font-size:42rpx;color:#7e9984;margin-right:13rpx}
.search-input{flex:1;font-size:25rpx;color:#263b2c}
.search-action{font-size:24rpx;color:#0a7a37;font-weight:700}
.filters{margin:25rpx 0}
.chips{white-space:nowrap}
.chip-track{display:flex;gap:15rpx;padding-bottom:8rpx}
.chip{flex:none;background:#fff;color:#617762;border:1rpx solid #e6ece3;border-radius:38rpx;padding:17rpx 25rpx;font-size:24rpx}
.chip.active{background:#0e783d;color:#fff;border-color:#0e783d;font-weight:700}
.product-grid{display:flex;flex-wrap:wrap;justify-content:space-between;gap:20rpx}
.product-col{width:calc(50% - 10rpx)}
.retry,.load-more{color:#14753c;text-align:center;padding:26rpx;font-size:24rpx}
.load-more{background:#fff;border-radius:20rpx;margin-top:25rpx}
</style>
