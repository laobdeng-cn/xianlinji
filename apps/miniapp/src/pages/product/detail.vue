<template>
  <view class="detail-page">
    <view v-if="loading"><view class="skeleton" /><view class="skeleton" /></view>
    <view v-else-if="!product" class="empty-panel"><text class="empty-icon">🥬</text><text class="empty-title">商品暂不可见</text><text class="empty-note">{{error || '可能已下架或尚未通过审核'}}</text><view class="back" @tap="back">返回</view></view>
    <template v-else>
      <view class="gallery">
        <image v-if="product.image_url" class="cover" :src="imageUrl(product.image_url)" mode="aspectFill"/>
        <text v-else class="gallery-emoji">{{ produceEmoji(product.name) }}</text>
        <text class="gallery-label">鲜邻集 · 本地鲜选</text>
      </view>
      <view class="intro surface">
        <view class="price-line"><view><text class="yen">¥</text><text class="number">{{yuan(product.price)}}</text><text class="per"> / {{product.unit}}</text></view><text v-if="hasDiscount" class="original">¥{{yuan(product.list_price || 0)}}</text></view>
        <text class="name">{{product.name}}</text>
        <text class="desc">{{product.description || '本地优选，认真挑选每一份新鲜。'}}</text>
        <view class="qualities"><text>🌿 产地直供</text><text>🛡️ 审核上架</text><text>📦 库存 {{product.stock_quantity}}</text></view>
      </view>
      <view v-if="store" class="store surface" @tap="openStore">
        <view class="store-icon">🌱</view>
        <view class="store-main"><text class="store-name">{{store.name}} <text class="cert">✓ 认证商家</text></text><text class="store-loc">{{[store.city,store.district].filter(Boolean).join(' · ') || '本地农场'}}</text></view><text class="store-arrow">进店逛逛　›</text>
      </view>
      <view class="details surface"><text class="details-title">商品详情</text><view class="detail-row"><text>规格</text><text>{{product.unit}}</text></view><view class="detail-row"><text>产地</text><text>{{product.origin_place || '以商家信息为准'}}</text></view><view class="detail-row"><text>库存</text><text>{{product.stock_quantity}} 件</text></view></view>
      <view class="note">温馨提示：购物车为本地预览，结算、配送时效及支付能力尚未接入。</view>
      <view class="bottom">
        <view class="cart-shortcut" @tap="openCart"><text>🛒</text><text>购物车</text></view>
        <view class="quantity"><text @tap="minus">－</text><text>{{quantity}}</text><text @tap="plus">＋</text></view>
        <view class="add" :class="{disabled: product.stock_quantity < 1}" @tap="add">{{ product.stock_quantity < 1 ? '暂时无货' : '加入购物车' }}</view>
      </view>
    </template>
  </view>
</template>
<script setup lang="ts">
import { ref, computed } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { fetchProduct, fetchStore, imageUrl, produceEmoji, yuan, type Product, type Store } from '@/services/api'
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
.detail-page{padding:0 0 165rpx;min-height:100vh;background:#f7f9f4}
.gallery{height:570rpx;background:linear-gradient(130deg,#e7f4d8,#f4eacb);position:relative;display:flex;justify-content:center;align-items:center}
.cover{width:100%;height:100%}.gallery-emoji{font-size:240rpx}
.gallery-label{position:absolute;bottom:25rpx;left:27rpx;background:#ffffffd9;color:#187341;border-radius:20rpx;padding:10rpx 19rpx;font-size:22rpx}
.intro,.store,.details{margin:18rpx 24rpx;padding:25rpx}
.price-line{display:flex;align-items:baseline;gap:19rpx}
.yen{color:#f15b1e;font-weight:800;font-size:28rpx}.number{font-size:55rpx;font-weight:900;color:#ef5924}.per{font-size:23rpx;color:#738477}.original{color:#9aa79b;text-decoration:line-through;font-size:23rpx}
.name{display:block;color:#1a3422;font-size:38rpx;font-weight:800;margin:15rpx 0}
.desc{font-size:23rpx;color:#7a897b;line-height:1.7}
.qualities{display:flex;justify-content:space-between;margin-top:24rpx;padding-top:24rpx;border-top:1rpx solid #eff2ea;color:#298149;font-size:22rpx}
.store{display:flex;align-items:center}
.store-icon{height:94rpx;width:94rpx;background:#e9f6df;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:54rpx}
.store-main{flex:1;margin-left:17rpx;min-width:0}
.store-name{display:block;color:#24422c;font-size:28rpx;font-weight:800}
.cert{color:#108149;font-size:20rpx}
.store-loc{display:block;color:#8b9d8e;font-size:22rpx;margin-top:7rpx}
.store-arrow{color:#51865f;font-size:20rpx}
.details-title{display:block;font-size:30rpx;color:#23452d;font-weight:800;margin-bottom:18rpx}
.detail-row{display:flex;justify-content:space-between;border-top:1rpx solid #f1f2ef;padding:17rpx 0;color:#829184;font-size:24rpx}
.detail-row text:last-child{color:#304639}
.note{text-align:center;color:#94a296;font-size:20rpx;padding:18rpx 38rpx;line-height:1.7}
.bottom{position:fixed;bottom:0;left:0;right:0;background:#fff;display:flex;align-items:center;gap:16rpx;padding:18rpx 20rpx calc(18rpx + env(safe-area-inset-bottom));border-top:1rpx solid #e7ece6}
.cart-shortcut{display:flex;flex-direction:column;align-items:center;font-size:20rpx;color:#506b55;width:98rpx}
.cart-shortcut text:first-child{font-size:34rpx}
.quantity{display:flex;align-items:center;justify-content:space-around;border:1rpx solid #d6e5d9;border-radius:30rpx;height:74rpx;width:160rpx;font-size:25rpx;color:#184a2a}
.add{flex:1;background:#ff6b2d;color:#fff;border-radius:40rpx;text-align:center;line-height:77rpx;height:77rpx;font-weight:800;font-size:26rpx}
.disabled{background:#aab5a9}.back{color:#0b7a3b;padding:22rpx}
</style>
