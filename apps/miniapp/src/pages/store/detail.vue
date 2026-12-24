<template>
  <view class="shop-page ui-page" :class="{ 'ui-dock-page': !!store }">
    <AccountPageHeader :title="store?.name || '店铺首页'" />
    <view v-if="loading" class="shop-state" aria-label="正在加载店铺"><view class="skeleton" /><view class="skeleton" /></view>
    <template v-else>
      <view v-if="store || unavailable" class="shop-hero" :class="{ 'shop-closed': unavailable }">
        <image class="hero-image brand-scene" :src="farmPhoto" mode="aspectFill" aria-hidden="true" />
        <view v-if="store?.cover_url" class="hero-image">
          <StoreMedia :src="store.cover_url" :label="store.name + '封面'" fill />
        </view>
        <view class="hero-copy"><MarketIcon name="leaf-white" :size="38" /><text>自戎贡耕</text></view>
        <text v-if="store" class="hero-caption">本地好农产 · 新鲜送到家</text>
        <view v-else class="closed-hero-label"><MarketIcon name="store" :size="52" /><text>店铺暂不可用</text></view>
      </view>

      <view v-if="!store" class="shop-state">
        <view class="shop-empty" role="status">
          <view class="state-symbol"><MarketIcon :name="unavailable ? 'store' : 'settings-info'" :size="70" /></view>
          <text class="empty-title">{{ unavailable ? '店铺暂不可用' : '店铺加载失败' }}</text>
          <text class="empty-note">{{ unavailable ? '暂时无法浏览该店铺，可查看其他本地农场。' : error }}</text>
          <button v-if="storeId" class="shop-action" @tap="load">重新加载</button>
          <button class="shop-outline" @tap="openFarms">返回本地农场</button>
        </view>
      </view>

      <template v-else>
        <view class="shop-profile">
          <view class="profile-row">
            <view class="profile-logo">
              <image class="profile-photo" :src="avatarFallback" mode="aspectFill" aria-hidden="true" />
              <view v-if="store.logo_url || store.cover_url" class="profile-photo">
                <StoreMedia :src="store.logo_url || store.cover_url" :label="store.name + '头像'" fill />
              </view>
            </view>
            <view class="profile-copy">
              <view class="profile-name"><text>{{ store.name }}</text><text class="verified">✓ 认证农场</text></view>
              <view v-if="storeRegion" class="profile-location"><MarketIcon name="pin" :size="22" /><text>{{ storeRegion }}</text></view>
              <button v-if="reviewCaption" class="rating" @tap="openReviews"><text v-if="rating" class="rating-score">★ {{ rating }}</text>{{ reviewCaption }}</button>
            </view>
            <button class="shop-outline follow" :aria-pressed="followed" :disabled="changing" @tap="toggleFollow">{{ followed ? '已关注' : '＋关注' }}</button>
          </view>

          <button v-if="store.description" class="about" @tap="activate('info')">
            <text class="about-copy"><text class="about-lead">店铺简介：</text> {{ store.description }}</text><MarketIcon name="chevron" :size="19" />
          </button>
          <view class="shop-shortcuts">
            <button class="shop-shortcut shortcut-live" :disabled="!activeLive" @tap="activeLive && openLive(activeLive)">
              <MarketIcon name="live-hall-camera" :size="35" /><view><text>进入直播</text><text v-if="!activeLive">暂无直播</text></view><text v-if="activeLive" class="live-badge">直播中</text>
            </button>
            <button class="shop-shortcut shortcut-next" :disabled="!nextLive" @tap="nextLive && openLive(nextLive)">
              <MarketIcon name="live-hall-calendar" :size="34" /><view><text>直播预告</text><text>{{ nextLive ? liveTime(nextLive.scheduled_at).slice(5) : '暂无预告' }}</text></view>
            </button>
            <!-- #ifdef MP-WEIXIN -->
            <button class="shop-shortcut shortcut-contact" open-type="contact">
              <MarketIcon name="headset" :size="34" /><text>联系客服</text>
            </button>
            <!-- #endif -->
            <!-- #ifdef H5 -->
            <button class="shop-shortcut shortcut-contact" @tap="contact">
              <MarketIcon name="headset" :size="34" /><text>联系客服</text>
            </button>
            <!-- #endif -->
            <button class="shop-shortcut shortcut-review" @tap="openReviews">
              <MarketIcon name="mine-star" :size="34" /><view><text>店铺评价</text><text v-if="reviewCaption">{{ reviewCaption }}</text></view>
            </button>
          </view>
        </view>

        <view id="farm-catalog" class="catalog">
          <view class="shop-tabs" aria-label="店铺栏目">
            <button v-for="tab in tabs" :key="tab.key" :class="{ active: section === tab.key }"
              :aria-pressed="section === tab.key" @tap="activate(tab.key, false)">
              <text>{{ tab.label }}</text><view v-if="tab.key === 'activity' && sessions.length" class="activity-dot" />
            </button>
          </view>
          <template v-if="section === 'products'">
            <scroll-view v-if="categoryOptions.length" class="category-scroll" scroll-x aria-label="店铺商品分类">
              <view class="category-row">
                <button class="category-chip" :class="{ active: !categoryId }" @tap="selectCategory('')">全部</button>
                <button v-for="item in categoryOptions" :key="item.id" class="category-chip"
                  :class="{ active: categoryId === item.id }" @tap="selectCategory(item.id)">{{ item.name }}</button>
              </view>
            </scroll-view>
            <view v-if="products.length || sort" class="catalog-tools">
              <button :class="{ active: !sort }" @tap="setSort(undefined)">综合 <text class="sort-arrow">⌄</text></button>
              <button :class="{ active: !!sort }" @tap="setSort(sort === 'price_asc' ? 'price_desc' : 'price_asc')">
                {{ sort === 'price_asc' ? '价格 ↑' : sort === 'price_desc' ? '价格 ↓' : '价格 ↕' }}
              </button>
              <button class="layout-switch" :aria-label="listView ? '切换到网格' : '切换到列表'" @tap="listView = !listView">
                <MarketIcon name="grid" :size="32" />
              </button>
            </view>
            <view v-if="productsError" class="shop-empty" role="status">
              <text class="empty-title">商品列表加载失败</text>
              <button class="shop-action" :disabled="catalogLoading" @tap="loadProducts(!!products.length)">重新加载</button>
            </view>
            <view v-if="!products.length && !productsError" class="shop-empty" role="status">
              <template v-if="catalogLoading"><view class="skeleton" aria-label="正在加载商品" /></template>
              <template v-else>
                <view class="state-symbol"><MarketIcon name="cart" :size="69" /></view>
                <text class="empty-title">{{ categoryId ? '此分类暂无商品' : '暂无在售商品' }}</text>
                <text class="empty-note">{{ categoryId ? '可以查看店铺的其他商品。' : '店铺暂未上架商品，敬请期待。' }}</text>
                <button v-if="categoryId" class="shop-outline" @tap="selectCategory('')">查看全部商品</button>
                <button v-else-if="!followed" class="shop-outline" :disabled="changing" @tap="toggleFollow">关注店铺</button>
              </template>
            </view>
            <view v-if="products.length" class="shop-products" :class="{ 'product-list': listView }">
              <MarketProduct v-for="product in products" :key="product.id" :product="product" :row="listView"
                shop :shop-badge="categoryNames[product.category_id]" :live-match="activeLive?.featured_product_id === product.id"
                @added="refreshCartBadge" />
            </view>
            <button v-if="products.length && products.length < total && !productsError" class="shop-outline more"
              :disabled="catalogLoading" @tap="loadProducts(true)">{{ catalogLoading ? '正在加载…' : '加载更多商品' }}</button>
          </template>
          <view v-else-if="section === 'categories'" class="shop-details">
            <button class="session-row" @tap="browseCategory('')"><MarketIcon name="grid" :size="32" /><view>全部商品</view><MarketIcon name="chevron" :size="18" /></button>
            <button v-for="item in categoryOptions" :key="item.id" class="session-row" @tap="browseCategory(item.id)">
              <MarketIcon name="leaf" :size="32" /><view>{{ item.name }}</view><MarketIcon name="chevron" :size="18" />
            </button>
          </view>
          <view v-else-if="section === 'activity'" class="shop-details">
            <button v-for="session in sessions" :key="session.id" class="session-row" @tap="openLive(session)">
              <MarketIcon name="live-hall-camera" :size="36" /><view><text>{{ session.title }}</text>
                <text>{{ session.status === 'live' ? '直播中' : '直播预告 · ' + liveTime(session.scheduled_at) }}</text></view>
              <MarketIcon name="chevron" :size="18" />
            </button>
            <text v-if="!sessions.length">暂无店铺动态</text>
          </view>
          <view v-else class="shop-details">
            <text class="details-heading">店铺简介</text><text>{{ store.description || '商家暂未填写农场介绍。' }}</text>
            <text v-if="address" class="details-heading">农场地址</text><text v-if="address">{{ address }}</text>
            <text class="details-heading">配送说明</text><text>请在结算时选择收货地址，查看配送方式、预约时段和费用。</text>
          </view>
        </view>

        <view class="shop-dock ui-fixed">
          <button class="dock-link" @tap="go('/pages/index/index')"><MarketIcon name="home-outline" :size="37" />首页</button>
          <button class="dock-link" @tap="activate('categories')"><MarketIcon name="grid" :size="36" />分类</button>
          <button class="dock-link dock-cart" @tap="openCart"><MarketIcon name="cart" :size="37" />菜篮子
            <text v-if="cartBadge" class="cart-dot">{{ cartBadge > 99 ? '99+' : cartBadge }}</text>
          </button>
          <button class="shop-action dock-cta" @tap="activate('products')">进店逛逛</button>
        </view>
      </template>
    </template>
  </view>
</template>

<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { onLoad, onShareAppMessage, onShareTimeline, onShow } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import MarketIcon from '@/components/MarketIcon.vue'
import MarketProduct from '@/components/MarketProduct.vue'
import StoreMedia from '@/components/StoreMedia.vue'
import { CatalogApiError, fetchStore, fetchProducts, fetchCategories, requestCatalog, type Category, type Product, type ProductSort, type Store } from '@/services/api'
import { cartCount } from '@/services/cart'
import { useLibraryToggle } from '@/services/consumer-library'
import { fetchLiveSessions, liveTime, type LiveSession } from '@/services/live'
import { reviewFeedUrl, serviceFields, type Review } from '@/services/reviews'
import { orderPreviewProducts, storefrontCover } from '@/services/storefront-media'

const tabs = [
  { key: 'products', label: '商品' }, { key: 'categories', label: '分类' },
  { key: 'activity', label: '动态' }, { key: 'info', label: '店铺信息' },
] as const
type Section = typeof tabs[number]['key']

const farmPhoto = '/static/storefront/sample-farm.jpg'
const section = ref<Section>('products')
const storeId = ref('')
const store = ref<Store | null>(null)
const { saved: followed, changing, toggle: toggleFollow, refresh: refreshFollow } = useLibraryToggle('store_follow', () => store.value?.id)
const products = ref<Product[]>([])
const categories = ref<Category[]>([])
const seenCategories = ref<string[]>([])
const categoryId = ref('')
const sort = ref<ProductSort>()
const listView = ref(false)
const total = ref(0)
const loading = ref(true)
const catalogLoading = ref(false)
const error = ref('')
const productsError = ref(false)
const unavailable = ref(false)
const cartBadge = ref(0)
const sessions = ref<LiveSession[]>([])
const reviewCaption = ref('')
const rating = ref('')
let catalogRevision = 0

const categoryOptions = computed(() => categories.value.filter(item => seenCategories.value.includes(item.id)))
const avatarFallback = computed(() => store.value && !store.value.cover_url ? storefrontCover(store.value) || farmPhoto : farmPhoto)
const categoryNames = computed(() => Object.fromEntries(categories.value.map(item => [item.id, item.name])))
const storeRegion = computed(() => [...new Set([store.value?.province, store.value?.city, store.value?.district].filter(Boolean))].join(' · '))
const address = computed(() => [storeRegion.value, store.value?.address_line].filter(Boolean).join(' '))
const activeLive = computed(() => sessions.value.find(item => item.status === 'live'))
const nextLive = computed(() => sessions.value.find(item => item.status === 'scheduled'))

async function loadProducts(append = false) {
  if (!store.value || (append && catalogLoading.value)) return
  const revision = ++catalogRevision
  const id = store.value.id
  catalogLoading.value = true
  productsError.value = false
  if (!append) { products.value = []; total.value = 0 }
  try {
    const result = await fetchProducts({ store_id:id, category_id:categoryId.value || undefined,
      sort:sort.value, limit:20, offset:append ? products.value.length : 0 })
    if (revision !== catalogRevision || store.value?.id !== id) return
    const rows = sort.value ? result.items : orderPreviewProducts(result.items)
    products.value = append ? [...products.value, ...rows] : rows
    total.value = result.total
    seenCategories.value = [...new Set([...seenCategories.value, ...rows.map(item => item.category_id)])]
  } catch {
    if (revision === catalogRevision) productsError.value = true
  } finally {
    if (revision === catalogRevision) catalogLoading.value = false
  }
}

async function loadPublicExtras(id: string) {
  void fetchCategories().then(rows => { if (store.value?.id === id) categories.value = rows }).catch(() => {})
  void requestCatalog<{items:Review[];has_more:boolean}>('/api/v1/reviews/store/' + encodeURIComponent(id)).then(result => {
    if (store.value?.id !== id) return
    const count = result.items.length
    reviewCaption.value = count ? count + (result.has_more ? '+' : '') + ' 条评价' : '暂无评价'
    if (count && !result.has_more) {
      const sum = result.items.reduce((total, item) => total + serviceFields.reduce((score, field) => score + item.service[field.key], 0), 0)
      rating.value = (sum / (count * serviceFields.length)).toFixed(1)
    }
  }).catch(() => {})
  try {
    const matching: LiveSession[] = []
    let offset = 0
    while (store.value?.id === id) {
      const page = await fetchLiveSessions(offset)
      if (store.value?.id !== id) return
      matching.push(...page.items.filter(row => row.store_id === id))
      offset += page.items.length
      sessions.value = [...matching]
      if (!page.items.length || offset >= page.total || (activeLive.value && nextLive.value)) return
    }
  } catch { /* Store remains available when the optional live feed fails. */ }
}

async function load() {
  if (!storeId.value) return
  loading.value = true
  error.value = ''
  unavailable.value = false
  try {
    store.value = await fetchStore(storeId.value)
    void refreshFollow()
    void loadProducts()
    void loadPublicExtras(store.value.id)
  } catch (reason) {
    store.value = null
    unavailable.value = reason instanceof CatalogApiError && reason.status === 404
    error.value = reason instanceof Error ? reason.message : '请稍后重试'
  } finally {
    loading.value = false
  }
}

function selectCategory(id: string) {
  if (categoryId.value === id) return
  categoryId.value = id
  void loadProducts()
}
function browseCategory(id: string) {
  selectCategory(id)
  void activate('products')
}
function setSort(value: ProductSort | undefined) {
  if (sort.value === value) return
  sort.value = value
  void loadProducts()
}
async function activate(tab: Section, scroll = true) {
  section.value = tab
  if (!scroll) return
  await nextTick()
  uni.pageScrollTo({ selector:'#farm-catalog', duration:220 })
}
function go(url: string) { uni.reLaunch({ url }) }
function openFarms() { go('/pages/nearby/index') }
function openCart() {
  if (getCurrentPages().slice(-2, -1)[0]?.route === 'pages/cart/index') uni.navigateBack()
  else uni.navigateTo({ url:'/pages/cart/index' })
}
function openReviews() { uni.navigateTo({ url:reviewFeedUrl('store', storeId.value) }) }
function openLive(session: LiveSession) { uni.navigateTo({ url:'/pages/live/detail?id=' + encodeURIComponent(session.id) }) }
function contact() { uni.showModal({ title:'联系客服', content:'请在微信小程序联系客服。已下单时也可在订单详情申请售后。', showCancel:false }) }
function refreshCartBadge() { cartBadge.value = cartCount() }

onLoad(params => {
  if (typeof params?.id !== 'string' || !params.id) {
    error.value = '缺少店铺参数'
    loading.value = false
    return
  }
  storeId.value = params.id
  void load()
})
onShow(() => { refreshCartBadge(); if (store.value) void refreshFollow() })
// #ifdef MP-WEIXIN
onShareAppMessage(() => ({
  title: store.value ? `${store.value.name} · 产地直供好物` : '自戎贡耕优选店铺',
  path: '/pages/store/detail?id=' + encodeURIComponent(storeId.value),
}))
onShareTimeline(() => ({
  title: store.value ? `${store.value.name} · 本地新鲜直供` : '自戎贡耕优选店铺',
  query: 'id=' + encodeURIComponent(storeId.value),
}))
// #endif
</script>

<style scoped>
.shop-page { --ui-dock-height: 60px; --ui-header-background: #ffffff; --brand: #dc2430; --line: #ececf0; min-height: 100vh; background: #f5f5f7; color: #18181b; }
.shop-page button { line-height: 1.3; }
.shop-page button::after { border: 0; }
.shop-hero { position: relative; height: clamp(80px, 24vw, 152px); overflow: hidden; background: #1c1917; color: #fff; }
.hero-image, .profile-photo { position: absolute; inset: 0; width: 100%; height: 100%; }
.brand-scene { transform: scaleX(-1); }
.shop-hero::after { position: absolute; inset: 0; background: linear-gradient(90deg, rgba(24, 24, 27, 0.72) 0%, rgba(24, 24, 27, 0.36) 44%, transparent 78%); pointer-events: none; content: ''; }
.hero-copy, .hero-caption, .closed-hero-label { position: absolute; z-index: 1; left: 20px; text-shadow: 0 1px 6px rgba(0, 0, 0, 0.45); }
.hero-copy { top: 14px; display: flex; align-items: center; gap: 4px; font-size: 18px; font-weight: 800; }
.hero-caption { top: 38px; font-size: 11px; }
.hero-caption::after { display: block; width: 82%; height: 1px; margin-top: 3px; border-radius: 50%; background: #f4d676; content: ''; }
.shop-closed::after { background: rgba(24, 24, 27, 0.72); }
.closed-hero-label { inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 4px; font-weight: 750; }
.closed-hero-label .market-icon { filter: brightness(0) invert(1); }
.shop-profile { position: relative; z-index: 2; margin-top: -8px; padding: 10px 12px 12px; border-radius: 14px 14px 0 0; background: #fff; }
.profile-row { display: flex; align-items: center; gap: 8px; padding-inline: 2px; }
.profile-logo { position: relative; flex: none; width: 54px; height: 54px; overflow: hidden; border-radius: 10px; background: #f5f5f7; border: 1px solid #ececf0; }
.profile-copy { flex: 1; min-width: 0; }
.profile-name { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 6px; font-size: 17px; font-weight: 780; line-height: 1.24; overflow-wrap: anywhere; }
.verified { padding: 1px 5px; border-radius: 4px; background: #15803d; color: #fff; font-size: 10px; white-space: nowrap; }
.profile-location, .rating { display: flex; align-items: center; gap: 4px; color: #6b7280; font-size: 11px; line-height: 1.32; }
.rating { padding: 1px 0; margin: 0; border: 0; background: transparent; }
.rating-score { color: #d97706; font-weight: 750; }
.shop-outline, .shop-action { width: fit-content; min-height: 40px; margin: 0 auto; padding: 7px 14px; border: 1px solid var(--brand); border-radius: 999px; background: #fff; color: var(--brand); font-size: 13px; font-weight: 700; }
.shop-action { background: var(--brand); color: #fff; }
.follow { flex: none; min-height: 36px; margin: 0; padding: 6px 14px; white-space: nowrap; }
.about { display: flex; align-items: center; gap: 5px; width: 100%; min-height: 38px; margin: 8px 0; padding: 7px 10px; border: 0; border-radius: 10px; background: #f5f5f7; color: #3f3f46; font-size: 12px; text-align: left; }
.about-copy { display: -webkit-box; flex: 1; overflow: hidden; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
.about-lead { font-weight: 750; color: #18181b; }
.shop-shortcuts { display: flex; gap: 6px; margin-top: 8px; }
.shop-shortcut { position: relative; display: flex; justify-content: center; align-items: center; flex: 1; min-width: 0; min-height: 44px; gap: 4px; margin: 0; padding: 5px 4px; border: 1px solid var(--line); border-radius: 10px; background: #f8f8fa; color: #18181b; font-size: 11px; font-weight: 700; text-align: left; }
.shop-shortcut view { min-width: 0; }
.shop-shortcut view text { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.shop-shortcut view text + text { margin-top: 2px; color: #6b7280; font-size: 9px; font-weight: 500; }
.shop-shortcuts .shop-shortcut[disabled] { color: #71717a; opacity: 1; }
.shop-shortcuts .shortcut-live { background: #fff5f6; border-color: #fecdd3; }
.shop-shortcuts .shortcut-next { background: #fffbeb; border-color: #fde68a; }
.shop-shortcuts .shortcut-review { background: #f8f5ff; border-color: #e9d5ff; }
.shortcut-live .market-icon { filter: brightness(0) saturate(100%) invert(24%) sepia(83%) saturate(3400%) hue-rotate(344deg); }
.shortcut-next .market-icon { filter: brightness(0) saturate(100%) invert(58%) sepia(76%) saturate(1177%) hue-rotate(351deg); }
.shortcut-review .market-icon { filter: brightness(0) saturate(100%) invert(44%) sepia(63%) saturate(1531%) hue-rotate(224deg); }
.live-badge { position: absolute; top: -5px; right: 2px; padding: 1px 5px; border-radius: 8px; background: #dc2430; color: #fff; font-size: 8px; font-weight: 700; }
.catalog { margin-top: 8px; background: #fff; }
.shop-tabs, .catalog-tools, .category-row { display: flex; align-items: center; gap: 5px; }
.shop-tabs { background: #ffffff; border-bottom: 1px solid #ececf0; }
.shop-tabs button, .catalog-tools button { min-height: 44px; margin: 0; padding: 4px 10px; border: 0; background: none; color: #52525b; font-size: 13px; }
.shop-tabs button { position: relative; display: flex; align-items: center; justify-content: center; flex: 1; border-radius: 0; white-space: nowrap; }
.shop-tabs .active::before { position: absolute; bottom: 0; left: 50%; width: 32px; height: 3px; transform: translateX(-50%); border-radius: 3px; background: var(--brand); content: ''; }
.activity-dot { align-self: flex-start; width: 5px; height: 5px; margin: 12px 0 0 2px; border-radius: 50%; background: #dc2430; }
.catalog .active { color: var(--brand); font-weight: 750; }
.category-scroll { width: 100%; }
.category-row { width: max-content; padding: 8px 11px 4px; }
.category-chip { margin: 0; padding: 5px 12px; border: 0; border-radius: 999px; background: #f5f5f7; color: #3f3f46; font-size: 12px; white-space: nowrap; }
.category-chip.active { background: #fff1f2; color: #dc2430; font-weight: 700; }
.catalog-tools { padding: 0 6px; }
.sort-arrow { font-size: 11px; }
.catalog-tools .layout-switch { margin-left: auto; }
.shop-products { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 8px; padding: 4px 10px 12px; }
.shop-products.product-list { grid-template-columns: minmax(0,1fr); }
.shop-state, .shop-details { padding: 12px; }
.shop-empty { display: flex; flex-direction: column; align-items: center; gap: 7px; padding: 27px 12px; text-align: center; }
.shop-empty .empty-note { margin: 0; }
.state-symbol { display: grid; place-items: center; width: 80px; height: 63px; border-radius: 46% 54% 43% 57%; background: #fff1f2; }
.shop-closed + .shop-state .state-symbol { background: #ececf0; }
.more { display: block; margin: 8px auto; }
.shop-details { display: flex; flex-direction: column; gap: 8px; color: #52525b; font-size: 13px; }
.details-heading { color: #18181b; font-weight: 750; }
.session-row { display: flex; align-items: center; gap: 6px; width: 100%; margin: 0; padding: 10px; border: 1px solid var(--line); border-radius: 10px; text-align: left; font-size: 13px; background: #fff; }
.session-row view { display: flex; flex: 1; flex-direction: column; min-width: 0; }
.session-row view text + text { color: #6b7280; font-size: 11px; }
.shop-dock { position: fixed; bottom: 0; left: 0; right: 0; z-index: 21; max-width: var(--ui-max-width, 760px); margin-inline: auto; display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)) minmax(0, 42%); align-items: center; gap: 4px; padding: 6px 10px calc(6px + var(--ui-safe-bottom)); border-top: 1px solid var(--line); background: #fff; }
.dock-link { position: relative; display: flex; flex-direction: column; align-items: center; justify-content: center; width: 100%; min-width: 0; min-height: 44px; gap: 2px; margin: 0; padding: 0; border: 0; background: transparent; color: #3f3f46; font-size: 11px; }
.cart-dot { position: absolute; top: 0; left: calc(50% + 8px); padding: 1px 5px; border-radius: 999px; background: #dc2430; color: #fff; font-size: 9px; font-weight: 700; }
.dock-cta { width: 100%; min-width: 0; margin: 0; min-height: 40px; padding: 8px 10px; font-size: 14px; }
@media (max-width: 359px) {
  .profile-logo { width: 44px; height: 44px; }
  .follow { padding-inline: 8px; }
  .shop-shortcut { flex-direction: column; text-align: center; }
}
</style>
