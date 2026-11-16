<template>
  <view class="page-root">
    <view v-if="loading"><view class="skeleton"/><view class="skeleton"/></view>
    <view v-else-if="!store" class="empty-panel"><text class="empty-icon">🌱</text><text class="empty-title">店铺暂不可访问</text><text class="empty-note">{{error}}</text></view>
    <template v-else>
      <view class="farm-cover"><text class="scenery">🌳 🌿 🥬</text><text class="farm-brand">{{ store.name }}</text><text class="farm-caption">源自本地 · 鲜产直达</text></view>
      <view class="store-card surface">
        <view class="store-emblem">🌱</view>
        <view class="store-info"><text class="store-title">{{store.name}} <text class="verified">✓</text></text><text class="muted">平台已认证 · 本地好农场</text></view>
      </view>
      <view class="features surface"><text>🌿 产地直供</text><text>🚚 本地商家</text><text>🛡️ 审核保障</text></view>
      <view class="address surface"><text class="address-title">📍 农场地址</text><text class="address-info">{{[store.province,store.city,store.district,store.address_line].filter(Boolean).join(' ') || '商家尚未填写地址'}}</text><text v-if="store.description" class="desc">{{store.description}}</text></view>
      <view class="section-header"><text class="section-name">农场鲜货</text><text class="section-more">{{products.length}} 件商品</text></view>
      <view v-if="products.length" class="product-grid"><ProductTile v-for="p in products" :key="p.id" :product="p" class="product-col"/></view>
      <view v-else class="empty-panel"><text class="empty-title">农场好物正在上新</text><text class="empty-note">这里只显示完成平台审核并已上架的商品</text></view>
    </template>
  </view>
</template>
<script setup lang="ts">
import { ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import ProductTile from '@/components/ProductTile.vue'
import { fetchStore, fetchProducts, type Product, type Store } from '@/services/api'
const store = ref<Store|null>(null)
const products = ref<Product[]>([])
const loading = ref(true)
const error = ref('')
onLoad(async (params) => {
  if(typeof params?.id !== 'string'){ error.value='缺少店铺参数';loading.value=false;return }
  try {
    const [s, p] = await Promise.all([fetchStore(params.id),fetchProducts({store_id:params.id,limit:100})])
    store.value=s;products.value=p.items
  } catch(e) { error.value=e instanceof Error?e.message:'店铺加载失败' }
  finally { loading.value=false }
})
</script>
<style scoped>
.farm-cover{height:345rpx;border-radius:27rpx;background:linear-gradient(145deg,#2d8352,#a2cf73);position:relative;display:flex;flex-direction:column;align-items:center;justify-content:center;color:#fff}
.scenery{font-size:92rpx;margin-bottom:10rpx}.farm-brand{font-size:54rpx;font-weight:900}.farm-caption{font-size:24rpx;margin-top:10rpx;letter-spacing:3rpx}
.store-card{display:flex;align-items:center;position:relative;margin:-35rpx 13rpx 20rpx;padding:23rpx}
.store-emblem{width:93rpx;height:93rpx;background:#eff8e5;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:48rpx}
.store-info{margin-left:19rpx}
.store-title{display:block;color:#183e28;font-weight:800;font-size:31rpx;margin-bottom:8rpx}
.verified{color:#14914c;font-size:26rpx}
.features{display:flex;justify-content:space-around;padding:24rpx 8rpx;font-size:22rpx;color:#217840}
.address{padding:25rpx;margin-top:20rpx}
.address-title{display:block;font-size:27rpx;font-weight:800;color:#23432a;margin-bottom:15rpx}
.address-info{display:block;font-size:23rpx;color:#667a69;line-height:1.7}
.desc{display:block;font-size:23rpx;color:#849587;border-top:1rpx solid #edf1eb;margin-top:18rpx;padding-top:17rpx}
.product-grid{display:flex;flex-wrap:wrap;justify-content:space-between;gap:20rpx}
.product-col{width:calc(50% - 10rpx)}
</style>
