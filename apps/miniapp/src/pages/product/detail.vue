<template>
  <view class="detail-page">
    <view v-if="loading"><view class="skeleton" /><view class="skeleton" /></view>
    <view v-else-if="!product" class="empty-panel"><text class="empty-icon">🥬</text><text class="empty-title">商品暂不可见</text><text class="empty-note">{{error || '可能已下架或尚未通过审核'}}</text><view class="back" @tap="back">返回</view></view>
    <template v-else>
      <view class="gallery">
        <ProductCover :src="product.image_url" :name="product.name" :emoji-size="240" style="display:block;width:100%;height:100%" />
        <text v-if="product.origin_place" class="gallery-label">{{ product.origin_place }}</text>
      </view>
      <view class="intro surface">
        <view class="price-line"><view><text class="yen">¥</text><text class="number">{{yuan(product.price)}}</text><text class="per"> / {{product.unit}}</text></view><text v-if="hasDiscount" class="original">¥{{yuan(product.list_price || 0)}}</text></view>
        <text class="name">{{product.name}}</text>
        <view class="purchase-options"><text class="stock" :class="{ sold: !product.stock_quantity }">{{ product.stock_quantity ? '库存 ' + product.stock_quantity + ' 件' : '暂时无货' }}</text>
          <view v-if="product.stock_quantity" class="quantity" aria-label="购买数量"><text @tap="minus">－</text><text>{{ quantity }}</text><text @tap="plus">＋</text></view>
        </view>
      </view>
      <view v-if="store" class="store surface" @tap="openStore">
        <view class="store-icon">{{ store.name.slice(0, 1) }}</view>
        <view class="store-main"><text class="store-name">{{store.name}} <text class="cert">✓ 认证商家</text></text><text class="store-loc">{{[store.city,store.district].filter(Boolean).join(' · ') || '本地农场'}}</text></view><text class="store-arrow">进店逛逛　›</text>
      </view>
      <view class="details surface"><text class="details-title">商品详情</text><text v-if="product.description" class="desc">{{ product.description }}</text><view class="detail-row"><text>规格</text><text>{{product.unit}}</text></view><view v-if="product.origin_place" class="detail-row"><text>产地</text><text>{{product.origin_place}}</text></view></view>
      <view class="bottom">
        <button class="cart-shortcut" @tap="openCart">查看购物车</button>
        <button class="add" :disabled="product.stock_quantity < 1" @tap="add">{{ product.stock_quantity < 1 ? '暂时无货' : '加入购物车' }}</button>
      </view>
    </template>
  </view>
</template>
<script setup lang="ts">
import { ref, computed } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { fetchProduct, fetchStore, yuan, type Product, type Store } from '@/services/api'
import ProductCover from '@/components/ProductCover.vue'
import { addToCart } from '@/services/cart'
const product = ref<Product | null>(null)
const store = ref<Store | null>(null)
const loading = ref(true)
const error = ref('')
const quantity = ref(1)
const hasDiscount = computed(() => !!product.value?.list_price && Number(product.value.list_price) > Number(product.value.price))
async function load(id: string) {
  try {
    const p = await fetchProduct(id)
    product.value = p
    try { store.value = await fetchStore(p.store_id) } catch { /* product remains available */ }
  } catch(e) { error.value = e instanceof Error ? e.message : '查询失败' }
  finally { loading.value = false }
}
function minus() { quantity.value = Math.max(1, quantity.value - 1) }
function plus() { quantity.value = Math.min(99, product.value?.stock_quantity || 1, quantity.value + 1) }
function add() {
  if (!product.value || !addToCart(product.value, quantity.value)) return uni.showToast({ title:'暂无库存',icon:'none' })
  uni.showToast({title:'已加入购物车',icon:'success'})
}
function back() { uni.navigateBack({delta:1}) }
function openCart() { uni.reLaunch({url:'/pages/cart/index'}) }
function openStore() { if(store.value) uni.navigateTo({url:'/pages/store/detail?id='+encodeURIComponent(store.value.id)}) }
onLoad((params) => { if(typeof params?.id === 'string') load(params.id); else { error.value='缺少商品参数';loading.value=false } })
</script>
<style scoped>
.detail-page { padding:0 0 calc(125rpx + env(safe-area-inset-bottom)); min-height:100vh; }
.gallery { height:475rpx; background:#e5eee0; position:relative; }
.gallery-label { position:absolute; bottom:22rpx; left:24rpx; color:#1b4c34; background:#f9fbf5; border-radius:14rpx; padding:7rpx 13rpx; font-size:21rpx; }
.intro,.store,.details { margin:15rpx 24rpx; padding:22rpx; }
.price-line { display:flex; align-items:baseline; flex-wrap:wrap; gap:14rpx; }
.yen,.number { color:#ad3f1c; font-weight:850; font-variant-numeric:tabular-nums; }
.yen { font-size:28rpx; }.number { font-size:54rpx; }
.per,.original { font-size:23rpx; color:#66786b; }.original { text-decoration:line-through; }
.name { display:block; color:#203328; font-size:36rpx; font-weight:800; margin:8rpx 0 18rpx; overflow-wrap:anywhere; }
.purchase-options { border-top:1rpx solid #e4ebe3; padding-top:17rpx; display:flex; align-items:center; justify-content:space-between; gap:12rpx; }
.stock { color:#3a634b; font-size:23rpx; }.stock.sold { color:#8b4d2d; }
.quantity { display:flex; align-items:center; justify-content:space-between; gap:6rpx; min-height:60rpx; font-size:23rpx; color:#234634; }
.quantity text:first-child,.quantity text:last-child { width:57rpx; height:57rpx; line-height:55rpx; text-align:center; border-radius:13rpx; background:#edf3eb; font-size:28rpx; }
.quantity text:nth-child(2) { min-width:35rpx; text-align:center; }
.store { display:flex; align-items:center; gap:13rpx; }
.store-icon { height:64rpx; width:64rpx; line-height:64rpx; text-align:center; flex:none; background:#e4f0e4; color:#20583f; border-radius:15rpx; font-size:30rpx; font-weight:800; }
.store-main { flex:1; min-width:0; }
.store-name { display:block; color:#203328; font-size:26rpx; font-weight:750; overflow-wrap:anywhere; }
.cert { color:#247150; font-size:19rpx; white-space:nowrap; }
.store-loc { display:block; font-size:21rpx; color:#607266; margin-top:5rpx; }
.store-arrow { color:#235d43; font-size:21rpx; flex:none; }
.details-title { display:block; font-size:28rpx; color:#203328; font-weight:800; margin-bottom:12rpx; }
.desc { display:block; font-size:23rpx; line-height:1.6; color:#506458; white-space:pre-wrap; margin-bottom:17rpx; }
.detail-row { display:flex; justify-content:space-between; gap:14rpx; border-top:1rpx solid #e4ebe3; padding:13rpx 0; color:#607266; font-size:23rpx; }
.detail-row text:last-child { color:#203328; text-align:right; }
.bottom { position:fixed; bottom:0; left:0; right:0; z-index:21; background:#fff; display:flex; align-items:center; gap:13rpx; padding:13rpx 24rpx calc(13rpx + env(safe-area-inset-bottom)); border-top:1rpx solid #dde6df; }
.cart-shortcut,.add { height:74rpx; line-height:74rpx; border-radius:16rpx; font-size:24rpx; font-weight:750; padding:0 15rpx; margin:0; }
.cart-shortcut { flex:0 0 33%; background:#edf3ee; color:#235d43; }.add { flex:1; background:#146444; color:#fff; }
.add[disabled] { background:#e4e8e2; color:#627366; }
.back { color:#145e43; padding:22rpx; }
</style>
