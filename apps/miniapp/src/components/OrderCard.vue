<template>
  <view class="order-card" :class="group.primary.tone">
    <!-- 紧凑合并模式（多商品同状态）或无商品降级 -->
    <template v-if="group.compact || !group.cards.length">
      <view class="card-head">
        <button class="shop-name" @tap="emit('action', 'detail')">
          <image class="store-icon" src="/static/storefront/icons/pay-store.svg" mode="aspectFit" aria-hidden="true" />
          <text class="shop-label">{{ group.cards.length > 1 ? group.primary.shop + ' 等' + group.cards.length + '家店' : group.primary.shop }}</text>
          <view class="chevron-right" aria-hidden="true" />
        </button>
        <button class="card-status-btn" @tap="emit('action', 'detail')">
          <text class="card-status" :class="group.primary.tone">{{ group.primary.status }}</text>
        </button>
      </view>

      <button v-if="group.compact" class="products-compact" @tap="emit('action', 'detail')">
        <view class="compact-thumbs">
          <view v-for="(item, index) in products.slice(0, 2)" :key="item.id" class="product-photo compact-photo">
            <ProductCover :src="photo(item)" :name="item.name" :emoji-size="34" style="display:block;width:100%;height:100%" />
            <text v-if="index === 1" class="compact-count">共{{ count }}件</text>
          </view>
        </view>
        <view class="product-copy">
          <text class="product-name">{{ products.slice(0, 2).map(item => item.name).join('、') }}</text>
          <text class="product-spec">{{ group.cards.length > 1 ? '来自 ' + group.cards.length + ' 个店铺' : group.primary.shop }}</text>
        </view>
        <view class="product-right">
          <view class="unit-price">
            <text class="unit-symbol">¥</text>
            <text class="unit-num">{{ group.amount }}</text>
          </view>
          <text class="item-qty">共{{ count }}件</text>
        </view>
      </button>
    </template>

    <!-- 标准店铺商品区块（单店与多店均采用统一顶栏） -->
    <template v-else>
      <view
        v-for="(card, cardIndex) in group.cards"
        :key="card.id"
        class="store-section"
        :class="{ 'store-section--next': cardIndex > 0 }"
      >
        <view class="card-head">
          <button class="shop-name" @tap="emit('store', card)">
            <image class="store-icon" src="/static/storefront/icons/pay-store.svg" mode="aspectFit" aria-hidden="true" />
            <text class="shop-label">{{ card.shop }}</text>
            <view class="chevron-right" aria-hidden="true" />
          </button>
          <button
            v-if="cardIndex === 0"
            class="card-status-btn"
            aria-label="查看订单详情"
            @tap="emit('action', 'detail')"
          >
            <text class="card-status" :class="group.primary.tone">{{ group.primary.status }}</text>
          </button>
          <text v-else-if="card.tone !== group.primary.tone" class="card-status" :class="card.tone">{{ card.status }}</text>
          <text v-else-if="group.storeCount > 1" class="store-meta">小计 ¥{{ card.amount }}</text>
        </view>

        <view class="product-line">
          <button v-if="card.products[0]" class="product-row" @tap="emit('action', 'detail')">
            <view class="product-photo">
              <ProductCover :src="photo(card.products[0])" :name="card.products[0].name" :emoji-size="42" style="display:block;width:100%;height:100%" />
            </view>
            <view class="product-copy">
              <text class="product-name">{{ card.products[0].name }}</text>
              <text class="product-spec">{{ productSpec(card.products[0]) }}</text>
              <text v-if="card.products.length > 1" class="other-products">另有 {{ card.products.length - 1 }} 种商品 ›</text>
            </view>
            <view class="product-right">
              <view class="unit-price">
                <text class="unit-symbol">¥</text>
                <text class="unit-num">{{ card.products[0].amount }}</text>
              </view>
              <text class="item-qty">×{{ card.products[0].quantity }}</text>
            </view>
          </button>

          <button v-if="inlineRefund && card.banner" class="order-banner after-sale" @tap="emit('action', 'after-sale', card)">
            <image class="banner-icon" src="/static/storefront/icons/mine-ord-refund.svg" mode="aspectFit" aria-hidden="true" />
            <text class="banner-title">{{ card.banner.title }}</text>
            <view class="banner-sep" aria-hidden="true" />
            <text class="banner-text">{{ card.banner.body }}</text>
            <view class="chevron-right chevron-right--sm" aria-hidden="true" />
          </button>
        </view>

        <view v-if="card.tone !== group.primary.tone || (card.saleId && card.tone === 'shipping')" class="sub-actions">
          <template v-if="card.tone !== group.primary.tone">
            <button
              v-for="button in card.buttons.filter(entry => entry.action !== 'detail')"
              :key="button.action"
              class="card-button outline"
              :disabled="busy"
              @tap="emit('action', button.action, card)"
            >{{ button.label }}</button>
          </template>
          <button v-if="card.saleId && card.tone === 'shipping'" class="card-button outline" @tap="emit('action', 'after-sale', card)">查看售后</button>
        </view>
      </view>
    </template>

    <!-- 物流 / 售后进度预览条 -->
    <button
      v-if="!inlineRefund && group.primary.banner"
      class="order-banner"
      :class="group.primary.banner.action"
      @tap="emit('action', group.primary.banner.action, group.primary)"
    >
      <image
        class="banner-icon"
        :src="group.primary.banner.action === 'logistics' ? '/static/storefront/icons/mine-ord-recv.svg' : '/static/storefront/icons/mine-ord-refund.svg'"
        mode="aspectFit"
        aria-hidden="true"
      />
      <text class="banner-title">{{ group.primary.banner.title }}</text>
      <view class="banner-sep" aria-hidden="true" />
      <text class="banner-text">{{ group.primary.banner.body }}</text>
      <text v-if="group.primary.banner.at && group.primary.banner.action === 'logistics'" class="banner-time">{{ time(group.primary.banner.at, true) }}</text>
      <view class="chevron-right chevron-right--sm" aria-hidden="true" />
    </button>

    <view v-if="group.compact && group.cards.some(card => card.saleId)" class="sub-actions">
      <button class="card-button outline" @tap="emit('action', 'after-sale')">查看售后</button>
    </view>
    <text v-if="group.storeCount > group.cards.length" class="hidden-stores">还有 {{ group.storeCount - group.cards.length }} 家店铺可在订单详情查看</text>

    <!-- 底部分隔线 + 时间/合计行 + 操作按钮行 -->
    <view class="card-footer">
      <view class="footer-meta">
        <text class="order-time">{{ time(group.primary.date) }}</text>
        <view class="footer-total">
          <text class="total-label">{{ totalLabel }}</text>
          <text class="total-symbol">¥</text>
          <text class="total-amount">{{ totalAmount }}</text>
        </view>
      </view>

      <view v-if="group.buttons.length" class="card-actions">
        <button
          v-for="button in group.buttons"
          :key="button.action"
          class="card-button"
          :class="buttonClass(button)"
          :disabled="busy"
          @tap="emit('action', button.action)"
        >{{ button.label }}</button>
      </view>
      <text v-if="paymentUnavailable && group.primary.tone === 'pending'" class="payment-note">当前暂未开通微信支付</text>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import ProductCover from './ProductCover.vue'
import type { Product } from '@/services/api'
import { storefrontPhotos } from '@/services/storefront-media'
import type { OrderAction, OrderButton, OrderListCard, OrderListGroup, OrderProduct } from '@/services/order-list'

const props = defineProps<{ group: OrderListGroup; catalog: Record<string, Product | undefined>; busy?: boolean; paymentUnavailable?: boolean }>()
const emit = defineEmits<{ action: [OrderAction, OrderListCard?]; store: [OrderListCard] }>()

const products = computed(() => props.group.cards.flatMap(card => card.products))
const count = computed(() => products.value.reduce((total, item) => total + item.quantity, 0))
const inlineRefund = computed(() => props.group.primary.tone === 'refund' && props.group.cards.length === 1)

const totalLabel = computed(() => {
  if (inlineRefund.value && props.group.primary.refundAmount) {
    return props.group.primary.refundSettled ? '已退款' : '申请退款'
  }
  return props.group.storeCount > 1 ? '整单合计' : '合计'
})

const totalAmount = computed(() => {
  if (inlineRefund.value && props.group.primary.refundAmount) return props.group.primary.refundAmount
  return props.group.amount
})

function photo(item: OrderProduct) {
  return item.photo || storefrontPhotos(props.catalog[item.productId] || { id: item.productId, image_url: null })[0]
}

function origin(item: OrderProduct) {
  return item.origin || props.catalog[item.productId]?.origin_place
}

function productSpec(item: OrderProduct) {
  const parts = [item.unit, origin(item)].filter(Boolean)
  return parts.join(' · ')
}

function buttonClass(button: OrderButton) {
  if (button.action === 'review') return 'accent-outline'
  return button.style === 'solid' ? 'solid' : 'outline'
}

function time(value: string, short = false) {
  const timestamp = Date.parse(value)
  if (!Number.isFinite(timestamp)) return '待更新'
  const date = new Date(timestamp + 8 * 60 * 60 * 1000).toISOString().slice(0, 16).replace('T', ' ')
  return short ? date.slice(5) : date
}
</script>

<style scoped>
.order-card {
  min-width: 0;
  padding: 14px;
  border-radius: 14px;
  background: #ffffff;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.025);
  box-sizing: border-box;
}

.shop-name,
.card-status-btn,
.product-row,
.products-compact {
  box-sizing: border-box;
  margin: 0;
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  line-height: 1.3;
  text-align: left;
}

.shop-name::after,
.card-status-btn::after,
.product-row::after,
.products-compact::after,
.order-banner::after,
.card-button::after {
  border: 0;
}

.store-section--next {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid #f2f2f5;
}

.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 12px;
}

.shop-name {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex: 1;
}

.store-icon {
  width: 18px;
  height: 18px;
  flex: none;
}

.shop-label {
  min-width: 0;
  overflow: hidden;
  color: #1a1a1a;
  font-size: 15px;
  font-weight: 700;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.chevron-right {
  width: 6px;
  height: 6px;
  flex: none;
  border-top: 1.5px solid #9a9aa2;
  border-right: 1.5px solid #9a9aa2;
  transform: rotate(45deg);
  margin-left: 1px;
}

.chevron-right--sm {
  width: 5px;
  height: 5px;
  border-color: #9a9aa2;
}

.card-status-btn {
  flex: none;
}

.card-status {
  flex: none;
  font-size: 14px;
  font-weight: 600;
  color: #666666;
  white-space: nowrap;
}

.card-status.pending,
.card-status.shipping,
.card-status.refund {
  color: #dc2430;
}

.card-status.waiting {
  color: #d96b1f;
}

.card-status.complete,
.card-status.neutral {
  color: #666666;
}

.store-meta {
  flex: none;
  color: #8c8c8c;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.product-row,
.products-compact {
  display: flex;
  align-items: flex-start;
  gap: 11px;
  width: 100%;
  min-width: 0;
}

.product-photo {
  position: relative;
  flex: none;
  width: 82px;
  height: 74px;
  overflow: hidden;
  border-radius: 10px;
  background: #f5f5f7;
}

.compact-thumbs {
  display: flex;
  gap: 6px;
  flex: none;
}

.compact-photo {
  width: 62px;
  height: 62px;
  border-radius: 8px;
}

.compact-count {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  padding: 2px 0;
  background: rgba(26, 26, 26, 0.62);
  color: #ffffff;
  text-align: center;
  font-size: 10px;
  line-height: 1.2;
}

.product-copy {
  flex: 1;
  min-width: 0;
  padding-top: 1px;
}

.product-name {
  display: -webkit-box;
  overflow: hidden;
  color: #1a1a1a;
  font-size: 15px;
  font-weight: 700;
  line-height: 1.35;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.product-spec {
  display: block;
  margin-top: 6px;
  color: #8c8c8c;
  font-size: 12px;
  line-height: 1.35;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.other-products {
  display: block;
  margin-top: 4px;
  color: #666666;
  font-size: 12px;
}

.product-right {
  flex: none;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  padding-top: 1px;
  margin-left: 4px;
}

.unit-price {
  display: flex;
  align-items: baseline;
  color: #1a1a1a;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.unit-symbol {
  font-size: 12px;
  font-weight: 600;
  margin-right: 1px;
}

.unit-num {
  font-size: 15px;
  font-weight: 700;
  line-height: 1.2;
}

.item-qty {
  margin-top: 5px;
  color: #8c8c8c;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.order-banner {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  margin: 12px 0 0;
  padding: 9px 10px;
  border: 0;
  border-radius: 8px;
  background: #f5f6f8;
  color: #1a1a1a;
  text-align: left;
  box-sizing: border-box;
  line-height: 1.3;
}

.order-banner.after-sale {
  background: #fff5f5;
}

.banner-icon {
  width: 16px;
  height: 16px;
  flex: none;
}

.banner-title {
  flex: none;
  font-size: 13px;
  font-weight: 700;
  color: #1a1a1a;
  white-space: nowrap;
}

.order-banner.after-sale .banner-title {
  color: #dc2430;
}

.banner-sep {
  width: 1px;
  height: 11px;
  flex: none;
  background: #dcdfe4;
}

.banner-text {
  flex: 1;
  min-width: 0;
  color: #666666;
  font-size: 12px;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.banner-time {
  flex: none;
  color: #8c8c8c;
  font-size: 11px;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.hidden-stores {
  display: block;
  margin-top: 8px;
  color: #8c8c8c;
  font-size: 12px;
}

.sub-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 10px;
}

.card-footer {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid #f1f1f4;
}

.footer-meta {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.order-time {
  color: #8c8c8c;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.footer-total {
  display: flex;
  align-items: baseline;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.total-label {
  color: #333333;
  font-size: 13px;
  font-weight: 500;
  margin-right: 4px;
}

.total-symbol {
  color: #dc2430;
  font-size: 13px;
  font-weight: 700;
  margin-right: 1px;
}

.total-amount {
  color: #dc2430;
  font-size: 18px;
  font-weight: 700;
  line-height: 1.15;
}

.card-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 12px;
}

.card-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  margin: 0;
  height: 32px;
  min-width: 82px;
  padding: 0 16px;
  border-radius: 999px;
  border: 1px solid #d5d6da;
  background: #ffffff;
  color: #333333;
  font-size: 13px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
  box-sizing: border-box;
}

.card-button.solid {
  border-color: transparent;
  background: linear-gradient(90deg, #e2343f 0%, #d92632 100%);
  color: #ffffff;
  font-weight: 600;
}

.card-button.accent-outline {
  border-color: #e56870;
  background: #fff3f4;
  color: #dc2430;
  font-weight: 600;
}

.card-button[disabled] {
  opacity: 0.52;
}

.payment-note {
  display: block;
  margin-top: 8px;
  text-align: right;
  color: #8c8c8c;
  font-size: 11px;
}

@media (max-width: 340px) {
  .order-card {
    padding: 12px;
  }

  .product-photo {
    width: 72px;
    height: 66px;
  }

  .compact-photo {
    width: 54px;
    height: 54px;
  }

  .product-name {
    font-size: 14px;
  }

  .card-button {
    min-width: 74px;
    padding: 0 12px;
    font-size: 12px;
  }
}
</style>
