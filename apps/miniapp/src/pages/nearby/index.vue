<template>
  <view class="market-subpage market-tab-page ui-page ui-tab-page nearby-page">
    <AccountPageHeader title="本地农场" custom-back @back="back" />
    <view class="nearby-hero">
      <image
        class="nearby-hero-photo"
        src="/static/storefront/market-morning.jpg"
        mode="aspectFill"
        aria-hidden="true"
      />
      <view class="nearby-hero-shade" aria-hidden="true" />
      <view class="nearby-hero-copy">
        <view class="nearby-brand">
          <MarketIcon name="leaf" :size="28" />
          <text>鲜邻集</text>
        </view>
        <text class="nearby-title">本地农场</text>
        <text class="nearby-caption">产地直达 · 新鲜安心</text>
      </view>
    </view>
    <view class="farm-list">
      <view class="farm-region" role="region" aria-label="当前浏览地区">
        <view class="farm-region-icon" aria-hidden="true">
          <MarketIcon name="pin" :size="30" />
        </view>
        <view class="farm-region-copy">
          <text class="farm-region-label">当前浏览地区</text>
          <text class="farm-region-value">{{ regionDisplay }}</text>
        </view>
        <button class="farm-region-action" aria-label="切换浏览地区" @tap="openRegion">
          <text>切换地区</text>
          <MarketIcon name="chevron" :size="22" />
        </button>
      </view>
      <button
        class="farm-filter-toggle"
        :aria-expanded="filtersOpen ? 'true' : 'false'"
        aria-label="按地名筛选"
        @tap="filtersOpen = !filtersOpen"
      >
        <text>{{ filtersOpen ? '收起地名筛选' : '按地名筛选' }}</text>
      </button>
      <view v-if="filtersOpen" class="farm-filter" role="search" aria-label="按地名筛选农场">
        <view class="region-field">
          <MarketIcon name="pin" :size="24" /><text class="region-label">城市</text>
          <input v-model="city" class="region-input" aria-label="城市" placeholder="不限" :maxlength="80" confirm-type="search" @confirm="load" />
        </view>
        <view class="region-field">
          <text class="region-label">区县</text>
          <input v-model="district" class="region-input" aria-label="区县" placeholder="不限" :maxlength="80" confirm-type="search" @confirm="load" />
        </view>
        <button class="filter-button" @tap="load">筛选</button>
        <button v-if="isFiltered" class="farm-list-action" aria-label="查看全部农场" @tap="reset">查看全部</button>
      </view>

      <view v-if="!loading && !error && stores.length" class="section-header farm-heading">
        <text class="section-name">{{ isFiltered ? '当地农场' : '全部农场' }}</text>
        <text class="farm-count">共 {{ total }} 家</text>
      </view>
      <view v-if="loading" class="farm-list-grid" role="status" aria-busy="true" aria-label="正在加载农场">
        <view class="skeleton farm-skeleton" aria-hidden="true" />
        <view class="skeleton farm-skeleton" aria-hidden="true" />
      </view>
      <view v-else-if="error" class="farm-state farm-state-error" role="alert" aria-label="加载失败">
        <view class="farm-state-mark" aria-hidden="true">
          <MarketIcon name="settings-wifi" :size="56" />
          <view class="farm-state-badge"><text>!</text></view>
        </view>
        <text class="farm-state-title">加载失败</text>
        <text class="farm-state-note">暂时无法获取农场列表，请稍后重试</text>
        <button class="farm-primary" aria-label="重新加载农场列表" @tap="reload">重新加载</button>
      </view>
      <view v-else-if="stores.length" class="farm-list-grid">
        <view v-for="store in stores" :key="store.id" class="farm-list-card">
          <view class="farm-card-head" @tap="openStore(store.id)">
            <StoreMedia class="farm-card-cover" :src="storefrontCover(store) || store.logo_url" :label="store.name + '封面'" fill>
              <MarketIcon name="store" :size="64" />
            </StoreMedia>
            <view class="farm-card-body">
              <text class="farm-name">{{ store.name }}</text>
              <view class="farm-place">
                <MarketIcon name="pin" :size="24" />
                <text>{{ [store.city, store.district].filter(Boolean).join(' · ') || '地区待完善' }}</text>
              </view>
              <text v-if="store.description" class="farm-description">{{ store.description }}</text>
              <button class="farm-visit" :aria-label="'进入店铺 ' + store.name" @tap.stop="openStore(store.id)">
                <text>进入店铺</text><MarketIcon name="chevron" :size="22" />
              </button>
            </view>
          </view>
          <view
            v-if="productsByStore[store.id] && productsByStore[store.id].length"
            class="farm-card-products"
            :aria-label="store.name + '推荐商品'"
          >
            <MarketProduct
              v-for="product in productsByStore[store.id]"
              :key="product.id"
              :product="product"
              green-cart
            />
          </view>
        </view>
        <button v-if="stores.length < total" class="farm-list-action farm-more" :disabled="loadingMore" :aria-busy="loadingMore ? 'true' : 'false'" aria-label="加载更多农场" @tap="nextPage">
          {{ loadingMore ? '加载中…' : '加载更多农场' }}
        </button>
      </view>
      <view v-else class="farm-state farm-state-empty" role="status" aria-label="暂无农场">
        <view class="farm-state-mark" aria-hidden="true">
          <MarketIcon class="farm-state-home" name="home-outline" :size="86" />
        </view>
        <text class="farm-state-title">{{ isFiltered ? '该地区暂无农场' : '暂无农场' }}</text>
        <text class="farm-state-note">{{ isFiltered ? '可以切换其他地区，查看当地农场' : '稍后再来查看当地农场' }}</text>
        <button
          v-if="isFiltered"
          class="farm-primary"
          aria-label="切换地区查看农场"
          @tap="openRegion"
        >
          切换地区
        </button>
        <button
          v-if="isFiltered"
          class="farm-list-action"
          aria-label="查看全部农场"
          @tap="reset"
        >
          查看全部
        </button>
      </view>
    </view>
    <BottomNav current="nearby" />
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onPullDownRefresh, onShow, onUnload } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import BottomNav from '@/components/BottomNav.vue'
import MarketIcon from '@/components/MarketIcon.vue'
import MarketProduct from '@/components/MarketProduct.vue'
import StoreMedia from '@/components/StoreMedia.vue'
import { fetchProducts, fetchStores, type Product, type Store } from '@/services/api'
import { readBrowseRegion, regionLabel, regionPage, type BrowseRegion } from '@/services/browse-region'
import { storefrontCover } from '@/services/storefront-media'

const STORE_PAGE_SIZE = 20
const PREVIEW_LIMIT = 3
const PREVIEW_BATCH_SIZE = 4

type FilterState = { city: string; district: string }

const stores = ref<Store[]>([])
const productsByStore = ref<Record<string, Product[]>>({})
const city = ref('')
const district = ref('')
const filtersOpen = ref(false)
const appliedFilters = ref<FilterState>({ city: '', district: '' })
const savedRegion = ref<BrowseRegion | null>(null)
const loading = ref(true)
const loadingMore = ref(false)
const error = ref('')
const total = ref(0)

let requestId = 0
let lastSavedRegionKey = ''
let regionConfirmed = false

function regionKey(region: BrowseRegion | null) {
  return region ? `${region.province}\0${region.city}\0${region.district}` : ''
}

const isFiltered = computed(() => Boolean(appliedFilters.value.city || appliedFilters.value.district))
const regionDisplay = computed(() => {
  const { city: appliedCity, district: appliedDistrict } = appliedFilters.value
  if (!appliedCity && !appliedDistrict) return '全部区域'
  if (savedRegion.value && savedRegion.value.city === appliedCity && savedRegion.value.district === appliedDistrict) {
    return regionLabel(savedRegion.value)
  }
  return [...new Set([appliedCity, appliedDistrict].filter(Boolean))].join(' · ')
})

async function loadStorePreviews(pageStores: Store[], id: number) {
  const seen = new Set<string>()
  const pending = pageStores.filter(store => {
    if (!store.id || store.id in productsByStore.value || seen.has(store.id)) return false
    seen.add(store.id)
    return true
  })
  for (let i = 0; i < pending.length; i += PREVIEW_BATCH_SIZE) {
    if (id !== requestId) return
    const batch = pending.slice(i, i + PREVIEW_BATCH_SIZE)
    const settled = await Promise.allSettled(
      batch.map(async store => {
        const result = await fetchProducts({ store_id: store.id, limit: PREVIEW_LIMIT, in_stock: true })
        return [store.id, (result.items ?? []).slice(0, PREVIEW_LIMIT)] as const
      }),
    )
    if (id !== requestId) return
    const next = { ...productsByStore.value }
    let changed = false
    for (const entry of settled) {
      if (entry.status === 'fulfilled') {
        const [storeId, items] = entry.value
        next[storeId] = items
        changed = true
      }
    }
    if (changed) productsByStore.value = next
  }
}

async function loadWithFilters(filters: FilterState) {
  const id = ++requestId
  appliedFilters.value = { city: filters.city, district: filters.district }
  loading.value = true
  loadingMore.value = false
  error.value = ''
  try {
    const result = await fetchStores({ ...appliedFilters.value, limit: STORE_PAGE_SIZE })
    if (id !== requestId) return
    stores.value = result.items
    total.value = result.total
    productsByStore.value = {}
    void loadStorePreviews(result.items, id)
  } catch (reason) {
    if (id === requestId) error.value = reason instanceof Error ? reason.message : '网络异常'
  } finally {
    if (id === requestId) loading.value = false
  }
}

function load() {
  uni.hideKeyboard()
  return loadWithFilters({ city: city.value.trim(), district: district.value.trim() })
}

function reload() {
  return loadWithFilters(appliedFilters.value)
}

async function nextPage() {
  if (loading.value || loadingMore.value || stores.value.length >= total.value) return
  const id = requestId
  loadingMore.value = true
  try {
    const result = await fetchStores({ ...appliedFilters.value, limit: STORE_PAGE_SIZE, offset: stores.value.length })
    if (id !== requestId) return
    stores.value.push(...result.items)
    total.value = result.total
    void loadStorePreviews(result.items, id)
  } catch {
    if (id === requestId) uni.showToast({ title: '加载失败，请重试', icon: 'none' })
  } finally {
    if (id === requestId) loadingMore.value = false
  }
}

function applySavedRegion(region: BrowseRegion | null) {
  savedRegion.value = region
  lastSavedRegionKey = regionKey(region)
  city.value = region?.city ?? ''
  district.value = region?.district ?? ''
  return load()
}

function reset() {
  city.value = ''
  district.value = ''
  void load()
}

function openStore(id: string) {
  uni.navigateTo({ url: '/pages/store/detail?id=' + encodeURIComponent(id) })
}

function openRegion() {
  uni.navigateTo({ url: regionPage, events: { browseRegionSaved() { regionConfirmed = true } } })
}

function back() {
  if (typeof getCurrentPages === 'function' && getCurrentPages().length > 1) {
    uni.navigateBack({ fail: () => { uni.reLaunch({ url: '/pages/index/index' }) } })
    return
  }
  uni.reLaunch({ url: '/pages/index/index' })
}

onLoad(() => {
  void applySavedRegion(readBrowseRegion())
})

onShow(() => {
  const current = readBrowseRegion()
  const nextKey = regionKey(current)
  if (regionConfirmed || nextKey !== lastSavedRegionKey) {
    regionConfirmed = false
    void applySavedRegion(current)
  }
})

onUnload(() => {
  requestId++
})

onPullDownRefresh(async () => {
  try {
    await reload()
  } finally {
    uni.stopPullDownRefresh()
  }
})
</script>

<style scoped>
/* Page shell — do not set padding-bottom so .ui-tab-page reserves BottomNav */
.nearby-page {
  min-height: 100%;
  background: #f6faf4;
  color: #182a1e;
  box-sizing: border-box;
}

/* Full-width countryside hero (~128-152px) with translucent light left overlay */
.nearby-hero {
  position: relative;
  width: 100%;
  height: 144px;
  overflow: hidden;
  background: linear-gradient(135deg, #e7f3e0 0%, #cce5be 58%, #9ec889 100%);
}
.nearby-hero-photo {
  position: absolute;
  top: 0;
  right: 0;
  bottom: 0;
  left: 0;
  z-index: 0;
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: center;
}
.nearby-hero-shade {
  position: absolute;
  top: 0;
  right: 0;
  bottom: 0;
  left: 0;
  z-index: 1;
  pointer-events: none;
  background: linear-gradient(
    90deg,
    rgba(255, 255, 255, 0.92) 0%,
    rgba(246, 252, 242, 0.84) 38%,
    rgba(246, 252, 242, 0.42) 64%,
    rgba(246, 252, 242, 0) 88%
  );
}
.nearby-hero-copy {
  position: relative;
  z-index: 2;
  display: flex;
  flex-direction: column;
  justify-content: center;
  height: 100%;
  max-width: 68%;
  padding: 12px 16px 22px;
  box-sizing: border-box;
}
.nearby-brand {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: #1f7a30;
  font-size: 13px;
  font-weight: 700;
  line-height: 1.2;
  letter-spacing: 0.02em;
}
.nearby-title {
  display: block;
  margin-top: 4px;
  color: #156d24;
  font-size: 24px;
  font-weight: 800;
  line-height: 1.18;
  letter-spacing: -0.01em;
  text-shadow: 0 1px 0 rgba(255, 255, 255, 0.7);
}
.nearby-caption {
  display: block;
  margin-top: 6px;
  color: #256832;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.35;
}

/* Main white-to-pale-green content surface overlapping bottom of hero */
.farm-list {
  position: relative;
  z-index: 2;
  margin-top: -12px;
  padding: 12px var(--ui-gutter, 12px) 16px;
  border-radius: 16px 16px 0 0;
  background: linear-gradient(180deg, #ffffff 0%, #f8fbf6 96px, #f5f9f2 100%);
  box-sizing: border-box;
}

/* Region strip: green pin, wrapping region copy (no clipping), right switch CTA */
.farm-region {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 44px;
  padding: 8px 10px 8px 12px;
  border: 1px solid #e1edd9;
  border-radius: 12px;
  background: #f1f7ee;
  box-shadow: 0 2px 8px rgba(24, 62, 34, 0.04);
  box-sizing: border-box;
}
.farm-region-icon {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  color: #169830;
}
.farm-region-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 2px 6px;
}
.farm-region-label {
  flex: none;
  color: #637467;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.4;
  white-space: nowrap;
}
.farm-region-value {
  min-width: 0;
  color: #16261b;
  font-size: 13px;
  font-weight: 700;
  line-height: 1.4;
  white-space: normal;
  overflow-wrap: anywhere;
  word-break: break-word;
}
.farm-filter-toggle {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  min-height: 32px;
  margin: 6px 0 0;
  padding: 4px 10px;
  border: 1px solid #d6e6cf;
  border-radius: 999px;
  background: #ffffff;
  color: #1c6e2f;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.25;
  white-space: nowrap;
  cursor: pointer;
}
.farm-region-action,
.farm-region-action.farm-filter-toggle {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 2px;
  min-height: 36px;
  margin: 0;
  padding: 4px 2px 4px 10px;
  border: 0;
  border-left: 1px solid #dbe7d6;
  border-radius: 0;
  background: transparent;
  color: #158d2e;
  font-size: 13px;
  font-weight: 700;
  line-height: 1.3;
  white-space: nowrap;
  cursor: pointer;
}

/* Compact optional manual filter */
.farm-filter {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
  padding: 8px;
  border: 1px solid #e1edd9;
  border-radius: 12px;
  background: #ffffff;
  box-sizing: border-box;
}
.region-field {
  display: flex;
  align-items: center;
  flex: 1 1 112px;
  gap: 6px;
  min-width: 0;
  min-height: 38px;
  padding: 0 10px;
  border: 1px solid #e2ecd9;
  border-radius: 10px;
  background: #f4f8f1;
  box-sizing: border-box;
}
.region-label {
  flex: none;
  color: #35583d;
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
}
.region-input {
  flex: 1;
  width: 100%;
  min-width: 0;
  height: 36px;
  padding: 0 2px;
  border: 0;
  background: transparent;
  color: #182b1e;
  font-size: 13px;
  line-height: 36px;
  outline: none;
}
.filter-button {
  flex: none;
  min-height: 38px;
  margin: 0;
  padding: 0 14px;
  border: 0;
  border-radius: 10px;
  background: #189130;
  color: #ffffff;
  font-size: 13px;
  font-weight: 700;
  line-height: 38px;
  white-space: nowrap;
  cursor: pointer;
}

/* Section heading */
.farm-heading {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin: 12px 2px 8px;
}
.farm-heading .section-name {
  color: #183622;
  font-size: 15px;
  font-weight: 800;
  line-height: 1.3;
}
.farm-count {
  flex: none;
  color: #5b6d5e;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.3;
}

/* Farm cards list */
.farm-list-grid {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.farm-list-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  border: 1px solid #e3ece0;
  border-radius: 16px;
  background: #ffffff;
  box-shadow: 0 3px 12px rgba(24, 62, 34, 0.05);
  box-sizing: border-box;
  overflow: hidden;
}
.farm-card-head {
  display: flex;
  align-items: stretch;
  gap: 10px;
  min-width: 0;
}
/* Explicit height and relative positioning for StoreMedia 'fill', ~30% width */
.farm-card-cover {
  position: relative;
  flex: 0 0 30%;
  width: 30%;
  min-width: 84px;
  max-width: 124px;
  height: 86px;
  border-radius: 10px;
  overflow: hidden;
  background: #eaf2e4;
  display: block;
  object-fit: cover;
}
.farm-card-body {
  position: relative;
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}
.farm-card-title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 6px;
}
.farm-name {
  max-width: 100%;
  color: #16291d;
  font-size: 15px;
  font-weight: 800;
  line-height: 1.3;
  overflow-wrap: anywhere;
}
.certification {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 3px;
  padding: 2px 6px;
  border-radius: 999px;
  background: #edf4e4;
  color: #216134;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.2;
}
.farm-place {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 3px;
  color: #546658;
  font-size: 12px;
  line-height: 1.35;
  overflow-wrap: anywhere;
}
.farm-description {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  margin-top: 4px;
  color: #607063;
  font-size: 12px;
  line-height: 1.4;
  white-space: normal;
  overflow-wrap: anywhere;
}
.farm-visit {
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 2px;
  align-self: flex-start;
  width: max-content;
  min-height: 32px;
  margin: 0 0 0 auto;
  padding: 4px 0 4px 6px;
  border: 0;
  background: transparent;
  color: #158d2e;
  font-size: 12px;
  font-weight: 700;
  line-height: 1.3;
  white-space: nowrap;
  cursor: pointer;
}
.farm-card-body .farm-visit {
  align-self: flex-end;
  margin-top: 4px;
  padding: 4px 0 0;
}

/* Full-width 3-product row; compact inner card pad keeps title/price/cart visible at 320-430px while keeping 44px tap */
.farm-card-products {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  width: 100%;
  min-width: 0;
  padding-top: 10px;
  border-top: 1px solid #eef4eb;
  box-sizing: border-box;
}

.farm-card-products :deep(.fresh-copy) {
  padding: 6px;
}
.farm-card-products :deep(.fresh-buy) {
  flex-wrap: wrap;
  gap: 0;
}
.farm-card-products :deep(.fresh-value) {
  flex: 1 0 auto;
}
.farm-card-products :deep(.fresh-add) {
  margin-left: auto;
}

/* Load-more footer & secondary actions */
.farm-list-action {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: var(--ui-tap, 44px);
  margin: 0 auto;
  padding: 0 18px;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: #158d2e;
  font-size: 14px;
  font-weight: 700;
  line-height: 1.3;
  cursor: pointer;
}
.farm-more {
  grid-column: 1 / -1;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  min-height: var(--ui-tap, 44px);
  margin-top: 2px;
  border: 1px solid #dfebd8;
  border-radius: 14px;
  background: #ffffff;
  box-sizing: border-box;
}
.farm-list-action.farm-more {
  width: 100%;
  padding: 0 16px;
  border: 1px solid #dfebd8;
  border-radius: 14px;
  background: #ffffff;
}
/* Empty & error states (centered neutral mark + large green pill CTA; region strip stays above) */
.farm-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 40px 20px 48px;
  text-align: center;
  box-sizing: border-box;
}
.farm-state-mark {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 84px;
  height: 84px;
  margin: 0 auto 18px;
  border-radius: 50%;
  background: #f1f5f1;
  color: #8b9a8e;
}
.farm-state-empty .farm-state-mark {
  width: 136px;
  border-radius: 45% 55% 42% 42%;
  background:
    radial-gradient(ellipse at 22% 105%, #c4e1ad 36%, transparent 37%),
    radial-gradient(ellipse at 80% 115%, #d9edca 45%, transparent 46%),
    #edf6e8;
}
.farm-state-home {
  margin-bottom: 8px;
  filter: invert(33%) sepia(22%) saturate(1200%) hue-rotate(53deg);
}
.farm-state-error .farm-state-mark {
  background: #f2f4f5;
  color: #98a4ad;
}
.farm-state-badge {
  position: absolute;
  right: 2px;
  bottom: 2px;
  display: flex;
  align-items: center;
  justify-content: center;
  min-width: 24px;
  height: 24px;
  padding: 0 6px;
  border: 2px solid #ffffff;
  border-radius: 999px;
  background: #189130;
  color: #ffffff;
  font-size: 13px;
  font-weight: 800;
  line-height: 1;
  box-sizing: border-box;
}
.farm-state-error .farm-state-badge {
  background: #ef5348;
}
.farm-state-title {
  display: block;
  color: #1e2922;
  font-size: 18px;
  font-weight: 700;
  line-height: 1.35;
}
.farm-state-note {
  display: block;
  max-width: 280px;
  margin: 8px auto 0;
  color: #6b776f;
  font-size: 14px;
  line-height: 1.5;
}
.farm-primary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 196px;
  max-width: 240px;
  width: 62%;
  min-height: 46px;
  margin: 28px auto 0;
  padding: 0 24px;
  border: 0;
  border-radius: 999px;
  background: #14962b;
  color: #ffffff;
  font-size: 16px;
  font-weight: 700;
  line-height: 46px;
  box-shadow: 0 6px 16px rgba(20, 150, 43, 0.22);
  box-sizing: border-box;
  cursor: pointer;
}
.farm-primary:active {
  background: #107d23;
}

/* Silent pale gray skeleton cards (no animation) */
.farm-skeleton {
  min-height: 14px;
  border-radius: 8px;
  background: #ecefed;
  color: transparent;
  pointer-events: none;
}
.farm-list-grid > .farm-skeleton {
  min-height: 188px;
  border: 1px solid #ebeeec;
  border-radius: 16px;
  background: #f3f5f3;
}

/* WXSS button border resets (class selectors only) */
.farm-region-action::after,
.farm-filter-toggle::after,
.filter-button::after,
.farm-visit::after,
.farm-list-action::after,
.farm-primary::after {
  border: 0;
}

/* Compact mobile adjustments (320px-374px) */
@media (max-width: 374px) {
  .region-field {
    flex-basis: 42%;
  }
  .filter-button {
    width: 100%;
  }
}
@media (max-width: 359px) {
  .nearby-hero {
    height: 132px;
  }
  .nearby-hero-copy {
    max-width: 74%;
    padding: 10px 12px 20px;
  }
  .nearby-title {
    font-size: 21px;
  }
  .farm-list {
    padding: 10px 10px 16px;
  }
  .farm-region {
    gap: 6px;
    padding: 8px 8px 8px 10px;
  }
  .farm-list-card {
    gap: 8px;
    padding: 10px;
  }
  .farm-card-head {
    gap: 8px;
  }
  .farm-card-cover {
    min-width: 78px;
    height: 78px;
  }
  .farm-card-products {
    gap: 6px;
    padding-top: 8px;
  }
}

/* Two-column layout on wider viewports */
@media (min-width: 600px) {
  .nearby-hero {
    height: 152px;
  }
  .farm-list-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--ui-grid-gap, 12px);
  }
  .farm-list-card {
    margin-bottom: 0;
  }
  .farm-more {
    grid-column: 1 / -1;
  }
}
</style>
