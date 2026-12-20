<template>
  <view class="market-home ui-page ui-tab-page">
    <!-- 顶部浅灰无缝导航区 -->
    <view class="home-header" :style="{ paddingTop: navTop + 'px' }">
      <view class="home-nav-row" :style="{ minHeight: navHeight + 'px', paddingRight: capsuleSpace + 'px' }">
        <view class="brand-lockup">
          <text class="brand-title">自戎贡耕</text>
          <image class="brand-leaf" src="/static/storefront/icons/home-leaf-fresh.png" mode="aspectFit" aria-hidden="true" />
        </view>
        <button class="region-pill" :aria-label="browsePreference ? '选择地区 ' + browseRegion : '选择地区'" @tap="openRegion">
          <MarketIcon name="pin" :size="24" />
          <text class="region-text">{{ browseRegion }}</text>
          <view class="region-caret" aria-hidden="true" />
        </button>
      </view>

      <!-- 搜索栏 + 热搜 -->
      <view class="search-wrap">
        <view class="search-bar">
          <button class="search-input-btn" aria-label="搜索商品、店铺或直播" @tap="search()">
            <MarketIcon name="search" :size="30" />
            <text class="search-placeholder">搜索商品、店铺或直播</text>
          </button>
          <button class="search-submit" @tap="search()">搜索</button>
        </view>

        <view v-if="shownHotSearches.length" class="hot-row" aria-label="热门搜索">
          <text class="hot-label">热搜</text>
          <view class="hot-pills">
            <button v-for="term in shownHotSearches.slice(0, 4)" :key="term" class="hot-pill" @tap="search(term)">
              {{ term }}
            </button>
          </view>
        </view>
      </view>
    </view>

    <view class="home-body">
      <!-- 主活动 Banner 轮播 -->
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
              <image class="hero-img" :src="slide.photo" mode="aspectFill" aria-hidden="true" />
              <view class="hero-wash" aria-hidden="true" />
              <view class="hero-copy">
                <text class="hero-kicker">{{ slide.kicker || '时令鲜采' }}</text>
                <text class="hero-title">{{ slide.linkType ? slide.title : (slide.headline ? slide.title + ' · ' + slide.headline : slide.title) }}</text>
                <text class="hero-sub">{{ slide.linkType ? (slide.headline || slide.caption) : slide.caption }}</text>
                <view class="hero-cta">
                  <text>立即查看</text>
                  <view class="cta-chevron" aria-hidden="true" />
                </view>
              </view>
            </view>
          </swiper-item>
        </swiper>
        <view class="hero-dots" aria-hidden="true">
          <view
            v-for="(slide, idx) in shownCampaigns"
            :key="slide.id"
            class="hero-dot"
            :class="{ 'hero-dot--active': heroIndex === idx }"
          />
        </view>
      </view>

      <!-- 私域会员邀请制入口横幅 -->
      <button class="private-club-strip" @tap="openPrivateMembership">
        <view class="private-club-left">
          <text class="private-club-tag">{{ isActiveMember ? '私域会员' : '会员邀请制' }}</text>
          <text class="private-club-copy">
            {{ isActiveMember ? '已开通私域会员 · 专属邀请函与直播下单权益已解锁' : clubBannerCopy }}
          </text>
        </view>
        <text class="private-club-cta">{{ isActiveMember ? '我的邀请函 ›' : '去开通 ›' }}</text>
      </button>

      <!-- 2x5 分类宫格白卡 -->
      <view v-if="regionalCategories.length" class="home-card cat-card" aria-label="地区推荐频道">
        <view class="cat-grid">
          <button v-for="entry in regionalCategories" :key="entry.id" class="cat-item" @tap="goCategory(entry.id)">
            <view class="cat-icon-box">
              <image class="cat-svg" src="/static/storefront/icons/home-leaf-fresh.png" mode="aspectFit" aria-hidden="true" />
            </view>
            <text class="cat-name">{{ entry.name }}</text>
          </button>
          <button class="cat-item" @tap="goCategory()">
            <view class="cat-icon-box">
              <image class="cat-svg" src="/static/storefront/icons/home-all-red.png" mode="aspectFit" aria-hidden="true" />
            </view>
            <text class="cat-name">全部分类</text>
          </button>
        </view>
      </view>
      <view v-else class="home-card cat-card" aria-label="商品分类">
        <view class="cat-grid">
          <button v-for="category in shortcuts" :key="category.icon" class="cat-item" @tap="openCategory(category)">
            <view class="cat-icon-box" :class="{ 'cat-icon-box--farm': category.icon === 'farm' }">
              <image
                v-if="category.icon === 'gift'"
                class="cat-svg"
                src="/static/storefront/icons/home-help-heart.png"
                mode="aspectFit"
                aria-hidden="true"
              />
              <image
                v-else-if="category.icon === 'all'"
                class="cat-svg"
                src="/static/storefront/icons/home-all-red.png"
                mode="aspectFit"
                aria-hidden="true"
              />
              <image
                v-else
                class="cat-photo"
                :class="{ 'cat-photo--farm': category.icon === 'farm' }"
                :src="homeArt + 'category-' + category.icon + '.png'"
                :mode="category.icon === 'farm' ? 'aspectFill' : 'aspectFit'"
                aria-hidden="true"
              />
            </view>
            <text class="cat-name">{{ category.label }}</text>
          </button>
        </view>
      </view>

      <!-- 极简四项服务保障条 -->
      <view class="service-strip" aria-label="购物服务">
        <button
          v-for="(service, idx) in services"
          :key="service.name"
          class="service-cell"
          :class="{ 'service-cell--sep': idx > 0 }"
          @tap="showService(service)"
        >
          <image class="service-icon" :src="'/static/storefront/icons/' + service.icon + '.png'" mode="aspectFit" aria-hidden="true" />
          <text class="service-label">{{ service.name }}</text>
        </button>
      </view>

      <!-- 双列权益卡片 -->
      <view class="perk-grid">
        <button class="home-card perk-card" @tap="goNearby">
          <view class="perk-copy">
            <view class="perk-title-row">
              <text class="perk-title">助农惠民</text>
              <view class="perk-chevron" aria-hidden="true" />
            </view>
            <text class="perk-sub">支持本地农场</text>
          </view>
          <image class="perk-img" :src="homeArt + 'category-produce.png'" mode="aspectFit" aria-hidden="true" />
        </button>

        <button class="home-card perk-card" @tap="goMine">
          <view class="perk-copy">
            <view class="perk-title-row">
              <text class="perk-title">会员中心</text>
              <view class="perk-chevron" aria-hidden="true" />
            </view>
            <text class="perk-sub">会员与账户服务</text>
          </view>
          <image class="perk-img perk-img--crown" src="/static/storefront/icons/home-perk-crown.png" mode="aspectFit" aria-hidden="true" />
        </button>
      </view>

      <!-- 节气尝鲜 · 限量预售日历（P0-3） -->
      <view v-if="presaleItems.length" class="home-card section-card presale-home-card">
        <view class="section-head">
          <view class="section-title-group">
            <text class="section-title">节气尝鲜 · 限量预售</text>
            <text class="section-sub">先订后采 · 限量配额</text>
          </view>
        </view>

        <view class="presale-home-list">
          <view v-for="item in presaleItems" :key="item.id" class="presale-home-row" @tap="openProduct(item.id)">
            <view class="presale-thumb">
              <ProductCover class="cover-fill" :src="item.image_url || '/static/storefront/sample-corn.jpg'" :name="item.name" :emoji-size="44" />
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
                  <button class="presale-go-btn" @tap.stop="openProduct(item.id)">立即预订</button>
                </view>
              </view>
            </view>
          </view>
        </view>
      </view>

      <!-- 今日鲜选 -->
      <view class="home-card section-card">
        <view class="section-head">
          <view class="section-title-group">
            <text class="section-title">今日鲜选</text>
            <text class="section-sub">当日优选 · 新鲜直达</text>
          </view>
          <button class="section-more" aria-label="查看更多鲜选商品" @tap="goCategory()">
            <text>查看更多</text>
            <view class="more-chevron" aria-hidden="true" />
          </button>
        </view>

        <view v-if="loading && !quickPicks.length" class="picks-grid" aria-busy="true">
          <view v-for="n in 2" :key="n" class="pick-skeleton" aria-hidden="true">
            <view class="sk-photo" />
            <view class="sk-line" />
            <view class="sk-line sk-line--short" />
          </view>
        </view>

        <view v-else-if="quickPicks.length" class="picks-grid">
          <view v-for="{ product, photo, discount } in quickPicks" :key="product.id" class="pick-card" @tap="openProduct(product.id)">
            <view class="pick-media">
              <ProductCover class="cover-fill" :src="photo" :name="product.name" :emoji-size="48" />
              <text v-if="discount" class="pick-badge">特惠</text>
            </view>
            <view class="pick-body">
              <text class="pick-title">{{ product.name }}</text>
              <text v-if="productMeta(product)" class="pick-meta">{{ productMeta(product) }}</text>
              <view class="pick-foot">
                <view class="pick-price-wrap">
                  <text class="price-yen">¥</text>
                  <text class="price-num">{{ yuan(product.price) }}</text>
                  <text v-if="discount" class="price-old">¥{{ yuan(product.list_price || '') }}</text>
                </view>
                <button class="cart-fab" :aria-label="'加入购物车 ' + product.name" @tap.stop="addPick(product)">
                  <MarketIcon name="cart-white" :size="26" />
                </button>
              </view>
            </view>
          </view>
        </view>

        <view v-else-if="productError" class="section-empty" role="alert">
          <text class="empty-title">加载失败</text>
          <text class="empty-note">暂时无法获取商品，请重试</text>
          <button class="empty-btn" @tap="loadProducts()">重新加载</button>
        </view>

        <view v-else class="section-empty">
          <text class="empty-title">暂无商品</text>
          <text class="empty-note">当前暂无推荐商品</text>
          <button class="empty-btn" @tap="goCategory()">逛逛其他分类</button>
        </view>
      </view>

      <!-- 直播带货 -->
      <view class="home-card section-card">
        <view class="section-head">
          <view class="section-title-group">
            <text class="section-title">直播带货</text>
            <text class="section-sub">走进产地 · 现场选好物</text>
          </view>
          <button class="section-more" aria-label="查看全部直播" @tap="goLive()">
            <text>查看全部</text>
            <view class="more-chevron" aria-hidden="true" />
          </button>
        </view>

        <view v-if="liveLoading && !hasLiveCards" class="live-grid" aria-busy="true">
          <view v-for="n in 2" :key="n" class="live-skeleton" aria-hidden="true" />
        </view>

        <view v-else-if="hasLiveCards" class="live-grid" :class="{ 'live-grid--single': liveCards.length === 1 }">
          <view v-for="card in liveCards" :key="card.id" class="live-card" @tap="openLiveCard(card)">
            <ProductCover class="cover-fill" :src="card.photo" :name="card.title" :emoji-size="52" />
            <view class="live-scrim" aria-hidden="true" />
            <view class="live-badge" :class="{ 'live-badge--on': card.isLive }">
              <view v-if="card.isLive" class="live-dot" aria-hidden="true" />
              <text>{{ card.badge }}</text>
            </view>
            <view class="live-play" aria-hidden="true">
              <view class="live-play-tri" />
            </view>
            <text class="live-title">{{ card.title }}</text>
          </view>
        </view>

        <view v-else-if="liveError" class="section-empty" role="alert">
          <text class="empty-title">加载失败</text>
          <text class="empty-note">暂时无法获取直播，请重试</text>
          <button class="empty-btn" @tap="loadLive()">重新加载</button>
        </view>

        <view v-else class="section-empty">
          <text class="empty-title">暂无直播</text>
          <text class="empty-note">可进入直播大厅查看预告</text>
          <button class="empty-btn" @tap="goLive()">查看直播预告</button>
        </view>

        <view v-if="!liveLoading && !hasLiveCards && farmCards.length" class="farm-links" aria-label="推荐店铺">
          <button v-for="card in farmCards" :key="card.id" class="farm-link" @tap="openLiveCard(card)">
            <text>{{ card.storeName }}</text>
            <view class="more-chevron" aria-hidden="true" />
          </button>
        </view>
      </view>

      <!-- 底部推荐分栏 + 商品流 -->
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

        <view v-if="loading && !products.length" class="feed-grid">
          <view v-for="n in 2" :key="n" class="home-card pick-skeleton" aria-hidden="true">
            <view class="sk-photo" />
            <view class="sk-line" />
            <view class="sk-line sk-line--short" />
          </view>
        </view>

        <view v-else-if="productError && !products.length" class="home-card section-empty">
          <text class="empty-title">商品加载失败</text>
          <text class="empty-note">{{ productError }}</text>
          <button class="empty-btn" @tap="loadProducts()">重新加载</button>
        </view>

        <view v-else-if="feedProducts.length" class="feed-grid">
          <view v-for="product in feedProducts" :key="product.id" class="home-card feed-card" @tap="openProduct(product.id)">
            <view class="pick-media feed-media">
              <ProductCover class="cover-fill" :src="storefrontPhotos(product)[0]" :name="product.name" :emoji-size="48" />
              <text v-if="hasDiscount(product)" class="pick-badge">特惠</text>
              <text v-if="!product.stock_quantity" class="sold-mask">暂时无货</text>
            </view>
            <view class="feed-body">
              <text class="pick-title">{{ product.name }}</text>
              <text v-if="feedMeta(product)" class="pick-meta">{{ feedMeta(product) }}</text>
              <view class="pick-foot">
                <view class="pick-price-wrap">
                  <text class="price-yen">¥</text>
                  <text class="price-num">{{ yuan(product.price) }}</text>
                  <text v-if="hasDiscount(product)" class="price-old">¥{{ yuan(product.list_price || '') }}</text>
                </view>
                <button
                  v-if="product.stock_quantity"
                  class="cart-fab"
                  :aria-label="'加入购物车 ' + product.name"
                  @tap.stop="addPick(product)"
                >
                  <MarketIcon name="cart-white" :size="26" />
                </button>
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
            <text class="preview-coupon-note">查看演示优惠</text>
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
import { searchUrl, suggestedSearches } from '@/services/storefront-search'
import { addToCart, cartCount } from '@/services/cart'
import { couponCenterUrl } from '@/services/coupons-ui'
import { fetchLiveSessions, type LiveSession } from '@/services/live'
import { isLoggedIn } from '@/services/consumer'
import { fetchMembership } from '@/services/membership'
import { fetchPresaleCalendar, togglePresaleReminder, type PresaleItem } from '@/services/gifts-presale'
import { marketHero, orderPreviewProducts, storefrontCover, storefrontPhotos } from '@/services/storefront-media'

type CategoryShortcut = { icon: string; label: string; match?: RegExp; keyword?: string; nearby?: boolean }
type LiveCard = {
  id: string; photo: string; avatar: string; title: string; storeName: string
  badge: string; action: string; isLive: boolean; storeLink?: boolean
}

const navTop = ref(0)
const navHeight = ref(44)
const capsuleSpace = ref(12)
// #ifdef MP-WEIXIN
function measureHeader() {
  const info = typeof uni.getWindowInfo === 'function' ? uni.getWindowInfo() : uni.getSystemInfoSync()
  const capsule = uni.getMenuButtonBoundingClientRect()
  navTop.value = info.statusBarHeight || 0
  const valid = capsule.width > 0 && capsule.top >= navTop.value
  navHeight.value = valid ? Math.max(44, capsule.height + 2 * (capsule.top - navTop.value)) : 44
  capsuleSpace.value = valid ? Math.max(12, info.windowWidth - capsule.left + 10) : 12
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
  { icon: 'meat', label: '禽畜肉蛋', match: /禽|畜|肉蛋|蛋品/, keyword: '肉' },
  { icon: 'fish', label: '水产海鲜', match: /水产|海鲜|鱼虾/, keyword: '鱼' },
  { icon: 'mushroom', label: '山珍干货', match: /山珍|干货|菌菇/, keyword: '菌' },
  { icon: 'preserves', label: '地方特产', match: /特产|土产/, keyword: '特产' },
  { icon: 'gift', label: '助农专区', nearby: true },
  { icon: 'farm', label: '生态农场', nearby: true },
  { icon: 'all', label: '全部分类' },
]
const campaigns = [
  { id: 'strawberry', title: '本地时令', headline: '果园鲜选', caption: '果园直采 · 新鲜直达', photo: '/static/storefront/strawberry-gallery-banner.jpg', category: shortcuts[1] },
  { id: 'orange', title: '果香正好', headline: '鲜果上桌', caption: '甜蜜鲜果 · 好物不远', photo: homeArt + 'orange-hero.jpg', category: shortcuts[1] },
  { id: 'produce', title: '田间采鲜', headline: '时令果蔬', caption: '本地好物 · 送到餐桌', photo: marketHero, category: shortcuts[0] },
]
const services = [
  { icon: 'home-srv-leaf', name: '本地优选', note: '可从商品详情查看产地与所属店铺。' },
  { icon: 'home-srv-truck', name: '产地直发', note: '可用配送方式、运费与配送范围以结算页为准。' },
  { icon: 'home-srv-shield', name: '新鲜保障', note: '收到农产品后请及时检查，并按商品说明保存。' },
  { icon: 'home-srv-headset', name: '售后服务', note: '如需售后，可从「我的」进入订单详情查看或提交申请。' },
]
const feeds = [
  { key: 'local', label: '本地推荐' },
  { key: 'offers', label: '特惠商品' },
  { key: 'new', label: '新品上架' },
  { key: 'origin', label: '产地优选' },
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

const shownHotSearches = computed(() =>
  homeConfig.value?.hot_searches?.length ? homeConfig.value.hot_searches : suggestedSearches,
)
const clubBannerCopy = computed(() =>
  homeConfig.value?.club_banner_copy || '凭邀请码立即开通 · 解锁直播与下单，赠积分与无门槛礼券',
)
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
  return [region.province.replace(/(省|市)$/, ''), region.district].join(' · ')
})

function hasDiscount(product: Product) {
  return !!product.list_price && Number(product.list_price) > Number(product.price)
}

function productMeta(product: Product) {
  return [product.unit, product.origin_place].filter(Boolean).join(' · ')
}

function feedMeta(product: Product) {
  return [product.origin_place, storeNames.value.get(product.store_id)].filter(Boolean).join(' · ') || product.unit
}

const feedProducts = computed(() => {
  switch (feed.value) {
    case 'offers': return products.value.filter(hasDiscount)
    case 'new': return products.value
    case 'origin': return orderPreviewProducts(products.value.filter(product => product.origin_place))
    default: return orderPreviewProducts(products.value)
  }
})

const quickPicks = computed(() => {
  const available = orderPreviewProducts(products.value).filter(product => product.stock_quantity > 0)
  const byId = new Map(available.map(product => [product.id, product]))
  const featured = preview
    ? ['ed678f7d-d7b8-5cbb-bf50-d49c73913134', '2a6bc4ab-22ac-5b34-a09c-2c6d49096c49', '31e95ce4-6397-5688-b2e6-e7754fc8941d', '51f28cbf-886d-53a1-ad71-f907dc8de9c7']
      .flatMap(id => byId.has(id) ? [byId.get(id)!] : [])
    : available.filter(hasDiscount)
  return [...new Set([...featured, ...available])].slice(0, 2).map(product => ({
    product, photo: storefrontPhotos(product)[0], discount: hasDiscount(product),
  }))
})

const liveCards = computed<LiveCard[]>(() => {
  const upcoming = sessions.value.filter(session => session.status !== 'ended')
  const cards = [...upcoming.filter(session => session.status === 'live'), ...upcoming.filter(session => session.status === 'scheduled')]
    .slice(0, 2)
    .map((session, index): LiveCard => {
      const store = storeById.value.get(session.store_id)
      const cover = store ? storefrontCover(store) : ''
      const isLive = session.status === 'live'
      return {
        id: session.id,
        storeName: session.store_name,
        title: session.title,
        photo: preview ? homeArt + (index === 0 ? 'strawberry-live.jpg' : 'orchard-live.jpg') : cover || farmPhoto,
        avatar: store?.logo_url || cover || farmPhoto,
        badge: isLive ? '直播中' : '直播预告',
        action: isLive ? '进入直播' : '查看预告',
        isLive,
      }
    })
  const shownStores = new Set(upcoming.map(item => item.store_id))
  for (const store of stores.value) {
    if (cards.length >= 2) break
    if (shownStores.has(store.id)) continue
    const cover = storefrontCover(store) || farmPhoto
    cards.push({
      id: store.id, storeName: store.name, title: store.city ? '本地果园 · 产地探访' : '农场好物 · 产地探访',
      photo: preview ? homeArt + 'orchard-live.jpg' : cover,
      avatar: store.logo_url || cover,
      badge: '农场探访', action: '进店看看', isLive: false, storeLink: true,
    })
  }
  return cards
})
const hasLiveCards = computed(() => liveCards.value.some(card => !card.storeLink))
const farmCards = computed(() => liveCards.value.filter(card => card.storeLink))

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

async function addPick(product: Product) {
  const activeSpecs = (product.specs || []).filter(s => s.is_active)
  if (activeSpecs.length > 0) {
    uni.showToast({ title: '请先选择具体规格', icon: 'none' })
    openProduct(product.id)
    return
  }
  try {
    if (!await addToCart(product)) return uni.showToast({ title: '该商品暂时无货', icon: 'none' })
    refreshCartCount()
    uni.showToast({ title: '已加入购物车', icon: 'success' })
  } catch { uni.showToast({ title: '购物车更新失败，请重试', icon: 'none' }) }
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

function showService(service: typeof services[number]) {
  uni.showModal({ title: service.name, content: service.note, showCancel: false })
}

function goLive() { uni.redirectTo({ url: '/pages/live/index' }) }
function goNearby() { uni.navigateTo({ url: '/pages/nearby/index' }) }
function goMine() { uni.reLaunch({ url: '/pages/mine/index' }) }
function openCouponCenter() { uni.navigateTo({ url: couponCenterUrl }) }
function openProduct(id: string) { uni.navigateTo({ url: '/pages/product/detail?id=' + encodeURIComponent(id) }) }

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
