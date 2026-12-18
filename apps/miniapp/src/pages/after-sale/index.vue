<template>
  <view class="after-sale-page">
    <view class="as-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="as-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="as-nav-back" aria-label="返回" @tap="goBack">
          <view class="as-back-chevron" aria-hidden="true" />
        </button>
        <text class="as-nav-title" role="heading">退款 / 售后</text>
        <view class="as-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="sale-body regular">
      <!-- 顶部三栏切换卡片 -->
      <view class="sale-tabs" role="tablist" aria-label="退款与售后">
        <button
          v-for="(tab, idx) in tabs"
          :key="tab.key"
          class="sale-tab"
          :class="{ active: section === tab.key, 'sale-tab--sep': idx > 0 }"
          role="tab"
          :aria-selected="section === tab.key"
          @tap="section = tab.key"
        >
          <image
            class="tab-icon"
            :src="section === tab.key ? tab.activeIcon : tab.idleIcon"
            mode="aspectFit"
            aria-hidden="true"
          />
          <text class="tab-label">{{ tab.label }}</text>
          <view v-if="section === tab.key" class="tab-indicator" aria-hidden="true" />
        </button>
      </view>

      <!-- 加载 / 错误态 -->
      <view v-if="section !== 'help' && loading" aria-label="正在同步售后信息" role="status">
        <view class="skeleton" style="height: 200rpx; border-radius: 14px;" />
        <view class="skeleton" style="height: 200rpx; border-radius: 14px;" />
      </view>
      <view v-else-if="section !== 'help' && error" class="sale-panel sale-empty" role="status">
        <image class="empty-svg" src="/static/storefront/icons/as-refund-red.svg" mode="aspectFit" aria-hidden="true" />
        <text class="empty-title">{{ error }}</text>
        <button class="sale-outline" @tap="reload">重新加载</button>
      </view>

      <!-- 售后记录 -->
      <template v-else-if="section === 'records'">
        <view v-if="needsLogin" class="sale-panel sale-empty">
          <image class="empty-svg" src="/static/storefront/icons/as-refund-red.svg" mode="aspectFit" aria-hidden="true" />
          <text class="empty-title">登录后查看退款与售后记录</text>
          <button class="sale-primary" @tap="login">去登录</button>
        </view>

        <template v-else-if="current">
          <scroll-view v-if="records.length > 1" class="case-list" scroll-x :show-scrollbar="false" aria-label="切换售后单">
            <view class="case-row">
              <button
                v-for="sale in records"
                :key="sale.id"
                class="case-chip"
                :class="{ selected: current.id === sale.id }"
                :aria-pressed="current.id === sale.id"
                @tap="selectedId = sale.id"
              >
                {{ showingDemo ? sale.status : displaySaleTime(sale.createdAt, true).slice(0, 5) + ' · ' + sale.shopName + ' · ' + sale.status }}
              </button>
            </view>
          </scroll-view>

          <!-- 卡片 1：售后状态主卡片 -->
          <AfterSaleStatus
            :title="current.status"
            :description="statusCopy[current.phase].description"
            :icon="statusCopy[current.phase].icon"
            :tone="current.tone"
          >
            <view v-if="current.phase === 'rejected'" class="review-reason">
              <text class="review-reason-title">审核原因</text>
              <text class="review-reason-body">{{ current.reviewNote || '商家未填写具体原因。' }}</text>
            </view>

            <view class="status-actions">
              <view class="status-amount">
                <text class="amount-label">{{ current.phase === 'refunded' ? '已退款' : '申请金额' }}</text>
                <text class="amount-symbol">¥</text>
                <text class="amount-num">{{ yuan(current.phase === 'refunded' ? current.payment?.amount ?? current.amount : current.amount) }}</text>
              </view>
              <button
                v-if="current.kind === 'return-demo' || (current.returnAddress && current.tone !== 'issue' && !current.payment)"
                class="sale-primary status-cta"
                @tap="openReturn"
              >
                {{ current.tracking ? '查看寄回信息' : '查看地址与填运单' }}
              </button>
              <button v-else-if="current.tone === 'issue'" class="sale-outline status-cta" @tap="openHelp">查看售后帮助</button>
              <button v-else-if="current.phase !== 'review'" class="sale-outline status-cta" @tap="showRefund">
                {{ current.phase === 'refunded' ? '查看退款详情' : '查看退款进度' }}
              </button>
            </view>
          </AfterSaleStatus>

          <!-- 卡片 2：售后进度 -->
          <view id="sale-progress" class="sale-panel">
            <view class="sale-heading">
              <text class="sale-heading-title">售后进度</text>
            </view>

            <view class="progress-strip" :style="{ '--step-count': current.steps.length }">
              <view
                v-for="(step, index) in current.steps"
                :key="step.title"
                class="progress-step"
                :class="{
                  complete: index < current.currentStep || current.tone === 'done',
                  active: index === current.currentStep && current.tone === 'active',
                  issue: index === current.currentStep && current.tone === 'issue',
                }"
              >
                <view class="step-dot">
                  <text v-if="index < current.currentStep || current.tone === 'done'" class="step-glyph">✓</text>
                  <text v-else-if="index === current.currentStep && current.tone === 'issue'" class="step-glyph">!</text>
                  <view v-else-if="index === current.currentStep && current.tone === 'active'" class="step-core" />
                </view>
                <text class="step-label">{{ step.title }}</text>
                <text v-if="step.detail" class="step-detail">{{ step.detail }}</text>
              </view>
            </view>

            <view v-if="current.tracking" class="dispatch-info">
              <text class="dispatch-carrier">{{ current.tracking.carrier }}</text>
              <text class="dispatch-num">{{ current.tracking.number }}</text>
              <button class="sale-link" aria-label="复制运单号" @tap="copy(current.tracking.number)">复制</button>
            </view>

            <view v-if="['refund', 'refunded', 'closed'].includes(current.phase)" class="progress-details">
              <view class="payment-row">
                <text class="detail-key">退款状态</text>
                <text class="detail-val" :class="current.tone === 'issue' ? 'issue-text' : 'accent-text'">{{ current.status }}</text>
              </view>
              <view v-if="current.payment?.out_refund_no" class="payment-row">
                <text class="detail-key">退款单号</text>
                <view class="inline-value">
                  <text class="mono-val">{{ current.payment.out_refund_no }}</text>
                  <button class="sale-link" aria-label="复制退款单号" @tap="copy(current.payment.out_refund_no)">复制</button>
                </view>
              </view>
              <view v-if="current.reviewNote" class="payment-row">
                <text class="detail-key">审核说明</text>
                <text class="detail-val">{{ current.reviewNote }}</text>
              </view>
            </view>
          </view>

          <!-- 卡片 3：售后商品与单据信息 -->
          <view class="sale-panel case-card">
            <view class="sale-heading case-goods-head">
              <text class="sale-heading-title">售后商品</text>
              <view class="case-shop">
                <image class="shop-icon" src="/static/storefront/icons/pay-store.svg" mode="aspectFit" aria-hidden="true" />
                <text class="shop-name">{{ current.shopName }}</text>
                <view class="shop-chevron" aria-hidden="true" />
              </view>
            </view>

            <AfterSaleProducts :products="current.products" :catalog="catalog" />

            <view class="case-facts">
              <view class="fact-row">
                <text class="fact-key">售后类型</text>
                <text class="fact-val">{{ current.kind !== 'refund' ? '退货退款' : current.scope === 'whole_order' ? '整笔退款' : '按商品退款' }}</text>
              </view>
              <view class="fact-row">
                <text class="fact-key">申请时间</text>
                <text class="fact-val mono-val">{{ displaySaleTime(current.createdAt) }}</text>
              </view>
              <view class="fact-row">
                <text class="fact-key">售后单号</text>
                <view class="inline-value">
                  <text class="fact-val mono-val">{{ current.id }}</text>
                  <button class="sale-link" aria-label="复制售后单号" @tap="copy(current.id)">复制</button>
                </view>
              </view>
              <view class="fact-row">
                <text class="fact-key">申请原因</text>
                <text class="fact-val">{{ current.reason }}</text>
              </view>
            </view>
          </view>

          <!-- 处理记录时间轴 -->
          <view v-if="current.history.length" class="sale-panel">
            <view class="sale-heading">
              <text class="sale-heading-title">处理记录</text>
            </view>
            <AfterSaleTimeline :entries="current.history" />
          </view>

          <view v-if="current.orderId && !showingDemo" class="record-actions">
            <button class="sale-outline neutral" @tap="goOrder(current.orderId, current.shopId)">查看订单</button>
            <button v-if="hasOlderForShop" class="sale-outline neutral" :disabled="historyBusy" @tap="loadOlderForShop">
              {{ historyBusy ? '正在加载…' : '加载本店更早的售后' }}
            </button>
          </view>
        </template>

        <!-- 空态：暂无售后记录 -->
        <view v-else class="sale-panel sale-empty">
          <view class="empty-badge">
            <image class="empty-svg" src="/static/storefront/icons/as-refund-red.svg" mode="aspectFit" aria-hidden="true" />
          </view>
          <text class="empty-title">{{ saleId ? '该售后单暂不可查看' : '暂无售后记录' }}</text>
          <text class="sale-muted">订单出现问题时，可在此查看退款进度或发起申请</text>
          <button class="sale-outline empty-cta" @tap="section = 'apply'">查看可申请订单</button>
        </view>
      </template>

      <!-- 售后申请 -->
      <template v-else-if="section === 'apply'">
        <view class="sale-callout">
          <image class="callout-icon" src="/static/storefront/icons/set-info.svg" mode="aspectFit" aria-hidden="true" />
          <text>选择店铺订单后，可核对可退商品、数量和退款金额。</text>
        </view>

        <view v-if="needsLogin || showingDemo || !candidates.length" class="sale-panel sale-empty">
          <view class="empty-badge">
            <image class="empty-svg" src="/static/storefront/icons/as-doc-red.svg" mode="aspectFit" aria-hidden="true" />
          </view>
          <text class="empty-title">{{ needsLogin || showingDemo ? '登录后可查看可申请的订单' : '当前没有可申请的订单' }}</text>
          <button v-if="needsLogin || showingDemo" class="sale-primary empty-cta" @tap="login">去登录</button>
          <button v-else class="sale-outline empty-cta" @tap="openOrders">查看我的订单</button>
          <button v-if="showingDemo" class="sale-outline neutral empty-cta" @tap="openApplication(demoApplicationOrderId, demoApplicationShopId)">
            试用申请售后演示
          </button>
        </view>

        <view v-for="{ order, shop } in candidates" :key="shop.id" class="sale-panel">
          <view class="sale-heading">
            <view class="case-shop">
              <image class="shop-icon" src="/static/storefront/icons/pay-store.svg" mode="aspectFit" aria-hidden="true" />
              <text class="shop-name shop-name--bold">{{ shop.store_name }}</text>
            </view>
          </view>
          <view v-for="item in shop.items" :key="item.id" class="application-items">
            <text class="app-item-name">{{ item.name }}</text>
            <text class="app-item-qty">可退 {{ item.refundable_quantity }} 件</text>
          </view>
          <view class="apply-row">
            <text class="sale-muted mono-val">{{ displaySaleTime(order.created_at) }}</text>
            <button class="sale-outline apply-btn" @tap="openApplication(order.id, shop.id)">申请售后</button>
          </view>
        </view>
      </template>

      <!-- 售后帮助 -->
      <template v-else>
        <view class="sale-panel">
          <view class="sale-heading">
            <text class="sale-heading-title">售后常见问题</text>
          </view>
          <view v-for="(faq, fIdx) in questions" :key="faq.title" class="faq-row" :class="{ 'faq-row--first': fIdx === 0 }">
            <button class="faq-question" :aria-expanded="activeQuestion === faq.title" @tap="activeQuestion = activeQuestion === faq.title ? '' : faq.title">
              <text class="faq-q-text">{{ faq.title }}</text>
              <view class="faq-chevron" :class="{ open: activeQuestion === faq.title }" aria-hidden="true" />
            </button>
            <text v-if="activeQuestion === faq.title" class="faq-answer">{{ faq.answer }}</text>
          </view>
        </view>

        <view class="sale-panel help-actions">
          <button class="sale-outline neutral" @tap="openHelp">前往帮助中心</button>
          <!-- #ifdef MP-WEIXIN -->
          <button class="sale-primary" open-type="contact" session-from="consumer-after-sale">联系客服</button>
          <!-- #endif -->
        </view>

        <button v-if="afterSalePreview" class="sale-outline neutral demo-return-btn" @tap="openReturn">查看退货寄回演示</button>
      </template>

      <button
        v-if="!loading && !error && section !== 'help' && !orderId && offset < total"
        class="sale-outline neutral more-orders"
        :disabled="paging"
        @tap="loadMore"
      >
        {{ paging ? '正在加载…' : '继续查找更早的订单' }}
      </button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import AfterSaleProducts from '@/components/AfterSaleProducts.vue'
import AfterSaleStatus from '@/components/AfterSaleStatus.vue'
import AfterSaleTimeline from '@/components/AfterSaleTimeline.vue'
import { fetchProduct, yuan } from '@/services/api'
import {
  afterSaleApplyUrl, afterSaleOrderUrl, afterSalePreview, demoReturnCase, displaySaleTime, findShopSale, hasRefundOption,
  readReturnTracking, returnCaseUrl, returnDemoUrl, toRefundCase, type ReturnTracking, type SalePhase,
} from '@/services/after-sale-ui'
import { applicationPreview, demoApplicationOrderId, demoApplicationShopId, previewRefundStates, sampleRefund } from '@/services/after-sale-application'
import { fetchAfterSales, fetchOrder, fetchOrders, token, type ConsumerOrder } from '@/services/consumer'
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

const tabs = [
  { key: 'records', label: '售后记录', activeIcon: '/static/storefront/icons/as-headset-red.svg', idleIcon: '/static/storefront/icons/as-headset-gray.svg' },
  { key: 'apply', label: '售后申请', activeIcon: '/static/storefront/icons/as-doc-red.svg', idleIcon: '/static/storefront/icons/as-doc-gray.svg' },
  { key: 'help', label: '售后帮助', activeIcon: '/static/storefront/icons/as-help-red.svg', idleIcon: '/static/storefront/icons/as-help-gray.svg' },
] as const

const statusCopy: Record<SalePhase, { description: string; icon: string }> = {
  review: { description: '申请已提交，商家审核结果将在这里更新。', icon: 'live-hall-clock' },
  refund: { description: '商家已通过审核。退款状态和退款单号可在下方查看。', icon: 'mine-refund' },
  refunded: { description: '退款已确认，可在原支付渠道查看到账记录。', icon: 'inbox-check' },
  rejected: { description: '商家未通过本次申请。如有疑问，可通过售后帮助联系平台。', icon: 'settings-info' },
  closed: { description: '这笔退款已关闭。如需查询后续处理方式，可联系平台。', icon: 'settings-info' },
  return: { description: '商家已通过审核。请先核对退货地址，寄出商品后填写运单。', icon: 'truck' },
  receive: { description: '运单已填写。商家签收后，售后进度会在这里更新。', icon: 'mine-package' },
  inspect: { description: '商家已签收包裹。验货通过后进入退款处理。', icon: 'shield' },
}

const questions = [
  { title: '如何申请退款？', answer: '在「售后申请」选择对应的店铺订单。进入申请页选择退款方式、填写原因并核对金额。提交后可直接查看售后进度。' },
  { title: '审核通过后，退款什么时候到账？', answer: '审核通过只是售后申请已通过。请在「售后记录」查看微信退款状态，到账时间以实际入账为准。' },
  { title: '需要寄回商品时怎么办？', answer: '请先从订单或客服处确认寄回方式和准确地址。本地退货演示里的地址不可用于实际寄件。' },
]

const section = ref<typeof tabs[number]['key']>('records')
const activeQuestion = ref('')
const orders = ref<ConsumerOrder[]>([])
const orderId = ref('')
const shopId = ref('')
const saleId = ref('')
const selectedId = ref('')
const offset = ref(0)
const total = ref(0)
const catalog = ref<Record<string, string>>({})
const loading = ref(true)
const paging = ref(false)
const historyBusy = ref(false)
const error = ref('')
const signedIn = ref(false)
const explicitDemo = ref(false)
const tracking = ref<ReturnTracking>()
let requestSequence = 0

const previewRequest = computed(() => sampleRefund(orderId.value, shopId.value, saleId.value))
const needsLogin = computed(() => !signedIn.value && !showingDemo.value && !previewRequest.value)
const showingDemo = computed(() => afterSalePreview && !orderId.value && (explicitDemo.value || !signedIn.value))
const demoRefunds = previewRefundStates()
const demoImages = applicationPreview(demoApplicationOrderId)?.images || {}
const scopedShops = computed(() => orders.value.flatMap(order => order.stores
  .filter(shop => !shopId.value || shop.id === shopId.value).map(shop => ({ order, shop }))))
const records = computed(() => {
  if (showingDemo.value) return [demoReturnCase(tracking.value), ...demoRefunds]
  return scopedShops.value.flatMap(({ order, shop }) => shop.after_sales.map(sale => toRefundCase(order, shop, sale)))
    .sort((a, b) => Date.parse(b.createdAt) - Date.parse(a.createdAt))
})
const current = computed(() => records.value.find(row => row.id === selectedId.value)
  || (saleId.value ? undefined : records.value[0]))
const currentShop = computed(() => scopedShops.value.find(({ shop }) => shop.id === current.value?.shopId)?.shop)
const hasOlderForShop = computed(() => !!currentShop.value && currentShop.value.after_sale_count > currentShop.value.after_sales.length)
const candidates = computed(() => scopedShops.value.filter(({ shop }) => hasRefundOption(shop)))
const requestedImages = new Set<string>()

watch(current, record => {
  if (previewRequest.value || showingDemo.value) return
  for (const { productId } of record?.products || []) {
    if (!productId || requestedImages.has(productId)) continue
    requestedImages.add(productId)
    void fetchProduct(productId).then(product => {
      catalog.value = { ...catalog.value, [productId]: storefrontPhotos(product)[0] || '' }
    }).catch(() => {})
  }
}, { immediate: true })

function goBack() {
  if (getCurrentPages().length > 1) uni.navigateBack()
  else uni.reLaunch({ url: '/pages/mine/index' })
}

async function reload() {
  const sequence = ++requestSequence
  const account = token()
  signedIn.value = !!account
  tracking.value = showingDemo.value ? readReturnTracking() : undefined
  error.value = ''
  offset.value = 0
  total.value = 0
  paging.value = false
  orders.value = []
  if (showingDemo.value) {
    catalog.value = demoImages
    loading.value = false
    return
  }
  const sample = previewRequest.value
  if (sample) {
    catalog.value = applicationPreview(orderId.value)?.images || {}
    selectedId.value = sample.sale.id
    orders.value = [{ ...sample.order, stores: [{ ...sample.shop, after_sales: [sample.sale], after_sale_count: 1 }] }]
    loading.value = false
    return
  }
  loading.value = !!account
  if (!account) return
  try {
    if (!orderId.value) {
      const page = await fetchOrders(20)
      if (sequence !== requestSequence || account !== token()) return
      orders.value = page.items
      offset.value = page.items.length
      total.value = page.total
      return
    }
    const order = await fetchOrder(orderId.value)
    if (sequence !== requestSequence || account !== token()) return
    const shop = order.stores.find(row => row.id === shopId.value)
    if (shop && saleId.value) {
      await findShopSale(shop, saleId.value, () => sequence === requestSequence && account === token())
      if (sequence !== requestSequence || account !== token()) return
      selectedId.value = saleId.value
    }
    if (sequence === requestSequence && account === token()) orders.value = [order]
  } catch (reason) {
    if (sequence === requestSequence && account === token()) error.value = reason instanceof Error ? reason.message : '售后信息加载失败'
  } finally {
    if (sequence === requestSequence) {
      loading.value = false
      signedIn.value = !!token()
      if (showingDemo.value) tracking.value = readReturnTracking()
    }
  }
}

async function loadMore() {
  if (paging.value || offset.value >= total.value) return
  paging.value = true
  const sequence = requestSequence
  const account = token()
  try {
    const page = await fetchOrders(20, offset.value)
    if (sequence !== requestSequence || account !== token()) return
    const known = new Set(orders.value.map(order => order.id))
    orders.value = [...orders.value, ...page.items.filter(item => !known.has(item.id))]
    offset.value += page.items.length
    total.value = page.items.length ? page.total : offset.value
  } catch (reason) {
    if (sequence === requestSequence) toast(reason instanceof Error ? reason.message : '读取更早订单失败')
  } finally {
    if (sequence === requestSequence) paging.value = false
  }
}

async function loadOlderForShop() {
  const shop = currentShop.value
  if (!shop || historyBusy.value) return
  historyBusy.value = true
  const sequence = requestSequence
  const account = token()
  try {
    const page = await fetchAfterSales(shop.id, shop.after_sales.length)
    if (sequence !== requestSequence || account !== token()) return
    const known = new Set(shop.after_sales.map(sale => sale.id))
    shop.after_sales.push(...page.items.filter(sale => !known.has(sale.id)))
    shop.after_sale_count = page.items.length ? page.total : shop.after_sales.length
  } catch (reason) {
    if (sequence === requestSequence) toast(reason instanceof Error ? reason.message : '读取售后记录失败')
  } finally {
    historyBusy.value = false
  }
}

function toast(title: string) { uni.showToast({ title, icon: 'none' }) }
function copy(data: string) { uni.setClipboardData({ data }) }
function login() { uni.navigateTo({ url: '/pages/auth/login' }) }
function openHelp() { uni.navigateTo({ url: '/pages/support/help?category=refund' }) }
function openOrders() { uni.navigateTo({ url: '/pages/orders/index' }) }
function openReturn() {
  const sale = current.value
  if (sale) uni.navigateTo({ url: sale.kind === 'return-demo' ? returnDemoUrl() : returnCaseUrl(sale) })
}
function showRefund() { uni.pageScrollTo({ selector: '#sale-progress', offsetTop: -105, duration: 220 }) }
function openApplication(order: string, shop: string) { uni.navigateTo({ url: afterSaleApplyUrl(order, shop) }) }
function goOrder(order: string, shop: string) {
  if (previewRequest.value || (order === orderId.value && getCurrentPages().slice(-2, -1)[0]?.route === 'pages/orders/detail')) return uni.navigateBack()
  uni.navigateTo({ url: afterSaleOrderUrl(order, shop) })
}

onLoad(options => {
  orderId.value = String(options?.order || '')
  shopId.value = String(options?.shop || '')
  saleId.value = String(options?.case || '')
  explicitDemo.value = options?.preview === '1'
  if (options?.section === 'apply') section.value = 'apply'
})
onShow(() => { void reload() })
</script>

<style scoped src="./sale.css"></style>
<style scoped>
.as-nav {
  position: sticky;
  top: 0;
  z-index: 20;
  background: #f5f5f7;
}

.as-nav-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 8px;
}

.as-nav-back,
.sale-tab,
.faq-question {
  margin: 0;
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  line-height: 1.3;
}

.as-nav-back::after,
.sale-tab::after,
.case-chip::after,
.faq-question::after {
  border: 0;
}

.as-nav-back {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  flex: none;
}

.as-back-chevron {
  width: 10px;
  height: 10px;
  border-left: 2px solid #1a1a1a;
  border-bottom: 2px solid #1a1a1a;
  transform: rotate(45deg);
  margin-left: 4px;
}

.as-nav-title {
  flex: 1;
  text-align: center;
  color: #1a1a1a;
  font-size: 18px;
  font-weight: 700;
  letter-spacing: 0.2px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.as-nav-spacer {
  width: 44px;
  height: 44px;
  flex: none;
}

.sale-tabs {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  padding: 6px 4px;
  border-radius: 14px;
  background: #ffffff;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.025);
}

.sale-tab {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  min-height: 58px;
  padding: 4px 4px 8px;
  color: #555555;
  font-size: 13.5px;
  font-weight: 500;
}

.sale-tab--sep::after {
  position: absolute;
  left: 0;
  top: 24%;
  height: 52%;
  width: 1px;
  background: #f0f0f3;
  content: '';
}

.sale-tab.active {
  color: #dc2430;
  font-weight: 700;
}

.tab-icon {
  width: 21px;
  height: 21px;
}

.tab-label {
  color: inherit;
  line-height: 1.25;
}

.tab-indicator {
  position: absolute;
  bottom: 2px;
  left: 50%;
  width: 26px;
  height: 3px;
  border-radius: 999px;
  background: #dc2430;
  transform: translateX(-50%);
}

.case-list {
  white-space: nowrap;
}

.case-row {
  display: inline-flex;
  gap: 8px;
  padding: 2px 0;
}

.case-chip {
  margin: 0;
  height: 32px;
  padding: 0 12px;
  border: 1px solid #e5e6eb;
  border-radius: 999px;
  background: #ffffff;
  color: #555555;
  font-size: 12px;
  font-weight: 500;
  line-height: 30px;
  white-space: nowrap;
}

.case-chip.selected {
  border-color: #dc2430;
  background: #fff2f3;
  color: #dc2430;
  font-weight: 700;
}

.status-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid #f1f1f4;
}

.status-amount {
  display: flex;
  align-items: baseline;
  font-variant-numeric: tabular-nums;
}

.amount-label {
  color: #666666;
  font-size: 13px;
  margin-right: 6px;
}

.amount-symbol {
  color: #dc2430;
  font-size: 14px;
  font-weight: 700;
  margin-right: 1px;
}

.amount-num {
  color: #dc2430;
  font-size: 21px;
  font-weight: 800;
  line-height: 1.1;
}

.status-cta {
  min-height: 34px;
  padding: 0 16px;
  font-size: 13px;
}

.review-reason {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 12px;
  padding: 10px 12px;
  border-radius: 10px;
  background: #fff5f5;
  font-size: 13px;
  line-height: 1.5;
}

.review-reason-title {
  color: #dc2430;
  font-weight: 700;
}

.review-reason-body {
  color: #555555;
}

.progress-strip {
  display: grid;
  grid-template-columns: repeat(var(--step-count), minmax(0, 1fr));
  margin: 4px 0 14px;
}

.progress-step {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  min-width: 0;
  text-align: center;
}

.progress-step:not(:last-child)::after {
  position: absolute;
  top: 12px;
  left: 50%;
  width: 100%;
  height: 1.5px;
  background: #e5e6eb;
  content: '';
}

.progress-step.complete::after {
  background: #dc2430;
}

.step-dot {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  border: 1.5px solid #d4d5dc;
  background: #ffffff;
  color: #8c8c8c;
  box-sizing: border-box;
}

.complete .step-dot {
  border-color: #dc2430;
  background: #dc2430;
  color: #ffffff;
}

.active .step-dot {
  border-color: transparent;
  background: rgba(220, 36, 48, 0.14);
}

.step-core {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  background: #dc2430;
}

.issue .step-dot {
  border-color: #d96b1f;
  background: #fff3eb;
  color: #d96b1f;
}

.step-glyph {
  font-size: 12px;
  font-weight: 800;
  line-height: 1;
}

.step-label {
  color: #8c8c8c;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.3;
}

.complete .step-label {
  color: #333333;
  font-weight: 600;
}

.active .step-label {
  color: #dc2430;
  font-weight: 700;
}

.issue .step-label {
  color: #d96b1f;
  font-weight: 700;
}

.step-detail {
  padding: 0 2px;
  color: #8c8c8c;
  font-size: 10.5px;
  line-height: 1.3;
  overflow-wrap: anywhere;
}

.dispatch-info {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  padding: 10px 12px;
  border-radius: 10px;
  background: #f6f7f9;
  font-size: 13px;
}

.dispatch-carrier {
  color: #1a1a1a;
  font-weight: 700;
  flex: none;
}

.dispatch-num {
  flex: 1;
  min-width: 0;
  color: #555555;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.progress-details {
  padding: 4px 12px;
  border-radius: 10px;
  background: #f6f7f9;
}

.payment-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  min-height: 36px;
  padding: 4px 0;
  font-size: 13px;
}

.payment-row + .payment-row {
  border-top: 1px solid #eceef2;
}

.detail-key {
  flex: none;
  color: #8c8c8c;
}

.detail-val {
  min-width: 0;
  color: #1a1a1a;
  text-align: right;
  overflow-wrap: anywhere;
}

.accent-text {
  color: #dc2430;
  font-weight: 700;
}

.issue-text {
  color: #d96b1f;
  font-weight: 700;
}

.inline-value {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  min-width: 0;
  flex: 1;
}

.mono-val {
  color: #333333;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
  text-align: right;
}

.case-goods-head {
  align-items: center;
}

.case-shop {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
}

.shop-icon {
  width: 17px;
  height: 17px;
  flex: none;
}

.shop-name {
  color: #333333;
  font-size: 13.5px;
  font-weight: 600;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.shop-name--bold {
  color: #1a1a1a;
  font-size: 15px;
  font-weight: 700;
}

.shop-chevron {
  width: 5px;
  height: 5px;
  flex: none;
  border-top: 1.5px solid #9a9aa2;
  border-right: 1.5px solid #9a9aa2;
  transform: rotate(45deg);
}

.case-facts {
  margin-top: 14px;
  padding-top: 10px;
  border-top: 1px solid #f1f1f4;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.fact-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  font-size: 13px;
  line-height: 1.45;
}

.fact-key {
  flex: none;
  color: #8c8c8c;
}

.fact-val {
  min-width: 0;
  color: #333333;
  text-align: right;
  overflow-wrap: anywhere;
}

.empty-badge {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 54px;
  height: 54px;
  border-radius: 50%;
  background: #fff2f3;
}

.empty-svg {
  width: 28px;
  height: 28px;
}

.empty-title {
  color: #1a1a1a;
  font-size: 15px;
  font-weight: 700;
}

.empty-cta {
  margin-top: 6px;
}

.callout-icon {
  width: 17px;
  height: 17px;
  flex: none;
  opacity: 0.65;
}

.application-items {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 10px;
  padding: 9px 0;
  border-top: 1px solid #f1f1f4;
  font-size: 14px;
}

.app-item-name {
  color: #1a1a1a;
  font-weight: 500;
  min-width: 0;
}

.app-item-qty {
  flex: none;
  color: #dc2430;
  font-size: 12.5px;
  font-weight: 600;
}

.apply-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid #f1f1f4;
}

.apply-btn {
  min-height: 32px;
  padding: 0 14px;
  font-size: 13px;
}

.faq-row {
  border-top: 1px solid #f1f1f4;
}

.faq-row--first {
  border-top: 0;
}

.faq-question {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-height: 46px;
  padding: 10px 0;
  text-align: left;
}

.faq-q-text {
  flex: 1;
  color: #1a1a1a;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.4;
}

.faq-chevron {
  width: 6px;
  height: 6px;
  flex: none;
  border-top: 1.6px solid #9a9aa2;
  border-right: 1.6px solid #9a9aa2;
  transform: rotate(45deg);
  transition: transform 0.16s ease;
}

.faq-chevron.open {
  transform: rotate(135deg);
}

.faq-answer {
  display: block;
  padding: 0 0 12px;
  color: #666666;
  font-size: 13px;
  line-height: 1.6;
}

.record-actions,
.help-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.record-actions button,
.help-actions button {
  flex: 1;
}

.demo-return-btn,
.more-orders {
  align-self: center;
}
</style>
