<template>
  <view class="logistics-page">
    <view class="logistics-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="log-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="log-nav-back" aria-label="返回" @tap="back">
          <view class="log-back-chevron" aria-hidden="true" />
        </button>
        <text class="log-nav-title" role="heading">查看物流</text>
        <view class="log-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="logistics-content">
      <view v-if="loading && !order" class="skeleton-state" role="status">
        <view class="panel skeleton-card"><view class="skel-line skel-line--md" /><view class="skel-line skel-line--lg" /></view>
        <view class="panel skeleton-card"><view class="skel-line skel-line--md" /><view class="skel-line skel-line--lg" /></view>
        <text class="muted">正在读取配送记录…</text>
      </view>

      <view v-else-if="!order" class="panel state-panel" role="status">
        <view class="hero-icon">
          <image class="hero-svg" src="/static/storefront/icons/auth-benefit-truck.svg" mode="aspectFit" aria-hidden="true" />
        </view>
        <text class="state-title">{{ needsLogin ? '登录后查看物流' : retryable ? '物流加载失败' : '物流链接已失效' }}</text>
        <text class="muted">{{ error }}</text>
        <view class="recovery-actions">
          <button v-if="needsLogin" class="solid-button" @tap="login">去登录</button>
          <button v-else-if="orderId && retryable" class="solid-button" @tap="load">重新加载</button>
          <button :class="retryable || needsLogin ? 'outline-button' : 'solid-button'" @tap="returnToOrderList">查看订单列表</button>
          <button v-if="fromInbox" class="plain-link" @tap="returnToInbox">返回消息</button>
        </view>
      </view>

      <template v-else>
        <view v-if="error" class="inline-error" role="alert">
          <text>{{ error }}</text>
          <button class="plain-link" @tap="load">重试</button>
        </view>

        <!-- 多包裹切换 -->
        <view v-if="parcels.length > 1" class="panel parcel-panel">
          <view class="section-heading">
            <text class="heading-title">分包裹配送</text>
            <text class="section-meta">共 {{ parcels.length }} 个店铺</text>
          </view>
          <scroll-view
            class="parcel-scroll"
            scroll-x
            :show-scrollbar="false"
            :scroll-into-view="selectedStore ? 'parcel-' + selectedStore.id : ''"
            aria-label="配送包裹"
          >
            <view class="parcel-tabs">
              <button
                v-for="(parcel, index) in parcels"
                :id="'parcel-' + parcel.store.id"
                :key="parcel.store.id"
                class="parcel-tab"
                :class="{ selected: selectedStore?.id === parcel.store.id }"
                :aria-pressed="selectedStore?.id === parcel.store.id"
                @tap="selectParcel(parcel.store.id)"
              >
                <view class="parcel-kicker">
                  <text>包裹 {{ index + 1 }}</text>
                  <text class="parcel-state">{{ parcel.status.label }}</text>
                </view>
                <text class="parcel-shop">{{ parcel.store.store_name || '店铺' }}</text>
              </button>
            </view>
          </scroll-view>
        </view>

        <template v-if="selectedStore && currentStatus">
          <!-- 物流概览卡 -->
          <view class="shipment-overview panel">
            <view class="shipment-summary">
              <view class="hero-icon">
                <image
                  class="hero-svg"
                  :src="selectedStore.status === 'completed' ? '/static/storefront/icons/auth-benefit-shield.svg' : '/static/storefront/icons/auth-benefit-truck.svg'"
                  mode="aspectFit"
                  aria-hidden="true"
                />
              </view>
              <view class="hero-copy">
                <view class="hero-title-row">
                  <text class="hero-title">{{ currentStatus.label }}</text>
                  <text v-if="demo" class="demo-badge">演示订单</text>
                </view>
                <text class="hero-note">{{ currentStatus.note }}</text>
              </view>
              <button v-if="timeline.length" class="refresh-pill" :disabled="loading" @tap="refresh">
                {{ loading ? '刷新中…' : '刷新' }}
              </button>
            </view>

            <view class="shipment-facts">
              <view class="fact-row">
                <text class="fact-label">配送方</text>
                <text class="fact-value">{{ selectedStore.shipping_carrier || (deliveryClosed ? '—' : isShipped ? '待商家填写' : '待安排') }}</text>
              </view>
              <view class="fact-row">
                <text class="fact-label">运单号</text>
                <view class="fact-inline">
                  <text class="fact-value mono-text" :selectable="!!selectedStore.shipping_tracking">{{ selectedStore.shipping_tracking || missingWaybill }}</text>
                  <button v-if="selectedStore.shipping_tracking" class="copy-pill" aria-label="复制运单号" @tap="copyWaybill">复制</button>
                </view>
              </view>
              <view v-if="selectedStore.delivery_slot" class="fact-row">
                <text class="fact-label">预约时段</text>
                <text class="fact-value">{{ deliveryWindowLabel(selectedStore.delivery_slot) }}（北京时间）</text>
              </view>
              <view v-if="selectedStore.shipped_at" class="fact-row">
                <text class="fact-label">发货时间</text>
                <text class="fact-value mono-text">{{ logisticsTime(selectedStore.shipped_at) }}</text>
              </view>
              <view v-if="order.recipient_name || maskedPhone" class="fact-row">
                <text class="fact-label">收货人</text>
                <text class="fact-value">{{ order.recipient_name }} {{ maskedPhone }}</text>
              </view>
            </view>
          </view>

          <!-- 完整物流轨迹 -->
          <view class="panel timeline-panel">
            <view class="section-heading">
              <text class="heading-title">物流轨迹</text>
              <text v-if="timeline.length" class="section-meta">{{ timeline.length }} 条记录</text>
            </view>

            <view v-if="timeline.length" class="timeline">
              <view v-for="(event, i) in timeline" :key="event.id" class="timeline-row" :class="{ latest: i === 0 }">
                <view class="timeline-axis">
                  <view class="timeline-dot" />
                  <view v-if="i < timeline.length - 1" class="timeline-line" />
                </view>
                <view class="timeline-body">
                  <view class="event-head">
                    <text class="event-title">{{ milestoneLabel(event) }}</text>
                    <text class="event-time">{{ logisticsTime(event.created_at) }}</text>
                  </view>
                  <text v-if="event.description" class="event-description">{{ event.description }}</text>
                  <text v-if="event.source === 'customer_confirmation'" class="confirmation-note">消费者确认</text>
                  <text v-else-if="event.source === 'carrier'" class="confirmation-note">承运商轨迹</text>
                </view>
              </view>
            </view>

            <view v-else class="timeline-empty" role="status">
              <text class="empty-title">暂无配送轨迹</text>
              <text class="muted">{{ emptyTimelineNote }}</text>
              <view class="recovery-actions">
                <button class="outline-button" @tap="openOrder">查看订单详情</button>
                <button v-if="!deliveryClosed" class="solid-button" :disabled="loading" @tap="refresh">{{ loading ? '刷新中…' : '刷新物流' }}</button>
              </view>
            </view>

            <text v-if="timeline.length" class="source-note">
              {{ timeline.some(event => event.source === 'carrier') ? '包含承运商轨迹与订单记录。' : '当前显示订单记录，承运商轨迹暂未更新。' }}
            </text>
          </view>

          <!-- 包裹商品卡 -->
          <view class="panel product-panel">
            <view class="section-heading">
              <text class="heading-title">{{ productsTitle }}</text>
              <view class="shop-tag">
                <image class="shop-icon" src="/static/storefront/icons/pay-store.svg" mode="aspectFit" aria-hidden="true" />
                <text class="section-meta">{{ selectedStore.store_name || '店铺' }}</text>
              </view>
            </view>
            <view v-for="entry in products" :key="entry.item.id" class="product-row">
              <view class="product-thumb">
                <ProductCover :src="images[entry.item.product_id]" :name="entry.item.name" :emoji-size="40" style="display:block;width:100%;height:100%" />
              </view>
              <view class="product-copy">
                <text class="product-name">{{ entry.item.name }}</text>
                <text v-if="entry.item.unit" class="muted">{{ entry.item.unit }}</text>
              </view>
              <text class="product-quantity">{{ isShipped && !entry.recorded ? '下单 ' : '' }}×{{ entry.quantity }}</text>
            </view>
            <text v-if="!products.length" class="muted product-empty">暂无对应商品记录。</text>
          </view>
        </template>

        <view v-else class="panel state-panel" role="status">
          <view class="hero-icon">
            <image class="hero-svg" src="/static/storefront/icons/auth-benefit-truck.svg" mode="aspectFit" aria-hidden="true" />
          </view>
          <text class="state-title">{{ missingParcel ? '物流包裹链接已失效' : '暂无配送包裹' }}</text>
          <text class="muted">{{ missingParcel ? '这笔订单找不到链接指向的包裹，可查看订单的最新状态。' : '包裹建立后会显示在这里，也可先查看订单详情。' }}</text>
          <view class="recovery-actions">
            <button class="solid-button" @tap="openOrder">查看订单详情</button>
            <button class="outline-button" :disabled="loading" @tap="refresh">{{ loading ? '刷新中…' : '重新加载' }}</button>
            <button v-if="missingParcel && stores.length === 1" class="plain-link" @tap="selectParcel(stores[0].id)">查看其他包裹</button>
          </view>
        </view>
      </template>
    </view>

    <view v-if="timeline.length" class="logistics-dock">
      <button class="solid-button dock-btn" @tap="openOrder">查看订单详情</button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { onLoad, onPullDownRefresh, onShow, onUnload } from '@dcloudio/uni-app'
import ProductCover from '@/components/ProductCover.vue'
import { deliveryWindowLabel, fetchOrder, refreshCarrierTracking, token, type ConsumerOrder } from '@/services/consumer'
import { fetchProduct } from '@/services/api'
import {
  chooseLogisticsStore, hasShipment, logisticsStatus, logisticsTime, logisticsTimeline, milestoneLabel,
  orderLinkUnavailable, parcelProducts, returnToOrderList,
} from '@/services/order-logistics'
import { returnToInbox } from '@/services/notifications'
import { detailPreviewId, makeDetailPreview, orderPreviewEnabled } from '@/services/order-list-demo'
import { storefrontPhotos } from '@/services/storefront-media'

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
const selectedId = ref('')
const order = ref<ConsumerOrder>()
const loading = ref(true)
const error = ref('')
const retryable = ref(true)
const needsLogin = ref(false)
const demo = ref(false)
const fromInbox = ref(false)
const images = ref<Record<string, string | null>>({})
const requestingImages = new Set<string>()
let owner = ''
let active = true
let sequence = 0
let hasShown = false
let resumeAfterLogin = false

const stores = computed(() => order.value?.stores || [])
const missingParcel = computed(() => !!selectedId.value && !stores.value.some(store => store.id === selectedId.value))
const selectedStore = computed(() => missingParcel.value ? undefined : chooseLogisticsStore(stores.value, selectedId.value))
const timeline = computed(() => selectedStore.value ? logisticsTimeline(selectedStore.value) : [])
const currentStatus = computed(() => order.value && selectedStore.value ? logisticsStatus(order.value, selectedStore.value, timeline.value[0]) : undefined)
const parcels = computed(() => {
  const value = order.value
  return value ? stores.value.map(store => ({ store, status: logisticsStatus(value, store, logisticsTimeline(store)[0]) })) : []
})
const isShipped = computed(() => !!selectedStore.value && hasShipment(selectedStore.value))
const deliveryClosed = computed(() => order.value?.status === 'cancelled' || order.value?.status === 'expired'
  || selectedStore.value?.status === 'cancelled' || selectedStore.value?.status === 'expired'
  || !!selectedStore.value?.after_sale_options.fulfillment_skipped)
const products = computed(() => selectedStore.value ? parcelProducts(selectedStore.value) : [])
const productsTitle = computed(() => isShipped.value && products.value.length && products.value.every(row => row.recorded) ? '包裹商品' : '订单商品')
const maskedPhone = computed(() => {
  const value = (order.value?.recipient_phone || '').replace(/[^0-9]/g, '')
  return value.length >= 8 ? value.slice(0, 3) + '****' + value.slice(-4) : value ? '****' : ''
})
const missingWaybill = computed(() => deliveryClosed.value ? '无运单' : selectedStore.value?.shipping_carrier === '商家配送'
  ? '商家配送，无需运单号' : isShipped.value ? '暂未录入运单号' : '待发货后更新')
const emptyTimelineNote = computed(() => {
  if (deliveryClosed.value || !isShipped.value) return currentStatus.value?.note
  if (selectedStore.value?.status === 'completed') return '订单已确认收货，当前没有可查看的配送记录。'
  return '包裹已发货，商家更新配送节点后会显示在这里。'
})

function selectParcel(id: string) { selectedId.value = id }

watch(products, rows => {
  if (demo.value) return
  for (const id of new Set(rows.map(row => row.item.product_id))) {
    if (id in images.value || requestingImages.has(id)) continue
    requestingImages.add(id)
    void fetchProduct(id)
      .then(product => { if (active) images.value[id] = storefrontPhotos(product)[0] || null })
      .catch(() => { if (active) images.value[id] = null })
      .finally(() => requestingImages.delete(id))
  }
})

async function load() {
  if (!active || (loading.value && sequence > 0)) return
  const request = ++sequence
  if (!orderId.value) {
    loading.value = false
    retryable.value = false
    error.value = '缺少订单编号，请从订单列表重新打开。'
    return
  }
  if (demo.value) {
    const sample = makeDetailPreview()
    order.value = sample.order
    if (!selectedId.value) selectedId.value = chooseLogisticsStore(sample.order.stores)?.id || ''
    images.value = sample.images
    loading.value = false
    error.value = ''
    return true
  }
  const session = token()
  if (session !== owner) order.value = undefined
  owner = session
  if (!session) {
    needsLogin.value = true
    loading.value = false
    error.value = '登录后可查看自己订单的配送信息。'
    return
  }
  loading.value = true
  needsLogin.value = false
  retryable.value = true
  error.value = ''
  try {
    const nextOrder = await fetchOrder(orderId.value)
    if (!active || request !== sequence || token() !== session) return
    order.value = nextOrder
    if (!selectedId.value) selectedId.value = chooseLogisticsStore(nextOrder.stores)?.id || ''
    return true
  } catch (reason) {
    if (!active || request !== sequence) return
    if (token() !== session) return
    if (orderLinkUnavailable(reason)) {
      order.value = undefined
      retryable.value = false
      error.value = '这笔订单暂不可查看，请返回订单列表。'
      return
    }
    error.value = order.value ? '刷新失败，仍显示上次获取的配送记录。' : '网络或服务暂不可用，请稍后重试。'
  } finally {
    if (active && request === sequence) {
      if (token() !== session) {
        order.value = undefined
        needsLogin.value = !token()
        error.value = needsLogin.value ? '登录已过期，请重新登录。' : '账号已切换，请重新加载。'
      }
      loading.value = false
    }
  }
}

async function refresh() {
  if (loading.value) return
  const parcel = selectedStore.value
  const session = token()
  let hint = '配送记录已刷新'
  if (!demo.value && parcel?.shipping_tracking && session && session === owner) {
    loading.value = true
    try {
      const result = await refreshCarrierTracking(parcel.id)
      if (!active || token() !== session) return
      parcel.logistics = result.items
      if (result.refresh === 'unavailable') hint = '承运商暂未响应，已保留现有记录'
    } catch {
      hint = '承运商暂未响应，请稍后重试'
    } finally {
      loading.value = false
    }
  }
  if (await load() && active) uni.showToast({ title: hint, icon: 'none' })
}

function copyWaybill() {
  const number = selectedStore.value?.shipping_tracking
  if (number && (demo.value || token() === owner)) uni.setClipboardData({
    data: number,
    fail: () => uni.showToast({ title: '复制失败，可长按运单号复制', icon: 'none' }),
  })
}

function login() {
  resumeAfterLogin = true
  uni.navigateTo({ url: '/pages/auth/login' })
}
function back() { uni.navigateBack({ fail: fromInbox.value ? returnToInbox : returnToOrderList }) }
function openOrder() {
  const previous = getCurrentPages().slice(-2, -1)[0]
  if (previous?.route === 'pages/orders/detail') return uni.navigateBack()
  uni.redirectTo({ url: '/pages/orders/detail?id=' + encodeURIComponent(orderId.value) + (fromInbox.value ? '&from=inbox' : '') })
}

onLoad(options => {
  orderId.value = typeof options?.id === 'string' ? options.id : ''
  selectedId.value = typeof options?.store === 'string' ? options.store : ''
  fromInbox.value = options?.from === 'inbox'
  demo.value = orderPreviewEnabled && orderId.value === detailPreviewId
})
onShow(() => {
  if (!hasShown || resumeAfterLogin || (!demo.value && owner !== token())) void load()
  hasShown = true
  resumeAfterLogin = false
})
onPullDownRefresh(async () => { try { await refresh() } finally { uni.stopPullDownRefresh() } })
onUnload(() => { active = false })
</script>

<style scoped src="./logistics.css"></style>
