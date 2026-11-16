<template>
  <view class="page-root">
    <view class="brand-row"><view><text class="leaf">❧</text><text class="brand">鲜邻集</text><text class="tagline">本地鲜产 · 多商户集市</text></view><text class="locale">📍 本地好物</text></view>
    <view class="search surface"><text class="search-icon">⌕</text><input class="search-input" v-model="keyword" placeholder="搜索蔬菜、水果、地方特产" confirm-type="search" @confirm="search" /><text class="search-go" @tap="search">搜索</text></view>
    <view class="hero">
      <text class="eyebrow">FRESH FROM LOCAL FARMS</text>
      <text class="hero-title">好物在身边\n鲜到家门口</text>
      <text class="hero-sub">本地农场直供 · 发现当季好味道</text>
      <view class="hero-action" @tap="goCategory()">每日鲜选　›</view>
      <text class="hero-emoji e1">🥬</text><text class="hero-emoji e2">🍅</text><text class="hero-emoji e3">🍊</text>
    </view>
    <view class="category-list surface">
      <view v-for="cat in categories.slice(0,5)" :key="cat.id" class="category-item" @tap="goCategory(cat.id)">
        <view class="category-icon">{{ categoryEmoji(cat.name) }}</view><text>{{ cat.name }}</text>
      </view>
      <text v-if="!categories.length && !loading" class="muted">分类待上新</text>
    </view>
    <view class="section-header"><text class="section-name">附近好店</text><text class="section-more" @tap="goNearby">更多农场 ›</text></view>
    <view v-if="stores.length" class="farm surface" @tap="openStore(stores[0].id)">
      <view class="farm-cover">🌿</view>
      <view class="farm-info"><text class="farm-name">{{ stores[0].name }} <text class="verified">✓ 已认证</text></text><text class="farm-sub">{{ stores[0].description || '认真种植 · 新鲜直供' }}</text><text class="farm-place">📍 {{ [stores[0].city, stores[0].district].filter(Boolean).join(' · ') || '本地农场' }}</text></view><text class="arrow">›</text>
    </view>
    <view v-else-if="!loading" class="empty-panel"><text class="empty-title">商家正在入驻</text><text class="empty-note">通过平台资质审核的店铺会展示在这里</text></view>
    <view class="section-header"><text class="section-name">本地鲜选</text><text class="section-more" @tap="goCategory()">全部商品 ›</text></view>
    <view v-if="loading"><view class="skeleton"/><view class="skeleton"/></view>
    <view v-else-if="error" class="empty-panel"><text class="empty-title">加载失败</text><text class="empty-note">{{ error }}</text><view class="retry" @tap="load">重新加载</view></view>
    <view v-else-if="products.length" class="product-grid"><ProductTile v-for="p in products" :key="p.id" :product="p" class="product-col"/></view>
    <view v-else class="empty-panel"><text class="empty-icon">🌱</text><text class="empty-title">好物正在上架</text><text class="empty-note">只展示经过平台审核、商家已上架的商品</text></view>
    <BottomNav current="home"/>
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
  loading.value = true; error.value = ''
  try {
    const [c,p,s] = await Promise.all([fetchCategories(),fetchProducts({limit:8}),fetchStores({limit:3})])
    categories.value = c; products.value = p.items; stores.value = s.items
  } catch (e) { error.value = e instanceof Error ? e.message : '请检查 API 服务' }
  finally { loading.value = false }
}
function categoryEmoji(name: string) { if(name.includes('蔬'))return '🥬'; if(name.includes('水果'))return '🍎'; if(name.includes('特'))return '🌾';return '🌱' }
function search() { uni.navigateTo({url:'/pages/category/index?keyword='+encodeURIComponent(keyword.value.trim())}) }
function goCategory(id = '') { uni.navigateTo({url:'/pages/category/index'+(id?'?categoryId='+encodeURIComponent(id):'')}) }
function goNearby() { uni.reLaunch({url:'/pages/nearby/index'}) }
function openStore(id: string) { uni.navigateTo({url:'/pages/store/detail?id='+encodeURIComponent(id)}) }
onLoad(load)
onPullDownRefresh(async()=>{await load();uni.stopPullDownRefresh()})
</script>
<style scoped>
.brand-row{display:flex;align-items:center;justify-content:space-between;margin:6rpx 0 22rpx}
.brand{font-size:42rpx;font-weight:900;color:#116b36}
.leaf{font-size:48rpx;color:#75ba32;margin-right:4rpx}
.tagline{font-size:19rpx;color:#6c9774;margin-left:13rpx}
.locale{font-size:21rpx;color:#356446}
.search{height:78rpx;display:flex;align-items:center;padding:0 22rpx;border:1rpx solid #a2d2b2;margin-bottom:22rpx}
.search-icon{font-size:39rpx;color:#78a087;margin-right:13rpx}
.search-input{flex:1;font-size:25rpx}
.search-go{color:#168844;font-weight:700;font-size:23rpx}
.hero{height:412rpx;position:relative;border-radius:32rpx;overflow:hidden;padding:38rpx 31rpx;background:linear-gradient(120deg,#dbf0c2,#ecf7df 70%,#bee2b2)}
.eyebrow{font-size:19rpx;letter-spacing:2rpx;color:#4f925f;position:relative;z-index:2}
.hero-title{font-size:52rpx;font-weight:900;line-height:1.26;color:#115e30;white-space:pre-line;display:block;max-width:70%;margin-top:25rpx;position:relative;z-index:2}
.hero-sub{font-size:22rpx;color:#4e7654;display:block;margin-top:20rpx;position:relative;z-index:2}
.hero-action{position:relative;z-index:2;display:inline-block;margin-top:21rpx;background:#ff6d34;color:#fff;font-size:22rpx;border-radius:40rpx;padding:13rpx 24rpx;font-weight:700}
.hero-emoji{position:absolute}.e1{right:-12rpx;bottom:14rpx;font-size:153rpx}.e2{right:119rpx;bottom:0;font-size:99rpx}.e3{right:6rpx;bottom:158rpx;font-size:91rpx}
.category-list{display:flex;justify-content:space-around;padding:27rpx 8rpx;margin-top:19rpx}
.category-item{width:20%;text-align:center;display:flex;flex-direction:column;align-items:center;gap:10rpx;font-size:21rpx;color:#36533c;font-weight:650}
.category-icon{width:78rpx;height:78rpx;display:flex;align-items:center;justify-content:center;background:#edf7e7;border-radius:25rpx;font-size:42rpx}
.farm{display:flex;align-items:center;padding:18rpx}
.farm-cover{width:120rpx;height:108rpx;background:#e8f4e4;border-radius:20rpx;display:flex;align-items:center;justify-content:center;font-size:65rpx}
.farm-info{flex:1;min-width:0;margin-left:20rpx}
.farm-name{font-size:28rpx;font-weight:800;color:#284732}
.verified{color:#148247;font-size:19rpx}
.farm-sub{display:block;font-size:21rpx;color:#839585;white-space:nowrap;text-overflow:ellipsis;overflow:hidden;margin:8rpx 0}
.farm-place{display:block;font-size:20rpx;color:#689273}
.arrow{font-size:35rpx;color:#8a9c8c}
.product-grid{display:flex;flex-wrap:wrap;justify-content:space-between;gap:19rpx}
.product-col{width:calc(50% - 10rpx)}
.retry{color:#167e41;margin-top:18rpx}
</style>
