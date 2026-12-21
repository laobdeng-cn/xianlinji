<template>
  <view class="favorites-page" :class="{ 'has-manage-bar': managing }">
    <view class="fav-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="fav-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="fav-nav-back" aria-label="返回" @tap="goBack">
          <view class="fav-back-chevron" aria-hidden="true" />
        </button>
        <text class="fav-nav-title" role="heading">我的收藏</text>
        <view class="fav-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="favorites-body">
      <!-- 预览模式多类型切换（仅未登录演示态展示） -->
      <view v-if="previewing" class="preview-tabs" role="tablist" aria-label="收藏类型">
        <button
          v-for="tab in tabs"
          :key="tab.key"
          class="preview-tab"
          :class="{ active: kind === tab.key }"
          role="tab"
          :aria-selected="kind === tab.key"
          @tap="kind = tab.key"
        >
          <text>{{ tab.shortLabel }} ({{ tab.count }})</text>
          <view v-if="kind === tab.key" class="preview-tab-bar" aria-hidden="true" />
        </button>
      </view>

      <!-- 轻工具信息行：总件数 + 管理 -->
      <view v-if="signedIn || previewing" class="fav-meta-row">
        <text class="fav-count-text">
          {{ previewing ? '演示收藏 · 共 ' + displayCount + ' 项' : '共收藏 ' + displayCount + ' 件商品' }}
        </text>
        <button v-if="records.length" class="manage-btn" :class="{ active: managing }" @tap="toggleManagement">
          {{ managing ? '完成' : '管理' }}
        </button>
      </view>

      <!-- 横向分类胶囊条 -->
      <scroll-view v-if="kind === 'product' && categories.length > 1" scroll-x :show-scrollbar="false" class="category-scroll">
        <view class="category-list">
          <button
            v-for="item in categories"
            :key="item.id"
            class="category-chip"
            :class="{ chosen: category === item.id }"
            :aria-pressed="category === item.id"
            @tap="changeCategory(item.id)"
          >
            {{ item.name }}
          </button>
        </view>
      </scroll-view>

      <!-- 2 列收藏商品网格 -->
      <view v-if="visible.length" class="favorite-grid">
        <view
          v-for="item in visible"
          :key="item.id"
          class="favorite-card"
          :class="{ 'favorite-card--selected': managing && selection.includes(item.id) }"
          @tap="managing ? select(item.id) : openItem(item)"
        >
          <view class="favorite-photo" :class="{ 'favorite-photo--inactive': signedIn && (!item.available || item.stock === 0) }">
            <ProductCover class="cover" :src="item.image" :name="item.title" :emoji-size="68" />
            <text
              v-if="item.tag"
              class="photo-tag"
              :class="{ 'photo-tag--inactive': item.tag === '已售罄' || item.tag === '已下架' }"
            >
              {{ item.tag }}
            </text>

            <button
              v-if="managing"
              class="photo-action selection"
              :class="{ selected: selection.includes(item.id) }"
              :aria-label="'选择 ' + item.title"
              :aria-pressed="selection.includes(item.id)"
              @tap.stop="select(item.id)"
            >
              <text v-if="selection.includes(item.id)" class="selection-check">✓</text>
            </button>
            <button
              v-else
              class="photo-action heart-btn"
              :aria-label="'取消收藏 ' + item.title"
              @tap.stop="removeOne(item.id)"
            >
              <image class="heart-icon" src="/static/storefront/icons/fav-heart-red.png" mode="aspectFit" aria-hidden="true" />
            </button>
          </view>

          <view class="favorite-copy">
            <text class="favorite-title">{{ item.title }}</text>
            <text class="favorite-description">{{ item.description }}</text>
            <view v-if="item.price" class="favorite-bottom">
              <view class="prices">
                <view class="price-main">
                  <text class="price-yen">¥</text>
                  <text class="price-num">{{ displayPrice(item.price) }}</text>
                </view>
                <text v-if="item.oldPrice" class="old-price">¥{{ displayPrice(item.oldPrice) }}</text>
              </view>
              <button
                v-if="!managing"
                class="cart-action"
                :disabled="editing || (signedIn && (!item.available || item.stock === 0))"
                :aria-label="'加入购物车 ' + item.title"
                @tap.stop="addFavorite(item)"
              >
                <image class="cart-icon" src="/static/storefront/icons/fav-cart-white.png" mode="aspectFit" aria-hidden="true" />
              </button>
            </view>
          </view>
        </view>
      </view>

      <!-- 空态 / 加载态 / 未登录态 -->
      <view v-else class="fav-empty" role="status">
        <view class="empty-circle" aria-hidden="true">
          <image class="empty-icon" src="/static/storefront/icons/fav-star-gray.png" mode="aspectFit" />
        </view>
        <text class="empty-title">
          {{ busy ? '正在加载收藏…' : error || (signedIn || previewing ? '暂无符合条件的收藏' : '登录后查看商品收藏') }}
        </text>
        <text v-if="!busy && !error" class="empty-desc">
          {{ signedIn || previewing ? '遇到喜欢的应季农货可以点心收藏，方便下次复购。' : '同步你在自戎贡耕收藏的好物与特惠提醒。' }}
        </text>
        <button v-if="error" class="fav-outline empty-btn" @tap="load()">重新加载</button>
        <button v-else-if="!signedIn && !previewing" class="fav-primary empty-btn" @tap="libraryLogin">去登录</button>
        <button v-else-if="category" class="fav-outline empty-btn" @tap="changeCategory('')">查看全部</button>
        <button v-else-if="!busy" class="fav-primary empty-btn" @tap="goHome">去首页逛逛</button>
      </view>

      <!-- 分页加载更多 -->
      <button v-if="more" class="fav-outline load-more-btn" :disabled="busy || editing" @tap="load(true)">
        {{ busy ? '加载中…' : error ? '重试加载' : '加载更多' }}
      </button>
    </view>

    <!-- 批量管理底栏 -->
    <view v-if="managing" class="manage-footer">
      <button class="select-all" :aria-pressed="allSelected" @tap="toggleAll">
        <view class="select-all-dot" :class="{ checked: allSelected }" aria-hidden="true">
          <text v-if="allSelected" class="selection-check">✓</text>
        </view>
        <text>{{ allSelected ? '取消全选' : '全选当前列表' }}</text>
      </button>
      <button class="remove-button" :disabled="!selection.length || editing" @tap="removeItems(selection)">
        移除收藏 ({{ selection.length }})
      </button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import ProductCover from '@/components/ProductCover.vue'
import { accountPreview, favoriteCategories, favoriteExamples, type FavoriteExample } from '@/services/account-preview'
import { fetchCategories, fetchProduct } from '@/services/api'
import { addToCart, resolveQuickAddSpec } from '@/services/cart'
import { isLoggedIn, token } from '@/services/consumer'
import { libraryError, libraryLogin, saveLibraryItem, useLibraryList } from '@/services/consumer-library'
import { displayPrice, storefrontPhotos } from '@/services/storefront-media'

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

function goHome() {
  uni.reLaunch({ url: '/pages/index/index' })
}

const tabOptions = [
  { key: 'product', label: '商品收藏', shortLabel: '商品' },
  { key: 'live', label: '直播收藏', shortLabel: '直播' },
  { key: 'store', label: '店铺收藏', shortLabel: '店铺' },
  { key: 'article', label: '文章收藏', shortLabel: '文章' },
]

type FavoriteCard = FavoriteExample & { stock?: number; available?: boolean }
const samples = ref([...favoriteExamples])
const signedIn = ref(false)
const previewing = computed(() => accountPreview && !signedIn.value)
const catalogCategories = ref<{ id: string; name: string }[]>([])
const kind = ref('product')
const category = ref('')
const managing = ref(false)
const selection = ref<string[]>([])
const editing = ref(false)

const { records: saved, total, more, busy, error, load } = useLibraryList(
  () => 'favorite',
  () => category.value || undefined,
)

const categories = computed(() => [
  { id: '', name: '全部' },
  ...(previewing.value
    ? favoriteCategories.slice(1).map(name => ({ id: name, name }))
    : catalogCategories.value),
])

const tabs = computed(() =>
  (previewing.value ? tabOptions : tabOptions.slice(0, 1)).map(option => ({
    ...option,
    count: previewing.value ? samples.value.filter(item => item.kind === option.key).length : total.value,
  })),
)

const records = computed<FavoriteCard[]>(() =>
  previewing.value
    ? samples.value.filter(item => item.kind === kind.value)
    : saved.value.map(row => ({
        id: row.id,
        kind: 'product',
        title: row.product?.name || row.label,
        description:
          [row.product?.origin_place, row.store?.name].filter(Boolean).join(' · ') ||
          (row.product ? row.product.unit : '商品暂不可购买'),
        image: row.product ? storefrontPhotos(row.product)[0] || '' : '',
        tag: row.product ? (row.product.stock_quantity ? row.product.unit || '' : '已售罄') : '已下架',
        stock: row.product?.stock_quantity,
        available: !!row.product,
        price: row.product?.price,
        oldPrice: row.product?.list_price || undefined,
      })),
)

const visible = computed(() =>
  previewing.value && kind.value === 'product' && category.value
    ? records.value.filter(item => item.category === category.value)
    : records.value,
)

const displayCount = computed(() => (previewing.value ? visible.value.length : total.value || visible.value.length))
const allSelected = computed(() => visible.value.length > 0 && selection.value.length === visible.value.length)

watch(kind, () => {
  category.value = ''
  managing.value = false
  selection.value = []
})

function changeCategory(next: string) {
  category.value = next
  selection.value = []
  if (signedIn.value) void load()
}

function toggleManagement() {
  managing.value = !managing.value
  selection.value = []
}

function select(id: string) {
  selection.value = selection.value.includes(id)
    ? selection.value.filter(item => item !== id)
    : [...selection.value, id]
}

function toggleAll() {
  selection.value = allSelected.value ? [] : visible.value.map(item => item.id)
}

function removeOne(id: string) {
  return removeItems([id])
}

async function removeItems(ids: string[]) {
  if (editing.value || !ids.length) return
  let hadError = false
  if (previewing.value) {
    samples.value = samples.value.filter(item => !ids.includes(item.id))
  } else {
    editing.value = true
    try {
      const results = await Promise.allSettled(ids.map(id => saveLibraryItem('favorite', id, false)))
      const failed = results.find(result => result.status === 'rejected')
      if (failed?.status === 'rejected') {
        hadError = true
        uni.showToast({ title: libraryError(failed.reason), icon: 'none' })
      }
      await load()
    } finally {
      editing.value = false
    }
  }
  selection.value = []
  if (!records.value.length) managing.value = false
  if (!hadError) {
    uni.showToast({ title: ids.length > 1 ? `已移除 ${ids.length} 件收藏` : '已取消收藏', icon: 'none' })
  }
}

function openItem(item: FavoriteCard) {
  if (!signedIn.value || !item.available) {
    return uni.showToast({ title: signedIn.value ? '商品已下架' : '演示内容，仅供界面预览', icon: 'none' })
  }
  uni.navigateTo({ url: '/pages/product/detail?id=' + encodeURIComponent(item.id) })
}

async function addFavorite(item: FavoriteCard) {
  if (!signedIn.value || !item.available) return openItem(item)
  if (editing.value) return
  const access = token()
  editing.value = true
  try {
    const product = await fetchProduct(item.id)
    if (access === token()) {
      const specChoice = resolveQuickAddSpec(product)
      if (specChoice.needsPicker) {
        uni.showToast({ title: '该商品有多种规格，请先选择规格', icon: 'none' })
        openItem(item)
        return
      }
      const added = await addToCart(product, 1, specChoice.specId)
      uni.showToast({ title: added ? '已加入购物车' : '库存不足', icon: added ? 'success' : 'none' })
    }
  } catch (reason) {
    uni.showToast({ title: libraryError(reason), icon: 'none' })
  } finally {
    editing.value = false
  }
}

onShow(() => {
  const active = isLoggedIn()
  if (active !== signedIn.value) {
    category.value = ''
    kind.value = 'product'
    selection.value = []
    managing.value = false
  }
  signedIn.value = active
  void load()
  if (active && !catalogCategories.value.length) {
    void fetchCategories()
      .then(value => {
        catalogCategories.value = value
      })
      .catch(() => {})
  }
})
</script>

<style scoped src="./favorites.css"></style>
