<template>
  <view class="category-page ui-page ui-tab-page">
    <!-- 顶部无缝浅灰顶栏 + 搜索 + 四项保障 -->
    <view class="cat-top-sticky">
      <view class="cat-nav" :style="{ paddingTop: navTop + 'px' }">
        <view class="cat-nav-bar" :style="{ height: navHeight + 'px' }">
          <text class="cat-nav-title" role="heading">分类</text>
        </view>
      </view>

      <view class="cat-search-wrap">
        <view class="cat-search-bar">
          <MarketIcon name="search" :size="30" />
          <input
            v-model="keyword"
            class="cat-search-input"
            aria-label="搜索农产品"
            placeholder="搜索农产品、土特产..."
            placeholder-class="cat-search-placeholder"
            :maxlength="80"
            confirm-type="search"
            @confirm="reload"
          />
          <button class="cat-search-btn" @tap="reload">搜索</button>
        </view>
      </view>

      <view class="cat-services" aria-label="购物服务">
        <button
          v-for="(service, idx) in services"
          :key="service.label"
          class="cat-srv-cell"
          :class="{ 'cat-srv-cell--sep': idx > 0 }"
          @tap="showService(service)"
        >
          <image class="cat-srv-icon" :src="'/static/storefront/icons/' + service.icon + '.png'" mode="aspectFit" aria-hidden="true" />
          <text class="cat-srv-text">{{ service.label }}</text>
        </button>
      </view>
    </view>

    <!-- 主体左右分栏 -->
    <view class="catalog-split">
      <!-- 左侧纯文字分类导航栏 -->
      <view class="cat-rail" aria-label="商品分类">
        <button
          v-for="entry in railItems"
          :key="entry.key"
          class="rail-item"
          :class="{ 'rail-item--active': isSelected(entry) }"
          :aria-pressed="isSelected(entry)"
          @tap="choose(entry)"
        >
          <view v-if="isSelected(entry)" class="rail-indicator" aria-hidden="true" />
          <text class="rail-label">{{ entry.label }}</text>
        </button>
      </view>

      <!-- 右侧内容区 -->
      <view class="cat-main">
        <!-- 分类头图 -->
        <view v-if="categoryBanner && items.length && !loading && !error" class="hero-banner">
          <image v-if="categoryBanner.photo" class="hero-banner-img" :src="categoryBanner.photo" mode="aspectFill" aria-hidden="true" />
          <view class="hero-banner-scrim" aria-hidden="true" />
          <view class="hero-banner-bar">
            <text class="hero-banner-title">{{ categoryBanner.title }}</text>
            <text v-if="categoryBanner.caption" class="hero-banner-sub">{{ categoryBanner.caption }}</text>
          </view>
        </view>

        <!-- 产地直播头图卡 -->
        <button
          v-else-if="showBanner && !loading && !error && (items.length || !activeFilters.length)"
          class="live-banner"
          @tap="openLive"
        >
          <ProductCover class="live-banner-img" :src="livePhoto" name="农场直播" :emoji-size="68" />
          <view class="live-pill" :class="{ 'live-pill--on': featuredLive?.status === 'live' }">
            <view class="live-pill-dot" aria-hidden="true" />
            <text>{{ liveLabel }}</text>
          </view>
          <view class="live-glass-bar">
            <text class="live-glass-title">{{ liveBannerTitle }}</text>
            <view class="live-glass-cta">
              <text>{{ featuredLive?.status === 'live' ? '进入直播' : '查看场次' }}</text>
              <view class="cta-arrow-red" aria-hidden="true" />
            </view>
          </view>
        </button>

        <!-- 快捷子分类白卡 -->
        <view v-if="quickItems.length" class="cat-card quick-card" aria-label="快捷分类">
          <view class="quick-grid" :style="{ '--quick-cols': Math.min(4, quickItems.length) }">
            <button
              v-for="(item, idx) in quickItems"
              :key="item.key"
              class="quick-item"
              :class="{ 'quick-item--active': isSelected(item), 'quick-item--sep': idx > 0 && idx % 4 !== 0 }"
              @tap="choose(item)"
            >
              <view class="quick-thumb">
                <image v-if="item.art" :src="item.art" class="quick-art" mode="aspectFit" aria-hidden="true" />
                <MarketIcon v-else-if="item.icon" :name="item.icon" :size="36" />
              </view>
              <text class="quick-label">{{ item.shortLabel || item.label }}</text>
            </button>
          </view>
        </view>

        <!-- 排序筛选 + 商品列表白卡 -->
        <view class="cat-card list-card">
          <view class="sort-bar" aria-label="商品排序和筛选">
            <button
              class="sort-btn"
              :class="{ 'sort-btn--active': !sort && !filters.discounted }"
              :aria-pressed="!sort && !filters.discounted"
              @tap="chooseDefault"
            >
              <text>综合</text>
              <view v-if="!sort && !filters.discounted" class="sort-underline" aria-hidden="true" />
            </button>

            <button
              class="sort-btn"
              :class="{ 'sort-btn--active': filters.discounted }"
              :aria-pressed="filters.discounted"
              @tap="toggleDiscount"
            >
              <text>特惠</text>
              <view v-if="filters.discounted" class="sort-underline" aria-hidden="true" />
            </button>

            <button
              class="sort-btn"
              :class="{ 'sort-btn--active': !!sort }"
              :aria-label="priceLabel"
              @tap="togglePrice"
            >
              <text>价格</text>
              <view class="price-arrows" aria-hidden="true">
                <view class="arrow-up" :class="{ 'arrow-on': sort === 'price_asc' }" />
                <view class="arrow-down" :class="{ 'arrow-on': sort === 'price_desc' }" />
              </view>
              <view v-if="!!sort" class="sort-underline" aria-hidden="true" />
            </button>

            <button
              class="sort-btn"
              :class="{ 'sort-btn--active': !!filters.origin }"
              :aria-pressed="!!filters.origin"
              @tap="openFilters"
            >
              <text>产地</text>
              <view class="caret-down" :class="{ 'caret-down--on': !!filters.origin }" aria-hidden="true" />
            </button>

            <button
              class="sort-btn"
              :class="{ 'sort-btn--active': filters.inStock || activeFilters.length > 0 }"
              @tap="openFilters"
            >
              <text>筛选</text>
              <view class="funnel-mark" aria-hidden="true" />
            </button>
          </view>

          <view v-if="activeFilters.length" class="filter-chips" aria-label="已选筛选条件">
            <button
              v-for="filter in activeFilters"
              :key="filter.key"
              class="filter-chip"
              :aria-label="'移除筛选：' + filter.label"
              @tap="removeFilter(filter.key)"
            >
              <text>{{ filter.label }}</text>
              <text class="chip-x" aria-hidden="true">×</text>
            </button>
            <button class="chips-clear" @tap="clearFilters">清除</button>
          </view>

          <view v-if="showResultSummary && !error && (items.length || (loading && !loadingMore))" class="result-summary">
            <text>{{ loading && !loadingMore ? '正在加载商品' : '共 ' + total + ' 件商品' }}</text>
          </view>

          <!-- 骨架屏 -->
          <view v-if="loading && !loadingMore" class="goods-list" aria-label="正在加载商品">
            <view v-for="n in 3" :key="n" class="goods-skeleton" aria-hidden="true">
              <view class="sk-thumb" />
              <view class="sk-copy">
                <view class="sk-line" />
                <view class="sk-line sk-line--mid" />
                <view class="sk-line sk-line--short" />
              </view>
            </view>
          </view>

          <!-- 错误状态 -->
          <view v-else-if="error" class="state-box" role="alert">
            <MarketIcon name="settings-wifi" :size="72" />
            <text class="state-title">加载失败，请重试</text>
            <text class="state-note">暂时无法获取商品列表</text>
            <button class="state-btn state-btn--primary" @tap="reload">重新加载</button>
          </view>

          <!-- 商品列表 -->
          <view v-else-if="items.length" class="goods-list">
            <view
              v-for="product in items"
              :key="product.id"
              class="goods-item"
              @tap="openProduct(product.id)"
            >
              <view class="goods-thumb">
                <ProductCover
                  class="goods-cover"
                  :src="storefrontPhotos(product)[0]"
                  :name="product.name"
                  :emoji-size="56"
                />
                <text v-if="hasDiscount(product) && product.stock_quantity" class="goods-badge">特惠</text>
                <text v-if="!product.stock_quantity" class="goods-soldout">暂时无货</text>
              </view>

              <view class="goods-info">
                <view class="goods-top">
                  <text class="goods-title">{{ product.name }}</text>
                  <text class="goods-meta">{{ goodsMeta(product) }}</text>
                  <view v-if="featuredLive?.featured_product_id === product.id" class="goods-tags">
                    <text class="goods-tag-live">直播同款</text>
                  </view>
                </view>

                <view class="goods-foot">
                  <view class="goods-prices">
                    <text class="goods-yen">¥</text>
                    <text class="goods-price">{{ yuan(product.price) }}</text>
                    <text v-if="hasDiscount(product)" class="goods-old">¥{{ yuan(product.list_price || '') }}</text>
                  </view>
                  <button
                    v-if="product.stock_quantity"
                    class="goods-add-btn"
                    :aria-label="'加入购物车 ' + product.name"
                    @tap.stop="addItem(product)"
                  >
                    + 加购
                  </button>
                  <text v-else class="goods-empty-label">缺货</text>
                </view>
              </view>
            </view>
          </view>

          <!-- 空态 -->
          <view v-else class="state-box">
            <MarketIcon name="basket" :size="72" />
            <text class="state-title">{{ emptyGroup ? '该分类暂无在售商品' : '暂无符合条件的商品' }}</text>
            <text class="state-note">{{ emptyGroup ? '试试其他分类或关键词' : '当前筛选条件下暂未找到相关商品' }}</text>
            <view class="state-actions">
              <button v-if="activeFilters.length || sort" class="state-btn state-btn--outline" @tap="clearFilters">清除筛选</button>
              <button class="state-btn state-btn--primary" @tap="reload">重新加载</button>
            </view>
          </view>

          <button
            v-if="!error && (!loading || loadingMore) && items.length < total"
            class="load-more-btn"
            :disabled="loadingMore"
            @tap="nextPage"
          >
            {{ loadingMore ? '加载中…' : '加载更多' }}
          </button>
        </view>
      </view>
    </view>

    <BottomNav current="category" home-style :cart-badge="cartItems" />

    <!-- 筛选弹窗 -->
    <view v-if="showFilters" class="filter-mask" @tap="showFilters = false">
      <view class="filter-sheet" @tap.stop>
        <view class="filter-heading">
          <text class="filter-heading-title">商品筛选</text>
          <button class="filter-close" aria-label="关闭筛选" @tap="showFilters = false">×</button>
        </view>
        <text class="filter-label">产地</text>
        <input
          v-model="draftFilters.origin"
          class="origin-input"
          aria-label="输入商品产地"
          placeholder="输入商品产地，如重庆"
          :maxlength="80"
        />
        <view v-if="originChoices.length" class="filter-options">
          <button
            v-for="origin in originChoices"
            :key="origin"
            class="filter-option"
            :class="{ 'option-on': draftFilters.origin === origin }"
            @tap="draftFilters.origin = draftFilters.origin === origin ? '' : origin"
          >
            {{ origin }}
          </button>
        </view>
        <text class="filter-label">商品状态</text>
        <view class="filter-options">
          <button
            class="filter-option"
            :class="{ 'option-on': draftFilters.inStock }"
            :aria-pressed="draftFilters.inStock"
            @tap="draftFilters.inStock = !draftFilters.inStock"
          >
            仅看有货
          </button>
          <button
            class="filter-option"
            :class="{ 'option-on': draftFilters.discounted }"
            :aria-pressed="draftFilters.discounted"
            @tap="draftFilters.discounted = !draftFilters.discounted"
          >
            仅看特惠
          </button>
        </view>
        <view class="filter-actions">
          <button class="filter-reset" @tap="resetDraft">清空</button>
          <button class="filter-apply" @tap="applyFilters">确认筛选</button>
        </view>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import BottomNav from '@/components/BottomNav.vue'
import MarketIcon from '@/components/MarketIcon.vue'
import ProductCover from '@/components/ProductCover.vue'
import { fetchCategories, fetchProducts, fetchStore, yuan, type Category, type Product, type ProductFilters, type ProductSort } from '@/services/api'
import { readBrowseRegion, regionParams } from '@/services/browse-region'
import { addToCart, cartCount } from '@/services/cart'
import { fetchLiveSessions, type LiveSession } from '@/services/live'
import { orderPreviewProducts, storefrontCover, storefrontPhotos } from '@/services/storefront-media'

type RailEntry = {
  key: string
  label: string
  icon: string
  categoryId?: string
  shortLabel?: string
  art?: string
  nearby?: boolean
  exact?: boolean
}
type FilterState = { origin: string; inStock: boolean; discounted: boolean }
type FilterKey = 'keyword' | 'origin' | 'inStock' | 'discounted'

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

const assets = '/static/storefront/'
const farmPhoto = assets + 'sample-farm.jpg'
const preview = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'
const pageSize = 20
const recommendation: RailEntry = { key: 'recommended', label: '推荐分类', icon: 'catalog-flame' }
const allCategory: RailEntry = { key: 'all', label: '全部分类', icon: 'basket', art: assets + 'home/category-all.png' }
const groups = [
  { key: 'vegetable', label: '新鲜蔬菜', icon: 'basket', art: 'home/category-produce', match: /果蔬|蔬|鲜菜/ },
  { key: 'fruit', label: '时令水果', shortLabel: '当季水果', icon: 'fruit', art: 'home/category-fruit', match: /水果|鲜果|果品/ },
  { key: 'grain', label: '粮油副食', icon: 'catalog-grain', art: 'home/category-rice', match: /粮油|粮食|副食|米面|谷物/ },
  { key: 'meat', label: '禽畜肉蛋', icon: 'catalog-egg', art: 'home/category-meat', match: /禽|畜|肉|蛋/ },
  { key: 'fish', label: '水产海鲜', icon: 'catalog-fish', art: 'home/category-fish', match: /水产|海鲜|鱼虾/ },
  { key: 'mushroom', label: '山珍干货', icon: 'catalog-mushroom', art: 'home/category-mushroom', match: /山珍|菌菇|干货/ },
  { key: 'specialty', label: '地方特产', icon: 'catalog-jar', art: 'home/category-preserves', match: /特产|土产/ },
]
const quickOrder = ['fruit', 'vegetable', 'meat', 'fish']
const services = [
  { label: '本地直供', icon: 'home-srv-store', note: '请在商品详情查看产地与所属店铺。' },
  { label: '产地直发', icon: 'home-srv-truck', note: '配送方式、运费与配送范围以结算页为准。' },
  { label: '绿色新鲜', icon: 'home-srv-leaf', note: '收到农产品后请及时检查，并按商品说明保存。' },
  { label: '售后服务', icon: 'home-srv-headset', note: '如需售后，可从「我的」进入订单详情查看或提交申请。' },
]

const categories = ref<Category[]>([])
const items = ref<Product[]>([])
const categoryId = ref('')
const emptyGroup = ref('')
const showAll = ref(false)
const keyword = ref('')
const appliedKeyword = ref('')
const sort = ref<ProductSort>()
const filters = ref<FilterState>({ origin: '', inStock: false, discounted: false })
const draftFilters = ref<FilterState>({ ...filters.value })
const showFilters = ref(false)
const originChoices = ref<string[]>([])
const loading = ref(true)
const loadingMore = ref(false)
const error = ref('')
const total = ref(0)
const cartItems = ref(0)
const featuredLive = ref<LiveSession>()
const liveCover = ref('')

let requestId = 0
let appliedQuery: ProductFilters = {}

const categoryById = computed(() => new Map(categories.value.map(item => [item.id, item])))
const topCategories = computed(() => categories.value.filter(item => !item.parent_id || !categoryById.value.has(item.parent_id)))

function rootCategoryId(id: string) {
  let current = categoryById.value.get(id)
  const seen = new Set<string>()
  while (current?.parent_id && !seen.has(current.id)) {
    seen.add(current.id)
    const parent = categoryById.value.get(current.parent_id)
    if (!parent) break
    current = parent
  }
  return current?.id || id
}

const activeRootId = computed(() => (categoryId.value ? rootCategoryId(categoryId.value) : ''))

const railItems = computed<RailEntry[]>(() => {
  const assigned = new Set<string>()
  const entries: RailEntry[] = groups.map(group => {
    const category = topCategories.value.find(value => !assigned.has(value.id) && group.match.test(value.name))
    if (category) assigned.add(category.id)
    return {
      key: group.key, label: group.label, shortLabel: 'shortLabel' in group ? group.shortLabel : undefined,
      icon: group.icon, categoryId: category?.id, art: group.art ? assets + group.art + '.png' : undefined,
    }
  })
  for (const category of topCategories.value) {
    if (!assigned.has(category.id)) entries.push({ key: category.id, label: category.name, icon: 'basket', categoryId: category.id })
  }
  return [
    recommendation, ...entries,
    { key: 'support', label: '助农专区', icon: 'home-gift', art: assets + 'home/category-gift.png', nearby: true },
    { key: 'farm', label: '生态农场', icon: 'greens', art: assets + 'home/category-farm.png', nearby: true },
    allCategory,
  ]
})

const quickItems = computed<RailEntry[]>(() => {
  if (activeRootId.value) {
    const parent = categoryById.value.get(activeRootId.value)
    const children = categories.value.filter(item => item.id !== activeRootId.value && rootCategoryId(item.id) === activeRootId.value)
    if (parent && children.length > 0) {
      const parentRail = railItems.value.find(item => item.categoryId === parent.id)
      const icon = parentRail?.icon || 'basket'
      return [
        { key: 'self-' + parent.id, label: '本级', icon, art: parentRail?.art, categoryId: parent.id, exact: true },
        ...children.map(child => ({
          key: child.id, label: child.name, icon, categoryId: child.id, exact: true,
        })),
      ]
    }
  }
  return quickOrder.flatMap(key => {
    const entry = railItems.value.find(item => item.key === key)
    return entry ? [entry] : []
  })
})

const showBanner = computed(() => !categoryId.value && !emptyGroup.value && !showAll.value && !appliedKeyword.value)
const categoryBanner = computed(() => {
  if (showBanner.value || appliedKeyword.value) return undefined
  if (showAll.value && !categoryId.value && !emptyGroup.value) {
    return {
      title: allCategory.label,
      photo: assets + 'market-morning.jpg',
      caption: '浏览全部在售商品',
    }
  }
  const selected = categoryId.value ? categoryById.value.get(categoryId.value) : undefined
  const railEntry = activeRootId.value
    ? railItems.value.find(item => item.categoryId === activeRootId.value)
    : railItems.value.find(item => item.key === emptyGroup.value)
  const title = selected?.parent_id ? selected.name : railEntry?.label || selected?.name
  if (!title) return undefined
  const isFruit = railEntry?.key === 'fruit' || /水果|鲜果|果品/.test(title)
  const parent = selected?.parent_id ? categoryById.value.get(selected.parent_id) : undefined
  return {
    title,
    photo: assets + (isFruit ? 'strawberry-gallery-banner.jpg' : 'market-morning.jpg'),
    caption: parent
      ? `${parent.name} · 在售商品`
      : emptyGroup.value
        ? '当前分类暂无上架商品'
        : '产地、库存与优惠可筛选',
  }
})

const activeFilters = computed<{ key: FilterKey; label: string }[]>(() => {
  const chips: { key: FilterKey; label: string }[] = []
  if (appliedKeyword.value) chips.push({ key: 'keyword', label: '关键词：' + appliedKeyword.value })
  if (filters.value.origin) chips.push({ key: 'origin', label: '产地：' + filters.value.origin })
  if (filters.value.inStock) chips.push({ key: 'inStock', label: '仅有货' })
  if (filters.value.discounted) chips.push({ key: 'discounted', label: '仅特惠' })
  return chips
})

const showResultSummary = computed(() => !showBanner.value || !!sort.value || activeFilters.value.length > 0)
const livePhoto = computed(() => preview && featuredLive.value ? assets + 'home/strawberry-live.jpg' : liveCover.value || assets + 'strawberry-gallery-banner.jpg')
const liveLabel = computed(() => {
  if (featuredLive.value?.status === 'live') return '直播中'
  return featuredLive.value ? '直播预告' : '直播专区'
})
const liveBannerTitle = computed(() => {
  if (featuredLive.value) {
    return [featuredLive.value.store_name, featuredLive.value.title].filter(Boolean).join(' · ')
  }
  return '山谷果园 · 鲜果采摘专场'
})
const priceLabel = computed(() => sort.value === 'price_asc'
  ? '价格从低到高，点击切换降序'
  : sort.value === 'price_desc' ? '价格从高到低，点击切换升序' : '按价格从低到高排序')

function hasDiscount(product: Product) {
  return !!product.list_price && Number(product.list_price) > Number(product.price)
}

function goodsMeta(product: Product) {
  const stock = product.stock_quantity > 10 ? '库存充足' : product.stock_quantity > 0 ? '库存 ' + product.stock_quantity : '暂时无货'
  return [product.unit, product.origin_place, stock].filter(Boolean).join(' · ')
}

function isSelected(entry: RailEntry) {
  if (entry.key === recommendation.key) return !categoryId.value && !emptyGroup.value && !showAll.value
  if (entry.key === allCategory.key) return !categoryId.value && !emptyGroup.value && showAll.value
  if (!entry.categoryId) return entry.key === emptyGroup.value
  if (entry.exact) return entry.categoryId === categoryId.value
  return entry.categoryId === categoryId.value || entry.categoryId === activeRootId.value
}

function choose(entry: RailEntry) {
  if (entry.nearby) {
    uni.reLaunch({ url: '/pages/nearby/index' })
    return
  }
  showAll.value = entry.key === allCategory.key
  categoryId.value = entry.categoryId || ''
  emptyGroup.value = entry.categoryId || entry.key === recommendation.key || entry.key === allCategory.key ? '' : entry.key
  void reload()
}

function recordOrigins(products: Product[]) {
  const places = products.flatMap(product => product.origin_place ? [product.origin_place] : [])
  originChoices.value = [...new Set([...originChoices.value, ...places])].slice(0, 6)
}

async function reload() {
  const id = ++requestId
  loadingMore.value = false
  error.value = ''
  appliedKeyword.value = keyword.value.trim()
  appliedQuery = {
    ...regionParams(readBrowseRegion()),
    category_id: categoryId.value || undefined, q: appliedKeyword.value || undefined,
    sort: sort.value, origin: filters.value.origin || undefined, in_stock: filters.value.inStock,
    discounted: filters.value.discounted, limit: pageSize,
  }
  if (emptyGroup.value) {
    items.value = []
    total.value = 0
    loading.value = false
    return
  }

  loading.value = true
  try {
    const result = await fetchProducts(appliedQuery)
    if (id !== requestId) return
    items.value = appliedQuery.sort ? result.items : orderPreviewProducts(result.items)
    total.value = result.total
    recordOrigins(result.items)
  } catch (reason) {
    if (id === requestId) error.value = reason instanceof Error ? reason.message : '网络异常'
  } finally {
    if (id === requestId) loading.value = false
  }
}

async function nextPage() {
  if (loading.value || items.value.length >= total.value) return
  const id = ++requestId
  loading.value = true
  loadingMore.value = true
  try {
    const result = await fetchProducts({ ...appliedQuery, offset: items.value.length })
    if (id !== requestId) return
    items.value.push(...result.items)
    total.value = result.total
    recordOrigins(result.items)
  } catch {
    if (id === requestId) uni.showToast({ title: '加载失败，请重试', icon: 'none' })
  } finally {
    if (id === requestId) {
      loading.value = false
      loadingMore.value = false
    }
  }
}

function chooseDefault() {
  if (!sort.value && !filters.value.discounted) return
  sort.value = undefined
  filters.value.discounted = false
  draftFilters.value = { ...filters.value }
  void reload()
}

function toggleDiscount() {
  filters.value.discounted = !filters.value.discounted
  draftFilters.value = { ...filters.value }
  void reload()
}

function togglePrice() {
  sort.value = sort.value === 'price_asc' ? 'price_desc' : 'price_asc'
  void reload()
}

function openFilters() {
  draftFilters.value = { ...filters.value }
  showFilters.value = true
}

function resetDraft() { draftFilters.value = { origin: '', inStock: false, discounted: false } }

function applyFilters() {
  filters.value = { ...draftFilters.value, origin: draftFilters.value.origin.trim() }
  draftFilters.value = { ...filters.value }
  showFilters.value = false
  void reload()
}

function removeFilter(key: string) {
  if (key === 'keyword') {
    keyword.value = ''
    appliedKeyword.value = ''
  } else if (key === 'origin') {
    filters.value.origin = ''
  } else if (key === 'inStock') {
    filters.value.inStock = false
  } else if (key === 'discounted') {
    filters.value.discounted = false
  } else {
    return
  }
  draftFilters.value = { ...filters.value }
  void reload()
}

function clearFilters() {
  keyword.value = ''
  appliedKeyword.value = ''
  sort.value = undefined
  filters.value = { origin: '', inStock: false, discounted: false }
  draftFilters.value = { ...filters.value }
  showFilters.value = false
  void reload()
}

async function loadLive() {
  try {
    const { items: sessions } = await fetchLiveSessions()
    featuredLive.value = sessions.find(session => session.status === 'live') || sessions.find(session => session.status === 'scheduled')
    if (!featuredLive.value) return
    const store = await fetchStore(featuredLive.value.store_id)
    liveCover.value = storefrontCover(store)
  } catch {
    // Banner falls back cleanly to local live list.
  }
}

function openLive() {
  const id = featuredLive.value?.id
  uni.navigateTo({ url: id ? '/pages/live/detail?id=' + encodeURIComponent(id) : '/pages/live/index' })
}

function openProduct(id: string) {
  uni.navigateTo({ url: '/pages/product/detail?id=' + encodeURIComponent(id) })
}

async function addItem(product: Product) {
  const activeSpecs = (product.specs || []).filter(s => s.is_active)
  if (activeSpecs.length > 1) {
    uni.showToast({ title: '多规格商品请先选择规格', icon: 'none' })
    openProduct(product.id)
    return
  }
  const chosenSpecId = activeSpecs.length === 1 ? activeSpecs[0].id : undefined
  try {
    if (!await addToCart(product, 1, chosenSpecId)) return uni.showToast({ title: '该商品暂时无货', icon: 'none' })
    refreshCart()
    uni.showToast({ title: '已加入购物车', icon: 'success' })
  } catch {
    uni.showToast({ title: '购物车更新失败，请重试', icon: 'none' })
  }
}

function showService(service: typeof services[number]) {
  uni.showModal({ title: service.label, content: service.note, showCancel: false })
}

function refreshCart() { cartItems.value = cartCount() }
let lastRegion = JSON.stringify(readBrowseRegion())
onShow(() => {
  refreshCart()
  const current = JSON.stringify(readBrowseRegion())
  if (current !== lastRegion) {
    lastRegion = current
    items.value = []
    void reload()
    void loadLive()
  }
})

onLoad(params => {
  categoryId.value = typeof params?.categoryId === 'string' ? params.categoryId : ''
  if (typeof params?.keyword === 'string') {
    try { keyword.value = decodeURIComponent(params.keyword) }
    catch { keyword.value = params.keyword }
  }
  void fetchCategories().then(result => {
    categories.value = result
    const pending = emptyGroup.value
      ? railItems.value.find(entry => entry.key === emptyGroup.value && entry.categoryId)
      : undefined
    if (pending) choose(pending)
  }).catch(() => { /* Keyword search remains available. */ })
  void loadLive()
  void reload()
})
</script>

<style scoped src="./category.css"></style>
