<template>
  <view class="market-home ui-page ui-tab-page">
    <!-- 顶部纯白清爽画布：品牌标志 + 地区选择 + 绿框搜索条 + 4大频道 + 直播卡 + 暖金邀请条 + 四项保障 -->
    <view class="home-top-canvas" :style="{ paddingTop: navTop + 'px' }">
      <!-- 顶部导航栏：旭日梯田徽标 + 自戎贡耕 + 定位区县（微信端自动避让右上胶囊） -->
      <view class="home-nav-row" :style="{ minHeight: navHeight + 'px', paddingRight: capsuleSpace + 'px' }">
        <view class="brand-lockup">
          <image class="brand-emblem-img" src="/static/storefront/icons/brand-emblem-v2.png" mode="aspectFit" aria-hidden="true" />
          <text class="brand-title">自戎贡耕</text>
        </view>
        <button class="region-pill" :aria-label="browsePreference ? '选择地区 ' + browseRegion : '选择地区'" @tap="openRegion">
          <image class="region-pin-img" src="/static/storefront/icons/mine-srv-pin.png" mode="aspectFit" aria-hidden="true" />
          <text class="region-text">{{ browseRegion }}</text>
          <view class="region-caret" aria-hidden="true" />
        </button>
      </view>

      <!-- 生态绿圆角边框搜索条 + 实心绿「搜索」按钮 -->
      <view class="search-wrap">
        <view class="search-bar">
          <button class="search-input-btn" aria-label="搜索蔬菜、水果、农产品或农场" @tap="search()">
            <MarketIcon name="search" :size="32" />
            <text class="search-placeholder">搜索蔬菜、水果、农产品或农场</text>
          </button>
          <button class="search-submit" @tap="search()">搜索</button>
        </view>
      </view>

      <!-- 4 大立体频道图标（纯白无框浮排：时令鲜果 / 新鲜蔬菜 / 粮油土货 / 定点自提） -->
      <view class="cat-strip" aria-label="核心商品频道">
        <view v-if="regionalCategories.length" class="cat-grid">
          <button v-for="entry in regionalCategories.slice(0, 4)" :key="entry.id" class="cat-item" @tap="goCategory(entry.id)">
            <view class="cat-img-box">
              <image class="cat-photo" :src="regionalCategoryIcon(entry.name)" mode="aspectFit" aria-hidden="true" />
            </view>
            <text class="cat-name">{{ entry.name }}</text>
          </button>
        </view>
        <view v-else class="cat-grid">
          <button v-for="channel in primaryChannels" :key="channel.key" class="cat-item" @tap="openPrimaryChannel(channel)">
            <view class="cat-img-box">
              <image class="cat-photo" :src="channel.art" mode="aspectFit" aria-hidden="true" />
            </view>
            <text class="cat-name">{{ channel.label }}</text>
          </button>
        </view>
      </view>

      <!-- 直播大卡：左实拍柔边过渡 + 右浅薄荷白渐变 + 生态绿「进入直播间」 -->
      <view v-if="featuredLiveCard" class="live-hero-wrap">
        <view class="live-hero-card" @tap="openLiveCard(featuredLiveCard)">
          <view class="live-hero-media">
            <ProductCover class="cover-fill" :src="featuredLiveCard.photo" :name="featuredLiveCard.title" :emoji-size="60" />
            <view class="live-media-fade" aria-hidden="true" />
            <view class="live-pill" :class="{ 'live-pill--sched': !featuredLiveCard.isLive }">
              <view v-if="featuredLiveCard.isLive" class="live-eq" aria-hidden="true">
                <view class="live-eq-bar live-eq-bar--1" />
                <view class="live-eq-bar live-eq-bar--2" />
                <view class="live-eq-bar live-eq-bar--3" />
              </view>
              <text class="live-pill-text">{{ featuredLiveCard.isLive ? '直播中' : '预告' }}</text>
            </view>
          </view>

          <view class="live-hero-info">
            <text class="live-hero-store">{{ featuredLiveCard.storeTitle }}</text>
            <text class="live-hero-sub">{{ featuredLiveCard.subtitle }}</text>
            <view class="live-enter-btn">
              <view class="live-play-tri" aria-hidden="true" />
              <text class="live-enter-text">{{ featuredLiveCard.action }}</text>
            </view>
          </view>
        </view>

        <button v-if="secondaryLiveCard" class="live-second-strip" @tap="openLiveCard(secondaryLiveCard)">
          <view class="live-second-left">
            <text class="live-second-tag">{{ secondaryLiveCard.isLive ? '直播中' : '预告' }}</text>
            <text class="live-second-title">{{ secondaryLiveCard.storeTitle }} · {{ secondaryLiveCard.subtitle }}</text>
          </view>
          <text class="live-second-cta">去看看 ›</text>
        </button>
      </view>

      <!-- 无直播场次时：同款左实拍 + 右浅薄荷白活动轮播卡 -->
      <view v-else class="hero-card">
        <swiper
          class="hero-swiper"
          circular
          autoplay
          :interval="5000"
          :duration="420"
          @change="onHeroChange"
        >
          <swiper-item v-for="slide in shownCampaigns" :key="slide.id">
            <view class="live-hero-card" @tap="openHeroSlide(slide)">
              <view class="live-hero-media">
                <image class="cover-fill" :src="slide.photo" mode="aspectFill" aria-hidden="true" />
                <view class="live-media-fade" aria-hidden="true" />
                <view class="live-pill live-pill--sched">
                  <text class="live-pill-text">{{ slide.kicker || '产地直供' }}</text>
                </view>
              </view>
              <view class="live-hero-info">
                <text class="live-hero-store">{{ slide.title }}</text>
                <text class="live-hero-sub">{{ slide.headline || slide.caption }}</text>
                <view class="live-enter-btn">
                  <view class="live-play-tri" aria-hidden="true" />
                  <text class="live-enter-text">进场看看</text>
                </view>
              </view>
            </view>
          </swiper-item>
        </swiper>
        <view v-if="shownCampaigns.length > 1" class="hero-dots" aria-hidden="true">
          <view
            v-for="(slide, idx) in shownCampaigns"
            :key="slide.id"
            class="hero-dot"
            :class="{ 'hero-dot--active': heroIndex === idx }"
          />
        </view>
      </view>

      <!-- 暖金私域邀请条：皇冠金卡图标 + 文案 + 棕色描边椭圆按钮 -->
      <view class="invite-strip" @tap="openPrivateMembership">
        <view class="invite-left">
          <image class="invite-vip-icon" src="/static/storefront/icons/invite-vip-card.png" mode="aspectFit" aria-hidden="true" />
          <text class="invite-copy">
            {{ isActiveMember ? '已免费加入 · 邀亲友享好礼' : '有邀请码？免费加入' }}
          </text>
        </view>
        <button class="invite-outline-btn" @tap.stop="openPrivateMembership">
          <text>{{ isActiveMember ? '去邀请' : '填写邀请码' }}</text>
          <view class="invite-chevron" aria-hidden="true" />
        </button>
      </view>

      <!-- 4 项生态绿服务保障条（白底轻框 + 竖向细分隔线） -->
      <view class="service-bar" aria-label="购物帮助与服务">
        <button
          v-for="(entry, idx) in helpEntries"
          :key="entry.key"
          class="service-cell"
          :class="{ 'service-cell--sep': idx > 0 }"
          @tap="handleHelpEntry(entry)"
        >
          <image class="service-icon" :src="'/static/storefront/icons/' + entry.icon + '.png'" mode="aspectFit" aria-hidden="true" />
          <text class="service-label">{{ entry.label }}</text>
        </button>
      </view>
    </view>

    <!-- 下半浅灰绿画布：4 标签切换 + 2 列高颜值鲜货卡片 -->
    <view class="home-feed-canvas">
      <view class="feed-tabs" aria-label="商品推荐分栏">
        <button
          v-for="tab in feeds"
          :key="tab.key"
          class="feed-tab"
          :class="{ 'feed-tab--active': feed === tab.key }"
          :aria-pressed="feed === tab.key"
          @tap="feed = tab.key"
        >
          <text class="feed-tab-text">{{ tab.label }}</text>
          <view v-if="feed === tab.key" class="feed-bar" aria-hidden="true" />
        </button>
      </view>

      <!-- 节令预售分栏（存在真实预售日历时优先展示预售进度卡） -->
      <template v-if="feed === 'presale' && presaleItems.length">
        <view class="goods-grid">
          <view v-for="item in presaleItems" :key="item.id" class="goods-card" @tap="openProduct(item.id)">
            <view class="goods-photo-wrap">
              <ProductCover class="cover-fill" :src="item.image_url || '/static/storefront/sample-corn.jpg'" :name="item.name" :emoji-size="56" />
              <text class="goods-corner-tag goods-corner-tag--green">{{ item.solar_term }}</text>
            </view>
            <view class="goods-body">
              <text class="goods-title">{{ item.name }}</text>
              <text class="goods-meta">{{ item.presale_ship_date ? '预计 ' + item.presale_ship_date + ' 现摘' : '应季现摘直发' }}</text>
              <view class="presale-mini-bar">
                <view class="presale-mini-track">
                  <view class="presale-mini-fill" :style="{ width: item.progress_percent + '%' }" />
                </view>
                <text class="presale-mini-stat">已订 {{ item.presale_sold_count }}/{{ item.presale_limit }}</text>
              </view>
              <view class="goods-foot">
                <view class="goods-price">
                  <text class="price-yen">¥</text>
                  <text class="price-whole">{{ splitPrice(item.price).whole }}</text>
                  <text class="price-frac">{{ splitPrice(item.price).frac }}</text>
                </view>
                <button class="goods-cta" @tap.stop="toggleHomePresaleRemind(item)">
                  {{ item.reminded ? '已提醒' : '提醒我' }}
                </button>
              </view>
            </view>
          </view>
        </view>
      </template>

      <!-- 商品加载骨架 -->
      <view v-else-if="loading && !products.length" class="goods-grid" aria-busy="true">
        <view v-for="n in 4" :key="n" class="goods-card goods-skeleton" aria-hidden="true">
          <view class="sk-photo" />
          <view class="sk-body">
            <view class="sk-line" />
            <view class="sk-line sk-line--short" />
            <view class="sk-line sk-line--price" />
          </view>
        </view>
      </view>

      <!-- 加载异常态 -->
      <view v-else-if="productError && !products.length" class="section-empty" role="alert">
        <text class="empty-title">商品加载失败</text>
        <text class="empty-note">{{ productError }}</text>
        <button class="empty-btn" @tap="loadProducts()">重新加载</button>
      </view>

      <!-- 双列生鲜卡片流 -->
      <view v-else-if="feedProducts.length" class="goods-grid">
        <view v-for="product in feedProducts" :key="product.id" class="goods-card" @tap="openProduct(product.id)">
          <view class="goods-photo-wrap">
            <ProductCover class="cover-fill" :src="storefrontPhotos(product)[0]" :name="product.name" :emoji-size="56" />
            <text v-if="hasDiscount(product)" class="goods-corner-tag">特惠</text>
            <text v-if="!product.stock_quantity" class="sold-mask">已售罄</text>
          </view>

          <view class="goods-body">
            <text class="goods-title">{{ product.name }}</text>
            <text class="goods-meta">{{ productMetaLine(product) }}</text>
            <view class="goods-tag-row">
              <text class="goods-tag">{{ productBadgeLabel(product) }}</text>
            </view>
            <view class="goods-foot">
              <view class="goods-price">
                <text class="price-yen">¥</text>
                <text class="price-whole">{{ splitPrice(product.price).whole }}</text>
                <text class="price-frac">{{ splitPrice(product.price).frac }}</text>
                <text v-if="hasActiveSpecs(product)" class="price-from">起</text>
              </view>
              <button
                v-if="product.stock_quantity"
                class="goods-cta"
                :aria-label="(hasActiveSpecs(product) ? '选规格 ' : '加入菜篮 ') + product.name"
                @tap.stop="handleCardAction(product)"
              >
                {{ hasActiveSpecs(product) ? '选规格' : '加菜篮' }}
              </button>
              <text v-else class="sold-tag">已售罄</text>
            </view>
          </view>
        </view>
      </view>

      <!-- 空态 -->
      <view v-else class="section-empty">
        <text class="empty-title">暂无相关商品</text>
        <text class="empty-note">可以切换其他分栏或去分类逛逛当季鲜货</text>
        <button class="empty-btn" @tap="goCategory()">去逛分类</button>
      </view>

      <view v-if="feedProducts.length && !(feed === 'presale' && presaleItems.length)" class="feed-more">
        <text v-if="loadingMoreProducts" class="feed-more-text">正在加载更多好物…</text>
        <button v-else-if="hasMoreProducts" class="feed-more-btn" @tap="loadMoreProducts">加载更多好物</button>
        <text v-else class="feed-more-text">已经到底啦，去分类逛逛更多当季鲜货</text>
      </view>

      <button v-if="preview" class="preview-coupon-bar" aria-label="领券中心" @tap="openCouponCenter">
        <text class="preview-coupon-title">领券中心</text>
        <view class="preview-coupon-right">
          <text class="preview-coupon-note">领取可用礼券</text>
          <view class="more-chevron" aria-hidden="true" />
        </view>
      </button>
    </view>

    <BottomNav current="home" home-style :cart-badge="cartItems" />
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { onLoad, onPullDownRefresh, onReachBottom, onShow } from '@dcloudio/uni-app'
import BottomNav from '@/components/BottomNav.vue'
import MarketIcon from '@/components/MarketIcon.vue'
import ProductCover from '@/components/ProductCover.vue'
import { fetchCategories, fetchHomeConfig, fetchProducts, fetchStores, imageUrl, yuan, type Category, type HomeConfig, type Product, type Store } from '@/services/api'
import { readBrowseRegion, regionPage, regionParams } from '@/services/browse-region'
import { fetchRegionalHome, type ConfiguredRegion } from '@/services/market-region'
import { searchUrl } from '@/services/storefront-search'
import { addToCartDetailed, cartCount, syncCart } from '@/services/cart'
import { couponCenterUrl } from '@/services/coupons-ui'
import { fetchLiveSessions, type LiveSession } from '@/services/live'
import { isLoggedIn } from '@/services/consumer'
import { fetchMembership } from '@/services/membership'
import { fetchPresaleCalendar, togglePresaleReminder, type PresaleItem } from '@/services/gifts-presale'
import { marketHero, orderPreviewProducts, storefrontCover, storefrontPhotos } from '@/services/storefront-media'

type CategoryShortcut = { icon: string; label: string; match?: RegExp; keyword?: string; nearby?: boolean }
type PrimaryChannel = {
  key: string
  art: string
  label: string
  matchOrder?: RegExp[]
  keyword?: string
  pickup?: boolean
}
type HelpEntry = {
  key: 'origin' | 'delivery' | 'aftersales' | 'support'
  icon: string
  label: string
  note?: string
}
type LiveCard = {
  id: string
  photo: string
  title: string
  storeTitle: string
  subtitle: string
  action: string
  isLive: boolean
  storeLink?: boolean
}

const navTop = ref(0)
const navHeight = ref(44)
const capsuleSpace = ref(14)
// #ifdef MP-WEIXIN
function measureHeader() {
  const info = typeof uni.getWindowInfo === 'function' ? uni.getWindowInfo() : uni.getSystemInfoSync()
  const capsule = uni.getMenuButtonBoundingClientRect()
  navTop.value = info.statusBarHeight || 0
  const valid = capsule.width > 0 && capsule.top >= navTop.value
  navHeight.value = valid ? Math.max(44, capsule.height + 2 * (capsule.top - navTop.value)) : 44
  capsuleSpace.value = valid ? Math.max(14, info.windowWidth - capsule.left + 10) : 14
}
measureHeader()
onMounted(() => uni.onWindowResize?.(measureHeader))
onUnmounted(() => uni.offWindowResize?.(measureHeader))
// #endif

const homeArt = '/static/storefront/home/'
const preview = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'
const farmPhoto = '/static/storefront/sample-farm.jpg'

const shortcuts: CategoryShortcut[] = [
  { icon: 'produce', label: '新鲜蔬菜', match: /蔬|鲜菜/, keyword: '菜' },
  { icon: 'fruit', label: '时令水果', match: /水果|鲜果|果品/, keyword: '水果' },
  { icon: 'rice', label: '粮油副食', match: /粮油|粮食|副食|米面|谷物/, keyword: '米' },
]

// 4 大高频直达频道（按优先级匹配真实分类 ID，无对应分类时走关键词搜索）
const primaryChannels: PrimaryChannel[] = [
  { key: 'fruit', art: homeArt + 'category-fruit-v2.png', label: '时令鲜果', matchOrder: [/时令水果|鲜果|水果|果品/], keyword: '水果' },
  { key: 'produce', art: homeArt + 'category-produce-v2.png', label: '新鲜蔬菜', matchOrder: [/新鲜蔬菜|时令蔬菜|蔬菜|鲜菜|叶菜/], keyword: '菜' },
  { key: 'rice', art: homeArt + 'category-rice-v2.png', label: '粮油土货', matchOrder: [/粮油|米面|五谷|粮食|副食|干货|杂粮/], keyword: '粮油' },
  { key: 'pickup', art: homeArt + 'category-pickup-v2.png', label: '定点自提', pickup: true },
]

const helpEntries: HelpEntry[] = [
  { key: 'origin', icon: 'srv-pin-green', label: '看产地' },
  { key: 'delivery', icon: 'srv-truck-green', label: '查配送', note: '支持送货上门与同店定点自提；具体运费、起送门槛与可用自提点以确认订单页实时核算为准。' },
  { key: 'aftersales', icon: 'srv-shield-green', label: '问售后', note: '收到商品后请尽快开箱检查，保留商品和包装并拍照，前往「我的订单」发起售后申请，由店铺核实处理。' },
  { key: 'support', icon: 'srv-headset-green', label: '找客服' },
]

const campaigns = [
  { id: 'strawberry', title: '青禾农场', headline: '带你看看今天现摘的草莓', caption: '果园直采 · 新鲜直达', photo: homeArt + 'strawberry-live.jpg', category: shortcuts[1] },
  { id: 'orange', title: '山谷鲜果园', headline: '当季鲜果现摘现发', caption: '甜蜜鲜果 · 好物不远', photo: homeArt + 'orange-hero.jpg', category: shortcuts[1] },
  { id: 'produce', title: '田间采鲜', headline: '清晨现摘直达餐桌', caption: '本地好物 · 送到餐桌', photo: marketHero, category: shortcuts[0] },
]

const feeds = [
  { key: 'featured', label: '产地精选' },
  { key: 'farms', label: '本地农场' },
  { key: 'drama', label: '短剧同款' },
  { key: 'presale', label: '节令预售' },
] as const

const heroIndex = ref(0)
const browsePreference = ref(readBrowseRegion())
const regionalHome = ref<ConfiguredRegion | null>(null)
const homeConfig = ref<HomeConfig | null>(null)
const presaleItems = ref<PresaleItem[]>([])
const products = ref<Product[]>([])
const stores = ref<Store[]>([])
const categories = ref<Category[]>([])
const sessions = ref<LiveSession[]>([])
const loading = ref(true)
const productError = ref('')
const liveLoading = ref(true)
const liveError = ref('')
const cartItems = ref(0)
const feed = ref<typeof feeds[number]['key']>('featured')
const hasMoreProducts = ref(false)
const loadingMoreProducts = ref(false)
const homePageSize = 16
let productLoadSequence = 0
let liveLoadSequence = 0
let homeLoadSequence = 0

const storeById = computed(() => new Map(stores.value.map(store => [store.id, store])))
const storeNames = computed(() => new Map(stores.value.map(store => [store.id, store.name])))

type HeroSlide = {
  id: string
  kicker?: string
  title: string
  headline: string
  caption: string
  photo: string
  category?: CategoryShortcut
  linkType?: 'category' | 'product' | 'live' | 'membership' | 'none'
  linkTarget?: string
}

const isActiveMember = ref(false)
async function refreshMemberFlag() {
  if (!isLoggedIn()) {
    isActiveMember.value = false
    return
  }
  try {
    const info = await fetchMembership()
    isActiveMember.value = info?.status === 'active'
  } catch {
    isActiveMember.value = false
  }
}

const shownCampaigns = computed<HeroSlide[]>(() => {
  const cmsBanners = homeConfig.value?.banners || []
  if (cmsBanners.length) {
    return cmsBanners.map(b => ({
      id: b.id,
      kicker: b.kicker || '时令鲜采',
      title: b.title,
      headline: b.headline || '',
      caption: b.caption || '',
      photo: b.image_url ? (b.image_url.startsWith('/static/') ? b.image_url : imageUrl(b.image_url)) : homeArt + 'strawberry-live.jpg',
      linkType: b.link_type,
      linkTarget: b.link_target,
    }))
  }
  return regionalHome.value?.banner_title
    ? [{ id: 'regional', kicker: '时令鲜采', title: regionalHome.value.banner_title, headline: regionalHome.value.banner_subtitle || '本地农产直发', caption: regionalHome.value.banner_subtitle || '本地农产',
      photo: homeArt + 'strawberry-live.jpg', category: shortcuts[0] }, ...campaigns.slice(1)]
    : campaigns
})

const regionalCategories = computed(() => (regionalHome.value?.category_ids || []).flatMap(id => categories.value.filter(category => category.id === id)))

const browseRegion = computed(() => {
  const region = browsePreference.value
  if (!region) return '选择地区'
  if (region.city && region.district && region.city !== region.district) {
    return `${region.city} · ${region.district}`
  }
  return region.district || region.city || region.province.replace(/(省|市)$/, '')
})

function regionalCategoryIcon(name: string) {
  if (/水果|鲜果|果/.test(name)) return homeArt + 'category-fruit-v2.png'
  if (/蔬|菜/.test(name)) return homeArt + 'category-produce-v2.png'
  if (/粮|油|米|干货|土货/.test(name)) return homeArt + 'category-rice-v2.png'
  return homeArt + 'category-pickup-v2.png'
}

function hasDiscount(product: Product) {
  return !!product.list_price && Number(product.list_price) > Number(product.price)
}

function hasActiveSpecs(product: Product) {
  return (product.specs || []).some(s => s.is_active)
}

function splitPrice(value?: string | number | null) {
  const formatted = yuan(value ?? 0)
  const dot = formatted.indexOf('.')
  if (dot < 0) return { whole: formatted, frac: '.00' }
  return { whole: formatted.slice(0, dot), frac: formatted.slice(dot) }
}

function productMetaLine(product: Product) {
  const origin = product.origin_place || storeNames.value.get(product.store_id) || '本地直采'
  const specText = hasActiveSpecs(product) ? '多规格' : (product.unit || '当季鲜货')
  return `${origin} · ${specText}`
}

function productBadgeLabel(product: Product) {
  if (hasDiscount(product)) return '特惠直降'
  if (hasActiveSpecs(product)) return '农场直供'
  return '产地直发'
}

const feedProducts = computed(() => {
  const ordered = orderPreviewProducts(products.value)
  switch (feed.value) {
    case 'farms': {
      const withOrigin = ordered.filter(p => p.origin_place || storeNames.value.has(p.store_id))
      return withOrigin.length ? withOrigin : ordered
    }
    case 'drama': {
      const discounted = ordered.filter(hasDiscount)
      const rest = ordered.filter(p => !hasDiscount(p))
      return [...discounted, ...rest]
    }
    case 'presale': {
      const seasonal = ordered.filter(p => p.stock_quantity > 0)
      return seasonal.length ? seasonal : ordered
    }
    default:
      return ordered
  }
})

const liveCards = computed<LiveCard[]>(() => {
  const upcoming = sessions.value.filter(session => session.status !== 'ended')
  return [...upcoming.filter(session => session.status === 'live'), ...upcoming.filter(session => session.status === 'scheduled')]
    .slice(0, 2)
    .map((session, index): LiveCard => {
      const store = storeById.value.get(session.store_id)
      const cover = store ? storefrontCover(store) : ''
      const isLive = session.status === 'live'
      return {
        id: session.id,
        title: session.title,
        storeTitle: session.store_name || store?.name || '合作农场直播',
        subtitle: session.title || '带你看看今天现摘的新鲜好货',
        photo: preview ? homeArt + (index === 0 ? 'strawberry-live.jpg' : 'orchard-live.jpg') : cover || farmPhoto,
        action: isLive ? '进入直播间' : '预约看播',
        isLive,
      }
    })
})
const featuredLiveCard = computed(() => liveCards.value[0] || null)
const secondaryLiveCard = computed(() => liveCards.value[1] || null)

function onHeroChange(event: { detail?: { current?: number } }) {
  heroIndex.value = Number(event?.detail?.current || 0)
}

function regionKey(region: ReturnType<typeof readBrowseRegion>) {
  return JSON.stringify(region ?? null)
}

async function loadProducts() {
  const sequence = ++productLoadSequence
  const region = browsePreference.value
  loading.value = true
  loadingMoreProducts.value = false
  productError.value = ''
  try {
    const result = await fetchProducts({ ...regionParams(region), limit: homePageSize, offset: 0 })
    if (sequence === productLoadSequence) {
      products.value = result.items
      hasMoreProducts.value = result.items.length < result.total
    }
  } catch (error) {
    if (sequence === productLoadSequence) {
      productError.value = error instanceof Error ? error.message : '请稍后重试'
    }
  } finally {
    if (sequence === productLoadSequence) loading.value = false
  }
}

async function loadMoreProducts() {
  if (loading.value || loadingMoreProducts.value || !hasMoreProducts.value) return
  const sequence = productLoadSequence
  const region = browsePreference.value
  loadingMoreProducts.value = true
  try {
    const result = await fetchProducts({ ...regionParams(region), limit: homePageSize, offset: products.value.length })
    if (sequence !== productLoadSequence) return
    const seen = new Set(products.value.map(item => item.id))
    const appended = result.items.filter(item => !seen.has(item.id))
    products.value = [...products.value, ...appended]
    hasMoreProducts.value = appended.length > 0 && products.value.length < result.total
  } catch {
    uni.showToast({ title: '加载更多失败，请上拉重试', icon: 'none' })
  } finally {
    if (sequence === productLoadSequence) loadingMoreProducts.value = false
  }
}

async function loadHomeContent() {
  const sequence = ++homeLoadSequence
  const region = browsePreference.value
  const [categoryResult, storeResult, content, cmsResult, presaleResult] = await Promise.allSettled([
    fetchCategories(),
    fetchStores({ ...regionParams(region), limit: 12 }),
    region ? fetchRegionalHome(region) : Promise.resolve({ content: null }),
    fetchHomeConfig(),
    fetchPresaleCalendar(),
  ])
  if (sequence !== homeLoadSequence) return
  if (categoryResult.status === 'fulfilled') categories.value = categoryResult.value
  if (storeResult.status === 'fulfilled') stores.value = storeResult.value.items
  if (content.status === 'fulfilled') regionalHome.value = content.value.content
  if (cmsResult.status === 'fulfilled') homeConfig.value = cmsResult.value
  if (presaleResult.status === 'fulfilled') presaleItems.value = presaleResult.value.items
}

async function loadLive() {
  const sequence = ++liveLoadSequence
  const region = browsePreference.value
  liveLoading.value = true
  liveError.value = ''
  try {
    const result = await fetchLiveSessions(0, region)
    if (sequence === liveLoadSequence) sessions.value = result.items
  } catch (error) {
    if (sequence !== liveLoadSequence) return
    liveError.value = error instanceof Error ? error.message : '请稍后重试'
  } finally {
    if (sequence === liveLoadSequence) liveLoading.value = false
  }
}

async function load() {
  await Promise.all([loadProducts(), loadLive(), loadHomeContent()])
}

function refreshCartCount() { cartItems.value = cartCount() }

async function handleCardAction(product: Product) {
  const activeSpecs = (product.specs || []).filter(s => s.is_active)
  if (activeSpecs.length > 0) {
    openProduct(product.id, true)
    return
  }
  try {
    if (isLoggedIn()) await syncCart()
    const result = await addToCartDetailed(product, 1)
    refreshCartCount()
    if (result.added <= 0) {
      uni.showToast({ title: '库存不足或已达上限', icon: 'none' })
      return
    }
    uni.showToast({ title: '已加入菜篮子', icon: 'success' })
  } catch { uni.showToast({ title: '菜篮子更新失败，请重试', icon: 'none' }) }
}

function search(keyword = '') { uni.navigateTo({ url: searchUrl(typeof keyword === 'string' ? keyword : '') }) }
function openRegion() { uni.navigateTo({ url: regionPage }) }
function openPrivateMembership() { uni.navigateTo({ url: '/pages/mine/membership' }) }

function openHeroSlide(slide: HeroSlide) {
  if (slide.linkType) {
    if (slide.linkType === 'membership') return openPrivateMembership()
    if (slide.linkType === 'product' && slide.linkTarget) return openProduct(slide.linkTarget)
    if (slide.linkType === 'live') {
      return slide.linkTarget
        ? uni.navigateTo({ url: '/pages/live/detail?id=' + encodeURIComponent(slide.linkTarget) })
        : goLive()
    }
    if (slide.linkType === 'category') return goCategory('', slide.linkTarget || '')
    return
  }
  if (slide.id === 'regional' || !slide.category) return goCategory()
  openCategory(slide.category)
}

function goCategory(id = '', query = '') {
  const params = id ? '?categoryId=' + encodeURIComponent(id) : query ? '?keyword=' + encodeURIComponent(query) : ''
  uni.redirectTo({ url: '/pages/category/index' + params })
}

function openCategory(shortcut: CategoryShortcut) {
  if (shortcut.nearby) return goNearby()
  const matched = categories.value.find(category => shortcut.match?.test(category.name))
  goCategory(matched?.id, shortcut.keyword)
}

function matchCategoryByPriority(patterns?: RegExp[]): Category | undefined {
  if (!patterns?.length) return undefined
  for (const regex of patterns) {
    const found = categories.value.find(category => regex.test(category.name))
    if (found) return found
  }
  return undefined
}

function openPrimaryChannel(channel: PrimaryChannel) {
  if (channel.pickup) {
    uni.navigateTo({ url: '/pages/club/local?tab=pickup' })
    return
  }
  const matched = matchCategoryByPriority(channel.matchOrder)
  if (matched?.id) {
    goCategory(matched.id, channel.keyword)
    return
  }
  if (channel.keyword) {
    uni.navigateTo({ url: '/pages/search/index?q=' + encodeURIComponent(channel.keyword) })
    return
  }
  goCategory()
}

function handleHelpEntry(entry: HelpEntry) {
  if (entry.key === 'origin') return goNearby()
  if (entry.key === 'support') return uni.navigateTo({ url: '/pages/support/help' })
  if (entry.note) {
    uni.showModal({ title: entry.label, content: entry.note, showCancel: false })
  }
}

function goLive() { uni.redirectTo({ url: '/pages/live/index' }) }
function goNearby() { uni.navigateTo({ url: '/pages/nearby/index' }) }
function openCouponCenter() { uni.navigateTo({ url: couponCenterUrl }) }
function openProduct(id: string, pickSpec = false) {
  const suffix = pickSpec ? '&pickSpec=1' : ''
  uni.navigateTo({ url: '/pages/product/detail?id=' + encodeURIComponent(id) + suffix })
}

async function toggleHomePresaleRemind(item: PresaleItem) {
  if (!isLoggedIn()) {
    uni.navigateTo({ url: '/pages/auth/login' })
    return
  }
  try {
    const res = await togglePresaleReminder(item.id, item.reminded)
    item.reminded = res.reminded
    item.reminder_count = res.reminder_count
    uni.showToast({ title: res.reminded ? '已预约采摘直发提醒' : '已取消提醒', icon: 'none' })
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '操作失败', icon: 'none' })
  }
}

function openLiveCard(card: LiveCard) {
  const page = card.storeLink ? '/pages/store/detail' : '/pages/live/detail'
  uni.navigateTo({ url: page + '?id=' + encodeURIComponent(card.id) })
}

onLoad(load)
onShow(() => {
  refreshCartCount()
  void refreshMemberFlag()
  const next = readBrowseRegion()
  if (regionKey(next) !== regionKey(browsePreference.value)) {
    browsePreference.value = next
    products.value = []; stores.value = []; sessions.value = []; regionalHome.value = null
    productError.value = ''; liveError.value = ''
    void load()
  }
})
onPullDownRefresh(async () => {
  try { await load() } finally { uni.stopPullDownRefresh() }
})
onReachBottom(() => {
  void loadMoreProducts()
})
</script>

<style scoped src="./home.css"></style>
