<template>
  <view class="market-home ui-page ui-tab-page">
    <!-- 顶部暖米白导航区：品牌标志 + 地区选择 + 松绿搜索条 -->
    <view class="home-header" :style="{ paddingTop: navTop + 'px' }">
      <view class="home-nav-row" :style="{ minHeight: navHeight + 'px', paddingRight: capsuleSpace + 'px' }">
        <view class="brand-lockup">
          <view class="brand-emblem" aria-hidden="true">
            <image class="brand-emblem-leaf" src="/static/storefront/icons/leaf-white.png" mode="aspectFit" />
          </view>
          <text class="brand-title">自戎贡耕</text>
        </view>
        <button class="region-pill" :aria-label="browsePreference ? '选择地区 ' + browseRegion : '选择地区'" @tap="openRegion">
          <MarketIcon name="pin" :size="28" />
          <text class="region-text">{{ browseRegion }}</text>
          <view class="region-caret" aria-hidden="true" />
        </button>
      </view>

      <!-- 简洁大号搜索框（松绿搜索按钮，高对比无干扰） -->
      <view class="search-wrap">
        <view class="search-bar">
          <button class="search-input-btn" aria-label="找蔬菜、水果或农场" @tap="search()">
            <MarketIcon name="search" :size="34" />
            <text class="search-placeholder">找蔬菜、水果或农场</text>
          </button>
          <button class="search-submit" @tap="search()">搜索</button>
        </view>
      </view>
    </view>

    <view class="home-body">
      <!-- 首屏核心位：左松绿实底文案 + 右半幅实拍农户弧形分屏直播大卡 -->
      <view v-if="featuredLiveCard" class="live-hero-wrap">
        <view class="live-hero-card" @tap="openLiveCard(featuredLiveCard)">
          <view class="live-hero-left">
            <view class="live-hero-status">
              <view class="live-status-dot" :class="{ 'live-status-dot--pulse': featuredLiveCard.isLive }" aria-hidden="true" />
              <text class="live-status-text">{{ featuredLiveCard.statusLine }}</text>
            </view>
            <text class="live-hero-title">{{ featuredLiveCard.title }}</text>
            <text class="live-hero-store">{{ featuredLiveCard.storeLine }}</text>
            <view class="live-hero-cta">
              <view class="live-play-tri" aria-hidden="true" />
              <text class="live-hero-cta-text">{{ featuredLiveCard.action }}</text>
            </view>
          </view>
          <view class="live-hero-media">
            <ProductCover class="cover-fill" :src="featuredLiveCard.photo" :name="featuredLiveCard.title" :emoji-size="64" />
          </view>
        </view>

        <button v-if="secondaryLiveCard" class="live-second-strip" @tap="openLiveCard(secondaryLiveCard)">
          <view class="live-second-left">
            <text class="live-second-tag">{{ secondaryLiveCard.isLive ? '直播中' : '预告' }}</text>
            <text class="live-second-title">{{ secondaryLiveCard.title }}</text>
          </view>
          <text class="live-second-cta">去看看 ›</text>
        </button>
      </view>

      <!-- 无直播场次时：同款左松绿实底 + 右实拍弧形活动卡（杜绝白字压亮图） -->
      <template v-else>
        <view class="hero-card">
          <swiper
            class="hero-swiper"
            circular
            autoplay
            :interval="5000"
            :duration="420"
            @change="onHeroChange"
          >
            <swiper-item v-for="slide in shownCampaigns" :key="slide.id">
              <view class="hero-slide" @tap="openHeroSlide(slide)">
                <view class="hero-slide-left">
                  <text class="hero-kicker">{{ slide.kicker || '产地直供' }}</text>
                  <text class="hero-title">{{ slide.linkType ? slide.title : (slide.headline ? slide.title + ' · ' + slide.headline : slide.title) }}</text>
                  <text class="hero-sub">{{ slide.linkType ? (slide.headline || slide.caption) : slide.caption }}</text>
                  <view class="live-hero-cta">
                    <text class="live-hero-cta-text">进场看看</text>
                    <view class="cta-chevron-dark" aria-hidden="true" />
                  </view>
                </view>
                <view class="hero-slide-media">
                  <image class="hero-img" :src="slide.photo" mode="aspectFill" aria-hidden="true" />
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
      </template>

      <!-- 4 项实用帮助入口：看产地 / 查配送 / 问售后 / 找客服（每项热区 >= 44px） -->
      <view class="help-strip" aria-label="购物帮助与服务">
        <button
          v-for="entry in helpEntries"
          :key="entry.key"
          class="help-cell"
          @tap="handleHelpEntry(entry)"
        >
          <image class="help-icon" :src="'/static/storefront/icons/' + entry.icon + '.png'" mode="aspectFit" aria-hidden="true" />
          <text class="help-label">{{ entry.label }}</text>
        </button>
      </view>

      <!-- 麦穗金免费邀请横幅（短句不截断，44px+ 大按钮） -->
      <view class="invite-strip" @tap="openPrivateMembership">
        <text class="invite-copy">
          {{ isActiveMember ? '已免费加入 · 邀亲友享好礼' : '有邀请码？免费加入' }}
        </text>
        <button class="invite-btn" @tap.stop="openPrivateMembership">
          {{ isActiveMember ? '邀亲友' : '填邀请码' }}
        </button>
      </view>

      <!-- 4 大高频频道单行白卡（真实分类 ID 映射 + 独立定点自提） -->
      <view class="home-card cat-card" aria-label="核心商品频道">
        <view v-if="regionalCategories.length" class="cat-grid cat-grid--four">
          <button v-for="entry in regionalCategories.slice(0, 4)" :key="entry.id" class="cat-item" @tap="goCategory(entry.id)">
            <view class="cat-icon-box">
              <image class="cat-svg" src="/static/storefront/icons/home-leaf-fresh.png" mode="aspectFit" aria-hidden="true" />
            </view>
            <text class="cat-name">{{ entry.name }}</text>
          </button>
        </view>
        <view v-else class="cat-grid cat-grid--four">
          <button v-for="channel in primaryChannels" :key="channel.key" class="cat-item" @tap="openPrimaryChannel(channel)">
            <view class="cat-icon-box" :class="{ 'cat-icon-box--pickup': channel.pickup }">
              <image
                v-if="channel.pickup"
                class="cat-svg"
                src="/static/storefront/icons/home-srv-store.png"
                mode="aspectFit"
                aria-hidden="true"
              />
              <image
                v-else
                class="cat-photo"
                :src="homeArt + 'category-' + channel.icon + '.png'"
                mode="aspectFit"
                aria-hidden="true"
              />
            </view>
            <text class="cat-name">{{ channel.label }}</text>
          </button>
        </view>
      </view>

      <!-- 今天吃点啥：首屏可见单列大选购卡 + 短剧同款/本地农场承接条 -->
      <view class="picks-section">
        <view class="section-head">
          <text class="section-title">今天吃点啥</text>
          <button class="section-more" aria-label="查看全部分类" @tap="goCategory()">
            <text>全部分类</text>
            <view class="more-chevron" aria-hidden="true" />
          </button>
        </view>

        <view v-if="loading && !quickPicks.length" class="single-list" aria-busy="true">
          <view v-for="n in 2" :key="n" class="home-card featured-skeleton" aria-hidden="true">
            <view class="sk-thumb" />
            <view class="sk-col">
              <view class="sk-line" />
              <view class="sk-line sk-line--short" />
            </view>
          </view>
        </view>

        <view v-else-if="quickPicks.length" class="single-list">
          <template v-for="(item, idx) in quickPicks" :key="item.product.id">
            <view class="home-card product-row-card" @tap="openProduct(item.product.id)">
              <view class="product-row-thumb">
                <ProductCover class="cover-fill" :src="item.photo" :name="item.product.name" :emoji-size="56" />
                <text v-if="item.discount" class="pick-badge">特惠</text>
              </view>
              <view class="product-row-body">
                <view class="product-row-top">
                  <text class="product-row-title">{{ productDisplayTitle(item.product) }}</text>
                  <text class="product-row-meta">{{ productMetaLine(item.product) }}</text>
                </view>
                <view class="product-row-foot">
                  <view class="pick-price-wrap">
                    <text class="price-yen">¥</text>
                    <text class="price-num">{{ yuan(item.product.price) }}</text>
                    <text v-if="item.discount" class="price-old">¥{{ yuan(item.product.list_price || '') }}</text>
                  </view>
                  <button
                    class="row-action-btn"
                    :class="idx === 0 ? 'row-action-btn--primary' : 'row-action-btn--outline'"
                    :aria-label="(item.multiSpec ? '选规格 ' : '加入菜篮 ') + item.product.name"
                    @tap.stop="handleCardAction(item.product, idx === 0)"
                  >
                    {{ cardActionLabel(item.multiSpec, idx === 0) }}
                  </button>
                </view>
              </view>
            </view>

            <!-- 首件商品下方：短剧同款 / 本地农场自然承接条（跳转真实农场或商品，无虚构背书） -->
            <button v-if="idx === 0" class="drama-strip" @tap="openDramaTarget">
              <view class="drama-strip-left">
                <text class="drama-strip-tag">产地精选</text>
                <text class="drama-strip-copy">{{ dramaStripTitle }}</text>
              </view>
              <view class="more-chevron" aria-hidden="true" />
            </button>
          </template>
        </view>

        <view v-else-if="productError" class="home-card section-empty" role="alert">
          <text class="empty-title">商品加载失败</text>
          <text class="empty-note">网络不太稳定，点下面重新加载</text>
          <button class="empty-btn" @tap="loadProducts()">重新加载</button>
        </view>

        <view v-else class="home-card section-empty">
          <text class="empty-title">暂无推荐商品</text>
          <text class="empty-note">可以去全部分类逛逛当季鲜货</text>
          <button class="empty-btn" @tap="goCategory()">去逛分类</button>
        </view>
      </view>

      <!-- 节气尝鲜 · 限量预售日历（保留原有预售预约能力，按新设计系统降噪放大） -->
      <view v-if="presaleItems.length" class="home-card section-card presale-home-card">
        <view class="section-head section-head--tight">
          <view class="section-title-group">
            <text class="section-title">节气尝鲜 · 限量预售</text>
            <text class="section-sub">先订后采 · 源头现摘</text>
          </view>
        </view>

        <view class="presale-home-list">
          <view v-for="item in presaleItems" :key="item.id" class="presale-home-row" @tap="openProduct(item.id)">
            <view class="presale-thumb">
              <ProductCover class="cover-fill" :src="item.image_url || '/static/storefront/sample-corn.jpg'" :name="item.name" :emoji-size="48" />
              <text class="presale-thumb-tag">{{ item.solar_term }}</text>
            </view>
            <view class="presale-meta">
              <text class="presale-name">{{ item.name }}</text>
              <text class="presale-ship">{{ item.presale_ship_date ? '预计 ' + item.presale_ship_date + ' 现摘直发' : '应季现摘直发' }}</text>
              <view class="presale-progress-row">
                <view class="presale-track">
                  <view class="presale-fill" :style="{ width: item.progress_percent + '%' }" />
                </view>
                <text class="presale-stat">已抢 {{ item.presale_sold_count }}/{{ item.presale_limit }}</text>
              </view>
              <view class="presale-foot">
                <view class="pick-price-wrap">
                  <text class="price-yen">¥</text>
                  <text class="price-num">{{ yuan(item.price) }}</text>
                </view>
                <view class="presale-btns">
                  <button class="presale-rem-btn" :class="{ active: item.reminded }" @tap.stop="toggleHomePresaleRemind(item)">
                    {{ item.reminded ? '已设提醒' : '提醒我' }}
                  </button>
                  <button class="presale-go-btn" @tap.stop="openProduct(item.id)">去预订</button>
                </view>
              </view>
            </view>
          </view>
        </view>
      </view>

      <!-- 更多当季鲜货（单列清晰大卡，告别拥挤双列小字） -->
      <view class="feed-section">
        <view class="feed-tabs" aria-label="商品推荐分栏">
          <button
            v-for="tab in feeds"
            :key="tab.key"
            class="feed-tab"
            :class="{ 'feed-tab--active': feed === tab.key }"
            :aria-pressed="feed === tab.key"
            @tap="feed = tab.key"
          >
            <text>{{ tab.label }}</text>
            <view v-if="feed === tab.key" class="feed-bar" aria-hidden="true" />
          </button>
        </view>

        <view v-if="loading && !products.length" class="single-list">
          <view v-for="n in 2" :key="n" class="home-card featured-skeleton" aria-hidden="true">
            <view class="sk-thumb" />
            <view class="sk-col">
              <view class="sk-line" />
              <view class="sk-line sk-line--short" />
            </view>
          </view>
        </view>

        <view v-else-if="productError && !products.length" class="home-card section-empty">
          <text class="empty-title">商品加载失败</text>
          <text class="empty-note">{{ productError }}</text>
          <button class="empty-btn" @tap="loadProducts()">重新加载</button>
        </view>

        <view v-else-if="feedProducts.length" class="single-list">
          <view v-for="product in feedProducts" :key="product.id" class="home-card product-row-card" @tap="openProduct(product.id)">
            <view class="product-row-thumb">
              <ProductCover class="cover-fill" :src="storefrontPhotos(product)[0]" :name="product.name" :emoji-size="52" />
              <text v-if="hasDiscount(product)" class="pick-badge">特惠</text>
              <text v-if="!product.stock_quantity" class="sold-mask">已售罄</text>
            </view>
            <view class="product-row-body">
              <view class="product-row-top">
                <text class="product-row-title">{{ product.name }}</text>
                <text class="product-row-meta">{{ productMetaLine(product) }}</text>
              </view>
              <view class="product-row-foot">
                <view class="pick-price-wrap">
                  <text class="price-yen">¥</text>
                  <text class="price-num">{{ yuan(product.price) }}</text>
                  <text v-if="hasDiscount(product)" class="price-old">¥{{ yuan(product.list_price || '') }}</text>
                </view>
                <button
                  v-if="product.stock_quantity"
                  class="row-action-btn row-action-btn--outline"
                  :aria-label="(hasActiveSpecs(product) ? '选规格 ' : '加入菜篮 ') + product.name"
                  @tap.stop="handleCardAction(product, false)"
                >
                  {{ hasActiveSpecs(product) ? '看商品' : '加菜篮' }}
                </button>
                <text v-else class="sold-tag">已售罄</text>
              </view>
            </view>
          </view>
        </view>

        <view v-else class="home-card section-empty">
          <text class="empty-title">{{ feed === 'offers' ? '暂无特惠商品' : '暂无在售商品' }}</text>
        </view>

        <view v-if="feedProducts.length" class="feed-more">
          <text v-if="loadingMoreProducts" class="feed-more-text">正在加载更多好物…</text>
          <button v-else-if="hasMoreProducts" class="feed-more-btn" @tap="loadMoreProducts">加载更多好物</button>
          <text v-else class="feed-more-text">已经到底啦，去分类逛逛更多当季鲜货</text>
        </view>

        <button v-if="preview" class="home-card preview-coupon-bar" aria-label="领券中心" @tap="openCouponCenter">
          <text class="preview-coupon-title">领券中心</text>
          <view class="preview-coupon-right">
            <text class="preview-coupon-note">领取可用礼券</text>
            <view class="more-chevron" aria-hidden="true" />
          </view>
        </button>
      </view>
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
import { addToCart, cartCount } from '@/services/cart'
import { couponCenterUrl } from '@/services/coupons-ui'
import { fetchLiveSessions, type LiveSession } from '@/services/live'
import { isLoggedIn } from '@/services/consumer'
import { fetchMembership } from '@/services/membership'
import { fetchPresaleCalendar, togglePresaleReminder, type PresaleItem } from '@/services/gifts-presale'
import { marketHero, orderPreviewProducts, storefrontCover, storefrontPhotos } from '@/services/storefront-media'

type CategoryShortcut = { icon: string; label: string; match?: RegExp; keyword?: string; nearby?: boolean }
type PrimaryChannel = {
  key: string
  icon: string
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
  storeLine: string
  statusLine: string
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

// 面向 40–70 岁的 4 大高频直达频道（按优先级匹配真实分类 ID，无对应分类时走关键词搜索，避免误落无关分类）
const primaryChannels: PrimaryChannel[] = [
  { key: 'fruit', icon: 'fruit', label: '时令鲜果', matchOrder: [/时令水果|鲜果|水果|果品/], keyword: '水果' },
  { key: 'produce', icon: 'produce', label: '新鲜蔬菜', matchOrder: [/新鲜蔬菜|时令蔬菜|蔬菜|鲜菜|叶菜/], keyword: '菜' },
  { key: 'rice', icon: 'rice', label: '粮油土货', matchOrder: [/粮油|米面|五谷|粮食|副食|干货|杂粮/], keyword: '粮油' },
  { key: 'pickup', icon: 'store', label: '定点自提', pickup: true },
]

const helpEntries: HelpEntry[] = [
  { key: 'origin', icon: 'home-srv-leaf', label: '看产地' },
  { key: 'delivery', icon: 'home-srv-truck', label: '查配送', note: '支持送货上门与同店定点自提；具体运费、起送门槛与可用自提点以确认订单页实时核算为准。' },
  { key: 'aftersales', icon: 'home-srv-shield', label: '问售后', note: '收到商品后请尽快开箱检查，保留商品和包装并拍照，前往「我的订单」发起售后申请，由店铺核实处理。' },
  { key: 'support', icon: 'home-srv-headset', label: '找客服' },
]

const campaigns = [
  { id: 'strawberry', title: '本地时令', headline: '果园鲜选', caption: '果园直采 · 新鲜直达', photo: '/static/storefront/strawberry-gallery-banner.jpg', category: shortcuts[1] },
  { id: 'orange', title: '果香正好', headline: '鲜果上桌', caption: '甜蜜鲜果 · 好物不远', photo: homeArt + 'orange-hero.jpg', category: shortcuts[1] },
  { id: 'produce', title: '田间采鲜', headline: '时令果蔬', caption: '本地好物 · 送到餐桌', photo: marketHero, category: shortcuts[0] },
]

const feeds = [
  { key: 'local', label: '大家常买' },
  { key: 'offers', label: '特惠好货' },
  { key: 'new', label: '当季上新' },
  { key: 'origin', label: '产地直供' },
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
const feed = ref<typeof feeds[number]['key']>('local')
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
      photo: b.image_url ? (b.image_url.startsWith('/static/') ? b.image_url : imageUrl(b.image_url)) : '/static/storefront/strawberry-gallery-banner.jpg',
      linkType: b.link_type,
      linkTarget: b.link_target,
    }))
  }
  return regionalHome.value?.banner_title
    ? [{ id: 'regional', kicker: '时令鲜采', title: regionalHome.value.banner_title, headline: '', caption: regionalHome.value.banner_subtitle || '本地农产',
      photo: '/static/storefront/strawberry-gallery-banner.jpg', category: shortcuts[0] }, ...campaigns.slice(1)]
    : campaigns
})

const regionalCategories = computed(() => (regionalHome.value?.category_ids || []).flatMap(id => categories.value.filter(category => category.id === id)))

const browseRegion = computed(() => {
  const region = browsePreference.value
  if (!region) return '选择地区'
  return region.district || region.city || region.province.replace(/(省|市)$/, '')
})

const dramaStripTitle = computed(() => {
  const firstStore = stores.value[0]
  if (firstStore?.name) return `看看 ${firstStore.name} 实时鲜货`
  return '逛逛本地合作农场 · 当季现摘'
})

function hasDiscount(product: Product) {
  return !!product.list_price && Number(product.list_price) > Number(product.price)
}

function hasActiveSpecs(product: Product) {
  return (product.specs || []).some(s => s.is_active)
}

function productDisplayTitle(product: Product) {
  const storeName = storeNames.value.get(product.store_id)
  if (storeName && !product.name.includes(storeName)) return `${storeName} · ${product.name}`
  return product.name
}

function productMetaLine(product: Product) {
  const parts = [product.origin_place, product.unit].filter(Boolean)
  return parts.join(' · ') || storeNames.value.get(product.store_id) || '产地直发'
}

function cardActionLabel(multiSpec: boolean, isPrimary: boolean) {
  if (multiSpec) return isPrimary ? '选规格' : '看商品'
  return '加菜篮'
}

function formatScheduledTime(iso: string | null) {
  if (!iso) return '即将开播'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '即将开播'
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  const hour = String(date.getHours()).padStart(2, '0')
  const minute = String(date.getMinutes()).padStart(2, '0')
  return `${month}-${day} ${hour}:${minute} 开播`
}

const feedProducts = computed(() => {
  switch (feed.value) {
    case 'offers': return products.value.filter(hasDiscount)
    case 'new': return products.value
    case 'origin': return orderPreviewProducts(products.value.filter(product => product.origin_place))
    default: return orderPreviewProducts(products.value)
  }
})

// 首屏「今天吃点啥」展示 3 个单列大选购卡，信息清楚不拥挤
const quickPicks = computed(() => {
  const available = orderPreviewProducts(products.value).filter(product => product.stock_quantity > 0)
  const byId = new Map(available.map(product => [product.id, product]))
  const featured = preview
    ? ['ed678f7d-d7b8-5cbb-bf50-d49c73913134', '2a6bc4ab-22ac-5b34-a09c-2c6d49096c49', '31e95ce4-6397-5688-b2e6-e7754fc8941d', '51f28cbf-886d-53a1-ad71-f907dc8de9c7']
      .flatMap(id => byId.has(id) ? [byId.get(id)!] : [])
    : available.filter(hasDiscount)
  return [...new Set([...featured, ...available])].slice(0, 3).map(product => ({
    product,
    photo: storefrontPhotos(product)[0],
    discount: hasDiscount(product),
    multiSpec: hasActiveSpecs(product),
  }))
})

const liveCards = computed<LiveCard[]>(() => {
  const upcoming = sessions.value.filter(session => session.status !== 'ended')
  return [...upcoming.filter(session => session.status === 'live'), ...upcoming.filter(session => session.status === 'scheduled')]
    .slice(0, 2)
    .map((session, index): LiveCard => {
      const store = storeById.value.get(session.store_id)
      const cover = store ? storefrontCover(store) : ''
      const isLive = session.status === 'live'
      const locality = store?.city || store?.district || ''
      const storeLine = locality ? `${locality} · ${session.store_name}` : session.store_name
      return {
        id: session.id,
        title: session.title,
        storeLine,
        photo: preview ? homeArt + (index === 0 ? 'strawberry-live.jpg' : 'orchard-live.jpg') : cover || farmPhoto,
        statusLine: isLive ? '正在直播' : formatScheduledTime(session.scheduled_at),
        action: isLive ? '进直播间' : '看预告',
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

async function handleCardAction(product: Product, pickSpecDirectly: boolean) {
  const activeSpecs = (product.specs || []).filter(s => s.is_active)
  if (activeSpecs.length > 0) {
    openProduct(product.id, pickSpecDirectly)
    return
  }
  try {
    if (!await addToCart(product)) return uni.showToast({ title: '该商品暂时无货', icon: 'none' })
    refreshCartCount()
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

function openDramaTarget() {
  const firstStore = stores.value[0]
  if (firstStore?.id) {
    uni.navigateTo({ url: '/pages/store/detail?id=' + encodeURIComponent(firstStore.id) })
    return
  }
  goNearby()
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
