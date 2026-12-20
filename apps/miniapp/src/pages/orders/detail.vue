<template>
  <view class="detail-page">
    <view class="detail-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="det-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="det-nav-back" aria-label="返回" @tap="back">
          <view class="det-back-chevron" aria-hidden="true" />
        </button>
        <text class="det-nav-title" role="heading">订单详情</text>
        <view class="det-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <!-- 加载骨架 -->
    <view v-if="loading && !order" class="detail-content loading-view" role="status">
      <view class="surface-card skeleton-card">
        <view class="skel-line skel-line--md" />
        <view class="skel-line skel-line--lg" />
      </view>
      <view class="surface-card skeleton-card">
        <view class="skel-line skel-line--md" />
        <view class="skel-line skel-line--lg" />
      </view>
      <text class="loading-caption">正在同步订单最新状态…</text>
    </view>

    <!-- 异常 / 未登录态 -->
    <view v-else-if="error && !order" class="detail-content">
      <view class="error-panel surface-card" role="status">
        <view class="hero-symbol">
          <image class="hero-svg" src="/static/storefront/icons/as-refund-red.png" mode="aspectFit" aria-hidden="true" />
        </view>
        <text class="error-title">{{ needsLogin ? '登录后查看订单' : inactiveLink ? '订单链接已失效' : '暂时无法获取订单' }}</text>
        <text class="error-message">{{ error }}</text>
        <view class="error-actions">
          <button v-if="needsLogin" class="detail-button solid" @tap="login">去登录</button>
          <button v-else-if="!inactiveLink" class="detail-button solid" @tap="load">重新加载</button>
          <button class="detail-button" :class="inactiveLink ? 'solid' : 'outline'" @tap="returnToOrderList">查看订单列表</button>
          <button v-if="fromInbox" class="detail-button outline" @tap="returnToInbox">返回消息</button>
        </view>
      </view>
    </view>

    <!-- 正常订单详情 -->
    <view v-else-if="order" class="detail-content">
      <!-- 卡片 1：订单状态与进度主卡 -->
      <view class="status-hero surface-card" :class="'hero-' + order.status">
        <view class="hero-main">
          <view class="hero-symbol">
            <image class="hero-svg" :src="heroSvg" mode="aspectFit" aria-hidden="true" />
          </view>
          <view class="hero-text">
            <view class="hero-title-row">
              <text class="hero-title">{{ hero.title }}</text>
              <text v-if="demo" class="demo-flag">演示订单</text>
            </view>
            <text class="hero-desc">{{ hero.description }}</text>
          </view>
        </view>

        <view v-if="order.status === 'paid' && progress.length" class="progress-steps" aria-label="订单进度">
          <view v-for="(step, index) in progress" :key="step.label" class="progress-step" :class="step.state">
            <view v-if="index < progress.length - 1" class="progress-line" :class="{ filled: step.state === 'done' }" />
            <view class="progress-node">
              <text v-if="step.state === 'done'" class="node-check" aria-hidden="true">✓</text>
              <view v-else-if="step.state === 'current'" class="node-core" aria-hidden="true" />
            </view>
            <text class="progress-label">{{ step.label }}</text>
            <text v-if="step.at" class="progress-date">{{ time(step.at, true) }}</text>
          </view>
        </view>

        <view v-else-if="order.status === 'pending_payment' && !order.payment_pending_confirmation" class="hero-deadline">
          <text>付款截止 {{ time(order.expires_at) }}</text>
        </view>
      </view>

      <view v-if="error" class="inline-notice">
        <text>{{ error }}</text>
        <text class="notice-retry" @tap="load">重试 ›</text>
      </view>

      <!-- 卡片 2：本地免费自提核销卡 / 收货地址卡片 -->
      <view v-if="order.fulfillment_mode === 'pickup'" class="pickup-voucher-card surface-card">
        <view class="pickup-voucher-head">
          <view class="pickup-voucher-title-row">
            <text class="pickup-voucher-tag">本地免费自提</text>
            <text class="pickup-voucher-state" :class="{ verified: !!order.pickup_verified_at }">
              {{ order.pickup_verified_at ? '已核销提货' : order.status === 'paid' ? '待到点核销' : '付款后凭码提货' }}
            </text>
          </view>
          <text class="pickup-voucher-point">{{ order.pickup_point_name || '本地自提点' }}</text>
          <text v-if="order.pickup_point_address" class="pickup-voucher-addr">{{ order.pickup_point_address }}</text>
          <text v-if="order.pickup_hours" class="pickup-voucher-hours">取货时间：{{ order.pickup_hours }}</text>
          <text class="pickup-voucher-contact">提货人：{{ order.recipient_name }} · {{ maskedPhone }}</text>
          <text v-if="order.buyer_note" class="buyer-note">买家留言：{{ order.buyer_note }}</text>
        </view>
        <view v-if="order.pickup_code" class="pickup-code-box">
          <view class="pickup-code-copy">
            <text class="pickup-code-label">自提核销码</text>
            <text selectable class="pickup-code-val">{{ order.pickup_code }}</text>
          </view>
          <button class="copy-pill" aria-label="复制自提核销码" @tap="copy(order.pickup_code)">复制核销码</button>
        </view>
        <view v-if="pickupQrMatrix.length && order.status !== 'cancelled' && order.status !== 'expired'" class="pickup-qr-wrap">
          <view class="pickup-qr-frame" :class="{ 'pickup-qr-frame--used': !!order.pickup_verified_at }">
            <view class="pickup-qr-grid" aria-label="自提核销二维码">
              <view v-for="(row, rIdx) in pickupQrMatrix" :key="rIdx" class="pickup-qr-row">
                <view
                  v-for="(dark, cIdx) in row"
                  :key="cIdx"
                  class="pickup-qr-cell"
                  :class="{ 'pickup-qr-cell--dark': dark }"
                />
              </view>
            </view>
            <view v-if="order.pickup_verified_at" class="pickup-qr-mask">
              <text class="pickup-qr-mask-text">已核销</text>
            </view>
          </view>
          <text class="pickup-qr-hint">
            {{ order.pickup_verified_at ? '该自提凭证已完成核销提货' : '到点后出示此二维码或核销码，供商家扫码核销' }}
          </text>
        </view>
      </view>
      <button v-else class="address-panel surface-card" aria-label="查看收货信息" @tap="showAddress">
        <image class="addr-pin" src="/static/storefront/icons/region-pin-red.png" mode="aspectFit" aria-hidden="true" />
        <view class="address-info">
          <view class="address-head">
            <text class="addr-name">{{ order.recipient_name }}</text>
            <text class="addr-phone">{{ maskedPhone }}</text>
          </view>
          <text class="address-detail">{{ order.address_text }}</text>
          <text v-if="order.buyer_note" class="buyer-note">买家留言：{{ order.buyer_note }}</text>
        </view>
        <view class="chevron-right" aria-hidden="true" />
      </button>

      <!-- 卡片 3：店铺商品卡片 -->
      <view v-for="store in order.stores" :key="store.id" class="store-card surface-card">
        <view class="store-header">
          <view class="store-title">
            <image class="store-icon" src="/static/storefront/icons/pay-store.png" mode="aspectFit" aria-hidden="true" />
            <text class="store-name">{{ store.store_name }}</text>
            <view class="chevron-right chevron-right--sm" aria-hidden="true" />
          </view>
          <text class="store-state" :class="'tag-' + store.status">
            {{ trackable.includes(store) ? '包裹' + (trackable.indexOf(store) + 1) + ' · ' : '' }}{{ packageState(store) }}
          </text>
        </view>

        <view v-for="item in store.items" :key="item.id" class="product-row">
          <view class="product-thumb">
            <ProductCover :src="productImages[item.product_id] || null" :name="item.name" :emoji-size="42" style="display:block;width:100%;height:100%" />
          </view>
          <view class="product-main">
            <text class="product-name">{{ item.name }}</text>
            <text class="product-spec">{{ item.unit }}</text>
            <view v-if="item.trace_batches?.length || itemSale(store, item)" class="item-pills">
              <button
                v-if="item.trace_batches?.length"
                class="sale-pill"
                :aria-expanded="traceItem === item.id"
                @tap="traceItem = traceItem === item.id ? '' : item.id"
              >
                {{ traceItem === item.id ? '收起发货批次' : '查看发货批次' }}
              </button>
              <button v-if="itemSale(store, item)" class="sale-pill" @tap="showItemSale(store, item)">
                {{ shortSaleStatus(itemSale(store, item)) }} ›
              </button>
            </view>
            <view v-if="traceItem === item.id" class="shipped-batches">
              <view v-for="entry in item.trace_batches" :key="entry.id" class="shipped-batch">
                <text selectable class="batch-code">批次 {{ entry.code }} · {{ entry.quantity }} 件</text>
                <text class="batch-meta">{{ entry.origin }}</text>
                <text v-if="entry.harvested_on" class="batch-meta">采摘日期 {{ entry.harvested_on }}</text>
                <text class="batch-meta">{{ entry.growing }}</text>
              </view>
            </view>
          </view>
          <view class="product-price-row">
            <text class="product-price">¥{{ yuan(item.unit_price) }}</text>
            <text class="product-count">×{{ item.quantity }}</text>
          </view>
        </view>

        <view v-if="store.delivery_slot" class="local-delivery">
          <image class="clock-icon" src="/static/storefront/icons/region-clock-gray.png" mode="aspectFit" aria-hidden="true" />
          <text>预约配送 {{ deliveryWindowLabel(store.delivery_slot) }} · 北京时间</text>
        </view>
        <view v-if="store.receipt_due_at && store.status === 'shipped'" class="local-delivery">
          <image class="clock-icon" src="/static/storefront/icons/region-clock-gray.png" mode="aspectFit" aria-hidden="true" />
          <text>{{ store.after_sale_options.in_progress ? '售后处理中，已暂停自动收货' : '预计自动收货 ' + time(store.receipt_due_at) }}</text>
        </view>

        <view
          v-if="canApply(store) || store.after_sale_count || (trackable.length > 1 && trackable.includes(store)) || reviewableItems(order, store).length || (remindable.includes(store) && order.status === 'paid' && !demo) || extendable.includes(store)"
          class="package-actions"
        >
          <button v-if="remindable.includes(store) && order.status === 'paid' && !demo" class="detail-button outline sm" :disabled="!!actionId" @tap="followUp(store, 'remind')">催发货</button>
          <button v-if="extendable.includes(store)" class="detail-button outline sm" :disabled="!!actionId" @tap="followUp(store, 'extend')">延长收货</button>
          <button v-if="canApply(store)" class="detail-button outline sm" :disabled="!!actionId" @tap="openApplication(store)">申请售后</button>
          <button v-if="store.after_sale_count && !store.items.some(item => itemSale(store, item))" class="detail-button outline sm" @tap="revealSale(store)">售后记录</button>
          <button v-if="trackable.length > 1 && trackable.includes(store)" class="detail-button soft sm" @tap="openLogistics(store.id)">查看物流 ›</button>
          <button v-if="reviewableItems(order, store).length" class="detail-button soft sm" @tap="openReviews(store.id)">{{ reviewActionLabel(store.id) }}</button>
        </view>

        <!-- 内嵌展开的售后详情 -->
        <view v-if="activeSaleStoreId === store.id" :id="'after-sale-' + store.id" class="sale-section">
          <view class="section-mini-head">
            <text class="mini-title">退款 / 售后</text>
            <button class="plain-button" @tap="activeSaleStoreId = ''">收起</button>
          </view>
          <view v-if="!store.after_sales.length" class="sale-empty">
            <text>{{ canApply(store) ? '该店铺暂无售后记录。' : store.after_sale_options.in_progress ? '该店铺有售后正在处理。' : '暂无可申请售后的商品。' }}</text>
            <button v-if="canApply(store)" class="plain-button accent" @tap="openApplication(store)">申请售后</button>
          </view>
          <view v-for="sale in store.after_sales" :key="sale.id" class="after-sale-card">
            <view class="sale-head">
              <text class="sale-status">{{ saleStatus(sale) }}</text>
              <text class="sale-amount">¥{{ yuan(sale.requested_amount) }}</text>
            </view>
            <view v-for="item in sale.items" :key="item.order_item_id" class="sale-line">
              <text>{{ item.name }} ×{{ item.quantity }}{{ item.unit }}</text>
              <text>¥{{ yuan(item.amount) }}</text>
            </view>
            <text v-if="sale.scope === 'whole_order'" class="sale-item-meta">整笔店铺订单退款</text>
            <text v-if="sale.points_return" class="sale-item-meta">抵扣积分 {{ sale.points_return }} 分按原有效期返还</text>
            <view class="sale-line"><text>申请原因</text><text>{{ sale.reason }}</text></view>
            <view v-if="sale.review_note" class="sale-line"><text>审核意见</text><text>{{ sale.review_note }}</text></view>
            <view v-if="sale.refund" class="refund-progress">
              <text class="refund-progress-title">{{ refundState(sale.refund.status) }}</text>
              <text selectable class="mono-text">退款单号 {{ sale.refund.out_refund_no }}</text>
              <text v-if="sale.refund.verified_at">{{ order.payment_method === 'wallet' ? '储值原路退回到账' : '微信确认' }} {{ time(sale.refund.verified_at) }}</text>
              <text v-if="sale.refund.exception_code" class="refund-warning">平台正在核查退款</text>
            </view>
            <view v-for="step in sale.events" :key="step.id" class="sale-history">
              <text class="history-point" />
              <view class="history-copy"><text>{{ saleEvent(step.action) }}</text><text class="history-time">{{ time(step.created_at) }}</text></view>
            </view>
            <button class="history-more" @tap="openSale(store.id, sale.id)">查看售后进度 ›</button>
          </view>
          <button v-if="store.after_sale_count > store.after_sales.length" class="history-more" :disabled="!!actionId" @tap="loadMoreSales(store)">查看更多售后</button>
        </view>
      </view>

      <!-- 卡片 4：物流信息预览卡片 -->
      <view v-if="logisticsStore" id="order-logistics" class="logistics-card surface-card">
        <view class="card-heading">
          <text class="card-heading-title">物流信息</text>
          <view class="heading-right">
            <button v-if="trackable.length > 1" class="plain-button parcel-picker" @tap="chooseStore(trackable, '选择包裹', selectLogistics)">
              {{ logisticsStore.store_name }} ⌄
            </button>
            <button class="plain-button" @tap="openLogistics(logisticsStore.id)">查看完整物流 ›</button>
          </view>
        </view>

        <view v-if="logisticsStore.shipping_carrier || logisticsStore.shipping_tracking" class="logistics-meta">
          <text class="logistics-carrier">
            {{ [logisticsStore.shipping_carrier, logisticsStore.shipping_tracking].filter(Boolean).join(' · ') }}
          </text>
          <button
            v-if="logisticsStore.shipping_tracking"
            class="copy-pill"
            aria-label="复制运单号"
            @tap="copy(logisticsStore.shipping_tracking)"
          >复制</button>
        </view>

        <view v-if="logisticsStore.logistics.length" class="track-timeline">
          <view v-for="(step, i) in visibleLogistics" :key="step.id" class="track-step" :class="{ latest: i === 0 }">
            <view class="track-axis">
              <view class="track-dot" />
              <view v-if="i < visibleLogistics.length - 1" class="track-line" />
            </view>
            <view class="track-content">
              <text class="track-desc">{{ step.description }}</text>
              <text class="track-meta">{{ time(step.created_at, true) }}</text>
            </view>
          </view>
        </view>
        <text v-else class="track-empty">暂无配送节点，商家录入后会显示在这里。</text>
      </view>

      <!-- 卡片 5：费用明细卡片 -->
      <view class="summary-card surface-card">
        <text class="card-heading-title summary-title">费用明细</text>
        <view class="summary-row"><text class="sum-key">商品总额</text><text class="sum-val">¥{{ yuan(goodsAmount) }}</text></view>
        <view class="summary-row"><text class="sum-key">配送费</text><text class="sum-val">¥{{ yuan(deliveryAmount) }}</text></view>
        <view v-if="discountAmount > 0 || order.coupon_discount" class="summary-row">
          <text class="sum-key">优惠券抵扣</text>
          <text class="sum-val accent">-¥{{ yuan((order.coupon_discount || 0) / 100 + discountAmount) }}</text>
        </view>
        <view v-if="order.points_applied" class="summary-row">
          <text class="sum-key">积分抵扣（{{ order.points_applied }} 积分）</text>
          <text class="sum-val accent">-¥{{ yuan(order.points_applied / 100) }}</text>
        </view>
        <view v-if="order.wallet_applied_cents" class="summary-row">
          <text class="sum-key">储值余额抵扣</text>
          <text class="sum-val accent">-¥{{ yuan(order.wallet_applied_cents / 100) }}</text>
        </view>
        <view v-if="refundAmount > 0" class="summary-row">
          <text class="sum-key">已退款</text>
          <text class="sum-val accent">-¥{{ yuan(refundAmount) }}</text>
        </view>
        <view class="summary-total">
          <text class="total-label">{{ order.status === 'paid' ? '订单实付' : order.status === 'pending_payment' ? (order.wallet_applied_cents ? '剩余现金应付' : '应付金额') : '订单金额' }}</text>
          <text class="total-amount">¥{{ yuan(order.status === 'pending_payment' && order.cash_payable_amount != null ? order.cash_payable_amount : order.total_amount) }}</text>
        </view>
        <view v-if="refundAmount > 0" class="summary-row refund-net">
          <text class="sum-key">扣除退款后</text>
          <text class="sum-val">¥{{ yuan(netPaymentAmount) }}</text>
        </view>
      </view>

      <!-- 卡片 6：订单信息卡片 -->
      <view class="summary-card surface-card">
        <view class="card-heading">
          <text class="card-heading-title">订单信息</text>
        </view>
        <view class="order-meta">
          <text class="meta-key">订单编号</text>
          <view class="meta-inline">
            <text class="meta-val mono-text">{{ order.id }}</text>
            <button class="copy-pill" aria-label="复制订单编号" @tap="copy(order.id)">复制</button>
          </view>
        </view>
        <view class="order-meta"><text class="meta-key">下单时间</text><text class="meta-val mono-text">{{ time(order.created_at) }}</text></view>
        <view v-if="order.paid_at" class="order-meta"><text class="meta-key">付款时间</text><text class="meta-val mono-text">{{ time(order.paid_at) }}</text></view>
        <view v-if="order.payment_method" class="order-meta">
          <text class="meta-key">支付方式</text>
          <text class="meta-val">{{ order.payment_method === 'wallet' ? '储值卡余额支付' : order.payment_method === 'wallet_wechat' ? '储值余额 + 微信支付' : '微信支付' }}</text>
        </view>
        <view v-if="order.fulfillment_mode === 'pickup'" class="order-meta">
          <text class="meta-key">履约方式</text>
          <text class="meta-val">本地免费自提（{{ order.pickup_point_name || '自提点' }}）</text>
        </view>
      </view>
    </view>

    <!-- 底部固定操作栏 -->
    <view v-if="order" class="detail-dock">
      <button v-if="order.status === 'pending_payment' && !order.payment_pending_confirmation" class="detail-button outline" :disabled="!!actionId" @tap="cancelPending">取消订单</button>
      <button v-if="canRequestSale.length" class="detail-button outline" :disabled="!!actionId" @tap="chooseStore(canRequestSale, '选择售后店铺', openApplication)">申请售后</button>
      <button v-else-if="storesWithSales.length" class="detail-button outline" @tap="chooseStore(storesWithSales, '选择售后店铺', revealSale)">查看售后</button>
      <button v-if="!demo && order.status !== 'pending_payment'" class="detail-button outline" :disabled="!!actionId || reordering" @tap="reorderThisOrder">{{ reordering ? '加入中…' : '再来一单' }}</button>
      <button v-if="trackable.length" class="detail-button" :class="receivable.length || reviewable.length ? 'outline' : 'solid'" @tap="openLogistics()">查看物流</button>
      <button v-if="receivable.length" class="detail-button solid" :disabled="!!actionId" @tap="chooseStore(receivable, '选择已收到的包裹', store => confirm(store.id))">确认收货</button>
      <button v-else-if="reviewable.length" class="detail-button solid" @tap="chooseStore(reviewable, '选择评价店铺', store => openReviews(store.id))">
        {{ reviewable.every(store => reviewActionLabel(store.id) === '查看评价') ? '查看评价' : '去评价' }}
      </button>
      <button v-else-if="order.status === 'pending_payment'" class="detail-button solid" @tap="openPayment">
        {{ paymentEnabled && !order.payment_pending_confirmation ? '去支付' : '查看支付状态' }}
      </button>
      <button v-else-if="!trackable.length" class="detail-button solid" :disabled="loading" @tap="load">刷新订单</button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { onLoad, onPullDownRefresh, onShow } from '@dcloudio/uni-app'
import { cancelOrder, fetchOrder, fetchAfterSales, confirmDelivery, deliveryWindowLabel, extendDeliveryReceipt, paymentCapabilities, remindShipment, token, type AfterSaleRequest, type ConsumerOrder, type OrderItem, type StoreOrder } from '@/services/consumer'
import { DEMO_REVIEW_OWNER, reviewableItems, reviewFormUrl, reviewedIds } from '@/services/reviews'
import { afterSaleApplyUrl, caseUrl, hasRefundOption as canApply } from '@/services/after-sale-ui'
import { paymentPageUrl } from '@/services/order-payment'
import { chooseLogisticsStore, logisticsTimeline, orderLinkUnavailable, orderLogisticsUrl, returnToOrderList } from '@/services/order-logistics'
import { returnToInbox } from '@/services/notifications'
import { detailPreviewId, makeDetailPreview, orderPreviewEnabled } from '@/services/order-list-demo'
import { fetchProduct, yuan, type Product } from '@/services/api'
import { addReorderedProducts } from '@/services/cart'
import ProductCover from '@/components/ProductCover.vue'
import { storefrontPhotos } from '@/services/storefront-media'
import { generateQrMatrix } from '@/utils/qrcode'

const navTop = ref(0)
const navHeight = ref(44)
// #ifdef MP-WEIXIN
function measureNav() {
  const info = typeof uni.getWindowInfo === 'function' ? uni.getWindowInfo() : uni.getSystemInfoSync()
  const capsule = uni.getMenuButtonBoundingClientRect()
  navTop.value = info.statusBarHeight || 0
  const valid = capsule.width > 0 && capsule.top >= navTop.value
  navHeight.value = valid ? Math.max(44, capsule.height + 2 * (capsule.top - navTop.value)) : 44
}
measureNav()
onMounted(() => uni.onWindowResize?.(measureNav))
onUnmounted(() => uni.offWindowResize?.(measureNav))
// #endif

const orderId = ref('')
let focus: { section: 'logistics' | 'after-sale'; storeId: string } | undefined
const demo = ref(false)
const paymentEnabled = ref(false)
const paymentChecked = ref(false)
const reviewed = ref(new Set<string>())
const activeSaleStoreId = ref('')
const logisticsStoreId = ref('')
const loading = ref(false)
const error = ref('')
const inactiveLink = ref(false)
const fromInbox = ref(false)
const needsLogin = ref(false)
let resumeAfterLogin = false
const actionId = ref('')
const reordering = ref(false)
const order = ref<ConsumerOrder | null>(null)
const traceItem = ref('')
const productImages = ref<Record<string, string | null>>({})
const resolvedProductIds = new Set<string>()
const fetchingProductIds = new Set<string>()

async function loadProductImages(value: ConsumerOrder) {
  const ids = [...new Set(value.stores.flatMap(store => store.items.map(item => item.product_id)))].slice(0, 30)
  for (const id of ids) {
    if (resolvedProductIds.has(id) || fetchingProductIds.has(id)) continue
    fetchingProductIds.add(id)
    void fetchProduct(id).then(product => {
      productImages.value = { ...productImages.value, [id]: storefrontPhotos(product)[0] || null }
    }).catch(() => {
      productImages.value = { ...productImages.value, [id]: null }
    }).finally(() => {
      fetchingProductIds.delete(id)
      resolvedProductIds.add(id)
    })
  }
}

const stores = computed(() => order.value?.stores || [])
const receivable = computed(() => stores.value.filter(store => store.status === 'shipped'))
const trackable = computed(() => stores.value.filter(store => store.status === 'shipped' || store.status === 'completed'))
const waiting = computed(() => stores.value.filter(store => store.status === 'awaiting_fulfillment' && !store.after_sale_options.fulfillment_skipped))
const remindable = computed(() => waiting.value.filter(store => !store.after_sale_options.in_progress))
const extendable = computed(() => receivable.value.filter(store => !store.after_sale_options.in_progress && !store.receipt_extended_at
  && !!store.receipt_due_at && Date.parse(store.receipt_due_at) > Date.now()))
const canRequestSale = computed(() => stores.value.filter(canApply))
const storesWithSales = computed(() => stores.value.filter(store => store.after_sale_count > 0))
const reviewable = computed(() => {
  const value = order.value
  return value ? stores.value.filter(store => reviewableItems(value, store).length > 0) : []
})
const hasCompletedStore = computed(() => stores.value.some(store => store.status === 'completed'))
const logisticsStore = computed(() => chooseLogisticsStore(trackable.value, logisticsStoreId.value))
const visibleLogistics = computed(() => logisticsStore.value ? logisticsTimeline(logisticsStore.value).slice(0, 2) : [])
const cents = (value?: string | null) => Math.round(Number(value || 0) * 100)
const goodsCents = computed(() => stores.value.reduce((sum, store) => sum + cents(store.subtotal_amount), 0))
const deliveryCents = computed(() => stores.value.reduce((sum, store) => sum + cents(store.delivery_fee), 0))
const totalCents = computed(() => cents(order.value?.total_amount))
const refundCents = computed(() => cents(order.value?.refund_amount))
const goodsAmount = computed(() => (goodsCents.value + (order.value?.points_applied || 0) + (order.value?.coupon_discount || 0)) / 100)
const deliveryAmount = computed(() => deliveryCents.value / 100)
const discountAmount = computed(() => Math.max(0, goodsCents.value + deliveryCents.value - totalCents.value) / 100)
const refundAmount = computed(() => refundCents.value / 100)
const netPaymentAmount = computed(() => Math.max(0, totalCents.value - refundCents.value) / 100)
const maskedPhone = computed(() => {
  const phone = order.value?.recipient_phone || ''
  return phone.length >= 8 ? phone.slice(0, 3) + '****' + phone.slice(-4) : phone
})
const pickupQrMatrix = computed<boolean[][]>(() => {
  const code = order.value?.pickup_code?.trim()
  if (!code || order.value?.fulfillment_mode !== 'pickup') return []
  try {
    return generateQrMatrix(code)
  } catch {
    return []
  }
})

const hero = computed(() => {
  if (order.value?.status === 'pending_payment' && order.value.payment_pending_confirmation) {
    return { title: '支付结果待确认', description: '系统正在核对付款结果，可查看并刷新支付状态', icon: 'clock' }
  }
  if (order.value?.status === 'pending_payment') return { title: '待支付', description: '请在付款截止前完成支付', icon: 'refund' }
  if (order.value?.status === 'cancelled') return { title: '订单已取消', description: '这笔订单已关闭', icon: 'doc' }
  if (order.value?.status === 'expired') return { title: '付款已超时', description: '订单已超过付款期限', icon: 'clock' }
  if (receivable.value.length) return {
    title: '待收货',
    description: waiting.value.length ? '部分包裹已发货，其余商品待发货' : '包裹正在配送中，请耐心等待',
    icon: 'truck',
  }
  if (waiting.value.length) return { title: '待发货', description: '商家正在准备商品', icon: 'store' }
  if (trackable.value.length) return { title: '已完成', description: '已收货，可查看配送及售后记录', icon: 'shield' }
  if (stores.value.length && stores.value.every(store => store.after_sale_options.fulfillment_skipped))
    return { title: '已退款', description: '商品无需发货，可查看售后记录', icon: 'refund' }
  return { title: '已付款', description: '可在下方查看订单信息', icon: 'doc' }
})

const heroSvg = computed(() => {
  if (hero.value.icon === 'truck') return '/static/storefront/icons/auth-benefit-truck.png'
  if (hero.value.icon === 'shield') return '/static/storefront/icons/auth-benefit-shield.png'
  if (hero.value.icon === 'store') return '/static/storefront/icons/pay-store.png'
  if (hero.value.icon === 'clock') return '/static/storefront/icons/region-clock-gray.png'
  if (hero.value.icon === 'doc') return '/static/storefront/icons/as-doc-red.png'
  return '/static/storefront/icons/as-refund-red.png'
})

const transitEvents = ['picked_up', 'in_transit', 'out_for_delivery', 'delivery_attempted']
function transitAt(store: StoreOrder) { return logisticsTimeline(store).find(row => transitEvents.includes(row.event_type))?.created_at }
function progressTime(values: (string | null | undefined)[], latest = false) {
  const present = values.filter((value): value is string => !!value && Number.isFinite(Date.parse(value)))
  present.sort((a, b) => Date.parse(a) - Date.parse(b))
  return latest ? present[present.length - 1] : present[0]
}
const progress = computed(() => {
  if (!order.value || hero.value.title === '已退款') return []
  const completed = hero.value.title === '已完成'
  const shippedAt = progressTime(trackable.value.map(store => store.shipped_at))
  const transit = progressTime(receivable.value.map(transitAt), true)
  return [
    { label: '已付款', state: 'done', at: order.value.paid_at || order.value.created_at },
    { label: '已发货', state: !trackable.value.length ? 'next' : transit || completed ? 'done' : 'current', at: shippedAt },
    { label: '运输中', state: completed ? 'done' : transit ? 'current' : 'next', at: transit },
    {
      label: completed ? '已收货' : '待收货',
      state: completed ? 'done' : 'next',
      at: completed ? progressTime(trackable.value.map(store => store.completed_at), true) : undefined,
    },
  ]
})

function packageState(store: StoreOrder) {
  if (store.after_sale_options.fulfillment_skipped) return '无需发货'
  if (store.status === 'shipped') return transitAt(store) ? '运输中' : '已发货'
  const labels: Record<string, string> = { pending_payment: '待支付', cancelled: '已取消', expired: '已关闭', awaiting_fulfillment: '待发货', completed: '已收货' }
  return labels[store.status] || store.status
}
function itemSale(store: StoreOrder, item: OrderItem) {
  return store.after_sales.find(sale => sale.scope === 'whole_order' || sale.items.some(line => line.order_item_id === item.id))
}
function shortSaleStatus(sale?: AfterSaleRequest) {
  if (!sale) return ''
  if (sale.funds_settled) return '已退款'
  if (sale.refund) return ({ submitting: '退款提交中', processing: '退款中', closed: '退款已关闭', abnormal: '退款待处理', verification_required: '退款核查中' } as Record<string, string>)[sale.refund.status] || '查看退款'
  return saleStatus(sale)
}
function showItemSale(store: StoreOrder, item: OrderItem) {
  const sale = itemSale(store, item)
  if (sale && !demo.value) openSale(store.id, sale.id)
  else void revealSale(store)
}
function chooseStore(options: StoreOrder[], title: string, action: (store: StoreOrder) => void) {
  if (options.length === 1) return action(options[0])
  if (!options.length) return
  const shown = options.length > 6 ? options.slice(0, 5) : options
  uni.showActionSheet({
    alertText: title,
    itemList: [...shown.map(store => store.store_name), ...(shown.length < options.length ? ['更多店铺'] : [])],
    success: result => {
      const store = shown[result.tapIndex]
      if (store) action(store)
      else if (options.length > shown.length) chooseStore(options.slice(shown.length), title, action)
    },
  })
}
function scrollTo(selector: string) {
  return nextTick(() => {
    const query = uni.createSelectorQuery()
    query.select(selector).boundingClientRect()
    query.select('.detail-nav').boundingClientRect()
    query.selectViewport().scrollOffset(() => {})
    query.exec(([target, header, viewport]) => {
      if (target && viewport) uni.pageScrollTo({ scrollTop: Math.max(0, target.top + viewport.scrollTop - (header?.height || 0) - 8), duration: 220 })
    })
  })
}
function selectLogistics(store: StoreOrder) { logisticsStoreId.value = store.id }
function openLogistics(id?: string) {
  if (order.value) uni.navigateTo({ url: orderLogisticsUrl(orderId.value, id || logisticsStore.value?.id) })
}
function revealSale(store: StoreOrder) {
  activeSaleStoreId.value = store.id
  return scrollTo('#after-sale-' + store.id)
}
function showAddress() {
  if (!order.value) return
  uni.showModal({ title: '收货信息', content: [order.value.recipient_name + '  ' + maskedPhone.value, order.value.address_text].join('\n'), showCancel: false })
}
function copy(value: string) { uni.setClipboardData({ data: value }) }
function reviewActionLabel(id: string) {
  const store = stores.value.find(row => row.id === id)
  const items = order.value && store ? reviewableItems(order.value, store) : []
  return items.length && items.every(item => item.review_submitted || reviewed.value.has(item.id)) ? '查看评价' : '去评价'
}

function refundState(value: string) {
  return ({
    submitting: '平台已创建退款单，待提交结果',
    processing: '微信退款处理中',
    succeeded: '微信已确认退款成功',
    closed: '退款已关闭',
    abnormal: '退款异常，平台待处理',
    verification_required: '退款结果不确定，平台核查中',
  } as Record<string, string>)[value] || value
}
function saleStatus(sale: AfterSaleRequest) {
  if (sale.refund) return refundState(sale.refund.status)
  return {
    requested: '商家审核中', awaiting_return: '待寄回商品', return_in_transit: '待商家签收',
    return_received: '商家签收 · 待验货', approved_pending_refund: '审核通过 · 待退款', rejected: '审核未通过',
  }[sale.status]
}
function saleEvent(value: string) {
  return ({
    requested: '发起售后申请', awaiting_return: '商家同意退货', return_in_transit: '买家提交寄回运单',
    return_received: '商家已签收', approved_pending_refund: '商家审核同意', rejected: '商家驳回申请',
  } as Record<string, string>)[value] || value
}
async function loadMoreSales(store: StoreOrder) {
  if (actionId.value) return
  actionId.value = store.id
  try {
    const history = await fetchAfterSales(store.id, store.after_sales.length)
    const seen = new Set(store.after_sales.map(sale => sale.id))
    store.after_sales.push(...history.items.filter(sale => !seen.has(sale.id)))
    store.after_sale_count = history.total
  } catch (e) {
    uni.showToast({ title: e instanceof Error ? e.message : '读取售后失败', icon: 'none' })
  } finally { actionId.value = '' }
}
function time(value: string, short = false) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '时间待更新'
  const timestamp = new Date(date.getTime() + 8 * 60 * 60 * 1000).toISOString().slice(0, 16).replace('T', ' ')
  return short ? timestamp.slice(5) : timestamp
}
async function load() {
  if (demo.value || !orderId.value || loading.value) return
  const account = token()
  needsLogin.value = !account
  inactiveLink.value = false
  if (needsLogin.value) {
    order.value = null
    error.value = '登录后可查看自己的订单和配送进度。'
    return
  }
  loading.value = true
  error.value = ''
  try {
    const nextOrder = await fetchOrder(orderId.value)
    if (account !== token()) { order.value = null; error.value = '登录状态已更新，请重新加载'; return }
    order.value = nextOrder
    void loadProductImages(nextOrder)
    if (nextOrder.status === 'pending_payment' && !paymentChecked.value) {
      void paymentCapabilities().then(result => {
        if (account === token()) { paymentEnabled.value = result.wechat_pay_enabled; paymentChecked.value = true }
      }).catch(() => {})
    }
    await showFocusedSection(nextOrder)
  } catch (e) {
    if (account !== token()) {
      order.value = null
      needsLogin.value = !token()
      error.value = needsLogin.value ? '登录已过期，请重新登录。' : '账号已切换，请重新加载。'
    } else if (orderLinkUnavailable(e)) {
      order.value = null
      inactiveLink.value = true
      error.value = '这笔订单暂不可查看，可到订单列表查找最新订单。'
    } else error.value = order.value ? '刷新失败，仍显示上次获取的订单。' : '暂时无法读取订单，请稍后重试。'
  } finally { loading.value = false }
}
async function showFocusedSection(value: ConsumerOrder) {
  const target = focus
  focus = undefined
  if (!target) return
  const targetStore = value.stores.find(store => store.id === target.storeId)
  if (!targetStore) return
  if (target.section === 'after-sale') await revealSale(targetStore)
  else if (trackable.value.some(store => store.id === targetStore.id)) {
    selectLogistics(targetStore)
    await scrollTo('#order-logistics')
  }
}
function openReviews(storeOrderId: string) {
  uni.navigateTo({ url: reviewFormUrl(orderId.value, storeOrderId) })
}
function openSale(storeOrderId: string, saleId: string) {
  if (demo.value) return uni.showToast({ title: '当前为售后演示记录', icon: 'none' })
  uni.navigateTo({ url: caseUrl(orderId.value, storeOrderId, saleId) })
}
function back() {
  uni.navigateBack({ delta: 1, fail: fromInbox.value ? returnToInbox : returnToOrderList })
}
function login() {
  resumeAfterLogin = true
  uni.navigateTo({ url: '/pages/auth/login' })
}
function openApplication(store: StoreOrder) {
  if (!actionId.value && canApply(store))
    uni.navigateTo({ url: afterSaleApplyUrl(orderId.value, store.id) })
}
async function followUp(store: StoreOrder, action: 'remind' | 'extend') {
  if (actionId.value || demo.value) return
  const session = token()
  actionId.value = store.id
  try {
    if (action === 'remind') {
      const result = await remindShipment(store.id)
      if (session === token()) uni.showToast({ title: result.status === 'already_reminded' ? '24 小时内已提醒' : '已提醒商家', icon: 'none' })
    } else {
      const result = await extendDeliveryReceipt(store.id)
      if (session === token()) uni.showModal({ title: '已延长收货', content: '新的自动收货时间 ' + time(result.receipt_due_at), showCancel: false })
    }
    if (session === token()) await load()
  } catch (reason) {
    if (session === token()) uni.showToast({ title: reason instanceof Error ? reason.message : '操作未完成，请重试', icon: 'none' })
  } finally { actionId.value = '' }
}
function confirm(id: string) {
  if (actionId.value) return
  uni.showModal({
    title: '确认收货',
    content: '请确认已收到这家店铺的商品。确认后会记录收货时间。',
    confirmText: '确认收货',
    cancelText: '取消',
    success: async result => {
      if (!result.confirm || actionId.value) return
      if (demo.value) return uni.showToast({ title: '演示订单未变更收货状态', icon: 'none' })
      actionId.value = id
      try {
        await confirmDelivery(id)
        uni.showToast({ title: '已确认收货', icon: 'success' })
        await load()
      } catch (e) {
        uni.showToast({ title: e instanceof Error ? e.message : '操作失败', icon: 'none', duration: 3000 })
      } finally { actionId.value = '' }
    },
  })
}
function cancelPending() {
  if (actionId.value || demo.value || order.value?.status !== 'pending_payment' || order.value.payment_pending_confirmation) return
  uni.showModal({
    title: '取消订单', content: '确认取消这笔待支付订单？', confirmText: '取消订单', cancelText: '返回',
    success: async result => {
      if (!result.confirm || actionId.value) return
      actionId.value = orderId.value
      try {
        await cancelOrder(orderId.value)
        await load()
      } catch (e) {
        uni.showToast({ title: e instanceof Error ? e.message : '暂时无法取消订单', icon: 'none' })
        await load()
      } finally { actionId.value = '' }
    },
  })
}
function openPayment() { if (order.value) uni.navigateTo({ url: paymentPageUrl(order.value.id) }) }
async function reorderThisOrder() {
  if (!order.value || reordering.value || demo.value) return
  reordering.value = true
  try {
    const qtyByKey = new Map<string, { productId: string; specId: string | null; quantity: number }>()
    for (const store of order.value.stores) {
      for (const item of store.items) {
        const specId = item.spec_id || null
        const key = `${item.product_id}:${specId || ''}`
        const prev = qtyByKey.get(key)
        qtyByKey.set(key, {
          productId: item.product_id,
          specId,
          quantity: (prev?.quantity || 0) + item.quantity,
        })
      }
    }
    const entries = [...qtyByKey.values()]
    const uniqueIds = [...new Set(entries.map(e => e.productId))]
    const fetched = await Promise.allSettled(uniqueIds.map(id => fetchProduct(id)))
    const productMap = new Map<string, Product>()
    uniqueIds.forEach((id, idx) => {
      const r = fetched[idx]
      if (r.status === 'fulfilled') productMap.set(id, r.value)
    })
    const ready: { product: Product; quantity: number; specId?: string | null }[] = []
    let skippedSpecCount = 0
    for (const entry of entries) {
      const prod = productMap.get(entry.productId)
      if (!prod) continue
      const activeSpecs = (prod.specs || []).filter(s => s.is_active)
      if (entry.specId) {
        const matchedSpec = activeSpecs.find(s => s.id === entry.specId && s.stock_quantity > 0)
        if (matchedSpec) {
          ready.push({ product: prod, quantity: entry.quantity, specId: matchedSpec.id })
        } else {
          skippedSpecCount += 1
        }
      } else if (activeSpecs.length > 0) {
        skippedSpecCount += 1
      } else if (prod.stock_quantity > 0) {
        ready.push({ product: prod, quantity: entry.quantity })
      }
    }
    if (!ready.length) {
      uni.showToast({
        title: skippedSpecCount ? '原规格已调整，请在商品页重新选择规格' : '原订单商品暂已下架或无货',
        icon: 'none',
        duration: 2400,
      })
      return
    }
    await addReorderedProducts(ready)
    uni.showToast({
      title: skippedSpecCount
        ? `已加购 ${ready.length} 件，另有 ${skippedSpecCount} 件规格已调整需重选`
        : ready.length < entries.length
          ? `已加购 ${ready.length} 件可售商品`
          : '已加入购物车',
      icon: 'success',
      duration: 2200,
    })
    uni.navigateTo({ url: '/pages/cart/index' })
  } catch {
    uni.showToast({ title: '加入购物车失败，请重试', icon: 'none' })
  } finally {
    reordering.value = false
  }
}

onLoad(options => {
  orderId.value = String(options?.id || '')
  fromInbox.value = options?.from === 'inbox'
  if ((options?.focus === 'logistics' || options?.focus === 'after-sale') && typeof options?.store === 'string')
    focus = { section: options.focus, storeId: options.store }
  demo.value = orderPreviewEnabled && orderId.value === detailPreviewId
  if (demo.value) {
    const preview = makeDetailPreview()
    order.value = preview.order
    productImages.value = preview.images
    if (focus?.section === 'logistics') logisticsStoreId.value = focus.storeId
    return
  }
  if (!orderId.value) {
    inactiveLink.value = true
    error.value = '缺少订单编号，请从订单列表重新打开。'
  } else void load()
})
onShow(() => {
  reviewed.value = demo.value ? reviewedIds(DEMO_REVIEW_OWNER) : new Set()
  if (demo.value && order.value) void showFocusedSection(order.value)
  else if (orderId.value && (order.value || resumeAfterLogin)) void load()
  resumeAfterLogin = false
})
onPullDownRefresh(async () => { try { await load() } finally { uni.stopPullDownRefresh() } })
</script>

<style scoped src="./detail.css"></style>
