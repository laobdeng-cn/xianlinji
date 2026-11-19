<template>
  <view class="detail-page">
    <view v-if="loading && !order" class="loading-view">
      <view class="skeleton-card"></view>
      <view class="skeleton-card compact"></view>
      <text>正在同步订单最新状态…</text>
    </view>
    <view v-else-if="error && !order" class="error-panel">
      <view class="error-symbol">!</view>
      <text class="error-title">暂时无法获取订单</text>
      <text class="error-message">{{ error }}</text>
      <view class="retry-button" @tap="load">重新加载</view>
    </view>
    <view v-else-if="order">
      <view class="status-hero" :class="'hero-' + order.status">
        <view class="hero-text">
          <text class="hero-eyebrow">ORDER STATUS</text>
          <text class="hero-title">{{ state(order.status) }}</text>
          <text class="hero-desc">{{ statusDescription(order.status) }}</text>
        </view>
        <view class="hero-symbol">{{ statusSymbol(order.status) }}</view>
        <view class="hero-bottom"><text>创建于 {{ time(order.created_at) }}</text><text v-if="loading">同步中…</text><text v-else>服务端订单状态</text></view>
      </view>
      <view v-if="error" class="inline-notice">{{ error }} <text @tap="load">重试 ›</text></view>

      <view class="address-panel surface-card">
        <view class="location-mark">⌖</view>
        <view class="address-info">
          <view class="address-head"><text class="recipient">{{ order.recipient_name }}</text><text class="phone">{{ order.recipient_phone }}</text></view>
          <text class="address-detail">{{ order.address_text }}</text>
          <text v-if="order.buyer_note" class="buyer-note">买家留言：{{ order.buyer_note }}</text>
        </view>
      </view>

      <view class="section-head"><text class="section-title">商品清单</text><text class="section-aside">共 {{ itemCount }} 件商品</text></view>
      <view v-for="store in order.stores" :key="store.id" class="store-card surface-card">
        <view class="store-header">
          <view class="store-title"><view class="store-logo">❧</view><text>{{ store.store_name }}</text></view>
          <view class="store-state" :class="'tag-' + store.status">{{ state(store.status) }}</view>
        </view>

        <view v-for="item in store.items" :key="item.id" class="product-row">
          <view class="product-thumb"><ProductCover :src="productImages[item.product_id] || null" :name="item.name" :emoji-size="56" style="display:block;width:100%;height:100%"/></view>
          <view class="product-main">
            <text class="product-name">{{ item.name }}</text>
            <text class="product-spec">{{ item.unit }} · 本地好物</text>
            <view class="product-price-row">
              <text class="product-price">¥{{ yuan(item.unit_price) }}</text>
              <text class="product-count">× {{ item.quantity }}</text>
            </view>
          </view>
        </view>
        <view class="store-subtotal"><text>店铺小计</text><text>¥{{ yuan(store.subtotal_amount) }}</text></view>

        <view class="store-divider"></view>
        <view class="section-mini-head"><view class="mini-heading"><text class="mini-icon">◉</text><text>配送进度</text></view><text class="mini-count">{{ (store.logistics || []).length }} 条记录</text></view>
        <view v-if="store.shipping_tracking" class="shipping-code">
          <view><text class="shipping-caption">配送方式</text><text>{{ store.shipping_carrier || '商家配送' }}</text></view>
          <view><text class="shipping-caption">运单号</text><text selectable>{{ store.shipping_tracking }}</text></view>
        </view>

        <view v-if="!store.logistics?.length" class="tracking-empty">
          <view class="tracking-empty-icon">📦</view>
          <view class="tracking-empty-copy"><text>{{ trackingEmptyTitle(store.status) }}</text><text>物流进度以商家录入记录为准</text></view>
        </view>
        <view v-else class="track-timeline">
          <view v-for="(step, i) in timeline(store)" :key="step.id" class="track-step">
            <view class="track-axis"><view class="track-dot" :class="{ 'latest-dot': i === 0 }"></view><view v-if="i !== timeline(store).length - 1" class="track-line"></view></view>
            <view class="track-content">
              <text class="track-desc">{{ step.description }}</text>
              <text class="track-meta">{{ time(step.created_at) }} · {{ step.source === 'customer_confirmation' ? '本人确认' : '商家记录' }}</text>
            </view>
          </view>
        </view>
        <view class="tracking-disclaimer">提示：当前为商家提供的履约记录，非快递公司实时轨迹。</view>
        <view v-if="store.status === 'shipped'" class="confirm-receipt" :class="{ 'action-disabled': !!actionId }" @tap="confirm(store.id)">确认已收到商品</view>

        <view class="store-divider"></view>
        <view class="section-mini-head"><view class="mini-heading"><text class="mini-icon after-icon">↺</text><text>退款 / 售后</text></view><text class="mini-count">按店铺子订单处理</text></view>
        <view v-if="store.after_sale" class="after-sale-card">
          <view class="sale-head"><text class="sale-status" :class="'sale-' + store.after_sale.status">{{ saleState(store.after_sale.status) }}</text><text class="sale-amount">¥{{ yuan(store.after_sale.requested_amount) }}</text></view>
          <view class="sale-line"><text>申请原因</text><text>{{ store.after_sale.reason }}</text></view>
          <view v-if="store.after_sale.review_note" class="sale-line"><text>审核意见</text><text>{{ store.after_sale.review_note }}</text></view>
          <view v-if="store.after_sale.refund" class="refund-progress">
            <text class="refund-progress-title">{{ refundState(store.after_sale.refund.status) }}</text>
            <text>退款金额：¥{{ yuan(store.after_sale.refund.amount) }}</text>
            <text selectable>退款单号：{{ store.after_sale.refund.out_refund_no }}</text>
            <text v-if="store.after_sale.refund.verified_at">微信确认：{{ time(store.after_sale.refund.verified_at) }}</text>
            <text v-if="store.after_sale.refund.exception_code" class="refund-warning">平台核查中：{{ store.after_sale.refund.exception_code }}</text>
          </view>
          <view v-else-if="store.after_sale.status === 'approved_pending_refund'" class="refund-progress"><text>商家已同意售后，等待平台发起退款</text></view>
          <view v-for="step in store.after_sale.events" :key="step.id" class="sale-history">
            <text class="history-point"></text><view><text>{{ saleEvent(step.action) }}</text><text>{{ time(step.created_at) }}</text></view>
          </view>
          <text class="refund-warning">仅当微信支付可信退款结果为 SUCCESS 时才显示退款成功，银行到账时间依支付渠道为准。</text>
        </view>
        <view v-else-if="canRequestAfterSale(store)" class="apply-card">
          <text class="apply-description">商品遇到问题？可以提交本店铺订单的全额售后申请，由商家审核。</text>
          <textarea v-model="reasons[store.id]" class="reason-input" maxlength="500" auto-height placeholder="请详细描述商品问题（至少 8 个字）"/>
          <view class="reason-footer"><text>{{ (reasons[store.id] || '').trim().length }}/500</text><view class="apply-button" :class="{ 'action-disabled': !!actionId }" @tap="apply(store.id)">提交售后申请</view></view>
          <text class="refund-warning">当前仅处理申请与审核，不会自动发起资金退款。</text>
        </view>
        <view v-else class="sale-empty">
          <view class="sale-empty-mark">✓</view>
          <view><text>暂无可申请的售后</text><text>须由服务端确认支付成功后才能申请</text></view>
        </view>
      </view>

      <view class="section-head"><text class="section-title">订单信息</text></view>
      <view class="summary-card surface-card">
        <view class="summary-row"><text>商品总额</text><text>¥{{ yuan(order.total_amount) }}</text></view>
        <view class="summary-row"><text>订单状态</text><text>{{ state(order.status) }}</text></view>
        <view v-if="order.status === 'pending_payment'" class="summary-row"><text>付款截止</text><text>{{ time(order.expires_at) }}</text></view>
        <view class="summary-total"><text>订单总额</text><view><text class="currency">¥</text><text>{{ yuan(order.total_amount) }}</text></view></view>
        <view class="order-number"><text>订单编号</text><text selectable>{{ order.id }}</text></view>
        <text class="security-note">付款以服务端核验结果为准；本页不代表支付或退款已完成。</text>
      </view>
      <view class="page-actions">
        <view class="secondary-action" @tap="back">返回上一页</view>
        <view class="primary-action" @tap="load">刷新订单状态</view>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { fetchOrder, requestAfterSale, confirmDelivery, type ConsumerOrder, type StoreOrder } from '@/services/consumer'
import { fetchProduct, yuan } from '@/services/api'
import ProductCover from '@/components/ProductCover.vue'

const orderId = ref('')
const loading = ref(true)
const error = ref('')
const actionId = ref('')
const order = ref<ConsumerOrder | null>(null)
const reasons = ref<Record<string, string>>({})
// The order API intentionally returns immutable item/price snapshots, not catalog images.
// Best-effort public catalog lookup enriches visuals without changing those snapshots.
// A delisted product falls back to the existing produce emoji.
const productImages = ref<Record<string, string | null>>({})
const resolvedProductIds = new Set<string>()
const fetchingProductIds = new Set<string>()

async function loadProductImages(value: ConsumerOrder) {
  const ids = [...new Set(value.stores.flatMap(store => store.items.map(item => item.product_id)))].slice(0, 30)
  for (const id of ids) {
    if (resolvedProductIds.has(id) || fetchingProductIds.has(id)) continue
    fetchingProductIds.add(id)
    // Nonblocking: the order detail is usable even if an image or product is unavailable.
    void fetchProduct(id).then(product => {
      productImages.value = { ...productImages.value, [id]: product.image_url }
    }).catch(() => {
      productImages.value = { ...productImages.value, [id]: null }
    }).finally(() => {
      fetchingProductIds.delete(id)
      resolvedProductIds.add(id)
    })
  }
}

const states: Record<string, string> = {
  pending_payment: '等待付款', cancelled: '订单已取消', expired: '订单已超时',
  paid: '已确认付款', awaiting_fulfillment: '等待发货',
  shipped: '配送途中', completed: '已完成',
}
const itemCount = computed(() => order.value?.stores.reduce((count, store) =>
  count + store.items.reduce((sum, item) => sum + item.quantity, 0), 0) || 0)

function state(value: string) { return states[value] || value }
function statusDescription(value: string) {
  return ({
    pending_payment: '订单已创建，等待支付结果确认',
    cancelled: '该订单已取消，无法继续付款',
    expired: '订单超过付款期限，已结束等待',
    paid: '支付已经过服务端核验，请查看各店铺的配送进度',
  } as Record<string, string>)[value] || '你可以查看下面的商品与订单记录'
}
function statusSymbol(value: string) {
  return ({pending_payment:'⌛',cancelled:'×',expired:'⌁',paid:'✓'} as Record<string,string>)[value] || '✓'
}
function refundState(value: string) {
  return ({
    submitting:'平台已创建退款单，待提交结果',
    processing:'微信退款处理中',
    succeeded:'微信已确认退款成功',
    closed:'退款关闭，平台待处理',
    abnormal:'退款异常，平台待处理',
    verification_required:'退款结果不确定，平台核查中',
  } as Record<string,string>)[value] || value
}
function saleState(value: string) {
  return ({requested:'商家审核中',approved_pending_refund:'审核通过 · 待退款',rejected:'审核未通过'} as Record<string,string>)[value] || value
}
function saleEvent(value: string) {
  return ({requested:'发起售后申请',approved_pending_refund:'商家审核同意',rejected:'商家驳回申请'} as Record<string,string>)[value] || value
}
function trackingEmptyTitle(value: string) {
  return value === 'awaiting_fulfillment' ? '商家正在准备发货' :
    value === 'pending_payment' ? '完成付款后将显示物流进度' :
    value === 'cancelled' || value === 'expired' ? '订单已结束，无物流进度' : '暂时没有物流节点'
}
function timeline(store: StoreOrder) { return [...(store.logistics || [])].reverse() }
function canRequestAfterSale(store: StoreOrder) {
  return order.value?.status === 'paid' && Number(store.subtotal_amount) > 0 &&
    ['awaiting_fulfillment','shipped','completed'].includes(store.status)
}
function time(value: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '时间待更新'
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}
async function load() {
  if (!orderId.value || loading.value && order.value) return
  loading.value = true
  error.value = ''
  try {
    const nextOrder = await fetchOrder(orderId.value)
    order.value = nextOrder
    void loadProductImages(nextOrder)
  }
  catch (e) { error.value = e instanceof Error ? e.message : '订单加载失败，请检查网络' }
  finally { loading.value = false }
}
function back() {
  uni.navigateBack({ delta: 1, fail: () => uni.navigateTo({ url: '/pages/orders/index' }) })
}
function apply(id: string) {
  if (actionId.value) return
  const reason = (reasons.value[id] || '').trim()
  if (reason.length < 8) {
    uni.showToast({ title: '售后原因至少 8 个字', icon: 'none' })
    return
  }
  uni.showModal({
    title: '提交售后申请',
    content: '申请本店铺子订单的全额售后。商家审核同意不代表实际退款成功，确认提交？',
    success: async result => {
      if (!result.confirm || actionId.value) return
      actionId.value = id
      try {
        await requestAfterSale(id, reason)
        uni.showToast({ title: '已提交申请', icon: 'success' })
        await load()
      } catch (e) {
        uni.showToast({ title: e instanceof Error ? e.message : '申请失败', icon: 'none', duration: 3000 })
      } finally { actionId.value = '' }
    },
  })
}
function confirm(id: string) {
  if (actionId.value) return
  uni.showModal({
    title: '确认收货',
    content: '请确认已收到这家店铺的商品。确认后会记录收货时间。',
    success: async result => {
      if (!result.confirm || actionId.value) return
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
onLoad(options => {
  orderId.value = String(options?.id || '')
  if (!orderId.value) error.value = '订单编号缺失，请返回订单列表'
  else void load()
})
onShow(() => { if (orderId.value && order.value) void load() })
</script>

<style scoped>
.detail-page{min-height:100vh;background:#f6f9f4;padding:22rpx 25rpx calc(110rpx + env(safe-area-inset-bottom));box-sizing:border-box}
.surface-card{background:#fff;border-radius:25rpx;box-shadow:0 8rpx 26rpx rgba(26,72,43,.04);border:1rpx solid #eef1eb}
.status-hero{position:relative;display:flex;flex-direction:column;overflow:hidden;min-height:230rpx;border-radius:30rpx;padding:31rpx;background:linear-gradient(115deg,#0c6d3b,#21985d);color:white}
.hero-pending_payment{background:linear-gradient(110deg,#1c794a,#3eab69)}
.hero-expired,.hero-cancelled{background:linear-gradient(115deg,#6f867b,#91a99a)}
.hero-text{position:relative;z-index:2;flex:1;max-width:81%}
.hero-eyebrow{display:block;font-size:18rpx;letter-spacing:3rpx;color:#daf2df}
.hero-title{display:block;margin:12rpx 0;font-weight:900;font-size:43rpx}
.hero-desc{display:block;font-size:22rpx;line-height:1.5;color:#e4f3e8}
.hero-symbol{position:absolute;right:25rpx;top:36rpx;display:flex;align-items:center;justify-content:center;width:93rpx;height:93rpx;border-radius:50%;background:rgba(255,255,255,.14);font-size:54rpx}
.hero-bottom{position:relative;z-index:2;display:flex;justify-content:space-between;margin-top:26rpx;padding-top:16rpx;border-top:1rpx solid rgba(255,255,255,.23);font-size:19rpx;color:#dbebdc}
.inline-notice{margin-top:15rpx;border-radius:13rpx;background:#fff1db;padding:17rpx;color:#9d692a;font-size:21rpx}
.inline-notice text{color:#11804b}
.address-panel{display:flex;gap:18rpx;align-items:flex-start;margin-top:21rpx;padding:25rpx}
.location-mark{width:59rpx;height:59rpx;border-radius:19rpx;background:#e8f4e9;color:#228c51;display:flex;align-items:center;justify-content:center;font-size:47rpx;flex-shrink:0}
.address-info{flex:1;min-width:0}
.address-head{display:flex;align-items:center;flex-wrap:wrap;gap:14rpx;margin-bottom:9rpx}
.recipient{font-weight:850;font-size:28rpx;color:#244630}.phone{font-size:23rpx;color:#6a8570}
.address-detail{display:block;font-size:23rpx;color:#526e59;line-height:1.6;word-break:break-all}
.buyer-note{display:block;color:#8b9e8e;font-size:21rpx;line-height:1.6;margin-top:10rpx}
.section-head{display:flex;justify-content:space-between;align-items:center;margin:34rpx 5rpx 17rpx}
.section-title{font-size:31rpx;font-weight:850;color:#244a31}
.section-aside{font-size:21rpx;color:#97a79c}
.store-card{padding:24rpx;margin-bottom:20rpx}
.store-header{display:flex;align-items:center;justify-content:space-between;gap:12rpx;padding-bottom:12rpx}
.store-title{display:flex;align-items:center;gap:10rpx;flex:1;min-width:0;color:#284b32;font-size:28rpx;font-weight:800}
.store-logo{display:flex;align-items:center;justify-content:center;background:#e5f5e3;border-radius:12rpx;width:42rpx;height:42rpx;color:#17894c;font-size:31rpx;flex-shrink:0}
.store-state{padding:8rpx 17rpx;border-radius:30rpx;background:#fff3e4;color:#b17b31;font-size:20rpx;white-space:nowrap}
.tag-awaiting_fulfillment,.tag-shipped,.tag-completed{background:#e8f6eb;color:#228653}
.tag-cancelled,.tag-expired{background:#f1f2ed;color:#88998a}
.product-row{display:flex;gap:19rpx;padding:19rpx 0;border-top:1rpx solid #f0f3ee}
.product-thumb{width:120rpx;height:121rpx;flex-shrink:0;display:flex;align-items:center;justify-content:center;border-radius:20rpx;background:linear-gradient(145deg,#e2f2d4,#f5f8eb);overflow:hidden;color:#4fa15e}
.product-main{flex:1;min-width:0}
.product-name{display:block;color:#294835;font-size:26rpx;font-weight:750;line-height:1.5}
.product-spec{display:block;color:#9aaa9c;font-size:21rpx;margin:6rpx 0 17rpx}
.product-price-row{display:flex;align-items:center;justify-content:space-between}
.product-price{color:#e56b2a;font-weight:850;font-size:27rpx}
.product-count{color:#77907b;font-size:23rpx}
.store-subtotal{display:flex;align-items:center;justify-content:space-between;padding:15rpx 0;color:#758a79;font-size:23rpx}
.store-subtotal text:last-child{color:#315f3c;font-weight:800;font-size:26rpx}
.store-divider{height:1rpx;background:#edf1ed;margin:21rpx 0}
.section-mini-head{display:flex;justify-content:space-between;align-items:center;gap:9rpx;margin-bottom:16rpx}
.mini-heading{display:flex;align-items:center;gap:11rpx;font-size:27rpx;color:#295238;font-weight:850}
.mini-icon{display:flex;align-items:center;justify-content:center;width:37rpx;height:37rpx;border-radius:12rpx;background:#e9f4ea;color:#289253;font-size:26rpx}
.after-icon{font-size:32rpx}
.mini-count{font-size:19rpx;color:#a0ada2}
.shipping-code{display:flex;gap:12rpx;justify-content:space-between;background:#f6faf4;padding:18rpx;border-radius:14rpx;font-size:23rpx;color:#316144;flex-wrap:wrap}
.shipping-code view{display:flex;flex-direction:column;gap:9rpx;max-width:100%}
.shipping-caption{font-size:19rpx;color:#9bae9e}
.tracking-empty{display:flex;align-items:center;gap:18rpx;padding:17rpx 12rpx;background:#f8faf6;border-radius:15rpx}
.tracking-empty-icon{font-size:45rpx}
.tracking-empty-copy{display:flex;flex-direction:column;gap:9rpx}
.tracking-empty-copy text:first-child{color:#426c4d;font-weight:750;font-size:23rpx}
.tracking-empty-copy text:last-child{color:#a0aea2;font-size:20rpx}
.track-timeline{margin:9rpx 0 12rpx;padding:0 10rpx}
.track-step{display:flex;align-items:stretch;gap:17rpx;min-height:89rpx}
.track-axis{display:flex;flex-direction:column;align-items:center;width:18rpx}
.track-dot{width:13rpx;height:13rpx;border-radius:50%;background:#b6d8bd;margin-top:8rpx;flex-shrink:0}
.latest-dot{width:17rpx;height:17rpx;background:#1e9654}
.track-line{flex:1;width:2rpx;background:#dcece0;margin:7rpx 0}
.track-content{flex:1;padding-bottom:20rpx}
.track-desc{display:block;font-size:23rpx;color:#345c40;line-height:1.55}
.track-meta{display:block;font-size:19rpx;color:#9cae9f;margin-top:8rpx}
.tracking-disclaimer{font-size:19rpx;line-height:1.65;color:#a2ada4;margin-top:13rpx}
.confirm-receipt{color:#137f45;border:1rpx solid #a8d8b3;border-radius:30rpx;text-align:center;padding:17rpx 12rpx;font-weight:800;font-size:23rpx;margin-top:20rpx}
.after-sale-card{background:#f8faf6;border-radius:17rpx;padding:20rpx}
.refund-progress{display:flex;flex-direction:column;gap:9rpx;background:#eaf5ec;color:#286340;padding:18rpx;border-radius:13rpx;margin:14rpx 0;font-size:21rpx;line-height:1.5}
.refund-progress-title{font-weight:850;color:#167f48;font-size:24rpx}
.sale-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:17rpx}
.sale-status{background:#fff2dc;color:#a57125;border-radius:22rpx;padding:9rpx 13rpx;font-size:21rpx;font-weight:700}
.sale-approved_pending_refund{background:#e6f4e9;color:#237f4c}
.sale-rejected{background:#f3ebe8;color:#9e6655}
.sale-amount{color:#e46729;font-size:29rpx;font-weight:850}
.sale-line{display:flex;gap:16rpx;align-items:flex-start;margin:12rpx 0;font-size:21rpx;line-height:1.6}
.sale-line text:first-child{color:#92a394;min-width:90rpx}
.sale-line text:last-child{color:#486a50;flex:1;word-break:break-all}
.sale-history{display:flex;gap:12rpx;margin-top:18rpx}
.history-point{width:10rpx;height:10rpx;background:#278d52;border-radius:50%;margin-top:12rpx}
.sale-history view{display:flex;flex-direction:column;gap:5rpx;font-size:21rpx;color:#426c4c}
.sale-history view text:last-child{color:#9dac9e;font-size:19rpx}
.refund-warning{display:block;color:#a77b43;font-size:20rpx;line-height:1.65;margin-top:19rpx}
.apply-card{background:#f9faf7;border-radius:17rpx;padding:20rpx}
.apply-description{display:block;color:#63806a;font-size:21rpx;line-height:1.65;margin-bottom:18rpx}
.reason-input{width:100%;min-height:140rpx;background:#fff;border:1rpx solid #e2ece2;padding:16rpx;box-sizing:border-box;border-radius:14rpx;font-size:23rpx;color:#31543b;line-height:1.6}
.reason-footer{display:flex;justify-content:space-between;align-items:center;margin-top:15rpx}
.reason-footer text{font-size:19rpx;color:#9baa9c}
.apply-button{font-size:22rpx;color:#fff;background:#168048;border-radius:27rpx;padding:15rpx 23rpx;font-weight:750}
.action-disabled{opacity:.5}
.sale-empty{display:flex;align-items:center;gap:17rpx;background:#f7faf5;border-radius:16rpx;padding:19rpx}
.sale-empty-mark{display:flex;align-items:center;justify-content:center;border-radius:50%;background:#e4f1e8;width:54rpx;height:54rpx;color:#71a17a;font-size:25rpx;flex-shrink:0}
.sale-empty view:last-child{display:flex;flex-direction:column;gap:7rpx}
.sale-empty text:first-child{color:#507059;font-size:23rpx;font-weight:700}
.sale-empty text:last-child{color:#9dad9f;font-size:20rpx}
.summary-card{padding:25rpx}
.summary-row{display:flex;justify-content:space-between;align-items:center;color:#829486;font-size:23rpx;padding:12rpx 0}
.summary-row text:last-child{color:#37583f}
.summary-total{display:flex;align-items:center;justify-content:space-between;border-top:1rpx dashed #e5eae3;margin-top:14rpx;padding-top:24rpx;font-size:25rpx;color:#305c3c;font-weight:750}
.summary-total view{color:#e5682b;font-weight:900;font-size:39rpx}
.currency{font-size:26rpx}
.order-number{display:flex;align-items:flex-start;gap:15rpx;justify-content:space-between;margin-top:25rpx;font-size:20rpx;color:#9aaa9d}
.order-number text:last-child{text-align:right;word-break:break-all;flex:1}
.security-note{display:block;font-size:19rpx;color:#a0ada2;line-height:1.7;margin-top:20rpx}
.page-actions{display:flex;gap:17rpx;margin-top:24rpx}
.secondary-action,.primary-action{flex:1;border-radius:35rpx;padding:21rpx 12rpx;text-align:center;font-size:24rpx;font-weight:800}
.secondary-action{border:1rpx solid #c5dec9;color:#358358;background:#fff}
.primary-action{color:white;background:#117d46}
.loading-view{padding-top:15rpx;text-align:center;color:#90a393;font-size:23rpx}
.skeleton-card{height:230rpx;margin-bottom:19rpx;border-radius:25rpx;background:linear-gradient(105deg,#e7f0e5,#f2f7ee)}
.skeleton-card.compact{height:160rpx}
.error-panel{background:#fff;border-radius:22rpx;text-align:center;padding:68rpx 26rpx;margin-top:22rpx}
.error-symbol{font-size:48rpx;color:#a56b3f;background:#fff0df;border-radius:50%;margin:auto;width:80rpx;height:80rpx;line-height:80rpx}
.error-title{display:block;font-size:30rpx;color:#3c6345;font-weight:800;margin:21rpx 0 8rpx}
.error-message{display:block;font-size:23rpx;color:#92a195;line-height:1.65}
.retry-button{margin:28rpx auto 0;color:white;background:#117e48;width:225rpx;padding:18rpx;border-radius:29rpx;font-size:24rpx}
</style>
