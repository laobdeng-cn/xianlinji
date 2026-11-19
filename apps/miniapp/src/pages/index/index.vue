<template>
  <view class="page-root market-home">
    <view class="market-top">
      <view class="market-search">
        <text class="search-icon" aria-hidden="true" />
        <input v-model="keyword" placeholder="搜蔬菜、水果、地方特产" confirm-type="search" @confirm="search" />
        <text class="search-action" @tap="search">搜索</text>
      </view>
      <view class="nearby-link" @tap="goNearby">附近农场 <text>›</text></view>
    </view>
    <view class="harvest" @tap="goCategory()">
      <image class="harvest-photo" src="/static/market-harvest.jpg" mode="aspectFill" />
      <view class="harvest-content">
        <text class="harvest-title">本地鲜货</text>
        <text class="harvest-subtitle">逛逛身边农场的当季好物</text>
        <text class="harvest-link">去选购　›</text>
      </view>
    </view>

    <view v-if="categories.length" class="category-strip" aria-label="商品分类">
      <view v-for="category in categories.slice(0, 5)" :key="category.id" class="category-item" @tap="goCategory(category.id)">
        <text class="category-icon">{{ categoryEmoji(category.name) }}</text>
        <text class="category-name">{{ category.name }}</text>
      </view>
    </view>

    <view class="section-header"><text class="section-name">本地鲜选</text><text class="section-more" @tap="goCategory()">全部商品 ›</text></view>
    <view v-if="loading" class="product-grid"><view class="product-col skeleton" /><view class="product-col skeleton" /></view>
    <view v-else-if="error" class="empty-panel"><text class="empty-title">商品加载失败</text><text class="empty-note">{{ error }}</text><view class="retry" @tap="load">重新加载</view></view>
    <view v-else-if="products.length" class="product-grid">
      <ProductTile v-for="product in products" :key="product.id" :product="product" :wide="products.length === 1" :class="products.length === 1 ? 'product-full' : 'product-col'" />
    </view>
    <view v-else class="empty-panel"><text class="empty-title">暂无在售商品</text></view>

    <view v-if="stores.length">
      <view class="section-header"><text class="section-name">附近好店</text><text class="section-more" @tap="goNearby">更多农场 ›</text></view>
      <view v-for="store in stores" :key="store.id" class="farm surface" @tap="openStore(store.id)">
        <view class="farm-mark">{{ store.name.slice(0, 1) }}</view>
        <view class="farm-info">
          <text class="farm-name">{{ store.name }}</text>
          <text v-if="store.city || store.district" class="farm-region">{{ [store.city, store.district].filter(Boolean).join(' · ') }}</text>
        </view>
        <text class="verified">已认证</text><text class="farm-arrow">›</text>
      </view>
    </view>
    <BottomNav current="home" />
  </view>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { onLoad, onPullDownRefresh } from '@dcloudio/uni-app'
import BottomNav from '@/components/BottomNav.vue'
import ProductTile from '@/components/ProductTile.vue'
import { fetchCategories, fetchProducts, fetchStores, type Category, type Product, type Store } from '@/services/api'

const keyword = ref('')
const products = ref<Product[]>([])
const stores = ref<Store[]>([])
const categories = ref<Category[]>([])
const loading = ref(true)
const error = ref('')
async function load() {
  loading.value = true
  error.value = ''
  const [categoryResult, productResult, storeResult] = await Promise.allSettled([
    fetchCategories(), fetchProducts({ limit: 8 }), fetchStores({ limit: 3 }),
  ])
  if (categoryResult.status === 'fulfilled') categories.value = categoryResult.value
  if (storeResult.status === 'fulfilled') stores.value = storeResult.value.items
  if (productResult.status === 'fulfilled') products.value = productResult.value.items
  else error.value = productResult.reason instanceof Error ? productResult.reason.message : '请稍后重试'
  loading.value = false
}
function categoryEmoji(name: string) {
  if (name.includes('蔬')) return '🥬'
  if (name.includes('水果')) return '🍐'
  if (name.includes('特')) return '🌾'
  return '🌱'
}
function search() { uni.navigateTo({ url: '/pages/category/index?keyword=' + encodeURIComponent(keyword.value.trim()) }) }
function goCategory(id = '') {
  uni.navigateTo({ url: '/pages/category/index' + (id ? '?categoryId=' + encodeURIComponent(id) : '') })
}
function goNearby() { uni.reLaunch({ url: '/pages/nearby/index' }) }
function openStore(id: string) { uni.navigateTo({ url: '/pages/store/detail?id=' + encodeURIComponent(id) }) }
onLoad(load)
onPullDownRefresh(async () => { await load(); uni.stopPullDownRefresh() })
</script>

<style scoped>
.market-home { padding-top: 18rpx; }
.market-top { display:flex; align-items:center; gap:16rpx; margin-bottom:20rpx; }
.market-search { min-width:0; flex:1; display:flex; align-items:center; gap:14rpx; height:74rpx; background:#fff; border:1rpx solid #c9d9cb; border-radius:37rpx; padding:0 18rpx; }
.market-search input { min-width:0; flex:1; font-size:23rpx; color:#21382c; }
.search-icon { position:relative; display:block; width:22rpx; height:22rpx; border:3rpx solid #6b8775; border-radius:50%; flex:none; margin-right:3rpx; }
.search-icon::after { content:''; position:absolute; width:10rpx; height:3rpx; background:#6b8775; right:-7rpx; bottom:-3rpx; transform:rotate(45deg); border-radius:2rpx; }
.search-action { color:#12583e; font-size:23rpx; font-weight:750; }
.nearby-link { flex:none; color:#235d43; font-size:23rpx; font-weight:750; padding:14rpx 0 14rpx 6rpx; }
.nearby-link text { color:#617768; }
.harvest { height:288rpx; position:relative; overflow:hidden; border-radius:24rpx; background:#123425; }
.harvest-photo { position:absolute; inset:0; width:100%; height:100%; }
.harvest-content { position:relative; height:100%; z-index:1; display:flex; flex-direction:column; align-items:flex-start; justify-content:center; padding:0 31rpx; }
.harvest-title { color:#fff; font-size:53rpx; font-weight:850; line-height:1.12; }
.harvest-subtitle { color:#e1f0df; font-size:22rpx; margin-top:14rpx; }
.harvest-link { background:#dbeecf; border-radius:30rpx; padding:10rpx 18rpx; color:#173d2b; font-size:21rpx; font-weight:750; margin-top:23rpx; }
.category-strip { display:flex; align-items:flex-start; justify-content:space-around; gap:7rpx; background:#fff; border:1rpx solid #e4ebe2; border-radius:19rpx; padding:18rpx 10rpx 17rpx; margin-top:16rpx; }
.category-item { flex:1; min-width:0; display:flex; flex-direction:column; align-items:center; gap:8rpx; text-align:center; }
.category-name { color:#273c30; font-size:22rpx; font-weight:650; max-width:100%; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.category-icon { width:62rpx; height:62rpx; line-height:62rpx; text-align:center; border-radius:20rpx; font-size:34rpx; background:#edf5e7; }
.product-grid { display:flex; flex-wrap:wrap; gap:16rpx; min-width:0; }
.product-col { width:calc(50% - 8rpx); }
.product-full { width:100%; }
.product-grid .skeleton { margin:0; height:280rpx; }
.farm { display:flex; align-items:center; gap:15rpx; padding:15rpx; margin-bottom:12rpx; }
.farm-mark { width:61rpx; height:61rpx; line-height:61rpx; text-align:center; border-radius:14rpx; background:#e1f1e5; color:#1c6748; font-size:28rpx; font-weight:800; flex:none; }
.farm-info { flex:1; min-width:0; }
.farm-name,.farm-region { display:block; overflow:hidden; white-space:nowrap; text-overflow:ellipsis; }
.farm-name { color:#22372a; font-size:26rpx; font-weight:750; }
.farm-region { color:#5c7163; font-size:21rpx; margin-top:4rpx; }
.verified { color:#28704f; background:#edf6ef; padding:5rpx 10rpx; border-radius:7rpx; font-size:19rpx; flex:none; }
.farm-arrow { color:#6c8375; font-size:32rpx; }
.retry { color:#13734c; font-size:24rpx; font-weight:700; padding-top:20rpx; }
</style>
