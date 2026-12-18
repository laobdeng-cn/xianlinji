<template>
  <view class="promotion-page">
    <view class="pro-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="pro-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="pro-nav-back" aria-label="返回" @tap="goBack">
          <view class="pro-back-chevron" aria-hidden="true" />
        </button>
        <text class="pro-nav-title" role="heading">推广中心</text>
        <view class="pro-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="promotion-body">
      <!-- 顶部品牌红渐变推广总览主卡 -->
      <view class="promo-hero">
        <view class="hero-glow" aria-hidden="true" />
        <view class="hero-arc" aria-hidden="true" />

        <view class="hero-top">
          <view class="hero-badge" aria-hidden="true">
            <image class="hero-badge-icon" src="/static/storefront/icons/promo-share-white.svg" mode="aspectFit" />
          </view>

          <view class="hero-copy">
            <text class="hero-title">{{ title }}</text>
            <text class="hero-sub">分享家乡好物 · 赚推广佣金</text>
          </view>

          <button
            v-if="profile?.status === 'approved' || profile?.status === 'disabled'"
            class="hero-wallet-btn"
            @tap="openWallet"
          >
            <text>佣金账户</text>
            <text class="hero-wallet-arrow" aria-hidden="true">›</text>
          </button>
        </view>

        <view v-if="commissions" class="hero-metrics">
          <view class="metric-cell">
            <text class="metric-label">累计佣金净额</text>
            <view class="metric-value">
              <text class="metric-yen">¥</text>
              <text class="metric-num">{{ commissions.pending_amount }}</text>
            </view>
          </view>
          <view class="metric-cell metric-cell--sep">
            <text class="metric-label">可推广商品</text>
            <view class="metric-value">
              <text class="metric-num">{{ productsTotal }}</text>
              <text class="metric-unit">件</text>
            </view>
          </view>
        </view>
      </view>

      <!-- 错误提示条 -->
      <view v-if="error" class="promo-alert" role="alert">{{ error }}</view>

      <!-- 首次加载态 -->
      <view v-if="busy && !profile" class="promo-card promo-empty" role="status">
        <text class="empty-title">正在加载推广资料…</text>
      </view>

      <!-- 申请 / 审核状态引导卡 -->
      <view
        v-if="profile && (profile.review_note || profile.status === 'not_applied' || profile.status === 'pending' || profile.status === 'rejected')"
        class="promo-card status-card"
      >
        <text class="status-card-title">{{ title }}</text>
        <text class="status-card-desc">
          {{
            profile.review_note ||
              (profile.status === 'not_applied'
                ? '审核通过后可分享指定商品并查看佣金明细。'
                : profile.status === 'pending'
                  ? '平台审核后会在这里显示结果。'
                  : '请根据审核意见调整后联系平台处理。')
          }}
        </text>
        <button v-if="profile.status === 'not_applied'" class="promo-primary apply-cta" :disabled="busy" @tap="apply">
          {{ busy ? '提交中…' : '提交申请' }}
        </button>
      </view>

      <!-- 已通过 / 已暂停主内容区 -->
      <template v-if="profile?.status === 'approved' || profile?.status === 'disabled'">
        <view class="promo-tabs" :class="{ 'promo-tabs--single': profile.status !== 'approved' }" role="tablist" aria-label="推广内容">
          <button
            v-if="profile.status === 'approved'"
            class="promo-tab"
            :class="{ active: tab === 'products' }"
            role="tab"
            :aria-selected="tab === 'products'"
            @tap="tab = 'products'"
          >
            <image
              class="promo-tab-icon"
              :src="tab === 'products' ? '/static/storefront/icons/promo-bag-red.svg' : '/static/storefront/icons/promo-bag-gray.svg'"
              mode="aspectFit"
              aria-hidden="true"
            />
            <text class="promo-tab-label">推广商品</text>
            <view v-if="tab === 'products'" class="promo-tab-indicator" aria-hidden="true" />
          </button>

          <button
            class="promo-tab"
            :class="{ active: tab === 'ledger', 'promo-tab--sep': profile.status === 'approved' }"
            role="tab"
            :aria-selected="tab === 'ledger'"
            @tap="tab = 'ledger'"
          >
            <image
              class="promo-tab-icon"
              :src="tab === 'ledger' ? '/static/storefront/icons/promo-ledger-red.svg' : '/static/storefront/icons/promo-ledger-gray.svg'"
              mode="aspectFit"
              aria-hidden="true"
            />
            <text class="promo-tab-label">佣金明细</text>
            <view v-if="tab === 'ledger'" class="promo-tab-indicator" aria-hidden="true" />
          </button>
        </view>

        <!-- Tab 1：推广商品大白卡 -->
        <view v-if="tab === 'products'" class="promo-card list-card">
          <view class="card-head">
            <text class="card-title">推广商品</text>
            <button class="refresh-btn" :disabled="busy" @tap="refresh">
              <image class="refresh-icon" src="/static/storefront/icons/wallet-refresh-red.svg" mode="aspectFit" aria-hidden="true" />
              <text>刷新</text>
            </button>
          </view>

          <view v-if="!items.length" class="list-empty">
            <image class="list-empty-icon" src="/static/storefront/icons/promo-bag-gray.svg" mode="aspectFit" aria-hidden="true" />
            <text class="empty-title">当前没有可推广商品</text>
            <text class="empty-desc">商家上架推广商品后将自动展示在这里</text>
          </view>

          <view v-else class="item-list">
            <view v-for="product in items" :key="product.product_id" class="product-row">
              <view class="product-photo">
                <ProductCover class="product-cover" :src="productPhotos[product.product_id]" :name="product.name" :emoji-size="52" />
              </view>

              <view class="product-copy">
                <text class="product-name">{{ product.name }}</text>
                <text class="product-meta">{{ product.store_name }} · ¥{{ yuan(product.price) }}</text>
                <text class="rate-pill">佣金率 {{ product.rate_bps / 100 }}%</text>
              </view>

              <view class="product-action-wrap">
                <button
                  v-if="!product.ref"
                  class="row-btn row-btn--outline"
                  :disabled="!!generating"
                  @tap="generate(product)"
                >
                  {{ generating === product.product_id ? '生成中…' : '生成链接' }}
                </button>
                <!-- #ifdef MP-WEIXIN -->
                <button
                  v-else
                  class="row-btn row-btn--solid"
                  open-type="share"
                  :data-product-id="product.product_id"
                >
                  分享给好友
                </button>
                <!-- #endif -->
                <!-- #ifndef MP-WEIXIN -->
                <button
                  v-else
                  class="row-btn row-btn--solid"
                  @tap="copyPath(product)"
                >
                  复制链接
                </button>
                <!-- #endif -->
              </view>
            </view>

            <button v-if="items.length < productsTotal" class="promo-outline load-more-btn" :disabled="busy" @tap="loadMore">
              {{ busy ? '加载中…' : '加载更多' }}
            </button>
          </view>
        </view>

        <!-- Tab 2：佣金明细大白卡 -->
        <view v-else class="promo-card list-card">
          <view class="card-head">
            <text class="card-title">佣金明细</text>
            <button class="wallet-entry-btn" @tap="openWallet">
              <text>佣金账户与提现</text>
              <text class="wallet-entry-arrow" aria-hidden="true">›</text>
            </button>
          </view>

          <view v-if="!commissions?.items.length" class="list-empty">
            <image class="list-empty-icon" src="/static/storefront/icons/promo-ledger-gray.svg" mode="aspectFit" aria-hidden="true" />
            <text class="empty-title">暂无佣金流水</text>
            <text class="empty-desc">好友通过你的分享链接下单后，佣金明细会展示在这里</text>
          </view>

          <view v-else class="item-list">
            <view v-for="row in commissions?.items || []" :key="row.id" class="ledger-row">
              <view class="ledger-icon-wrap" :class="row.kind === 'earned' ? 'ledger-icon-wrap--blush' : 'ledger-icon-wrap--gray'" aria-hidden="true">
                <image
                  class="ledger-icon"
                  :src="row.kind === 'earned' ? '/static/storefront/icons/wallet-red.svg' : '/static/storefront/icons/wallet-gray.svg'"
                  mode="aspectFit"
                />
              </view>

              <view class="ledger-copy">
                <text class="product-name">{{ row.product_name }}</text>
                <text class="product-meta">{{ row.store_name }} · {{ row.kind === 'earned' ? '已支付计入' : '退款冲回' }}</text>
              </view>

              <text class="ledger-amount" :class="{ 'ledger-amount--plus': row.kind === 'earned' }">
                {{ row.kind === 'earned' ? '+' : '' }}{{ row.amount }} 元
              </text>
            </view>

            <button
              v-if="commissions && commissions.items.length < commissions.total"
              class="promo-outline load-more-btn"
              :disabled="busy"
              @tap="loadMore"
            >
              {{ busy ? '加载中…' : '加载更多' }}
            </button>
          </view>
        </view>
      </template>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { onShareAppMessage, onShow } from '@dcloudio/uni-app'
import {
  applyForPromotion,
  createPromotionLink,
  fetchCommissionLedger,
  fetchPromotionProducts,
  fetchPromotionProfile,
  isLoggedIn,
  type CommissionPage,
  type PromotionProduct,
  type PromotionProfile,
  type PromotionStatus,
} from '@/services/consumer'
import { fetchProduct, yuan } from '@/services/api'
import ProductCover from '@/components/ProductCover.vue'
import { storefrontPhotos } from '@/services/storefront-media'

const navTop = ref(0)
const navHeight = ref(44)

function initNavMetrics() {
  try {
    const sys = uni.getSystemInfoSync()
    const statusBar = sys.statusBarHeight || 0
    if (typeof uni.getMenuButtonBoundingClientRect === 'function') {
      const rect = uni.getMenuButtonBoundingClientRect()
      if (rect && rect.top && rect.height) {
        navTop.value = statusBar
        navHeight.value = Math.max(44, rect.height + (rect.top - statusBar) * 2)
        return
      }
    }
    navTop.value = statusBar
    navHeight.value = 44
  } catch {
    navTop.value = 0
    navHeight.value = 44
  }
}
initNavMetrics()

function goBack() {
  const pages = getCurrentPages()
  if (pages.length > 1) {
    uni.navigateBack()
    return
  }
  uni.reLaunch({ url: '/pages/mine/index' })
}

const statuses: Record<PromotionStatus, string> = {
  not_applied: '申请成为推广员',
  pending: '申请待审核',
  approved: '推广资格已通过',
  rejected: '申请未通过',
  disabled: '推广资格已暂停',
}

const profile = ref<PromotionProfile | null>(null)
const items = ref<PromotionProduct[]>([])
const productPhotos = ref<Record<string, string | undefined>>({})
const requestedPhotos = new Set<string>()

watch(items, current => {
  for (const product of current.slice(0, 12)) {
    if (requestedPhotos.has(product.product_id)) continue
    requestedPhotos.add(product.product_id)
    void fetchProduct(product.product_id)
      .then(result => {
        productPhotos.value[product.product_id] = storefrontPhotos(result)[0]
      })
      .catch(() => {
        productPhotos.value[product.product_id] = storefrontPhotos({ id: product.product_id, image_url: null })[0]
      })
  }
})

const productsTotal = ref(0)
const commissions = ref<CommissionPage | null>(null)
const tab = ref<'products' | 'ledger'>('products')
const busy = ref(false)
const generating = ref('')
const error = ref('')
const title = computed(() => (profile.value ? statuses[profile.value.status] : '商品推广'))

function errorText(reason: unknown) {
  return reason instanceof Error ? reason.message : '操作失败，请稍后重试'
}

async function refresh() {
  if (busy.value) return
  if (!isLoggedIn()) {
    uni.navigateTo({ url: '/pages/auth/login' })
    return
  }
  busy.value = true
  error.value = ''
  try {
    profile.value = await fetchPromotionProfile()
    if (profile.value.status === 'approved') {
      const [products, ledger] = await Promise.all([fetchPromotionProducts(), fetchCommissionLedger()])
      items.value = products.items
      productsTotal.value = products.total
      commissions.value = ledger
    } else {
      items.value = []
      productsTotal.value = 0
      commissions.value = profile.value.status === 'not_applied' ? null : await fetchCommissionLedger()
      if (tab.value === 'products' && profile.value.status === 'disabled') tab.value = 'ledger'
    }
  } catch (reason) {
    error.value = errorText(reason)
  } finally {
    busy.value = false
  }
}

async function apply() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    profile.value = await applyForPromotion()
    uni.showToast({ title: '申请已提交', icon: 'success' })
  } catch (reason) {
    error.value = errorText(reason)
  } finally {
    busy.value = false
  }
}

async function generate(product: PromotionProduct) {
  if (generating.value) return
  generating.value = product.product_id
  error.value = ''
  try {
    const result = await createPromotionLink(product.product_id)
    items.value = items.value.map(item => (item.product_id === product.product_id ? { ...item, ref: result.ref } : item))
    uni.showToast({ title: '推广链接已生成', icon: 'success' })
  } catch (reason) {
    error.value = errorText(reason)
  } finally {
    generating.value = ''
  }
}

async function loadMore() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    if (tab.value === 'products') {
      const page = await fetchPromotionProducts(items.value.length)
      items.value = [...items.value, ...page.items]
      productsTotal.value = page.total
    } else if (commissions.value) {
      const page = await fetchCommissionLedger(commissions.value.items.length)
      commissions.value = { ...page, items: [...commissions.value.items, ...page.items] }
    }
  } catch (reason) {
    error.value = errorText(reason)
  } finally {
    busy.value = false
  }
}

function path(product: PromotionProduct) {
  return '/pages/product/detail?id=' + encodeURIComponent(product.product_id) + '&ref=' + encodeURIComponent(product.ref || '')
}

// #ifdef MP-WEIXIN
onShareAppMessage(options => {
  const productId = options.target?.dataset?.productId
  const product = items.value.find(item => item.product_id === productId && item.ref)
  return product
    ? { title: product.name + ' · 自戎贡耕', path: path(product) }
    : { title: '自戎贡耕', path: '/pages/index/index' }
})
// #endif

function openWallet() {
  uni.navigateTo({ url: '/pages/promotion/wallet' })
}

function copyPath(product: PromotionProduct) {
  uni.setClipboardData({
    data: path(product),
    success: () => uni.showToast({ title: '已复制推广路径', icon: 'success' }),
  })
}

onShow(refresh)
</script>

<style scoped src="./index.css"></style>
