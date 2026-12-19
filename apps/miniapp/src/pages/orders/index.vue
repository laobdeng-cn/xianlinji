<template>
  <view class="orders-page">
    <view class="ord-sticky">
      <view class="ord-nav" :style="{ paddingTop: navTop + 'px' }">
        <view class="ord-nav-bar" :style="{ height: navHeight + 'px' }">
          <button class="ord-nav-back" aria-label="返回" @tap="goBack">
            <view class="ord-back-chevron" aria-hidden="true" />
          </button>
          <text class="ord-nav-title" role="heading">我的订单</text>
          <view class="ord-nav-spacer" aria-hidden="true" />
        </view>
      </view>

      <view class="search-wrap">
        <view class="search-pill" aria-label="搜索订单">
          <image class="search-icon" src="/static/storefront/icons/search.png" mode="aspectFit" aria-hidden="true" />
          <input
            v-model="searchInput"
            class="search-input"
            aria-label="订单商品或订单号"
            placeholder="搜索商品名称、订单号"
            placeholder-class="search-placeholder"
            maxlength="150"
            confirm-type="search"
            @confirm="submitSearch"
          />
          <button v-if="searchInput || keyword" class="clear-search" aria-label="清除搜索" @tap="clearSearch">×</button>
          <button class="search-button" @tap="submitSearch">搜索</button>
        </view>
      </view>

      <scroll-view scroll-x class="filter-scroll" :show-scrollbar="false" :scroll-into-view="'order-filter-' + filter">
        <view class="order-filters" role="tablist" aria-label="订单状态">
          <button
            v-for="tab in orderFilters"
            :id="'order-filter-' + tab.key"
            :key="tab.key"
            class="filter-tab"
            :class="{ active: filter === tab.key }"
            role="tab"
            :aria-selected="filter === tab.key"
            @tap="selectFilter(tab.key)"
          >
            <view class="tab-inner">
              <text class="tab-label">{{ tab.label }}</text>
              <text v-if="badges[tab.key]" class="tab-badge">{{ badges[tab.key] }}</text>
            </view>
            <view v-if="filter === tab.key" class="tab-indicator" aria-hidden="true" />
          </button>
        </view>
      </scroll-view>
    </view>

    <view class="order-feed">
      <view v-if="loading" aria-label="正在加载订单" role="status">
        <view class="skeleton" style="height: 220rpx; border-radius: 14px;" />
        <view class="skeleton" style="height: 220rpx; border-radius: 14px;" />
        <view class="skeleton" style="height: 220rpx; border-radius: 14px;" />
      </view>
      <view v-else-if="needsLogin" class="state-panel">
        <image class="state-icon" src="/static/storefront/icons/mine-ord-pay.png" mode="aspectFit" aria-hidden="true" />
        <text class="state-title">登录后查看订单</text>
        <text class="state-description">登录自戎贡耕账号，查看实时订单与物流进度</text>
        <view class="state-actions">
          <button class="panel-button primary" @tap="openLogin">去登录</button>
        </view>
      </view>
      <view v-else-if="error" class="state-panel" role="status">
        <image class="state-icon" src="/static/storefront/icons/mine-ord-pay.png" mode="aspectFit" aria-hidden="true" />
        <text class="state-title">订单加载失败</text>
        <text class="state-description">{{ error }}</text>
        <view class="state-actions">
          <button class="panel-button primary" @tap="load">重新加载</button>
          <button v-if="filtered" class="panel-button" @tap="showAllOrders">查看全部订单</button>
        </view>
      </view>
      <template v-else>
        <view v-if="createdId && groups.some(group => group.id === createdId)" class="list-note created">
          订单已创建，可在下方查看最新状态。
        </view>
        <OrderCard
          v-for="group in groups"
          :key="group.id"
          :group="group"
          :catalog="catalog"
          :busy="actionBusy"
          :payment-unavailable="!demo && paymentUnavailable"
          @store="card => openStore(group.id, card)"
          @action="(action, card) => onCardAction(action, group, card)"
        />
        <view v-if="!groups.length" class="state-panel" role="status">
          <image class="state-icon" src="/static/storefront/icons/mine-ord-ship.png" mode="aspectFit" aria-hidden="true" />
          <text class="state-title">{{ emptyTitle }}</text>
          <text class="state-description">{{ moreError || emptyNote }}</text>
          <view class="state-actions">
            <button v-if="hasMore" class="panel-button primary" :disabled="loadingMore" @tap="loadMore">{{ moreLabel }}</button>
            <button v-if="filtered" class="panel-button" :class="{ primary: !hasMore }" @tap="showAllOrders">查看全部订单</button>
            <button v-else-if="!hasMore" class="panel-button primary" @tap="goHome">逛逛当季鲜货</button>
            <button v-if="!hasMore && !demo" class="panel-button" @tap="load">重新加载</button>
          </view>
        </view>
        <view v-if="groups.length && hasMore" class="pagination">
          <text v-if="moreError" class="state-description" role="alert">{{ moreError }}</text>
          <button class="load-more" :disabled="loadingMore" @tap="loadMore">{{ moreLabel }}</button>
        </view>
      </template>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { onLoad, onPullDownRefresh, onShow } from '@dcloudio/uni-app'
import OrderCard from '@/components/OrderCard.vue'
import { fetchProduct, type Product } from '@/services/api'
import { addReorderedProducts } from '@/services/cart'
import {
  cancelOrder, confirmDelivery, ConsumerApiError, fetchOrderFeed, isLoggedIn, paymentCapabilities,
  token, type ConsumerOrder, type OrderFeedPage,
} from '@/services/consumer'
import { paymentPageUrl } from '@/services/order-payment'
import { orderLogisticsUrl } from '@/services/order-logistics'
import { makeOrderGroups, orderFilters, type OrderAction, type OrderFilter, type OrderListCard, type OrderListGroup } from '@/services/order-list'
import { demoOrderGroups, detailPreviewId, orderPreviewEnabled } from '@/services/order-list-demo'
import { DEMO_REVIEW_OWNER, reviewedIds, reviewFormUrl } from '@/services/reviews'
import { afterSaleApplyUrl, caseUrl } from '@/services/after-sale-ui'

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

const pageSize = 50
const filter = ref<OrderFilter>('all')
const searchInput = ref('')
const keyword = ref('')
const createdId = ref('')
const orders = ref<ConsumerOrder[]>([])
const completedReviews = ref<Set<string>>()
const demo = ref(false)
const needsLogin = ref(false)
const paymentEnabled = ref(false)
const paymentUnavailable = ref(false)
const loading = ref(true)
const loadingMore = ref(false)
const actionBusy = ref(false)
const error = ref('')
const moreError = ref('')
const counts = ref<Partial<OrderFeedPage['counts']>>({})
const nextPage = ref<string>()
const catalog = ref<Record<string, Product | undefined>>({})
const requestedImages = new Set<string>()
let generation = 0
let previewRequested = false

const hasMore = computed(() => !!nextPage.value)
const filtered = computed(() => filter.value !== 'all' || !!keyword.value)
const moreLabel = computed(() => loadingMore.value ? '正在加载…' : moreError.value ? '重试加载' : '加载更早的订单')
const groups = computed(() => demo.value ? demoOrderGroups(filter.value, keyword.value, completedReviews.value)
  : makeOrderGroups(orders.value, filter.value, paymentEnabled.value, completedReviews.value))
const badges = computed<Partial<Record<OrderFilter, number | string>>>(() => {
  if (keyword.value) return {}
  return Object.fromEntries((['pending_payment', 'shipped'] as const).map(key => {
    const count = demo.value ? demoOrderGroups(key).length : counts.value[key] ?? 0
    return [key, count > 99 ? '99+' : count]
  }))
})
const emptyTitle = computed(() => {
  if (keyword.value) return hasMore.value ? '已加载订单中暂无匹配结果' : '没有找到相关订单'
  if (filter.value === 'all') return '还没有订单'
  const label = orderFilters.find(tab => tab.key === filter.value)?.label
  return (hasMore.value ? '已加载订单中暂无' : '暂无') + label + '订单'
})
const emptyNote = computed(() => {
  if (hasMore.value) return '还有更早的订单，可以继续查找。'
  if (filtered.value) return '可以查看全部订单，或换个关键词重新搜索。'
  return '下单后，可以在这里查看订单和配送进度。'
})

watch(groups, visible => {
  if (demo.value) return
  const ids = visible.slice(0, 10).flatMap(group => (group.compact
    ? group.cards.flatMap(card => card.products).slice(0, 2)
    : group.cards.flatMap(card => card.products.slice(0, 1))).map(item => item.productId))
  for (const id of new Set(ids)) {
    if (requestedImages.has(id)) continue
    requestedImages.add(id)
    void fetchProduct(id).then(product => { catalog.value[id] = product }).catch(() => {})
  }
})

function goBack() {
  const pages = getCurrentPages()
  if (pages.length > 1) {
    uni.navigateBack()
  } else {
    uni.reLaunch({ url: '/pages/mine/index' })
  }
}

function openLogin() { uni.navigateTo({ url: '/pages/auth/login' }) }
function goHome() { uni.reLaunch({ url: '/pages/index/index' }) }

function requestPage(beforeOrderId?: string) {
  return fetchOrderFeed({ filter: filter.value, q: keyword.value, limit: pageSize,
    before_order_id: beforeOrderId, reviewed_item_ids: [...(completedReviews.value ?? [])] })
}

function updatePageMetadata(page: OrderFeedPage) {
  counts.value = page.counts
  nextPage.value = page.next_before_order_id ?? undefined
}

async function load() {
  const request = ++generation
  const account = token()
  demo.value = orderPreviewEnabled && !createdId.value && (previewRequested || !account)
  needsLogin.value = !account && !demo.value
  error.value = ''
  moreError.value = ''
  loadingMore.value = false
  nextPage.value = undefined
  counts.value = {}
  orders.value = []
  completedReviews.value = demo.value ? reviewedIds(DEMO_REVIEW_OWNER) : undefined
  paymentEnabled.value = false
  paymentUnavailable.value = false
  if (demo.value || needsLogin.value) {
    loading.value = false
    return
  }

  loading.value = true
  try {
    const [payment, page] = await Promise.all([paymentCapabilities().then(value => ({ fulfilled:true, value })).catch(() => ({ fulfilled:false, value:undefined })), requestPage()])
    if (request !== generation || account !== token()) return
    orders.value = page.items
    updatePageMetadata(page)
    paymentEnabled.value = payment.fulfilled && !!payment.value?.wechat_pay_enabled
    paymentUnavailable.value = payment.fulfilled && !payment.value?.wechat_pay_enabled
  } catch (reason) {
    if (request === generation && account === token()) {
      error.value = reason instanceof Error ? reason.message : '订单加载失败'
    }
  } finally {
    if (request === generation) {
      loading.value = false
      needsLogin.value = !isLoggedIn()
    }
  }
}

async function loadMore() {
  const cursor = nextPage.value
  if (loading.value || loadingMore.value || !cursor) return
  loadingMore.value = true
  moreError.value = ''
  const request = generation
  const account = token()
  try {
    const page = await requestPage(cursor)
    if (request !== generation || account !== token()) return
    const known = new Set(orders.value.map(order => order.id))
    orders.value = [...orders.value, ...page.items.filter(order => !known.has(order.id))]
    updatePageMetadata(page)
  } catch (reason) {
    if (request !== generation) return
    if (!isLoggedIn() || (reason instanceof ConsumerApiError && reason.status === 404)) await load()
    else moreError.value = '更早的订单暂未加载，请重试。'
  } finally {
    if (request === generation) loadingMore.value = false
  }
}

function selectFilter(next: OrderFilter) {
  if (filter.value === next) return
  filter.value = next
  void load()
}

function submitSearch() {
  const next = searchInput.value.trim()
  if (next === keyword.value) return
  keyword.value = next
  void load()
}

function clearSearch() {
  searchInput.value = ''
  submitSearch()
}

function showAllOrders() {
  const reload = filtered.value || !!error.value
  filter.value = 'all'
  searchInput.value = ''
  keyword.value = ''
  if (reload) void load()
}

function openDetail(orderId: string, focus?: 'after-sale', storeOrderId?: string) {
  const segment = focus && storeOrderId ? '&focus=' + focus + '&store=' + encodeURIComponent(storeOrderId) : ''
  uni.navigateTo({ url: '/pages/orders/detail?id=' + encodeURIComponent(orderId) + segment })
}

function openStore(orderId: string, card: OrderListCard) {
  if (demo.value || !card.storeId) return performAction('detail', orderId, card)
  uni.navigateTo({ url: '/pages/store/detail?id=' + encodeURIComponent(card.storeId) })
}

function onCardAction(action: OrderAction, group: OrderListGroup, store?: OrderListCard) {
  if (actionBusy.value) return
  if (store || action === 'detail' || action === 'pay' || action === 'cancel' || action === 'logistics')
    return void performAction(action, group.id, store)
  const targets = group.cards.filter(card => card.buttons.some(button => button.action === action)
    || (action === 'after-sale' && card.saleId))
  chooseActionStore(action, group.id, targets)
}

function chooseActionStore(action: OrderAction, orderId: string, targets: OrderListCard[]) {
  if (targets.length < 2) return void performAction(action, orderId, targets[0])
  const available = targets.length > 6 ? targets.slice(0, 5) : targets
  const remaining = targets.slice(available.length)
  uni.showActionSheet({
    alertText: action === 'receipt' ? '选择已收到的包裹' : '选择店铺',
    itemList: [...available.map(card => card.shop), ...(remaining.length ? ['更多店铺'] : [])],
    success: ({ tapIndex }) => {
      if (available[tapIndex]) void performAction(action, orderId, available[tapIndex])
      else if (remaining.length) chooseActionStore(action, orderId, remaining)
    },
  })
}

function showError(reason: unknown, fallback: string) {
  uni.showToast({ title: reason instanceof Error ? reason.message : fallback, icon: 'none', duration: 2600 })
}

function confirm(title: string, content: string) {
  return new Promise<boolean>(resolve => uni.showModal({
    title, content, confirmText: title,
    success: result => resolve(result.confirm), fail: () => resolve(false),
  }))
}

async function reorder(card: OrderListCard) {
  const account = token()
  const lines = await Promise.allSettled(card.products.map(async item => ({
    product: await fetchProduct(item.productId), quantity: item.quantity,
  })))
  if (!account || account !== token()) return
  const available = lines.flatMap(result => result.status === 'fulfilled' ? [result.value] : [])
  const added = await addReorderedProducts(available)
  if (!added) {
    const failure = lines.find(result => result.status === 'rejected')
    if (!available.length && failure?.status === 'rejected') showError(failure.reason, '商品暂不可购')
    else uni.showToast({ title: '暂无可再加入购物车的商品', icon: 'none' })
    return
  }
  const expected = card.products.reduce((total, item) => total + item.quantity, 0)
  uni.showModal({
    title: '已加入购物车',
    content: added < expected ? '已按最新库存加入部分商品，请前往购物车核对。' : '请前往购物车核对最新价格和库存。',
    confirmText: '去购物车', cancelText: '继续查看',
    success: result => { if (result.confirm) uni.navigateTo({ url: '/pages/cart/index' }) },
  })
}

async function performAction(action: OrderAction, orderId: string, card?: OrderListCard) {
  if (action === 'review' && card && (demo.value || isLoggedIn())) {
    return uni.navigateTo({ url: reviewFormUrl(orderId, card.id, demo.value) })
  }
  if (demo.value) {
    if (orderId === detailPreviewId && action === 'logistics')
      return uni.navigateTo({ url: orderLogisticsUrl(orderId, card?.id) })
    if (orderId === detailPreviewId && (action === 'detail' || action === 'receipt'))
      return openDetail(orderId)
    if (action === 'after-sale' && card?.tone === 'refund') return uni.navigateTo({ url: caseUrl() })
    uni.showModal({
      title: card?.status || '演示订单',
      content: action === 'logistics' || action === 'after-sale'
        ? card?.banner?.body || '这是演示订单。登录后可查看实际进度。'
        : '这是演示订单。登录后可操作实际订单。',
      showCancel: false,
    })
    return
  }
  if (!isLoggedIn()) return openLogin()
  if (action === 'detail') return openDetail(orderId)
  if (action === 'logistics') return uni.navigateTo({ url: orderLogisticsUrl(orderId, card?.id) })
  if (action === 'after-sale' && card?.saleId) return uni.navigateTo({ url: caseUrl(orderId, card.id, card.saleId) })
  if (action === 'request-refund' && card) return uni.navigateTo({ url: afterSaleApplyUrl(orderId, card.id) })
  if (action === 'after-sale' || action === 'request-refund') return openDetail(orderId, 'after-sale', card?.id)
  if (actionBusy.value) return
  const account = token()
  actionBusy.value = true
  try {
    switch (action) {
      case 'cancel':
        if (!await confirm('取消订单', '确认取消这笔订单？预占库存将释放。')) return
        if (account !== token()) return
        await cancelOrder(orderId)
        break
      case 'receipt':
        if (!card || !await confirm('确认收货', '请确认已收到这家店铺的商品。')) return
        if (account !== token()) return
        await confirmDelivery(card.id)
        uni.showToast({ title: '已确认收货', icon: 'success' })
        break
      case 'pay':
        if (paymentEnabled.value) uni.navigateTo({ url: paymentPageUrl(orderId) })
        return
      case 'reorder':
        if (card) await reorder(card)
        return
    }
    await load()
  } catch (reason) {
    showError(reason, '订单操作失败')
    if (action !== 'reorder') await load()
  } finally {
    actionBusy.value = false
  }
}

onLoad(options => {
  previewRequested = options?.preview === '1'
  if (typeof options?.created === 'string') createdId.value = options.created
  const requested = orderFilters.find(tab => tab.key === options?.filter)
  if (requested) filter.value = requested.key
})
onShow(() => { void load() })
onPullDownRefresh(async () => {
  try { await load() } finally { uni.stopPullDownRefresh() }
})
</script>

<style scoped src="./index.css"></style>
