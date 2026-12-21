<template>
  <view class="payment-page">
    <view class="pay-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="pay-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="pay-nav-back" aria-label="返回" @tap="back">
          <view class="pay-back-chevron" aria-hidden="true" />
        </button>
        <text class="pay-nav-title" role="heading">{{ navTitle }}</text>
        <view class="pay-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="pay-body">
      <view v-if="loading && !order" class="pay-card pay-state-card" role="status">
        <view class="state-ring state-ring--neutral"><view class="pay-spinner" /></view>
        <text class="state-title">正在读取订单…</text>
        <text class="state-desc">请稍候，正在同步订单商品与应付金额</text>
      </view>

      <view v-else-if="!order" class="pay-card pay-state-card">
        <view class="state-ring state-ring--neutral"><text class="state-glyph">!</text></view>
        <text class="state-title">{{ needsLogin ? '请先登录' : '暂时无法查看支付信息' }}</text>
        <text class="state-desc">{{ loadError }}</text>
        <view class="state-actions">
          <button v-if="needsLogin" class="pay-btn-primary" @tap="login">去登录</button>
          <button v-else-if="orderId" class="pay-btn-primary" @tap="load()">重新加载</button>
          <button class="pay-btn-outline" @tap="openOrders">查看订单列表</button>
        </view>
      </view>

      <!-- 主界面：支付订单 -->
      <template v-else-if="phase === 'method'">
        <view class="pay-card pay-order-card">
          <view v-for="(store, storeIndex) in displayStores" :key="store.id || storeIndex" class="store-block" :class="{ 'store-block--next': storeIndex > 0 }">
            <view class="store-head" @tap="openStore(store.store_id)">
              <image class="store-icon" src="/static/storefront/icons/pay-store.png" mode="aspectFit" aria-hidden="true" />
              <text class="store-name">{{ store.store_name }}</text>
              <view class="chevron-right" aria-hidden="true" />
            </view>

            <view v-for="item in store.items" :key="item.id" class="goods-row">
              <view class="goods-thumb">
                <image
                  v-if="itemImage(item.product_id)"
                  class="goods-img"
                  :src="itemImage(item.product_id)"
                  mode="aspectFill"
                />
                <image
                  v-else
                  class="goods-placeholder"
                  src="/static/storefront/product-placeholder.png"
                  mode="aspectFill"
                  aria-hidden="true"
                />
              </view>
              <view class="goods-info">
                <view class="goods-top">
                  <text class="goods-title">{{ item.name }}</text>
                  <text class="goods-spec">{{ itemSpec(item.unit) }}</text>
                </view>
                <view class="goods-bottom">
                  <view class="price-inline price-inline--item">
                    <text class="price-symbol">¥</text>
                    <text class="price-whole">{{ splitMoney(item.unit_price).whole }}</text>
                    <text class="price-frac">{{ splitMoney(item.unit_price).frac }}</text>
                  </view>
                  <text class="goods-qty">×{{ item.quantity }}</text>
                </view>
              </view>
            </view>
          </view>

          <view class="fee-list">
            <view class="fee-row">
              <text class="fee-label">商品总价</text>
              <text class="fee-value">¥{{ yuan(goodsAmount) }}</text>
            </view>
            <view class="fee-row">
              <text class="fee-label">运费</text>
              <text class="fee-value">¥{{ yuan(deliveryAmount) }}</text>
            </view>
            <view class="fee-row">
              <text class="fee-label">优惠券</text>
              <view class="fee-discount-wrap">
                <text class="fee-discount" :class="{ 'fee-discount--zero': couponAmount <= 0 }">
                  {{ couponAmount > 0 ? '- ¥' + yuan(couponAmount) : '¥0.00' }}
                </text>
                <view v-if="couponAmount > 0" class="chevron-right chevron-right--sm" aria-hidden="true" />
              </view>
            </view>
            <view v-if="pointsAmount > 0" class="fee-row">
              <text class="fee-label">积分抵扣</text>
              <text class="fee-discount">- ¥{{ yuan(pointsAmount) }}</text>
            </view>
          </view>

          <view v-if="order.wallet_applied_cents" class="fee-row">
            <text class="fee-label">储值余额已抵扣</text>
            <text class="fee-value">-¥{{ yuan(order.wallet_applied_cents / 100) }}</text>
          </view>

          <view class="card-divider" />

          <view class="total-row">
            <text class="total-label">{{ order.wallet_applied_cents ? '剩余需微信支付' : '需支付' }}</text>
            <view class="price-inline price-inline--total">
              <text class="total-symbol">¥</text>
              <text class="total-whole">{{ splitMoney(order.cash_payable_amount ?? order.total_amount).whole }}</text>
              <text class="total-frac">{{ splitMoney(order.cash_payable_amount ?? order.total_amount).frac }}</text>
            </view>
          </view>
        </view>

        <view class="pay-card pay-method-card">
          <text class="method-heading">选择支付方式</text>
          <view class="method-row">
            <image class="wechat-icon" src="/static/storefront/icons/pay-wechat.png" mode="aspectFit" aria-hidden="true" />
            <view class="method-copy">
              <view class="method-title-row">
                <text class="method-name">微信支付</text>
                <text class="recommend-tag">推荐</text>
              </view>
              <text class="method-desc">使用微信支付，安全便捷</text>
            </view>
            <view class="radio-ring" aria-label="已选择微信支付">
              <view class="radio-core" />
            </view>
          </view>
        </view>

        <view class="trust-strip" aria-label="交易安全保障">
          <view class="trust-cell">
            <image class="trust-icon" src="/static/storefront/icons/pay-shield.png" mode="aspectFit" aria-hidden="true" />
            <text class="trust-text">支付安全保障</text>
          </view>
          <view class="trust-cell trust-cell--mid">
            <image class="trust-icon" src="/static/storefront/icons/pay-lock.png" mode="aspectFit" aria-hidden="true" />
            <text class="trust-text">平台交易担保</text>
          </view>
          <view class="trust-cell">
            <image class="trust-icon" src="/static/storefront/icons/pay-shield.png" mode="aspectFit" aria-hidden="true" />
            <text class="trust-text">资金安全无忧</text>
          </view>
        </view>

        <view class="pay-cta-wrap">
          <button class="pay-btn-primary" :disabled="!canPay" @tap="pay">
            立即支付 ¥{{ yuan(order.cash_payable_amount ?? order.total_amount) }}
          </button>
        </view>

        <view v-if="!demo" class="order-aux">
          <view class="aux-line">
            <text class="aux-text" selectable>订单号 {{ order.id }}</text>
            <text class="aux-link" @tap="copyOrder">复制</text>
            <template v-if="deadline !== null">
              <text class="aux-sep">·</text>
              <text class="aux-text">{{ deadline > 0 ? '剩余 ' + paymentCountdown(deadline) : '已到付款截止时间' }}</text>
            </template>
          </view>
          <button
            v-if="order.status === 'pending_payment' && status !== 'unconfirmed'"
            class="aux-cancel"
            :disabled="busy || loading"
            @tap="cancel"
          >
            取消订单
          </button>
        </view>
      </template>

      <!-- 支付中 / 核对结果 -->
      <template v-else-if="phase === 'processing'">
        <view class="pay-card pay-state-card" role="status">
          <view class="state-ring state-ring--warm"><view class="pay-spinner pay-spinner--warm" /></view>
          <text class="state-title">{{ verification ? '正在核对支付结果' : '支付处理中' }}</text>
          <text class="state-desc">
            {{ verification ? '系统正在读取这笔订单的付款状态…' : demo ? '正在生成本次演示的支付结果…' : '正在向微信支付发起支付，请稍候…' }}
          </text>
          <view class="card-divider" />
          <view class="meta-rows">
            <view class="meta-row">
              <text class="meta-label">订单编号</text>
              <view class="meta-val-wrap">
                <text class="meta-val" selectable>{{ order.id }}</text>
                <text class="meta-copy" @tap="copyOrder">复制</text>
              </view>
            </view>
            <view class="meta-row">
              <text class="meta-label">应付金额</text>
              <text class="meta-amount">¥{{ yuan(order.total_amount) }}</text>
            </view>
            <view v-if="deadline !== null && deadline > 0" class="meta-row">
              <text class="meta-label">付款时限</text>
              <text class="meta-val">剩余 {{ paymentCountdown(deadline) }}</text>
            </view>
          </view>
        </view>

        <view class="pay-cta-wrap">
          <button class="pay-btn-primary" disabled>
            {{ verification ? '正在核对支付结果…' : '支付处理中…' }}
          </button>
          <text class="cta-note">请勿重复支付，支付结果将在订单页面同步更新</text>
        </view>
      </template>

      <!-- 支付结果与异常状态 -->
      <template v-else>
        <view class="pay-card pay-state-card" role="status">
          <view
            class="state-ring"
            :class="{
              'state-ring--success': status === 'success',
              'state-ring--error': status === 'failure',
              'state-ring--warm': status === 'unconfirmed',
              'state-ring--neutral': status === 'expired' || status === 'cancelled' || status === 'pending',
            }"
            aria-hidden="true"
          >
            <view v-if="status === 'success'" class="css-check" />
            <text v-else-if="status === 'failure'" class="state-glyph">×</text>
            <text v-else-if="status === 'unconfirmed'" class="state-glyph">!</text>
            <text v-else class="state-glyph">−</text>
          </view>

          <text class="state-title">{{ resultCopy.label }}</text>
          <text class="state-desc">{{ resultCopy.note }}</text>

          <view v-if="resultAlert" class="result-alert" :class="'alert-' + resultAlert.tone" role="alert">
            <text class="alert-text">{{ resultAlert.text }}</text>
          </view>

          <view class="card-divider" />

          <view class="meta-rows">
            <view class="meta-row">
              <text class="meta-label">订单编号</text>
              <view class="meta-val-wrap">
                <text class="meta-val" selectable>{{ order.id }}</text>
                <text class="meta-copy" @tap="copyOrder">复制</text>
              </view>
            </view>
            <view class="meta-row">
              <text class="meta-label">{{ status === 'success' ? '实付金额' : status === 'failure' || status === 'pending' ? '应付金额' : '订单金额' }}</text>
              <text class="meta-amount">¥{{ yuan(order.total_amount) }}</text>
            </view>
            <view v-if="status === 'success'" class="meta-row">
              <text class="meta-label">支付方式</text>
              <text class="meta-val">{{ paymentMethodLabel }}</text>
            </view>
            <view v-if="status === 'success' && !demo && walletPaidCents > 0" class="meta-row">
              <text class="meta-label">储值余额实付</text>
              <text class="meta-val">¥{{ yuan(walletPaidCents / 100) }}</text>
            </view>
            <view v-if="status === 'success' && !demo && walletPaidCents > 0 && cashPaidCents > 0" class="meta-row">
              <text class="meta-label">微信支付实付</text>
              <text class="meta-val">¥{{ yuan(cashPaidCents / 100) }}</text>
            </view>
            <view v-if="status === 'success' && paidAtLabel" class="meta-row">
              <text class="meta-label">付款时间</text>
              <text class="meta-val">{{ paidAtLabel }}</text>
            </view>
            <view v-if="status === 'expired' || status === 'cancelled'" class="meta-row">
              <text class="meta-label">订单状态</text>
              <text class="meta-val">{{ status === 'expired' ? '已超时关闭' : '已取消' }}</text>
            </view>
            <view v-if="deadline !== null && order.status === 'pending_payment' && status !== 'unconfirmed'" class="meta-row">
              <text class="meta-label">付款时限</text>
              <text class="meta-val">
                {{ deadline > 0 ? '剩余 ' + paymentCountdown(deadline) : '已到付款截止时间' }}
                <text v-if="expiresAtLabel">（{{ expiresAtLabel }} 前）</text>
              </text>
            </view>
          </view>
        </view>

        <view v-if="status === 'failure' || status === 'unconfirmed'" class="pay-card tips-card">
          <view class="tips-head">
            <text class="tips-title">{{ status === 'unconfirmed' ? '处理说明' : '温馨提示' }}</text>
            <!-- #ifdef MP-WEIXIN -->
            <button class="tips-contact" open-type="contact" session-from="consumer-payment">联系客服</button>
            <!-- #endif -->
            <!-- #ifndef MP-WEIXIN -->
            <button class="tips-contact" @tap="contactSupport">联系客服</button>
            <!-- #endif -->
          </view>
          <text v-if="status === 'unconfirmed'" class="tips-line">• 系统正在与微信核对支付结果，请勿重复发起支付。</text>
          <text v-if="status === 'unconfirmed'" class="tips-line">• {{ requiresReview ? '请保留微信支付凭证，核对结果会随刷新同步。' : '点击下方「刷新支付状态」可读取服务端最新确认结果。' }}</text>
          <text v-if="status === 'failure'" class="tips-line">• 请保持网络稳定，并在付款截止前完成支付。</text>
          <text v-if="status === 'failure'" class="tips-line">• 如多次支付失败，可查看订单状态或联系客服处理。</text>
        </view>

        <view class="result-actions">
          <button v-if="status === 'unconfirmed'" class="pay-btn-primary" :disabled="loading" @tap="refreshPayment">
            {{ loading ? '正在刷新…' : '刷新支付状态' }}
          </button>
          <button v-else-if="status === 'success'" class="pay-btn-primary" @tap="demo ? goHome() : openOrder()">
            {{ demo ? '返回首页' : '查看订单' }}
          </button>
          <button v-else-if="canPay" class="pay-btn-primary" @tap="phase = 'method'">
            {{ status === 'failure' ? '重新支付' : '继续支付' }} ¥{{ yuan(order.cash_payable_amount ?? order.total_amount) }}
          </button>
          <button v-else-if="!demo && order.status === 'pending_payment'" class="pay-btn-primary" disabled>
            {{ capabilityUnknown ? '暂无法确认支付能力' : !enabled ? '当前环境暂未开通微信支付' : '请在微信小程序内完成支付' }}
          </button>
          <button v-else-if="!demo" class="pay-btn-primary" @tap="openOrder">查看订单</button>

          <view class="result-secondary-row">
            <button v-if="!demo && status !== 'expired' && status !== 'cancelled' && status !== 'success'" class="pay-btn-outline" @tap="openOrder">查看订单</button>
            <button v-if="!demo && (status === 'expired' || status === 'cancelled' || (order.status === 'pending_payment' && !canPay && status !== 'unconfirmed'))" class="pay-btn-outline" :disabled="busy || loading" @tap="load(false, true)">
              {{ loading ? '正在刷新…' : '刷新状态' }}
            </button>
            <button v-if="(status === 'success' || status === 'failure') && !demo" class="pay-btn-outline" @tap="goHome">返回首页</button>
            <button v-if="demo" class="pay-btn-outline" @tap="phase = 'method'">返回支付订单</button>
          </view>

          <button
            v-if="!demo && order.status === 'pending_payment' && status !== 'unconfirmed'"
            class="aux-cancel"
            :disabled="busy || loading"
            @tap="cancel"
          >
            取消订单
          </button>
        </view>
      </template>

      <!-- 演示状态切换（仅 preview=1 时展示在底部，不干扰主屏还原） -->
      <view v-if="demo" class="demo-bar" aria-label="支付演示状态切换">
        <text class="demo-label">演示状态</text>
        <view class="demo-chips">
          <button
            v-for="item in scenarios"
            :key="item.key"
            class="demo-chip"
            :class="{ 'demo-chip--active': scenario === item.key }"
            :disabled="busy"
            @tap="chooseScenario(item.key)"
          >
            {{ item.label }}
          </button>
        </view>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { onHide, onLoad, onShow, onUnload } from '@dcloudio/uni-app'
import { fetchProduct, yuan } from '@/services/api'
import { cancelOrder, ConsumerApiError, fetchOrder, isLoggedIn, paymentCapabilities, refreshOrderPaymentStatus, token, type ConsumerOrder } from '@/services/consumer'
import { paymentCountdown, paymentResult, paymentSeconds, requestOrderPayment, type PaymentAttempt } from '@/services/order-payment'
import { requestWechatSubscribe } from '@/services/notifications'
import { productImageSource } from '@/services/product-image'
import { storefrontPhotos } from '@/services/storefront-media'

const previewEnabled = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'
let wechatRuntime = false
// #ifdef MP-WEIXIN
wechatRuntime = true
// #endif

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

type DemoScenario = 'pending' | 'success' | 'failure' | 'unconfirmed' | 'review' | 'expired' | 'cancelled' | 'unavailable'
const scenarios: { key: DemoScenario; label: string }[] = [
  { key: 'pending', label: '待支付' },
  { key: 'success', label: '支付成功' },
  { key: 'failure', label: '支付失败' },
  { key: 'unconfirmed', label: '待确认' },
  { key: 'review', label: '需核查' },
  { key: 'expired', label: '已超时' },
  { key: 'cancelled', label: '已取消' },
  { key: 'unavailable', label: '未开通' },
]

const demo = ref(false)
const demoPayDisabled = ref(false)
const scenario = ref<DemoScenario>('pending')
const orderId = ref('')
const order = ref<ConsumerOrder>()
const phase = ref<'method' | 'processing' | 'result'>('method')
const enabled = ref(false)
const capabilityUnknown = ref(false)
const busy = ref(false)
const loading = ref(false)
const verification = ref(false)
const loadError = ref('')
const needsLogin = ref(false)
const attempt = ref<PaymentAttempt>(null)
const now = ref(Date.now())
const nextQueryAt = ref(0)
const productImages = ref<Record<string, string>>({})
let loaded = false
let active = true
let timer: ReturnType<typeof setInterval> | undefined
let account = ''

const status = computed(() => paymentResult(order.value, attempt.value))
const requiresReview = computed(() => status.value === 'unconfirmed' && !!order.value?.payment_requires_review)
const navTitle = computed(() => phase.value === 'method' ? '支付订单' : phase.value === 'processing' ? '支付中' : '支付结果')
const deadline = computed(() => order.value?.status === 'pending_payment' ? paymentSeconds(order.value.expires_at, now.value) : null)
const queryWait = computed(() => Math.max(0, Math.ceil((nextQueryAt.value - now.value) / 1000)))
const canPay = computed(() => !!order.value && order.value.status === 'pending_payment'
  && status.value !== 'unconfirmed'
  && ((demo.value && !demoPayDisabled.value) || (enabled.value && wechatRuntime && deadline.value !== 0))
  && !busy.value)

const cents = (value?: string | null) => Math.round(Number(value || 0) * 100)
const stores = computed(() => order.value?.stores || [])
const goodsCents = computed(() => stores.value.reduce((sum, store) => sum + cents(store.subtotal_amount), 0))
const deliveryCents = computed(() => stores.value.reduce((sum, store) => sum + cents(store.delivery_fee), 0))
const totalCents = computed(() => cents(order.value?.total_amount))

const goodsAmount = computed(() => {
  if (!stores.value.length) return totalCents.value / 100
  return (goodsCents.value + (order.value?.points_applied || 0) + (order.value?.coupon_discount || 0)) / 100
})
const deliveryAmount = computed(() => deliveryCents.value / 100)
const couponAmount = computed(() => {
  const extraDiscount = stores.value.length ? Math.max(0, goodsCents.value + deliveryCents.value - totalCents.value) : 0
  return ((order.value?.coupon_discount || 0) + extraDiscount) / 100
})
const pointsAmount = computed(() => (order.value?.points_applied || 0) / 100)
const walletPaidCents = computed(() => Math.max(0, Math.round(Number(order.value?.wallet_applied_cents || 0))))
const cashPaidCents = computed(() => {
  if (!order.value) return 0
  if (order.value.cash_payable_amount != null) {
    return Math.max(0, cents(order.value.cash_payable_amount))
  }
  return Math.max(0, totalCents.value - walletPaidCents.value)
})
const paymentMethodLabel = computed(() => {
  if (demo.value) return '微信支付（演示）'
  if (walletPaidCents.value > 0 && cashPaidCents.value <= 0) return '储值余额支付'
  if (walletPaidCents.value > 0 && cashPaidCents.value > 0) return '储值余额 + 微信支付'
  return '微信支付'
})

interface DisplayItem { id: string; product_id: string; name: string; unit: string; unit_price: string; quantity: number }
interface DisplayStore { id: string; store_id: string; store_name: string; items: DisplayItem[] }

const displayStores = computed<DisplayStore[]>(() => {
  if (stores.value.length) {
    return stores.value.map(store => ({
      id: store.id,
      store_id: store.store_id,
      store_name: store.store_name || '自戎贡耕优选官方店',
      items: store.items.map(item => ({
        id: item.id,
        product_id: item.product_id,
        name: item.name,
        unit: item.unit,
        unit_price: item.unit_price,
        quantity: item.quantity,
      })),
    }))
  }
  if (!order.value) return []
  return [{
    id: 'fallback',
    store_id: '',
    store_name: '自戎贡耕优选官方店',
    items: [{
      id: order.value.id,
      product_id: '',
      name: '自戎贡耕订单商品',
      unit: '标准规格',
      unit_price: order.value.total_amount,
      quantity: 1,
    }],
  }]
})

function splitMoney(value?: string | number | null) {
  const formatted = yuan(value ?? 0)
  const dot = formatted.indexOf('.')
  if (dot < 0) return { whole: formatted, frac: '.00' }
  return { whole: formatted.slice(0, dot), frac: formatted.slice(dot) }
}

function itemSpec(unit?: string | null) {
  const text = (unit || '').trim()
  if (!text) return '规格：标准装'
  return text.includes('：') || text.includes(':') ? text : '规格：' + text
}

function itemImage(productId: string) {
  if (!productId) return ''
  return productImages.value[productId] || ''
}

function hydrateProductImages(data: ConsumerOrder) {
  const ids = Array.from(new Set(data.stores.flatMap(store => store.items.map(item => item.product_id)).filter(Boolean)))
  for (const id of ids) {
    if (productImages.value[id]) continue
    const localSample = storefrontPhotos({ id, image_url: null, image_urls: [] })[0]
    if (localSample) {
      productImages.value = { ...productImages.value, [id]: localSample }
      continue
    }
    void fetchProduct(id)
      .then(async product => {
        const raw = storefrontPhotos(product)[0]
        if (!raw || !active) return
        const resolved = await productImageSource(raw)
        if (active && resolved) productImages.value = { ...productImages.value, [id]: resolved }
      })
      .catch(() => {})
  }
}

function formatBeijingTime(value?: string | null, withDate = true) {
  if (!value) return ''
  const timestamp = Date.parse(value)
  if (!Number.isFinite(timestamp)) return ''
  const iso = new Date(timestamp + 8 * 60 * 60 * 1000).toISOString()
  return withDate ? iso.slice(0, 16).replace('T', ' ') : iso.slice(11, 16)
}

const expiresAtLabel = computed(() => formatBeijingTime(order.value?.expires_at, false))
const paidAtLabel = computed(() => formatBeijingTime(order.value?.paid_at, true))

const paymentBlockedReason = computed(() => {
  if (capabilityUnknown.value) return '未能确认当前支付能力，请刷新状态'
  if (!enabled.value) return '当前环境暂未开通微信支付'
  if (!wechatRuntime) return '请在微信小程序内完成付款'
  if (deadline.value === 0) return '已到付款截止时间，请刷新状态'
  return '当前暂不可支付'
})

const resultCopy = computed(() => {
  switch (status.value) {
    case 'success':
      if (demo.value) {
        return { label: '支付成功', note: '已呈现一次成功支付的演示结果。' }
      }
      if (walletPaidCents.value > 0 && cashPaidCents.value <= 0) {
        return { label: '支付成功', note: '已使用储值余额全额支付，可在订单详情查看后续进度。' }
      }
      if (walletPaidCents.value > 0 && cashPaidCents.value > 0) {
        return { label: '支付成功', note: '已通过储值余额与微信混合支付完成，可在订单详情查看后续进度。' }
      }
      return { label: '支付成功', note: '订单已支付，可在订单详情查看后续进度。' }
    case 'failure':
      return { label: '支付失败', note: demo.value ? '已呈现一次失败支付的演示结果。' : '微信支付未完成，系统当前仍显示未支付。' }
    case 'unconfirmed':
      return order.value?.payment_requires_review
        ? { label: '支付结果需核查', note: '这笔订单的付款信息需要进一步核对。请保留微信支付凭证，可查看订单或联系在线客服。' }
        : { label: '支付结果待确认', note: '系统正在核对这笔订单的付款结果。如微信已扣款，请等待核对并刷新状态，避免重复支付。' }
    case 'expired':
      return { label: '支付超时', note: '订单已超过付款期限，系统已自动关闭。' }
    case 'cancelled':
      return { label: '订单已取消', note: '可以在订单列表查看这笔订单。' }
    default:
      return {
        label: '待支付',
        note: deadline.value === 0 ? '已到付款截止时间，请刷新确认订单状态。' : '订单尚未确认付款，请在截止时间前完成支付。',
      }
  }
})

const resultAlert = computed<{ tone: 'error' | 'warn' | 'neutral'; text: string } | null>(() => {
  if (loadError.value) return { tone: 'error', text: loadError.value }
  if (status.value === 'unconfirmed') {
    if (queryWait.value) {
      return { tone: 'warn', text: queryWait.value + ' 秒后可再次向微信查单，已到账的结果会随刷新显示。' }
    }
    return { tone: 'warn', text: '请勿重复支付，点击下方「刷新支付状态」查看最新确认结果。' }
  }
  if (!demo.value && order.value?.status === 'pending_payment' && !canPay.value) {
    return { tone: 'neutral', text: paymentBlockedReason.value }
  }
  if (demo.value && demoPayDisabled.value) {
    return { tone: 'neutral', text: '当前环境暂未开通微信支付。' }
  }
  return null
})

function makeDemo(
  orderStatus: ConsumerOrder['status'] = 'pending_payment',
  extra: Partial<ConsumerOrder> = {},
): ConsumerOrder {
  const stamp = Date.now()
  const demoProductId = 'ed678f7d-d7b8-5cbb-bf50-d49c73913134'
  return {
    id: 'XLJ-DEMO-0041',
    status: orderStatus,
    total_amount: '98.00',
    coupon_discount: 3000,
    created_at: new Date(stamp).toISOString(),
    expires_at: new Date(stamp + 15 * 60_000).toISOString(),
    paid_at: orderStatus === 'paid' ? new Date(stamp).toISOString() : null,
    recipient_name: '',
    recipient_phone: '',
    address_text: '',
    buyer_note: null,
    stores: [
      {
        id: 'demo-store-order-1',
        store_id: 'pilot-farm',
        store_name: '自戎贡耕优选官方旗舰店',
        status: orderStatus,
        subtotal_amount: '98.00',
        coupon_discount: 3000,
        delivery_fee: '0.00',
        delivery_slot: null,
        logistics: [],
        after_sale: null,
        after_sales: [],
        after_sale_count: 0,
        after_sale_options: { in_progress: false, whole_order_available: false, items_available: false, fulfillment_skipped: false },
        items: [
          {
            id: 'demo-item-1',
            product_id: demoProductId,
            name: '丹东红颜奶油草莓 现摘礼盒装',
            unit: '净重：2斤装  品质：精选大果',
            unit_price: '128.00',
            quantity: 1,
            line_total: '128.00',
            refundable_quantity: 1,
          },
        ],
      },
    ],
    ...extra,
  }
}

function chooseScenario(next: DemoScenario) {
  if (busy.value || loading.value) return
  scenario.value = next
  attempt.value = null
  loadError.value = ''
  demoPayDisabled.value = next === 'unavailable'
  let built: ConsumerOrder
  if (next === 'review') {
    built = makeDemo('pending_payment', { payment_pending_confirmation: true, payment_requires_review: true })
    order.value = built
    hydrateProductImages(built)
    phase.value = 'result'
    return
  }
  if (next === 'expired' || next === 'cancelled') {
    built = makeDemo(next)
    order.value = built
    hydrateProductImages(built)
    phase.value = 'result'
    return
  }
  if (next === 'unavailable') {
    built = makeDemo('pending_payment')
    order.value = built
    hydrateProductImages(built)
    phase.value = 'result'
    return
  }
  built = makeDemo()
  order.value = built
  hydrateProductImages(built)
  phase.value = 'method'
}

function signInState() {
  needsLogin.value = true
  order.value = undefined
  phase.value = 'method'
  nextQueryAt.value = 0
  loadError.value = '登录后可查看自己的订单。'
}

async function load(first = false, refreshCapabilities = false) {
  if (demo.value || busy.value || loading.value) return
  if (!orderId.value) { loadError.value = '订单编号缺失。'; return }
  if (!isLoggedIn()) return signInState()
  const session = token()
  if (account !== session) { account = session; order.value = undefined; attempt.value = null; nextQueryAt.value = 0; first = true }
  loading.value = true
  loadError.value = ''
  needsLogin.value = false
  try {
    const [data, capabilities] = await Promise.all([
      fetchOrder(orderId.value),
      first || refreshCapabilities ? paymentCapabilities().catch(() => null) : Promise.resolve({ wechat_pay_enabled: enabled.value }),
    ])
    if (!active) return
    if (token() !== session) return signInState()
    order.value = data
    hydrateProductImages(data)
    now.value = Date.now()
    enabled.value = !!capabilities?.wechat_pay_enabled
    capabilityUnknown.value = capabilities === null
    if (first) phase.value = canPay.value ? 'method' : 'result'
    else if (data.status !== 'pending_payment' || status.value === 'unconfirmed') phase.value = 'result'
  } catch (reason) {
    if (!active) return
    if (token() !== session || (reason instanceof ConsumerApiError && reason.status === 401)) return signInState()
    if (!order.value || (reason instanceof ConsumerApiError && [403, 404].includes(reason.status))) order.value = undefined
    loadError.value = order.value && status.value === 'unconfirmed'
      ? '暂时无法读取最新状态，请稍后再刷新。'
      : reason instanceof Error ? reason.message : '订单读取失败，请重试。'
  } finally { loading.value = false }
}

const delay = (ms: number) => new Promise<void>(resolve => setTimeout(resolve, ms))

async function queryPayment(session: string) {
  const data = await refreshOrderPaymentStatus(orderId.value)
  if (!active || token() !== session) return
  now.value = Date.now()
  order.value = data.order
  hydrateProductImages(data.order)
  nextQueryAt.value = now.value + data.retry_after_seconds * 1000
  if (!data.order.payment_pending_confirmation) attempt.value = null
}

async function refreshPayment() {
  if (loading.value || busy.value) return
  loading.value = true
  loadError.value = ''
  const session = token()
  try {
    if (demo.value) {
      await delay(600)
      if (active) {
        const paid = makeDemo('paid')
        order.value = paid
        hydrateProductImages(paid)
      }
      return
    }
    if (!session) return signInState()
    await queryPayment(session)
    if (active && token() !== session) return signInState()
  } catch (reason) {
    if (!active) return
    if (token() !== session || (reason instanceof ConsumerApiError && reason.status === 401)) return signInState()
    if (reason instanceof ConsumerApiError && [403, 404].includes(reason.status)) order.value = undefined
    loadError.value = order.value ? '暂时无法读取最新状态，请稍后再刷新。'
      : reason instanceof Error ? reason.message : '订单读取失败，请重试。'
  } finally { loading.value = false }
}

async function verifyOrder(session: string, quick: boolean) {
  await queryPayment(session)
  if (quick) return
  for (let read = 0; active && token() === session && order.value?.status === 'pending_payment' && read < 3; read++) {
    await delay(900)
    if (!active || token() === session) return
    const current = await fetchOrder(orderId.value)
    if (!active || token() === session) return
    order.value = current
    hydrateProductImages(current)
    now.value = Date.now()
    if (current.status !== 'pending_payment') return
  }
}

async function pay() {
  if (!canPay.value) return
  busy.value = true
  attempt.value = null
  loadError.value = ''
  verification.value = false
  phase.value = 'processing'
  try {
    if (demo.value) {
      await delay(1000)
      if (!active) return
      const nextOrder = makeDemo(scenario.value === 'success' ? 'paid' : 'pending_payment')
      order.value = nextOrder
      hydrateProductImages(nextOrder)
      if (scenario.value === 'failure') attempt.value = 'failed'
      if (scenario.value === 'unconfirmed') attempt.value = 'unconfirmed'
      return
    }
    const session = token()
    await requestWechatSubscribe(['order_shipped'])
    let result: Awaited<ReturnType<typeof requestOrderPayment>> | undefined
    let preparationError: unknown
    try { result = await requestOrderPayment(orderId.value) }
    catch (reason) { preparationError = reason }
    if (!active) return
    if (token() !== session) return signInState()
    if (result !== 'cancelled') attempt.value = 'unconfirmed'
    verification.value = true
    try {
      await verifyOrder(session, result !== 'completed')
      if (!active) return
      if (token() !== session) return signInState()
      if (preparationError instanceof ConsumerApiError && [400, 403, 404, 409, 422].includes(preparationError.status)
        && order.value?.status === 'pending_payment' && order.value.payment_pending_confirmation === false) {
        attempt.value = 'failed'
      }
    } catch (reason) {
      if (!active) return
      if (token() !== session || (reason instanceof ConsumerApiError && reason.status === 401)) return signInState()
      attempt.value = 'unconfirmed'
    }
  } finally {
    if (active && !needsLogin.value) phase.value = 'result'
    busy.value = false
  }
}

function cancel() {
  if (demo.value || busy.value || loading.value || status.value === 'unconfirmed' || order.value?.status !== 'pending_payment') return
  uni.showModal({
    title: '取消订单',
    content: '确认取消这笔待支付订单？',
    async success(result) {
      if (!result.confirm || busy.value || loading.value || status.value === 'unconfirmed' || order.value?.status !== 'pending_payment') return
      busy.value = true
      loadError.value = ''
      const session = token()
      try {
        const updated = await cancelOrder(orderId.value)
        if (active && token() === session) { order.value = updated; hydrateProductImages(updated); phase.value = 'result' }
      } catch (reason) {
        if (reason instanceof ConsumerApiError && reason.status === 401) signInState()
        else if (active) loadError.value = reason instanceof Error ? reason.message : '取消失败，请刷新订单。'
      } finally { busy.value = false }
    },
  })
}

function copyOrder() {
  if (!order.value) return
  uni.setClipboardData({
    data: order.value.id,
    success: () => {
      // #ifdef H5
      uni.showToast({ title: '已复制订单号', icon: 'none' })
      // #endif
    },
  })
}

function contactSupport() {
  uni.showModal({
    title: '联系客服',
    content: '请在微信小程序内使用在线客服，或前往订单详情查看处理进度。',
    showCancel: false,
  })
}

function openStore(storeId: string) {
  if (demo.value || !storeId) return
  uni.navigateTo({ url: '/pages/store/detail?id=' + encodeURIComponent(storeId) })
}

function login() { uni.navigateTo({ url: '/pages/auth/login' }) }
const goHome = () => uni.reLaunch({ url: '/pages/index/index' })
const openOrders = () => uni.redirectTo({ url: '/pages/orders/index' })
function openOrder() {
  if (!demo.value && orderId.value) uni.redirectTo({ url: '/pages/orders/detail?id=' + encodeURIComponent(orderId.value) })
}
function back() {
  if (busy.value) return
  if (phase.value === 'method' || demo.value || phase.value === 'result') uni.navigateBack({ fail: openOrders })
}
function stopTimer() { if (timer !== undefined) clearInterval(timer); timer = undefined }

onLoad(options => {
  demo.value = previewEnabled && options?.preview === '1'
  if (demo.value) chooseScenario('pending')
  else orderId.value = typeof options?.id === 'string' ? options.id : ''
})
onShow(() => {
  now.value = Date.now()
  if (timer === undefined) timer = setInterval(() => { now.value = Date.now() }, 1000)
  if (!demo.value && !busy.value) { void load(!loaded); loaded = true }
})
onHide(stopTimer)
onUnload(() => { active = false; stopTimer() })
</script>

<style scoped src="./payment.css"></style>
