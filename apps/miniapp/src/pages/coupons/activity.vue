<template>
  <view class="coupon-page">
    <view class="cpn-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="cpn-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="cpn-nav-back" aria-label="返回" @tap="goBack">
          <view class="cpn-back-chevron" aria-hidden="true" />
        </button>
        <text class="cpn-nav-title" role="heading">活动详情</text>
        <view class="cpn-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="coupon-body" :class="{ 'with-dock': !!coupon }">
      <template v-if="coupon">
        <CouponHero :title="heroTitle" subtitle="优选农产 · 新鲜直达">
          <view class="hero-badge">
            <text>{{ campaignStatus }}</text>
          </view>
        </CouponHero>

        <view class="coupon-panel campaign">
          <view class="campaign-heading">
            <text class="campaign-badge">{{ coupon.badge }}</text>
            <text class="campaign-title">{{ campaignTitle }}</text>
          </view>
          <text class="coupon-muted campaign-description">查看优惠门槛、活动时间和适用商品。</text>
          <CouponTicket
            :coupon="coupon"
            :benefit="couponBenefit(coupon)"
            :action="canClaim ? '立即领取' : owned && open ? '查看商品' : undefined"
            :show-dates="false"
            :muted="!open"
            show-tags
            @action="primaryAction"
          />
        </view>

        <view class="coupon-panel">
          <view class="coupon-heading">
            <view class="coupon-heading-title">
              <image class="coupon-heading-icon" src="/static/storefront/icons/coupon-ticket-red.png" mode="aspectFit" aria-hidden="true" />
              <text>优惠内容</text>
            </view>
          </view>
          <view class="benefit-table">
            <view class="benefit-row">
              <text class="benefit-label">{{ coupon.rate ? '折扣优惠' : '满减优惠' }}</text>
              <text class="benefit-val benefit-val--accent">{{ couponBenefit(coupon) }}</text>
            </view>
            <view class="benefit-row">
              <text class="benefit-label">适用范围</text>
              <text class="benefit-val">{{ couponScopes[coupon.scope] }}</text>
            </view>
            <view class="benefit-row">
              <text class="benefit-label">使用门槛</text>
              <text class="benefit-val">商品金额满 <text class="min-spend">¥{{ displayPrice(coupon.threshold) }}</text></text>
            </view>
            <view class="benefit-row">
              <text class="benefit-label">活动时间</text>
              <text class="benefit-val benefit-val--time">{{ period[0] }} 至 {{ period[1] }}（北京时间）</text>
            </view>
          </view>
        </view>

        <view id="activity-products" class="coupon-panel">
          <view class="coupon-heading">
            <view class="coupon-heading-title">
              <image class="coupon-heading-icon" src="/static/storefront/icons/coupon-gift-red.png" mode="aspectFit" aria-hidden="true" />
              <text>{{ campaign ? '适用商品' : '适用商品预览' }}</text>
            </view>
            <button v-if="products.length > 4" class="coupon-link" @tap="expanded = !expanded">
              {{ expanded ? '收起商品' : '展开更多' }}
            </button>
          </view>
          <view v-if="loading" class="catalog-note coupon-muted">正在加载商品…</view>
          <view v-else-if="loadError" class="catalog-note">
            <text class="coupon-muted">加载失败，请重试。</text>
            <button class="coupon-link" @tap="loadProducts">重新加载</button>
          </view>
          <view v-else-if="!products.length" class="catalog-note">
            <text class="coupon-muted">当前没有可展示的同类商品。</text>
            <button class="coupon-link" @tap="openCatalog">浏览其他商品</button>
          </view>
          <view v-else class="offer-products">
            <view v-for="product in visibleProducts" :key="product.id" class="offer-product">
              <view class="offer-photo" @tap="openProduct(product.id)">
                <ProductCover class="offer-cover" :src="storefrontPhotos(product)[0]" :name="product.name" :emoji-size="46" />
              </view>
              <text class="offer-product-name" @tap="openProduct(product.id)">{{ product.name }}</text>
              <view class="offer-product-bottom">
                <text class="offer-price">¥{{ displayPrice(product.price) }}</text>
                <button
                  class="offer-add"
                  :aria-label="'加入菜篮子 ' + product.name"
                  :disabled="adding.includes(product.id)"
                  @tap="add(product.id)"
                >
                  <image class="offer-add-icon" src="/static/storefront/icons/coupon-cart-red.png" mode="aspectFit" aria-hidden="true" />
                </button>
              </view>
            </view>
          </view>
        </view>

        <view class="coupon-panel">
          <view class="coupon-heading">
            <view class="coupon-heading-title">
              <image class="coupon-heading-icon" src="/static/storefront/icons/coupon-info-dark.png" mode="aspectFit" aria-hidden="true" />
              <text>活动规则</text>
            </view>
          </view>
          <view class="rules">
            <view v-for="(rule, index) in rules" :key="rule" class="rule">
              <text class="rule-index">{{ index + 1 }}</text>
              <text class="rule-text">{{ rule }}</text>
            </view>
          </view>
        </view>
      </template>

      <view v-else class="coupon-panel coupon-empty" role="status">
        <image class="coupon-empty-icon" src="/static/storefront/icons/coupon-ticket-gray.png" mode="aspectFit" aria-hidden="true" />
        <text class="coupon-empty-title">{{ campaignLoading ? '正在加载活动…' : '该活动暂不可查看' }}</text>
        <view class="coupon-empty-actions">
          <button v-if="!campaignLoading" class="coupon-outline" @tap="loadCampaign">重新加载</button>
          <button class="coupon-outline" @tap="openCenter">前往领券中心</button>
        </view>
      </view>
    </view>

    <view v-if="coupon" class="coupon-footer">
      <button class="coupon-primary" :disabled="claiming" @tap="primaryAction">
        {{ canClaim ? '立即领取' : '查看适用商品' }}
      </button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { onLoad, onShareAppMessage, onShareTimeline, onShow } from '@dcloudio/uni-app'
import CouponHero from '@/components/CouponHero.vue'
import CouponTicket from '@/components/CouponTicket.vue'
import ProductCover from '@/components/ProductCover.vue'
import { fetchCategories, fetchProduct, fetchProducts, fetchStores, type Product } from '@/services/api'
import { addToCart, resolveQuickAddSpec } from '@/services/cart'
import { isLoggedIn, token } from '@/services/consumer'
import {
  claimableCoupons,
  claimCoupon,
  claimIsOpen,
  couponBenefit,
  couponById,
  couponCenterUrl,
  couponScopes,
  featuredCouponId,
  formatCouponDate,
  isOwned,
  readCouponClaims,
  startsAt,
} from '@/services/coupons-ui'
import { displayPrice, orderPreviewProducts, storefrontPhotos } from '@/services/storefront-media'
import { campaignTicket, claimCampaign, fetchCampaign, fetchCouponWallet, marketCouponTime, type CouponCampaign } from '@/services/platform-coupons'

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
  uni.reLaunch({ url: '/pages/coupons/index' })
}

const couponId = ref('')
const campaign = ref<CouponCampaign>()
const campaignLoading = ref(false)
const claiming = ref(false)
const coupon = computed(() => (campaign.value ? campaignTicket(campaign.value) : couponById(couponId.value)))
const claimed = ref<string[]>([])
const now = ref(Date.now())
const owned = computed(() => (campaign.value ? claimed.value.includes(couponId.value) : isOwned(couponId.value, claimed.value)))
const open = computed(() =>
  campaign.value
    ? Date.parse(campaign.value.starts_at) <= now.value && now.value < Date.parse(campaign.value.ends_at)
    : !!coupon.value && claimIsOpen(coupon.value, now.value),
)
const canClaim = computed(
  () => open.value && !owned.value && (campaign.value ? campaign.value.remaining > 0 : claimableCoupons.some(row => row.id === couponId.value)),
)
const campaignStatus = computed(() =>
  !coupon.value
    ? ''
    : open.value
      ? campaign.value
        ? '限时满减优惠'
        : '限时优惠 · 演示'
      : now.value < (campaign.value ? Date.parse(campaign.value.starts_at) : startsAt(coupon.value))
        ? '活动未开始'
        : '活动已结束',
)
const period = computed(() =>
  campaign.value
    ? [marketCouponTime(campaign.value.starts_at), marketCouponTime(campaign.value.ends_at)]
    : [`${formatCouponDate(coupon.value?.start || '')} 00:00`, `${formatCouponDate(coupon.value?.end || '')} 23:59`],
)
const heroTitle = computed(() => (coupon.value?.rate ? '本地农货 · 限时折扣' : '本地农货 · 限时满减'))
const campaignTitle = computed(() => (couponId.value === featuredCouponId ? '本地农产购物节 · 满减优惠' : coupon.value?.title || ''))
const rules = computed(() => {
  const offer = coupon.value
  if (!offer) return []
  if (campaign.value) {
    return [
      '每个账号限领一张。活动剩余 ' + campaign.value.remaining + ' 张。',
      '商品金额达到券面门槛即可抵扣，配送费不参加满减。每单限用一张，优惠券与积分二选一。',
      '待付款订单取消或确认超时后释放占用。退款按实际支付金额核算，已核销优惠券不返还。',
    ]
  }
  return [
    '适用范围为' + couponScopes[offer.scope] + '，示例优惠为' + couponBenefit(offer) + '。',
    ...(offer.kind === 'new' ? ['本券为新人首单优惠示例。'] : []),
    '有效期按北京时间计算，过期后自动转入「已过期」。',
    '领取记录仅保存在当前设备，结算价格以确认订单页为准。',
  ]
})

const products = ref<Product[]>([])
const expanded = ref(false)
const visibleProducts = computed(() => (expanded.value ? products.value : products.value.slice(0, 4)))
const loading = ref(false)
const loadError = ref(false)
const adding = ref<string[]>([])

async function loadProducts() {
  if (!coupon.value || loading.value) return
  loading.value = true
  loadError.value = false
  const scope = coupon.value.scope
  try {
    const params = { in_stock: true, limit: 20 }
    if (scope === 'all') {
      products.value = orderPreviewProducts((await fetchProducts(params)).items)
    } else if (scope === 'farm') {
      const { items } = await fetchStores({ q: '青禾', limit: 20 })
      const farm = items.find(store => store.slug === 'pilot-farm' || store.name === '青禾农场')
      products.value = farm ? (await fetchProducts({ ...params, store_id: farm.id })).items : []
    } else {
      const pattern = scope === 'fresh' ? /蔬|果/ : /粮|谷|米|面/
      const categories = (await fetchCategories()).filter(item => pattern.test(item.name))
      const pages = await Promise.all(categories.map(item => fetchProducts({ ...params, category_id: item.id })))
      const unique = new Map(pages.flatMap(page => page.items).map(product => [product.id, product]))
      products.value = orderPreviewProducts([...unique.values()])
    }
  } catch {
    loadError.value = true
  } finally {
    loading.value = false
  }
}

function toast(title: string) {
  uni.showToast({ title, icon: 'none' })
}

function openCenter() {
  if (getCurrentPages().slice(-2, -1)[0]?.route === 'pages/coupons/center') return uni.navigateBack()
  uni.navigateTo({ url: couponCenterUrl })
}

function openCatalog() {
  uni.navigateTo({ url: '/pages/category/index' })
}

function openProduct(id: string) {
  uni.navigateTo({ url: '/pages/product/detail?id=' + encodeURIComponent(id) })
}

async function add(id: string) {
  if (adding.value.includes(id)) return
  adding.value = [...adding.value, id]
  try {
    const product = await fetchProduct(id)
    const specChoice = resolveQuickAddSpec(product)
    if (specChoice.needsPicker) {
      toast('该商品有多种规格，请先选择规格')
      openProduct(product.id)
      return
    }
    if (!(await addToCart(product, 1, specChoice.specId))) return toast('商品暂时缺货')
    uni.showToast({ title: '已加入菜篮子', icon: 'success' })
  } catch (reason) {
    toast(reason instanceof Error ? reason.message : '加入菜篮子失败')
  } finally {
    adding.value = adding.value.filter(item => item !== id)
  }
}

async function primaryAction() {
  if (claiming.value) return
  if (canClaim.value) {
    if (campaign.value && !isLoggedIn()) return uni.navigateTo({ url: '/pages/auth/login' })
    const access = token()
    claiming.value = true
    try {
      if (campaign.value) {
        await claimCampaign(couponId.value)
        if (access !== token()) return
        claimed.value = [couponId.value]
      } else {
        claimed.value = claimCoupon(couponId.value)
      }
      uni.showToast({ title: campaign.value ? '优惠券已领取' : '已领取演示券', icon: 'success' })
    } catch (reason) {
      now.value = Date.now()
      toast(reason instanceof Error ? reason.message : '领取失败，请重试')
    } finally {
      claiming.value = false
    }
    return
  }
  await nextTick()
  uni.pageScrollTo({ selector: '#activity-products', offsetTop: -104, duration: 230 })
}

async function loadCampaign() {
  if (!couponId.value || campaignLoading.value) return
  now.value = Date.now()
  if (couponById(couponId.value)) {
    claimed.value = readCouponClaims()
    await loadProducts()
    return
  }
  campaignLoading.value = true
  claimed.value = []
  const access = token()
  try {
    campaign.value = await fetchCampaign(couponId.value)
    if (access) {
      const rows = await fetchCouponWallet().catch(() => [])
      if (access === token()) claimed.value = rows.map(row => row.campaign_id)
    }
    await loadProducts()
  } catch {
    campaign.value = undefined
  } finally {
    campaignLoading.value = false
  }
}

onLoad(options => {
  couponId.value = String(options?.id || featuredCouponId)
})
onShow(() => {
  void loadCampaign()
})
// #ifdef MP-WEIXIN
onShareAppMessage(() => ({
  title: coupon.value ? `自戎贡耕领券 · ${coupon.value.title}` : '自戎贡耕优惠券活动',
  path: '/pages/coupons/activity?id=' + encodeURIComponent(couponId.value),
}))
onShareTimeline(() => ({
  title: coupon.value ? `自戎贡耕领券 · ${coupon.value.title}` : '自戎贡耕优惠券活动',
  query: 'id=' + encodeURIComponent(couponId.value),
}))
// #endif
</script>

<style scoped src="./coupon.css"></style>
<style scoped>
.hero-badge {
  display: inline-flex;
  align-items: center;
  padding: 4px 10px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.22);
  border: 1px solid rgba(255, 255, 255, 0.34);
  color: #ffffff;
  font-size: 11.5px;
  font-weight: 600;
}

.campaign-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.campaign-badge {
  padding: 2px 8px;
  border-radius: 999px;
  background: #fff2f3;
  color: #dc2430;
  font-size: 11px;
  font-weight: 700;
}

.campaign-title {
  color: #1a1a1a;
  font-size: 16px;
  line-height: 1.3;
  font-weight: 700;
}

.campaign-description {
  display: block;
  margin: 6px 0 12px;
}

.benefit-table {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.benefit-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 12px;
  background: #f7f7f9;
}

.benefit-label {
  flex: none;
  color: #8c8c8c;
  font-size: 13px;
}

.benefit-val {
  color: #1a1a1a;
  font-size: 13px;
  font-weight: 600;
  text-align: right;
  overflow-wrap: anywhere;
}

.benefit-val--accent,
.min-spend {
  color: #dc2430;
  font-weight: 700;
}

.benefit-val--time {
  font-variant-numeric: tabular-nums;
}

.offer-products {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.offer-product {
  min-width: 0;
  overflow: hidden;
  border-radius: 12px;
  background: #f7f7f9;
}

.offer-photo {
  overflow: hidden;
  aspect-ratio: 1.2;
  background: #f0f0f3;
}

.offer-cover {
  display: block;
  width: 100%;
  height: 100%;
}

.offer-product-name {
  display: block;
  overflow: hidden;
  margin: 8px 8px 0;
  color: #1a1a1a;
  font-size: 13px;
  line-height: 1.35;
  font-weight: 600;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.offer-product-bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding: 6px 8px 8px;
}

.offer-price {
  color: #dc2430;
  font-size: 15px;
  line-height: 1.2;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}

.offer-add {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: 28px;
  height: 28px;
  margin: 0;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: #fff2f3;
}

.offer-add::after {
  border: 0;
}

.offer-add[disabled] {
  opacity: 0.55;
}

.offer-add-icon {
  width: 15px;
  height: 15px;
}

.catalog-note {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 8px 0;
}

.rules {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.rule {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.rule-index {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: 18px;
  height: 18px;
  margin-top: 1px;
  border-radius: 50%;
  background: #fff2f3;
  color: #dc2430;
  font-size: 11px;
  font-weight: 700;
  line-height: 1;
}

.rule-text {
  flex: 1;
  min-width: 0;
  color: #666666;
  font-size: 13px;
  line-height: 1.5;
}
</style>
