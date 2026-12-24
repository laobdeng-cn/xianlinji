<template>
  <view class="discovery-page">
    <!-- 顶部胶囊感知导航 + 胶囊搜索框 -->
    <view class="search-header">
      <view class="srch-nav" :style="{ paddingTop: navTop + 'px' }">
        <view class="srch-nav-bar" :style="{ height: navHeight + 'px' }">
          <button class="srch-nav-back" aria-label="返回" @tap="back">
            <view class="srch-back-chevron" aria-hidden="true" />
          </button>
          <text class="srch-nav-title" role="heading">搜索</text>
          <view class="srch-nav-spacer" aria-hidden="true" />
        </view>
      </view>

      <view class="search-bar-wrap">
        <view class="search-bar">
          <image class="search-bar-icon" src="/static/storefront/icons/search-magnifier-gray.png" mode="aspectFit" aria-hidden="true" />
          <input
            v-model="draft"
            class="search-input"
            placeholder="搜索商品、店铺或直播"
            placeholder-style="color:#999999"
            maxlength="80"
            aria-label="搜索商品、店铺或直播"
            confirm-type="search"
            :focus="searchFocused"
            @focus="searchFocused = true"
            @blur="searchFocused = false"
            @confirm="submit()"
          />
          <button v-if="draft" class="search-clear" aria-label="清空关键词" @tap="clearQuery">×</button>
          <button class="search-submit" @tap="submit()">搜索</button>
        </view>
      </view>

      <view v-if="query" class="result-tabs" role="tablist" aria-label="搜索范围">
        <button
          v-for="entry in tabs"
          :key="entry.id"
          class="result-tab"
          :class="{ active: tab === entry.id }"
          role="tab"
          :aria-selected="tab === entry.id"
          @tap="chooseTab(entry.id)"
        >
          <text>{{ entry.label }}</text>
          <view v-if="tab === entry.id" class="result-tab-bar" aria-hidden="true" />
        </button>
      </view>
    </view>

    <!-- 搜索起始页 -->
    <view v-if="!query" class="discovery-body search-start">
      <view v-if="history.length" class="search-card">
        <view class="block-heading">
          <text class="block-title">搜索历史</text>
          <button class="clear-history-btn" @tap="askClear">
            <image class="trash-icon" src="/static/storefront/icons/search-trash-gray.png" mode="aspectFit" aria-hidden="true" />
            <text>清空</text>
          </button>
        </view>
        <view class="chip-list">
          <button v-for="entry in history" :key="entry" class="search-chip" @tap="submit(entry)">
            {{ entry }}
          </button>
        </view>
      </view>

      <view class="search-card recommend-card">
        <view class="block-heading">
          <view class="heading-icon">
            <image class="flame-icon" src="/static/storefront/icons/search-flame-red.png" mode="aspectFit" aria-hidden="true" />
            <text class="block-title">新鲜好物推荐</text>
          </view>
        </view>

        <view class="recommend-grid">
          <button
            v-for="(entry, idx) in suggestedTerms"
            :key="entry"
            class="hot-tile"
            :class="{ 'hot-tile--accent': idx === 0 }"
            @tap="submit(entry)"
          >
            {{ entry }}
          </button>
        </view>

        <button class="recommend-banner" @tap="submit('草莓')">
          <image class="recommend-cover" src="/static/storefront/strawberry-gallery-banner.jpg" mode="aspectFill" aria-hidden="true" />
          <view class="recommend-wash" aria-hidden="true" />
          <view class="recommend-copy">
            <text class="recommend-banner-title">当季草莓 · 产地直供</text>
            <view class="recommend-cta">
              <text>查看草莓</text>
              <text class="recommend-cta-arrow" aria-hidden="true">›</text>
            </view>
          </view>
        </button>
      </view>

      <view v-if="recommendations.length" class="search-card">
        <view class="block-heading">
          <text class="block-title">你可能喜欢</text>
        </view>
        <view class="rec-grid">
          <view v-for="product in recommendations" :key="product.id" class="rec-card" @tap="openProduct(product.id)">
            <view class="rec-photo">
              <ProductCover class="rec-cover" :src="storefrontPhotos(product)[0]" :name="product.name" :emoji-size="60" />
            </view>
            <view class="rec-info">
              <text class="rec-name">{{ product.name }}</text>
              <view class="rec-bottom">
                <view class="rec-price">
                  <text class="rec-yen">¥</text>
                  <text class="rec-num">{{ displayPrice(product.price) }}</text>
                </view>
                <button
                  v-if="product.stock_quantity"
                  class="rec-add"
                  :aria-label="'加入菜篮子 ' + product.name"
                  :disabled="addingIds.includes(product.id)"
                  @tap.stop="quickAdd(product)"
                >
                  +
                </button>
              </view>
            </view>
          </view>
        </view>
      </view>
    </view>

    <!-- 搜索结果页 -->
    <view v-else class="discovery-body result-body">
      <view v-if="tab === 'all' || tab === 'products'" class="result-toolbar">
        <button class="sort-button" :class="{ selected: !productFilters.sort }" @tap="setSort('')">综合</button>
        <button class="sort-button" :class="{ selected: !!productFilters.sort }" @tap="togglePrice">
          <text>{{ productFilters.sort === 'price_asc' ? '价格升序' : productFilters.sort === 'price_desc' ? '价格降序' : '价格' }}</text>
          <text class="sort-caret" aria-hidden="true">{{ productFilters.sort === 'price_asc' ? '▲' : '▼' }}</text>
        </button>
        <button class="sort-button" :class="{ selected: !!numberOfFilters }" @tap="openFilters">
          <image
            class="filter-btn-icon"
            :src="numberOfFilters ? '/static/storefront/icons/search-filter-red.png' : '/static/storefront/icons/search-filter-dark.png'"
            mode="aspectFit"
            aria-hidden="true"
          />
          <text>筛选{{ numberOfFilters ? ' (' + numberOfFilters + ')' : '' }}</text>
        </button>
      </view>

      <view v-if="tab === 'products' && categories.length" class="quick-filters">
        <button class="search-chip" :class="{ picked: !productFilters.category }" @tap="setCategory('')">全部</button>
        <button
          v-for="category in categories.slice(0, 6)"
          :key="category.id"
          class="search-chip"
          :class="{ picked: productFilters.category === category.id }"
          @tap="setCategory(category.id)"
        >
          {{ category.name }}
        </button>
      </view>

      <view v-if="(tab === 'all' || tab === 'products') && appliedFilters.length" class="active-filters">
        <button
          v-for="item in appliedFilters"
          :key="item.id"
          class="filter-chip"
          :aria-label="'移除筛选 ' + item.label"
          @tap="removeFilter(item.id)"
        >
          <text>{{ item.label }}</text>
          <text class="filter-chip-close">×</text>
        </button>
        <button class="quiet-button" @tap="clearProductFilters">清空筛选</button>
      </view>

      <view v-if="tab === 'stores' && chosenRegion" class="result-toolbar two-columns">
        <button class="sort-button" :class="{ selected: !localStores }" @tap="setStoreScope(false)">全部地区</button>
        <button class="sort-button" :class="{ selected: localStores }" @tap="setStoreScope(true)">
          <text>{{ chosenRegion.district }}</text>
        </button>
      </view>

      <view v-if="tab === 'live'" class="result-toolbar">
        <button
          v-for="filter in liveFilters"
          :key="filter.id"
          class="sort-button"
          :class="{ selected: liveFilter === filter.id }"
          @tap="setLiveFilter(filter.id)"
        >
          {{ filter.label }}
        </button>
      </view>

      <!-- 初次加载中 -->
      <view v-if="initialLoading" aria-label="正在查找相关内容" role="status">
        <view class="skeleton" style="height: 180rpx; border-radius: 14px;" />
        <view class="skeleton" style="height: 180rpx; border-radius: 14px;" />
        <view class="skeleton" style="height: 180rpx; border-radius: 14px;" />
      </view>

      <!-- 全部加载失败 -->
      <view v-else-if="allFailed" class="result-state error-state" role="alert">
        <view class="state-circle state-circle--blush">
          <image class="state-svg" src="/static/storefront/icons/search-wifi-gray.png" mode="aspectFit" aria-hidden="true" />
        </view>
        <text class="empty-title">{{ tab === 'all' ? '搜索结果加载失败' : tabName + '加载失败' }}</text>
        <text class="aside-note">请检查网络后重试。</text>
        <view class="state-actions">
          <button class="state-primary" @tap="tab === 'all' ? retryAll() : retryVisible()">重新加载</button>
          <button class="state-secondary" @tap="focusSearch">换个关键词</button>
        </view>
        <view v-if="tab === 'all'" class="module-retries">
          <button v-for="mod in moduleStates" :key="mod.id" class="module-retry" @tap="retryModule(mod.id)">
            重试{{ mod.label }}
          </button>
        </view>
      </view>

      <!-- 结果模块 -->
      <template v-else>
        <view v-if="showProducts" class="result-section">
          <view v-if="tab === 'all'" class="section-heading">
            <text class="block-title">商品</text>
            <button class="quiet-button section-more" @tap="chooseTab('products')">查看全部 ›</button>
          </view>

          <view v-if="tab === 'all' && displayedProducts.length > 1" class="rec-grid">
            <view v-for="product in displayedProducts" :key="product.id" class="rec-card" @tap="openProduct(product.id)">
              <view class="rec-photo">
                <ProductCover class="rec-cover" :src="storefrontPhotos(product)[0]" :name="product.name" :emoji-size="60" />
              </view>
              <view class="rec-info">
                <text class="rec-name">{{ product.name }}</text>
                <view class="rec-bottom">
                  <view class="rec-price">
                    <text class="rec-yen">¥</text>
                    <text class="rec-num">{{ displayPrice(product.price) }}</text>
                  </view>
                  <button
                    v-if="product.stock_quantity"
                    class="rec-add"
                    :aria-label="'加入菜篮子 ' + product.name"
                    :disabled="addingIds.includes(product.id)"
                    @tap.stop="quickAdd(product)"
                  >
                    +
                  </button>
                </view>
              </view>
            </view>
          </view>

          <view v-else-if="products.items.length" class="products-list">
            <MarketProduct
              v-for="product in displayedProducts"
              :key="product.id"
              :product="product"
              row
              detailed
              catalog
              @added="refreshCart"
            />
          </view>

          <view v-if="products.error" class="block-error" role="alert">
            <text class="block-error-text">商品加载失败</text>
            <button class="module-retry" :disabled="products.loading" @tap="retryModule('products')">重试</button>
          </view>
          <text v-else-if="tab === 'all' && products.loading" class="status-line" role="status">正在加载商品…</text>
          <button
            v-else-if="tab === 'products' && products.next !== null"
            class="result-message"
            :disabled="products.loading"
            @tap="loadProducts"
          >
            {{ products.loading ? '正在加载…' : products.items.length ? '加载更多商品' : '继续查找符合条件的商品' }}
          </button>
        </view>

        <view v-if="showStores" class="result-section">
          <view v-if="tab === 'all'" class="section-heading">
            <text class="block-title">店铺</text>
            <button class="quiet-button section-more" @tap="chooseTab('stores')">查看全部 ›</button>
          </view>
          <view v-if="stores.items.length" class="results-list">
            <view v-for="store in displayedStores" :key="store.id" class="store-result" @tap="openStore(store.id)">
              <view class="store-photo">
                <StoreMedia class="result-media" fill :src="storefrontCover(store) || store.logo_url" :label="store.name + '封面'">
                  <MarketIcon name="store" :size="50" />
                </StoreMedia>
              </view>
              <view class="store-copy">
                <text class="result-name">{{ store.name }}</text>
                <text v-if="store.description" class="result-copy">{{ store.description }}</text>
                <text v-if="store.city || store.district" class="location-note">{{ [store.city, store.district].filter(Boolean).join(' · ') }}</text>
              </view>
              <button class="result-action" :aria-label="'进入店铺 ' + store.name" @tap.stop="openStore(store.id)">进店</button>
            </view>
          </view>
          <view v-if="stores.error" class="block-error" role="alert">
            <text class="block-error-text">店铺加载失败</text>
            <button class="module-retry" :disabled="stores.loading" @tap="retryModule('stores')">重试</button>
          </view>
          <text v-else-if="tab === 'all' && stores.loading" class="status-line" role="status">正在加载店铺…</text>
          <button
            v-else-if="tab === 'stores' && stores.next !== null"
            class="result-message"
            :disabled="stores.loading"
            @tap="loadStores"
          >
            {{ stores.loading ? '正在加载…' : stores.items.length ? '加载更多店铺' : '继续查找符合条件的店铺' }}
          </button>
        </view>

        <view v-if="showLive" class="result-section">
          <view v-if="tab === 'all'" class="section-heading">
            <text class="block-title">直播</text>
            <button class="quiet-button section-more" @tap="chooseTab('live')">查看全部 ›</button>
          </view>
          <view v-if="live.items.length" class="results-list">
            <view v-for="room in displayedLive" :key="room.id" class="live-result" @tap="openLive(room.id)">
              <view class="live-picture">
                <StoreMedia class="result-media" fill :src="liveCover(room)" :label="room.store_name + '场次封面'">
                  <MarketIcon name="mine-video" :size="52" />
                </StoreMedia>
                <text class="live-tag" :class="{ 'on-air': room.status === 'live' }">
                  {{ room.status === 'live' ? (preview ? '直播演练' : '直播中') : '直播预告' }}
                </text>
              </view>
              <view class="live-copy">
                <text class="result-name">{{ room.title }}</text>
                <text v-if="room.description" class="result-copy">{{ room.description }}</text>
                <text class="location-note">{{ room.store_name }}</text>
                <text v-if="room.status === 'scheduled' && room.scheduled_at" class="location-note">{{ liveTime(room.scheduled_at) }}</text>
              </view>
              <button
                class="result-action"
                :class="{ outline: room.status === 'scheduled' }"
                :aria-label="(room.status === 'live' ? '进入直播 ' : '查看预告 ') + room.title"
                @tap.stop="openLive(room.id)"
              >
                {{ room.status === 'live' ? '进入直播' : '查看预告' }}
              </button>
            </view>
          </view>
          <view v-if="live.error" class="block-error" role="alert">
            <text class="block-error-text">直播加载失败</text>
            <button class="module-retry" :disabled="live.loading" @tap="retryModule('live')">重试</button>
          </view>
          <text v-else-if="tab === 'all' && live.loading" class="status-line" role="status">正在加载直播…</text>
          <button
            v-else-if="tab === 'live' && live.next !== null"
            class="result-message"
            :disabled="live.loading"
            @tap="loadLive"
          >
            {{ live.loading ? '正在加载…' : live.items.length ? '加载更多直播' : '继续查找符合条件的直播' }}
          </button>
        </view>

        <!-- 无结果空态 -->
        <view v-if="showEmpty" class="result-state empty-state">
          <view class="state-circle">
            <image class="state-svg" src="/static/storefront/icons/search-empty-gray.png" mode="aspectFit" aria-hidden="true" />
          </view>
          <text class="empty-title">
            {{ (tab === 'all' || tab === 'products') && appliedFilters.length ? '当前筛选下暂无相关商品' : '未找到相关' + (tab === 'all' ? '内容' : tabName) }}
          </text>
          <text class="aside-note">
            {{
              (tab === 'all' || tab === 'products') && appliedFilters.length
                ? '未找到符合当前筛选条件的「' + query + '」相关商品，试试清空筛选或更换关键词。'
                : '未找到与「' + query + '」相关的' + (tab === 'all' ? '内容' : tabName) + '，试试其他关键词或浏览推荐热词。'
            }}
          </text>
          <view class="state-actions">
            <button v-if="(tab === 'all' || tab === 'products') && appliedFilters.length" class="state-primary" @tap="clearProductFilters">清空筛选</button>
            <button v-else class="state-primary" @tap="focusSearch">换个关键词</button>
            <button v-if="(tab === 'all' || tab === 'products') && appliedFilters.length" class="state-secondary" @tap="focusSearch">换个关键词</button>
            <button v-else class="state-secondary" @tap="retryVisible">重新加载</button>
          </view>
          <view v-if="tab === 'all'" class="module-retries">
            <button v-for="mod in moduleStates" :key="mod.id" class="module-retry" @tap="retryModule(mod.id)">
              重查{{ mod.label }}
            </button>
          </view>
        </view>

        <template v-if="showEmpty || (tab === 'stores' && stores.items.length) || (tab === 'live' && live.items.length)">
          <view v-if="history.length" class="search-card">
            <view class="block-heading">
              <text class="block-title">搜索历史</text>
              <button class="clear-history-btn" @tap="askClear">
                <image class="trash-icon" src="/static/storefront/icons/search-trash-gray.png" mode="aspectFit" aria-hidden="true" />
                <text>清空</text>
              </button>
            </view>
            <view class="chip-list">
              <button v-for="entry in history" :key="entry" class="search-chip" @tap="submit(entry)">{{ entry }}</button>
            </view>
          </view>
          <view v-if="suggestedTerms.length" class="search-card">
            <view class="block-heading"><text class="block-title">推荐关键词</text></view>
            <view class="chip-list">
              <button v-for="entry in suggestedTerms" :key="entry" class="search-chip" @tap="submit(entry)">{{ entry }}</button>
            </view>
          </view>
        </template>

        <view v-if="showEmpty && recommendations.length" class="search-card">
          <view class="block-heading"><text class="block-title">你可能喜欢</text></view>
          <view class="rec-grid">
            <view v-for="product in recommendations" :key="product.id" class="rec-card" @tap="openProduct(product.id)">
              <view class="rec-photo">
                <ProductCover class="rec-cover" :src="storefrontPhotos(product)[0]" :name="product.name" :emoji-size="60" />
              </view>
              <view class="rec-info">
                <text class="rec-name">{{ product.name }}</text>
                <view class="rec-bottom">
                  <view class="rec-price">
                    <text class="rec-yen">¥</text>
                    <text class="rec-num">{{ displayPrice(product.price) }}</text>
                  </view>
                  <button
                    v-if="product.stock_quantity"
                    class="rec-add"
                    :aria-label="'加入菜篮子 ' + product.name"
                    :disabled="addingIds.includes(product.id)"
                    @tap.stop="quickAdd(product)"
                  >
                    +
                  </button>
                </view>
              </view>
            </view>
          </view>
        </view>
      </template>
    </view>

    <!-- 商品筛选底部抽屉 -->
    <view v-if="filterOpen" class="filter-overlay">
      <view class="filter-shade" @tap="closeFilters" />
      <view class="filter-sheet" role="dialog" aria-label="筛选商品">
        <view class="filter-header">
          <text class="block-title">商品筛选</text>
          <button class="sheet-close" aria-label="关闭筛选" @tap="closeFilters">×</button>
        </view>
        <scroll-view class="filter-body" scroll-y>
          <view class="filter-group">
            <text class="filter-label">商品类别</text>
            <view class="chip-list">
              <button class="search-chip" :class="{ picked: !filterDraft.category }" @tap="filterDraft.category = ''">全部</button>
              <button
                v-for="category in categories"
                :key="category.id"
                class="search-chip"
                :class="{ picked: filterDraft.category === category.id }"
                @tap="filterDraft.category = category.id"
              >
                {{ category.name }}
              </button>
            </view>
            <text v-if="categoryError" class="aside-note">{{ categoryError }}</text>
          </view>

          <view class="filter-group">
            <text class="filter-label">价格区间</text>
            <view class="price-range">
              <input v-model="filterDraft.min" class="range-input" type="digit" maxlength="11" placeholder="¥ 最低价" aria-label="最低价" />
              <text class="range-dash">—</text>
              <input v-model="filterDraft.max" class="range-input" type="digit" maxlength="11" placeholder="¥ 最高价" aria-label="最高价" />
            </view>
          </view>

          <view class="filter-group">
            <text class="filter-label">商品状态</text>
            <view class="chip-list">
              <button class="search-chip" :class="{ picked: filterDraft.stock }" :aria-pressed="filterDraft.stock" @tap="filterDraft.stock = !filterDraft.stock">
                仅看有货
              </button>
              <button
                class="search-chip"
                :class="{ picked: filterDraft.discounted }"
                :aria-pressed="filterDraft.discounted"
                @tap="filterDraft.discounted = !filterDraft.discounted"
              >
                仅看特惠
              </button>
            </view>
          </view>

          <text v-if="filterError" class="filter-error" role="alert">{{ filterError }}</text>
        </scroll-view>
        <view class="filter-footer">
          <button class="filter-reset" @tap="resetDraft">重置</button>
          <button class="apply-filters" @tap="applyFilters">确定{{ draftCount ? '（' + draftCount + '项）' : '' }}</button>
        </view>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, shallowRef } from 'vue'
import { onLoad, onShow, onUnload } from '@dcloudio/uni-app'
import MarketIcon from '@/components/MarketIcon.vue'
import MarketProduct from '@/components/MarketProduct.vue'
import ProductCover from '@/components/ProductCover.vue'
import StoreMedia from '@/components/StoreMedia.vue'
import { fetchCategories, fetchProducts, fetchStore, type Category, type Product, type Store } from '@/services/api'
import { readBrowseRegion, regionParams } from '@/services/browse-region'
import { addToCart, cartCount } from '@/services/cart'
import { liveTime, type LiveSession } from '@/services/live'
import { displayPrice, storefrontCover, storefrontPhotos } from '@/services/storefront-media'
import {
  clearSearchHistory,
  initialProductFilter,
  normalizeQuery,
  parseSearchPrices,
  readSearchHistory,
  rememberSearch,
  searchLive,
  searchProducts,
  searchStores,
  suggestedSearches,
  type LiveSearchFilter,
  type ProductSearchFilter,
  type SearchBatch,
} from '@/services/storefront-search'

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

type ModuleId = 'products' | 'stores' | 'live'
type Tab = 'all' | ModuleId
type AppliedFilterId = 'category' | 'price' | 'stock' | 'discounted'

const tabs: { id: Tab; label: string }[] = [
  { id: 'all', label: '综合' },
  { id: 'products', label: '商品' },
  { id: 'stores', label: '店铺' },
  { id: 'live', label: '直播' },
]
const moduleOrder: ModuleId[] = ['products', 'stores', 'live']
const liveFilters: { id: LiveSearchFilter; label: string }[] = [
  { id: 'all', label: '全部场次' },
  { id: 'live', label: '正在直播' },
  { id: 'scheduled', label: '开播预告' },
]

type Result<T> = { items: T[]; next: number | null; loading: boolean; error: boolean }
const newResult = <T,>(): Result<T> => ({ items: [], next: 0, loading: false, error: false })
const products = shallowRef(newResult<Product>())
const stores = shallowRef(newResult<Store>())
const live = shallowRef(newResult<LiveSession>())
const recommendations = ref<Product[]>([])
const covers = ref<Record<string, string>>({})
const pendingCovers = new Set<string>()
const categories = ref<Category[]>([])
const categoryError = ref('')
const draft = ref('')
const query = ref('')
const searchFocused = ref(false)
const history = ref<string[]>([])
const defaultSuggestedTerms = ['草莓', '时令蔬菜', '玉米', '农场', '脆梨', '土鸡蛋', '柑橘', '大米', '助农']
const suggestedTerms: string[] = Array.from(new Set([...suggestedSearches, ...defaultSuggestedTerms])).slice(0, 9)
const chosenRegion = ref(readBrowseRegion())
const cartItems = ref(cartCount())
const addingIds = ref<string[]>([])
const tab = ref<Tab>('all')
const productFilters = ref(initialProductFilter())
const filterOpen = ref(false)
const filterDraft = ref(initialProductFilter())
const filterError = ref('')
const localStores = ref(false)
const liveFilter = ref<LiveSearchFilter>('all')
const preview = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'

function filterCount(filter: ProductSearchFilter) {
  return [filter.category, filter.min || filter.max, filter.stock, filter.discounted].filter(Boolean).length
}
const draftCount = computed(() => filterCount(filterDraft.value))
const numberOfFilters = computed(() => filterCount(productFilters.value))
const categoryName = (id: string) => categories.value.find(item => item.id === id)?.name || id
const appliedFilters = computed<{ id: AppliedFilterId; label: string }[]>(() => {
  const filter = productFilters.value
  const items: { id: AppliedFilterId; label: string }[] = []
  if (filter.category) items.push({ id: 'category', label: categoryName(filter.category) })
  const min = filter.min.trim()
  const max = filter.max.trim()
  if (min || max) {
    items.push({ id: 'price', label: min && max ? `¥${min}-¥${max}` : min ? `¥${min}以上` : `¥${max}以下` })
  }
  if (filter.stock) items.push({ id: 'stock', label: '仅看有货' })
  if (filter.discounted) items.push({ id: 'discounted', label: '仅看特惠' })
  return items
})
const tabName = computed(() => tabs.find(entry => entry.id === tab.value)?.label)
const displayedProducts = computed(() => (tab.value === 'all' ? products.value.items.slice(0, 4) : products.value.items))
const displayedStores = computed(() => (tab.value === 'all' ? stores.value.items.slice(0, 3) : stores.value.items))
const displayedLive = computed(() => (tab.value === 'all' ? live.value.items.slice(0, 2) : live.value.items))
const moduleStates = [
  { id: 'products', label: '商品' },
  { id: 'stores', label: '店铺' },
  { id: 'live', label: '直播' },
] as const
const sections = computed(() =>
  tab.value === 'all'
    ? [products.value, stores.value, live.value]
    : [tab.value === 'products' ? products.value : tab.value === 'stores' ? stores.value : live.value],
)
const initialLoading = computed(
  () => sections.value.every(section => !section.items.length && !section.error) && sections.value.some(section => section.loading),
)
const isPresent = (section: Result<unknown>) => section.items.length > 0 || section.error || section.next !== null
const showProducts = computed(() => (tab.value === 'products' || tab.value === 'all') && isPresent(products.value))
const showStores = computed(() => (tab.value === 'stores' || tab.value === 'all') && isPresent(stores.value))
const showLive = computed(() => (tab.value === 'live' || tab.value === 'all') && isPresent(live.value))
const allFailed = computed(() => sections.value.every(section => !section.loading && section.error && !section.items.length))
const showEmpty = computed(() => sections.value.every(section => !section.loading && !isPresent(section)))

async function append<T>(bucket: { value: Result<T> }, load: (offset: number) => Promise<SearchBatch<T>>) {
  const current = bucket.value
  if (current.loading || current.next === null) return []
  const inFlight = { ...current, loading: true, error: false }
  bucket.value = inFlight
  try {
    const batch = await load(current.next)
    if (bucket.value !== inFlight) return []
    bucket.value = { items: [...current.items, ...batch.items], next: batch.next, loading: false, error: false }
    return batch.items
  } catch {
    if (bucket.value === inFlight) bucket.value = { ...current, loading: false, error: true }
    return []
  }
}

function loadProducts() {
  return append(products, offset => searchProducts(query.value, productFilters.value, offset, chosenRegion.value))
}

function loadStores() {
  return append(stores, offset => searchStores(query.value, chosenRegion.value, offset, localStores.value))
}

async function loadLive() {
  const rooms = await append(live, offset => searchLive(query.value, liveFilter.value, offset, chosenRegion.value))
  for (const room of rooms) {
    if (room.store_id in covers.value || pendingCovers.has(room.store_id)) continue
    pendingCovers.add(room.store_id)
    void fetchStore(room.store_id)
      .then(store => {
        covers.value[store.id] = storefrontCover(store) || store.logo_url || ''
      })
      .catch(() => {})
      .finally(() => pendingCovers.delete(room.store_id))
  }
}

function liveCover(room: LiveSession) {
  return covers.value[room.store_id] || (preview ? '/static/storefront/home/strawberry-live.jpg' : '')
}

function resetResults() {
  products.value = newResult()
  stores.value = newResult()
  live.value = newResult()
}

function focusSearch() {
  searchFocused.value = false
  void nextTick(() => {
    searchFocused.value = true
  })
}

function refreshCart() {
  cartItems.value = cartCount()
}

function openProduct(id: string) {
  uni.navigateTo({ url: '/pages/product/detail?id=' + encodeURIComponent(id) })
}

async function quickAdd(product: Product) {
  const activeSpecs = (product.specs || []).filter(s => s.is_active)
  if (activeSpecs.length > 1) {
    uni.showToast({ title: '多规格商品请先选择规格', icon: 'none' })
    openProduct(product.id)
    return
  }
  const chosenSpecId = activeSpecs.length === 1 ? activeSpecs[0].id : undefined
  if (addingIds.value.includes(product.id)) return
  addingIds.value = [...addingIds.value, product.id]
  try {
    if (!(await addToCart(product, 1, chosenSpecId))) {
      uni.showToast({ title: '该商品暂时无货', icon: 'none' })
      return
    }
    refreshCart()
    uni.showToast({ title: '已加入菜篮子', icon: 'success' })
  } catch {
    uni.showToast({ title: '菜篮子更新失败，请重试', icon: 'none' })
  } finally {
    addingIds.value = addingIds.value.filter(id => id !== product.id)
  }
}

function moduleState(id: ModuleId): Result<unknown> {
  return id === 'products' ? products.value : id === 'stores' ? stores.value : live.value
}

function retryModule(id: ModuleId) {
  if (!query.value) return
  const current = moduleState(id)
  if (current.loading || (current.items.length > 0 && !current.error)) return
  const resetEmpty = !current.items.length && current.next === null
  if (id === 'products') {
    if (resetEmpty) products.value = newResult()
    void loadProducts()
  } else if (id === 'stores') {
    if (resetEmpty) stores.value = newResult()
    void loadStores()
  } else {
    if (resetEmpty) live.value = newResult()
    void loadLive()
  }
}

function retryAll() {
  if (!query.value) return
  const failed = moduleOrder.filter(id => moduleState(id).error)
  if (failed.length) {
    for (const id of failed) retryModule(id)
    return
  }
  const empty = moduleOrder.filter(id => {
    const state = moduleState(id)
    return !state.loading && !state.items.length
  })
  for (const id of empty) retryModule(id)
}

function retryVisible() {
  if (tab.value === 'all') retryAll()
  else retryModule(tab.value)
}

function submit(value = draft.value) {
  searchFocused.value = false
  const next = normalizeQuery(value)
  if (!next) return clearQuery()
  draft.value = next
  query.value = next
  rememberSearch(next)
  history.value = readSearchHistory()
  productFilters.value = initialProductFilter()
  localStores.value = false
  liveFilter.value = 'all'
  resetResults()
  uni.hideKeyboard()
  uni.pageScrollTo({ scrollTop: 0, duration: 0 })
  void loadProducts()
  void loadStores()
  void loadLive()
}

function clearQuery() {
  draft.value = ''
  query.value = ''
  tab.value = 'all'
  resetResults()
}

function chooseTab(next: Tab) {
  if (tab.value === next) return
  tab.value = next
  uni.pageScrollTo({ scrollTop: 0, duration: 0 })
}

function setProductFilters(next: ProductSearchFilter) {
  productFilters.value = next
  products.value = newResult()
  void loadProducts()
}

function setSort(sort: ProductSearchFilter['sort']) {
  if (productFilters.value.sort !== sort) setProductFilters({ ...productFilters.value, sort })
}

function togglePrice() {
  setSort(productFilters.value.sort === 'price_asc' ? 'price_desc' : 'price_asc')
}

function setCategory(category: string) {
  if (productFilters.value.category !== category) setProductFilters({ ...productFilters.value, category })
}

function removeFilter(id: AppliedFilterId) {
  if (id === 'category') setProductFilters({ ...productFilters.value, category: '' })
  else if (id === 'price') setProductFilters({ ...productFilters.value, min: '', max: '' })
  else if (id === 'stock') setProductFilters({ ...productFilters.value, stock: false })
  else setProductFilters({ ...productFilters.value, discounted: false })
}

function clearProductFilters() {
  setProductFilters({ ...initialProductFilter(), sort: productFilters.value.sort })
}

function setStoreScope(local: boolean) {
  if (localStores.value === local) return
  localStores.value = local
  stores.value = newResult()
  void loadStores()
}

function setLiveFilter(filter: LiveSearchFilter) {
  if (liveFilter.value === filter) return
  liveFilter.value = filter
  live.value = newResult()
  void loadLive()
}

function openFilters() {
  filterDraft.value = { ...productFilters.value }
  filterError.value = ''
  filterOpen.value = true
  searchFocused.value = false
  uni.hideKeyboard()
}

function closeFilters() {
  filterOpen.value = false
  searchFocused.value = false
  uni.hideKeyboard()
}

function resetDraft() {
  filterDraft.value = initialProductFilter()
  filterError.value = ''
}

function applyFilters() {
  try {
    parseSearchPrices(filterDraft.value.min, filterDraft.value.max)
    setProductFilters({ ...filterDraft.value })
    closeFilters()
  } catch (reason) {
    filterError.value = reason instanceof Error ? reason.message : '请检查价格区间'
  }
}

function askClear() {
  uni.showModal({
    title: '清空搜索历史',
    content: '删除此设备上的搜索历史？',
    success(result) {
      if (!result.confirm) return
      try {
        clearSearchHistory()
        history.value = []
      } catch {
        uni.showToast({ title: '清空失败，请重试', icon: 'none' })
      }
    },
  })
}

const goHome = () => uni.reLaunch({ url: '/pages/index/index' })

function back() {
  if (filterOpen.value) return closeFilters()
  if (getCurrentPages().length > 1) uni.navigateBack({ fail: goHome })
  else goHome()
}

function openStore(id: string) {
  uni.navigateTo({ url: '/pages/store/detail?id=' + encodeURIComponent(id) })
}

function openLive(id: string) {
  uni.navigateTo({ url: '/pages/live/detail?id=' + encodeURIComponent(id) })
}

onLoad(options => {
  history.value = readSearchHistory()
  let keyword = typeof options?.q === 'string'
    ? options.q
    : typeof options?.keyword === 'string'
      ? options.keyword
      : ''
  // #ifdef MP-WEIXIN
  try {
    keyword = decodeURIComponent(keyword)
  } catch {
    /* 保留格式不完整的关键词。 */
  }
  // #endif
  if (normalizeQuery(keyword)) submit(keyword)
  void fetchCategories()
    .then(rows => {
      categories.value = rows
    })
    .catch(() => {
      categoryError.value = '商品分类暂不可用，可继续按价格或库存筛选。'
    })
  refreshRecommendations()
})

function refreshRecommendations() {
  const region = JSON.stringify(chosenRegion.value)
  recommendations.value = []
  void fetchProducts({ ...regionParams(chosenRegion.value), limit: 6, in_stock: true })
    .then(page => {
      if (region === JSON.stringify(chosenRegion.value)) recommendations.value = page.items.slice(0, 4)
    })
    .catch(() => {})
}

onShow(() => {
  refreshCart()
  const next = readBrowseRegion()
  if (JSON.stringify(next) === JSON.stringify(chosenRegion.value)) return
  chosenRegion.value = next
  refreshRecommendations()
  if (query.value) submit(query.value)
})

onUnload(resetResults)
</script>

<style scoped src="./search.css"></style>
