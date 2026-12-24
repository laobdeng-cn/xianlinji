<template>
  <view class="fresh-product"
    :class="{ 'fresh-product--row': row, 'fresh-product--large-photo': largePhoto, 'fresh-product--catalog': catalog, 'fresh-product--green-cart': greenCart, 'fresh-product--detailed': detailed, 'fresh-product--shop': shop }" @tap="open">
    <view class="fresh-photo">
      <ProductCover class="fresh-cover" :src="photo" :name="product.name" :emoji-size="83" style="display:block;width:100%;height:100%" />
      <text v-if="shop && shopBadge && product.stock_quantity" class="shop-photo-badge">{{ shopBadge }}</text>
      <text v-if="!product.stock_quantity" class="sold-out">{{ detailed ? '暂无货' : '暂时无货' }}</text>
    </view>
    <view class="fresh-copy">
      <view class="fresh-info">
        <text class="fresh-name">{{ product.name }}</text>
        <view v-if="(detailed || shop) && detailedMeta" class="fresh-meta">
          <text class="fresh-meta-value">{{ detailedMeta }}</text>
        </view>
        <view v-else-if="!detailed && location" class="fresh-place">
          <MarketIcon v-if="!catalog" name="pin" :size="21" /><text>{{ location }}</text>
        </view>
        <view v-if="(catalog || detailed || shop) && (liveMatch || hasDiscount)" class="catalog-tags">
          <text v-if="liveMatch" class="catalog-tag tag-live">直播同款</text>
          <text v-if="hasDiscount && (detailed || !liveMatch)" class="catalog-tag tag-discount">特惠商品</text>
        </view>
        <view v-if="detailed" class="fresh-stock-row">
          <text v-if="product.stock_quantity" class="fresh-stock">库存 {{ product.stock_quantity }}</text>
          <text v-else class="fresh-stock fresh-stock--empty">暂无货</text>
        </view>
      </view>
      <view class="fresh-buy">
        <view class="fresh-value">
          <text class="fresh-yen">¥</text><text class="fresh-price">{{ shop ? yuan(product.price) : displayPrice(product.price) }}</text>
          <text v-if="!detailed && !shop" class="fresh-unit">/{{ product.unit }}</text>
          <text v-if="(catalog || detailed || shop) && hasDiscount" class="fresh-old-price">¥{{ displayPrice(product.list_price || '') }}</text>
        </view>
        <button v-if="product.stock_quantity" class="fresh-add" :class="{ 'fresh-add--labelled': labelledAdd, 'fresh-add--detailed': detailed }" :aria-label="'加入菜篮子 ' + product.name" @tap.stop="add">
          <view class="fresh-add-surface">
            <MarketIcon v-if="detailed" name="cart-white" :size="24" />
            <text v-if="detailed">加购</text>
            <text v-else-if="labelledAdd">加入菜篮子</text>
            <MarketIcon v-else name="cart-white" :size="33" />
          </view>
        </button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { yuan, type Product } from '@/services/api'
import { addToCart } from '@/services/cart'
import { displayPrice, storefrontPhotos } from '@/services/storefront-media'
import MarketIcon from './MarketIcon.vue'
import ProductCover from './ProductCover.vue'

const props = defineProps<{
  product: Product; storeName?: string; row?: boolean; largePhoto?: boolean; labelledAdd?: boolean
  catalog?: boolean; liveMatch?: boolean; greenCart?: boolean; detailed?: boolean; shop?: boolean; shopBadge?: string
}>()
const emit = defineEmits<{ added: [] }>()
const photo = computed(() => storefrontPhotos(props.product)[0])
const location = computed(() => [props.product.origin_place, props.storeName].filter(Boolean).join(' · '))
const detailedMeta = computed(() => [props.product.unit, props.product.origin_place, props.storeName].filter(Boolean).join(' · '))
const hasDiscount = computed(() => !!props.product.list_price && Number(props.product.list_price) > Number(props.product.price))

function open() {
  uni.navigateTo({ url: '/pages/product/detail?id=' + encodeURIComponent(props.product.id) })
}
async function add() {
  try {
    if (!await addToCart(props.product)) return uni.showToast({ title: '该商品暂时无货', icon: 'none' })
    emit('added')
    uni.showToast({ title: '已加入菜篮子', icon: 'success' })
  } catch { uni.showToast({ title: '菜篮子更新失败，请重试', icon: 'none' }) }
}
</script>

<style scoped>
.fresh-product {
  display: flex;
  flex-direction: column;
  min-width: 0;
  overflow: hidden;
  border: 1px solid #ececf0;
  border-radius: 12px;
  background: #fff;
  box-shadow: none;
}
.fresh-photo {
  position: relative;
  overflow: hidden;
  width: 100%;
  height: auto;
  aspect-ratio: 4 / 3;
  background: #f5f5f7;
}
.fresh-product--large-photo .fresh-photo { aspect-ratio: 5 / 4; }
.sold-out {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  padding: 3px 6px;
  background: rgba(30, 36, 32, 0.78);
  color: #fff;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.25;
  text-align: center;
}
.fresh-copy {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  min-width: 0;
  padding: 10px;
}
.fresh-info { min-width: 0; }
.fresh-name {
  display: -webkit-box;
  overflow: hidden;
  color: #1e2420;
  font-size: 14px;
  font-weight: 700;
  line-height: 1.3;
  white-space: normal;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.fresh-place {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
  margin-top: 4px;
  color: #606b62;
  font-size: 12px;
  line-height: 1.3;
}
.fresh-place text {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.catalog-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 5px;
}
.catalog-tag {
  padding: 1px 6px;
  border: 1px solid #fecdd3;
  border-radius: 4px;
  background: #fff1f2;
  color: #dc2430;
  font-size: 10px;
  font-weight: 600;
  line-height: 1.35;
  white-space: nowrap;
}
.catalog-tag.tag-discount {
  background: #fff;
  color: #dc2430;
}
.fresh-buy {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
  margin-top: 4px;
  min-height: 44px;
}
.fresh-value {
  min-width: 0;
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 1px;
  white-space: nowrap;
  color: #dc2430;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}
.fresh-yen { font-size: 12px; }
.fresh-price { font-size: 18px; line-height: 1.05; }
.fresh-unit {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  color: #606b62;
  font-size: 11px;
  font-weight: 500;
}
.fresh-old-price {
  min-width: 0;
  overflow: hidden;
  margin-left: 4px;
  color: #606b62;
  font-size: 11px;
  font-weight: 400;
  text-decoration: line-through;
}
.fresh-add {
  display: grid;
  place-items: center;
  flex: none;
  box-sizing: border-box;
  width: 44px;
  height: 44px;
  min-width: 44px;
  min-height: 44px;
  margin: 0;
  padding: 0;
  border: 0;
  border-radius: 22px;
  background: transparent;
  color: #fff;
  line-height: 1;
}
.fresh-add-surface {
  display: grid;
  place-items: center;
  box-sizing: border-box;
  width: 36px;
  height: 36px;
  border-radius: 18px;
  background: #dc2430;
  color: #fff;
}
.fresh-add--labelled {
  width: auto;
  min-width: 44px;
  min-height: 44px;
  height: 44px;
  padding: 0;
  font-size: 12px;
  font-weight: 600;
  line-height: 1;
  white-space: nowrap;
}
.fresh-add--labelled .fresh-add-surface {
  width: auto;
  min-width: 36px;
  height: 36px;
  padding: 0 12px;
  font-size: 12px;
  font-weight: 600;
  line-height: 1;
  white-space: nowrap;
}
.fresh-add::after { border: 0; }
.fresh-add:focus-visible {
  outline: 2px solid #dc2430;
  outline-offset: 2px;
}
.fresh-product--green-cart .fresh-add-surface { background: #dc2430; }

.fresh-product--row {
  flex-direction: row;
  align-items: center;
  gap: 12px;
  padding: 12px 0;
  border: 0;
  border-bottom: 1px solid #ececf0;
  border-radius: 0;
  background: transparent;
}
.fresh-product--row:last-child { border-bottom: 0; }
.fresh-product--row .fresh-photo {
  flex: none;
  width: min(32%, 156px);
  border-radius: 8px;
}
.fresh-product--row .fresh-copy {
  flex: 1;
  padding: 2px 0;
}

@media (max-width: 539px) {
  .fresh-product--catalog {
    flex-direction: row;
    align-items: stretch;
    gap: 10px;
    padding: 10px;
  }
  .fresh-product--catalog .fresh-photo {
    flex: none;
    width: 86px;
    height: 86px;
    aspect-ratio: 1 / 1;
    border-radius: 8px;
  }
  .fresh-product--catalog .fresh-copy {
    padding: 0;
    gap: 6px;
  }
  .fresh-product--catalog .fresh-buy {
    margin-top: 0;
  }
}

@media (max-width: 359px) {
  .fresh-product--catalog {
    gap: 8px;
    padding: 8px;
  }
  .fresh-product--catalog .fresh-photo {
    width: 76px;
    height: 76px;
  }
  .fresh-product--catalog .fresh-name { font-size: 13px; }
  .fresh-product--catalog .fresh-price { font-size: 16px; }
  .fresh-product--catalog .fresh-add {
    width: 44px;
    height: 44px;
    min-width: 44px;
    min-height: 44px;
  }
  .fresh-product--catalog .fresh-add--labelled {
    width: auto;
  }
  .fresh-product--catalog .fresh-add-surface {
    width: 34px;
    height: 34px;
  }
  .fresh-product--catalog .fresh-add--labelled .fresh-add-surface {
    width: auto;
  }
}

.fresh-product--detailed,
.fresh-product--detailed:last-child {
  box-sizing: border-box;
  flex-direction: row;
  align-items: stretch;
  gap: 10px;
  padding: 10px;
  border: 1px solid #e3e8df;
  border-radius: 10px;
  background: #fff;
}
.fresh-product--detailed .fresh-photo {
  display: flex;
  flex: none;
  align-self: stretch;
  box-sizing: border-box;
  width: clamp(63px, 32%, 156px);
  min-width: 63px;
  height: auto;
  min-height: 88px;
  aspect-ratio: auto;
  border-radius: 8px;
}
.fresh-product--detailed .fresh-cover { position: absolute; inset: 0; }
.fresh-product--detailed .fresh-copy {
  flex: 1;
  min-width: 0;
  box-sizing: border-box;
  padding: 0;
  gap: 6px;
}
.fresh-product--detailed .fresh-info {
  min-width: 0;
  max-width: 100%;
}
.fresh-product--detailed .fresh-name {
  font-size: 14px;
  line-height: 1.32;
}
.fresh-product--detailed .fresh-meta {
  min-width: 0;
  max-width: 100%;
  margin-top: 4px;
  color: #606b62;
  font-size: 11px;
  line-height: 1.35;
}
.fresh-product--detailed .fresh-meta-value {
  display: block;
  min-width: 0;
  white-space: normal;
  overflow-wrap: anywhere;
}
.fresh-product--detailed .catalog-tags {
  min-width: 0;
  max-width: 100%;
  margin-top: 4px;
  gap: 4px;
}
.fresh-product--detailed .catalog-tag {
  max-width: 100%;
  box-sizing: border-box;
}
.fresh-product--detailed .fresh-stock-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  min-width: 0;
  max-width: 100%;
  margin-top: 4px;
}
.fresh-product--detailed .fresh-stock {
  color: #4f5b52;
  font-size: 11px;
  font-weight: 500;
  line-height: 1.3;
  font-variant-numeric: tabular-nums;
  white-space: normal;
  overflow-wrap: anywhere;
}
.fresh-product--detailed .fresh-stock--empty {
  color: #dc2430;
  font-weight: 600;
}
.fresh-product--detailed .fresh-buy {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0 6px;
  min-width: 0;
  max-width: 100%;
  margin-top: 2px;
  min-height: 28px;
}
.fresh-product--detailed .fresh-value {
  flex: 1 1 auto;
  min-width: 0;
  max-width: 100%;
  gap: 1px 2px;
}
.fresh-product--detailed .fresh-price {
  font-size: 17px;
}
.fresh-product--detailed .fresh-add {
  width: auto;
  min-width: 44px;
  min-height: 44px;
  height: 44px;
  max-width: 100%;
  margin-left: auto;
  padding: 0;
}
.fresh-product--detailed .fresh-add .fresh-add-surface {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  width: auto;
  min-width: 58px;
  max-width: 100%;
  height: 32px;
  padding: 0 10px;
  border-radius: 999px;
  background: #dc2430;
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  line-height: 1;
  white-space: nowrap;
}

@media (max-width: 539px) {
  .fresh-product--detailed,
  .fresh-product--detailed:last-child {
    gap: 8px;
    padding: 8px;
  }
  .fresh-product--detailed .fresh-photo {
    width: clamp(63px, 32%, 124px);
    min-width: 63px;
    min-height: 82px;
  }
  .fresh-product--detailed .fresh-copy {
    gap: 4px;
  }
  .fresh-product--detailed .fresh-price {
    font-size: 16px;
  }
}

@media (max-width: 359px) {
  .fresh-product--detailed,
  .fresh-product--detailed:last-child {
    gap: 6px;
    padding: 7px;
  }
  .fresh-product--detailed .fresh-photo {
    width: clamp(63px, 31%, 96px);
    min-width: 63px;
    min-height: 76px;
  }
  .fresh-product--detailed .sold-out {
    padding: 2px 4px;
    font-size: 10px;
  }
  .fresh-product--detailed .fresh-name {
    font-size: 13px;
  }
  .fresh-product--detailed .fresh-price {
    font-size: 15px;
  }
  .fresh-product--detailed .fresh-unit,
  .fresh-product--detailed .fresh-old-price {
    font-size: 10px;
  }
  .fresh-product--detailed .fresh-old-price {
    margin-left: 2px;
  }
  .fresh-product--detailed .fresh-add {
    width: auto;
    min-width: 44px;
    min-height: 44px;
    height: 44px;
  }
  .fresh-product--detailed .fresh-add .fresh-add-surface {
    min-width: 52px;
    height: 30px;
    padding: 0 8px;
    font-size: 11px;
  }
}
.fresh-product--shop {
  border-color: #ececf0;
  box-shadow: 0 2px 8px rgba(24, 24, 27, 0.05);
}
.fresh-product--shop .fresh-photo { aspect-ratio: 2.38 / 1; }
.fresh-product--shop.fresh-product--row .fresh-photo { aspect-ratio: 1; }
.shop-photo-badge {
  position: absolute;
  top: 4px;
  left: 5px;
  max-width: calc(100% - 10px);
  padding: 1px 6px;
  overflow: hidden;
  border-radius: 12px;
  background: rgba(24, 24, 27, 0.72);
  color: #fff;
  font-size: 10px;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.fresh-product--shop .fresh-value { color: #dc2430; }
.fresh-product--shop .fresh-name { min-height: auto; font-size: 13px; line-height: 1.25; }
.fresh-product--shop .fresh-meta { margin-top: 2px; color: #6b7280; font-size: 11px; line-height: 1.22; }
.fresh-product--shop .fresh-buy { min-height: 27px; margin-top: 2px; }
.fresh-product--shop .fresh-price { font-size: 17px; }
.fresh-product--shop .fresh-add { width: 36px; min-width: 36px; height: 36px; min-height: 36px; }
.fresh-product--shop .fresh-add-surface { width: 28px; height: 28px; background: #dc2430; }
/* Keep the cart control alongside the price without adding height to the grid card. */
.fresh-product--shop:not(.fresh-product--row) .fresh-copy { position: relative; padding: 4px 7px; }
.fresh-product--shop:not(.fresh-product--row) .fresh-buy { min-height: 21px; margin-top: 1px; padding-right: 35px; }
.fresh-product--shop:not(.fresh-product--row) .fresh-add { position: absolute; right: 6px; bottom: 2px; width: 34px; height: 34px; }
</style>
