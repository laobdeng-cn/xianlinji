<template>
  <view class="cart-page ui-page" :class="{ 'cart-page--dock': items.length && !error }">
    <!-- 顶部无缝浅灰导航 + 工具条 -->
    <view class="cart-sticky">
      <view class="cart-nav" :style="{ paddingTop: navTop + 'px' }">
        <view class="cart-nav-bar" :style="{ height: navHeight + 'px' }">
          <text class="cart-nav-title" role="heading">购物车</text>
        </view>
      </view>

      <view v-if="items.length" class="cart-toolbar">
        <button
          class="toolbar-select"
          :disabled="loading || !availableItems.length"
          :aria-pressed="allSelected"
          @tap="choose(availableItems, !allSelected)"
        >
          <view class="check-dot" :class="{ 'check-dot--on': allSelected }" aria-hidden="true">
            <view v-if="allSelected" class="check-mark" />
          </view>
          <text class="toolbar-all">全选</text>
          <text class="toolbar-count">(已选 {{ selectedQuantity }} 件)</text>
        </button>
        <button class="toolbar-manage" :aria-pressed="managing" @tap="managing = !managing">
          {{ managing ? '完成' : '管理' }}
        </button>
      </view>
    </view>

    <view class="cart-body">
      <button v-if="!signedIn && items.length" class="cart-card login-banner" @tap="openLogin">
        <view class="login-left">
          <image class="login-icon" src="/static/storefront/icons/pay-store.png" mode="aspectFit" aria-hidden="true" />
          <text class="login-copy">登录后查看配送报价与可用优惠</text>
        </view>
        <view class="login-cta">
          <text>立即登录</text>
          <view class="chevron-red" aria-hidden="true" />
        </view>
      </button>

      <view v-if="error" class="cart-card cart-error">
        <text class="error-copy">暂时无法核对商品库存，请重试。</text>
        <button class="error-retry" @tap="load">重试</button>
      </view>

      <view v-if="loading && !items.length" class="skeleton-wrap" aria-label="正在加载购物车">
        <view v-for="n in 2" :key="n" class="cart-card cart-skeleton" aria-hidden="true">
          <view class="sk-row">
            <view class="sk-thumb" />
            <view class="sk-copy">
              <view class="sk-line" />
              <view class="sk-line sk-line--mid" />
              <view class="sk-line sk-line--short" />
            </view>
          </view>
        </view>
      </view>

      <!-- 空购物车状态 -->
      <view v-else-if="!items.length && !error" class="cart-card empty-card">
        <image class="empty-icon" src="/static/storefront/icons/tab-cart.png" mode="aspectFit" aria-hidden="true" />
        <text class="empty-title">购物车还是空的</text>
        <text class="empty-sub">快去挑选新鲜本地好农产吧</text>
        <button class="empty-btn" @tap="browse">去逛逛</button>
      </view>

      <!-- 有商品：按店铺分组白卡 + 费用明细 -->
      <template v-else-if="items.length">
        <view v-for="group in groups" :key="group.storeId" class="cart-card shop-card">
          <view class="shop-head">
            <view class="shop-left">
              <button
                class="check-hit"
                :disabled="loading || !group.available.length"
                :aria-pressed="group.checked"
                :aria-label="'选中店铺 ' + group.name"
                @tap="choose(group.available, !group.checked)"
              >
                <view class="check-dot" :class="{ 'check-dot--on': group.checked }" aria-hidden="true">
                  <view v-if="group.checked" class="check-mark" />
                </view>
              </button>
              <button class="shop-link" :disabled="!group.shop" @tap="openStore(group.storeId)">
                <image class="shop-store-icon" src="/static/storefront/icons/pay-store.png" mode="aspectFit" aria-hidden="true" />
                <text class="shop-name">{{ group.name }}</text>
                <text v-if="group.shop" class="shop-tag">已认证</text>
              </button>
            </view>
            <view class="shop-head-right">
              <button class="shop-coupon-link" aria-label="前往领券中心" @tap.stop="openCoupons">领券</button>
              <view v-if="group.shop" class="chevron-gray" aria-hidden="true" @tap="openStore(group.storeId)" />
            </view>
          </view>

          <view
            v-for="item in group.items"
            :key="cartLineKey(item.productId, item.specId)"
            class="cart-row"
            :class="{ 'cart-row--inactive': item.availability === 'sold-out' || item.availability === 'unlisted' }"
          >
            <button
              class="check-hit row-check"
              :disabled="loading || item.availability !== 'available'"
              :aria-pressed="isSelected(item)"
              :aria-label="'选中 ' + item.name"
              @tap="choose([item], !isSelected(item))"
            >
              <view class="check-dot" :class="{ 'check-dot--on': isSelected(item) }" aria-hidden="true">
                <view v-if="isSelected(item)" class="check-mark" />
              </view>
            </button>

            <view class="item-thumb" @tap="openCartItem(item)">
              <ProductCover class="cover-fill" :src="photo(item)" :name="item.name" :emoji-size="52" />
              <view v-if="item.availability === 'sold-out' || item.availability === 'unlisted'" class="thumb-mask">
                <text class="thumb-mask-text">{{ availabilityLabel[item.availability] }}</text>
              </view>
            </view>

            <view class="item-info">
              <view class="item-top">
                <view class="item-title-row">
                  <text class="item-title" @tap="openCartItem(item)">{{ item.name }}</text>
                  <button
                    v-if="managing && (item.availability === 'available' || item.availability === 'unchecked')"
                    class="item-remove"
                    :aria-label="'移除 ' + item.name"
                    @tap="remove(item)"
                  >
                    移除
                  </button>
                </view>
                <text v-if="itemMeta(item)" class="item-spec">{{ itemMeta(item) }}</text>
              </view>

              <!-- 正常可购行 -->
              <view v-if="item.availability === 'available'" class="item-foot">
                <view class="item-prices">
                  <text class="price-yen">¥</text>
                  <text class="price-num">{{ yuan(item.price) }}</text>
                  <text v-if="hasDiscount(item)" class="price-old">¥{{ yuan(item.listPrice || '') }}</text>
                </view>

                <view class="stepper">
                  <button
                    class="step-btn"
                    :aria-label="'减少 ' + item.name + ' 数量'"
                    :disabled="loading || item.quantity <= 1"
                    @tap="change(item, -1)"
                  >
                    −
                  </button>
                  <text class="step-val">{{ item.quantity }}</text>
                  <button
                    class="step-btn"
                    :aria-label="'增加 ' + item.name + ' 数量'"
                    :disabled="loading || item.quantity >= maxQuantity(item)"
                    @tap="change(item, 1)"
                  >
                    +
                  </button>
                </view>
              </view>

              <!-- 库存不足 -->
              <view v-else-if="item.availability === 'insufficient'" class="issue-block">
                <view class="item-foot">
                  <view class="item-prices">
                    <text class="price-yen">¥</text>
                    <text class="price-num">{{ yuan(item.price) }}</text>
                  </view>
                  <text class="qty-locked">原数量 {{ item.quantity }}</text>
                </view>
                <text class="issue-warn">库存不足，当前最多可购 {{ maxQuantity(item) }} 件</text>
                <view class="issue-actions">
                  <button class="issue-btn issue-btn--primary" :disabled="loading" @tap="adjust(item)">
                    调整为 {{ maxQuantity(item) }} 件
                  </button>
                  <button class="issue-btn issue-btn--outline" :disabled="loading" @tap="remove(item)">
                    移除
                  </button>
                </view>
              </view>

              <!-- 未核对 -->
              <view v-else-if="item.availability === 'unchecked'" class="issue-block">
                <text class="issue-muted">{{ availabilityLabel[item.availability] }}</text>
                <view class="issue-actions">
                  <button class="issue-btn issue-btn--primary" :disabled="loading" @tap="load">核对库存</button>
                </view>
              </view>

              <!-- 售罄 / 下架 -->
              <view v-else class="item-foot">
                <text class="issue-muted">该商品{{ availabilityLabel[item.availability] }}</text>
                <button class="issue-btn issue-btn--outline" :disabled="loading" @tap="remove(item)">移除</button>
              </view>
            </view>
          </view>
        </view>

        <view v-if="invalidItems.length" class="cart-card invalid-bar">
          <text class="invalid-bar-text">共有 {{ invalidItems.length }} 件商品已售罄或下架</text>
          <button class="invalid-bar-btn" :disabled="loading" @tap="clearInvalidItems">一键清理</button>
        </view>

        <!-- 优惠明细抽屉组件（隐藏原绿色卡片，保留弹窗能力） -->
        <CheckoutBenefits
          v-model:panel="offerPanel"
          compact
          hide-card
          :items="selectedItems"
          :store-names="storeNames"
          :goods="total"
          :delivery="null"
          :actual="total"
        />

        <!-- 费用明细白卡 -->
        <view class="cart-card fee-card">
          <view class="fee-head">
            <text class="fee-title">费用明细</text>
            <button class="fee-link" @tap="offerPanel = 'details'">
              <text>优惠与说明</text>
              <view class="chevron-gray chevron-gray--sm" aria-hidden="true" />
            </button>
          </view>

          <view class="fee-rows">
            <view class="fee-row">
              <text class="fee-label">商品小计（已选 {{ selectedQuantity }} 件）</text>
              <text class="fee-value">¥{{ total }}</text>
            </view>
            <view v-if="savings" class="fee-row">
              <text class="fee-label">较划线价低</text>
              <text class="fee-discount">- ¥{{ yuan(savings / 100) }}</text>
            </view>
            <view class="fee-row">
              <text class="fee-label">配送费</text>
              <text class="fee-pending">待结算报价</text>
            </view>
          </view>

          <view class="fee-divider" />

          <view class="fee-total-row">
            <text class="fee-total-label">所选商品小计</text>
            <view class="fee-total-price">
              <text class="fee-total-yen">¥</text>
              <text class="fee-total-num">{{ total }}</text>
            </view>
          </view>
        </view>
      </template>

      <!-- 空购物车推荐商品 -->
      <view v-if="!items.length && !error && recommendations.length" class="rec-section">
        <view class="rec-head">
          <text class="rec-title">为你推荐</text>
          <button class="rec-more" @tap="moreRecommendations">
            <text>{{ recommendationPool.length > 2 ? '换一批' : '查看更多' }}</text>
            <text class="rec-more-ico" aria-hidden="true">{{ recommendationPool.length > 2 ? '↻' : '›' }}</text>
          </button>
        </view>
        <view class="rec-grid">
          <view v-for="{ product, cover } in recommendations" :key="product.id" class="cart-card rec-card" @tap="detail(product.id)">
            <view class="rec-media">
              <ProductCover class="cover-fill" :src="cover" :name="product.name" :emoji-size="48" />
            </view>
            <view class="rec-body">
              <text class="rec-name">{{ product.name }}</text>
              <view class="rec-foot">
                <view class="item-prices">
                  <text class="price-yen">¥</text>
                  <text class="price-num">{{ displayPrice(product.price) }}</text>
                  <text v-if="product.list_price && Number(product.list_price) > Number(product.price)" class="price-old">
                    ¥{{ displayPrice(product.list_price) }}
                  </text>
                </view>
                <button class="rec-add-btn" :aria-label="'加入购物车 ' + product.name" @tap.stop="addRecommended(product)">
                  <MarketIcon name="cart-white" :size="24" />
                </button>
              </view>
            </view>
          </view>
        </view>
      </view>

      <view v-if="!items.length && !loading && !error" class="cart-services" aria-label="购物服务">
        <button
          v-for="(service, idx) in services"
          :key="service.label"
          class="cart-srv-cell"
          :class="{ 'cart-srv-cell--sep': idx > 0 }"
          @tap="showService(service)"
        >
          <image class="cart-srv-icon" :src="'/static/storefront/icons/' + service.icon + '.png'" mode="aspectFit" aria-hidden="true" />
          <text class="cart-srv-text">{{ service.label }}</text>
        </button>
      </view>
    </view>

    <!-- 吸底结算栏 -->
    <view v-if="items.length && !error" class="cart-dock ui-fixed">
      <button
        class="dock-select"
        :disabled="loading || !availableItems.length"
        :aria-pressed="allSelected"
        @tap="choose(availableItems, !allSelected)"
      >
        <view class="check-dot" :class="{ 'check-dot--on': allSelected }" aria-hidden="true">
          <view v-if="allSelected" class="check-mark" />
        </view>
        <text class="dock-all">全选</text>
      </button>

      <view class="dock-sep" aria-hidden="true" />

      <view class="dock-summary" @tap="offerPanel = 'details'">
        <view class="dock-total-row">
          <text class="dock-total-label">合计：</text>
          <text class="dock-total-yen">¥</text>
          <text class="dock-total-num">{{ total }}</text>
        </view>
        <view class="dock-sub-row">
          <text class="dock-sub-text">{{ savings ? '已优惠 ¥' + yuan(savings / 100) + ' · 明细' : '共 ' + selectedQuantity + ' 件 · 明细' }}</text>
          <view class="chevron-gray chevron-gray--xs" aria-hidden="true" />
        </view>
      </view>

      <button class="dock-checkout" :disabled="loading || !selectedItems.length" @tap="checkout">
        去结算 ({{ selectedQuantity }})
      </button>
    </view>

    <BottomNav current="cart" home-style :cart-badge="count" />
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import BottomNav from '@/components/BottomNav.vue'
import CheckoutBenefits from '@/components/CheckoutBenefits.vue'
import MarketIcon from '@/components/MarketIcon.vue'
import ProductCover from '@/components/ProductCover.vue'
import { fetchProducts, fetchStore, yuan, type Product, type Store } from '@/services/api'
import { itemPriceComparison, type BenefitsPanel } from '@/services/checkout-benefits'
import { checkoutUrl, MAX_CHECKOUT_PRODUCTS } from '@/services/checkout-entry'
import { isLoggedIn } from '@/services/consumer'
import { displayPrice, orderPreviewProducts, storefrontCover, storefrontPhotos } from '@/services/storefront-media'
import {
  addToCart, availabilityLabel, cartLineKey, cartTotal, getCart, groupCartItems, loadCartStores, refreshCart, removeFromCart,
  setCartQuantity, setCartSelection, MAX_PURCHASE_QUANTITY, type CartItem,
} from '@/services/cart'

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

const farmPhoto = '/static/storefront/sample-farm.jpg'
const services = [
  { label: '本地直供', icon: 'home-srv-store', note: '请在商品详情查看产地与所属店铺。' },
  { label: '产地直发', icon: 'home-srv-truck', note: '配送方式、运费与配送范围以结算页为准。' },
  { label: '新鲜保障', icon: 'home-srv-shield', note: '收到农产品后请及时检查，并按商品说明保存。' },
  { label: '售后服务', icon: 'home-srv-headset', note: '如需售后，可从「我的」进入订单详情查看或提交申请。' },
]

const items = ref<CartItem[]>([])
const stores = ref<Record<string, Store>>({})
const loading = ref(false)
const error = ref(false)
const managing = ref(false)
const signedIn = ref(isLoggedIn())
const offerPanel = ref<BenefitsPanel>('')
const suggested = ref<Product[]>([])
const recommendationOffset = ref(0)

function isSelected(item: CartItem) { return item.availability === 'available' && item.selected !== false }
function maxQuantity(item: CartItem) { return Math.min(item.stock, MAX_PURCHASE_QUANTITY) }

const groups = computed(() => groupCartItems(items.value).map(group => {
  const shop = stores.value[group.storeId]
  const available = group.items.filter(item => item.availability === 'available')
  return {
    ...group, shop, available,
    name: shop?.name || '店铺商品',
    cover: shop ? shop.logo_url || storefrontCover(shop) || farmPhoto : farmPhoto,
    checked: available.length > 0 && available.every(isSelected),
  }
}))

const count = computed(() => items.value.reduce((sum, item) => sum + item.quantity, 0))
watch(count, value => {
  uni.setNavigationBarTitle({ title: value ? '购物车（' + (value > 99 ? '99+' : value) + '）' : '购物车' })
})
const availableItems = computed(() => items.value.filter(item => item.availability === 'available'))
const invalidItems = computed(() => items.value.filter(item => item.availability === 'sold-out' || item.availability === 'unlisted'))
const selectedItems = computed(() => availableItems.value.filter(isSelected))
const selectedQuantity = computed(() => selectedItems.value.reduce((sum, item) => sum + item.quantity, 0))
const allSelected = computed(() => availableItems.value.length > 0 && availableItems.value.every(isSelected))
const total = computed(() => cartTotal(selectedItems.value))
const savings = computed(() => itemPriceComparison(selectedItems.value).savings)
const storeNames = computed(() => Object.fromEntries(Object.values(stores.value).map(store => [store.id, store.name])))

const recommendationPool = computed(() => {
  const inCart = new Set(items.value.map(item => item.productId))
  return orderPreviewProducts(suggested.value).filter(product => product.stock_quantity > 0 && !inCart.has(product.id))
})
const recommendations = computed(() => {
  const pool = recommendationPool.value
  if (!pool.length) return []
  const start = recommendationOffset.value % pool.length
  return [...pool.slice(start), ...pool.slice(0, start)].slice(0, 2).map(product => ({
    product, cover: storefrontPhotos(product)[0],
  }))
})

function hasDiscount(item: CartItem) { return !!item.listPrice && Number(item.listPrice) > Number(item.price) }
function photo(item: CartItem) { return storefrontPhotos({ id: item.productId, image_url: item.imageUrl })[0] }
function itemMeta(item: CartItem) { return [item.specLabel, item.unit, item.origin].filter(Boolean).join(' · ') }

async function load() {
  if (loading.value) return
  loading.value = true
  error.value = false
  items.value = getCart()
  try {
    items.value = await refreshCart()
    if (!items.value.length) managing.value = false
    void loadCartStores(items.value).then(result => { stores.value = { ...stores.value, ...result } })
  } catch {
    error.value = true
  } finally {
    loading.value = false
  }
}

function loadDiscovery() {
  void fetchProducts({ limit: 24 }).then(result => { suggested.value = result.items }).catch(() => {})
}

async function updateCart(operation: () => Promise<CartItem[]>) {
  if (loading.value) return
  loading.value = true
  try {
    items.value = await operation()
    if (!items.value.length) managing.value = false
  }
  catch { uni.showToast({ title: '购物车更新失败，请重试', icon: 'none' }) }
  finally { loading.value = false }
}
function change(item: CartItem, delta: number) { return updateCart(() => setCartQuantity(item.productId, item.quantity + delta, item.specId)) }
function adjust(item: CartItem) {
  if (item.availability === 'insufficient') return updateCart(() => setCartQuantity(item.productId, maxQuantity(item), item.specId))
}
function remove(item: CartItem) { return updateCart(() => removeFromCart(item.productId, item.specId)) }
async function clearInvalidItems() {
  const targets = invalidItems.value.map(item => ({ productId: item.productId, specId: item.specId }))
  if (!targets.length || loading.value) return
  await updateCart(async () => {
    let latest = getCart()
    for (const target of targets) latest = await removeFromCart(target.productId, target.specId)
    return latest
  })
  uni.showToast({ title: '已清理失效商品', icon: 'success' })
}
function openCoupons() { uni.navigateTo({ url: '/pages/coupons/center' }) }
function choose(lines: CartItem[], selected: boolean) {
  return updateCart(() => setCartSelection(lines.map(item => ({ productId: item.productId, specId: item.specId })), selected))
}

function addRecommended(product: Product) {
  const activeSpecs = (product.specs || []).filter(s => s.is_active)
  if (activeSpecs.length > 0) {
    uni.showToast({ title: '请先选择商品规格', icon: 'none' })
    detail(product.id)
    return
  }
  return updateCart(async () => {
    if (!await addToCart(product)) {
      uni.showToast({ title: '该商品暂时无货', icon: 'none' })
      return getCart()
    }
    if (!stores.value[product.store_id]) {
      void fetchStore(product.store_id).then(store => { stores.value[store.id] = store }).catch(() => {})
    }
    uni.showToast({ title: '已加入购物车', icon: 'success' })
    return getCart()
  })
}

function moreRecommendations() {
  if (recommendationPool.value.length > 2) recommendationOffset.value += 2
  else uni.navigateTo({ url: '/pages/category/index' })
}

function browse() { uni.reLaunch({ url: '/pages/index/index' }) }
function detail(id: string) { uni.navigateTo({ url: '/pages/product/detail?id=' + encodeURIComponent(id) }) }
function openCartItem(item: CartItem) {
  uni.navigateTo({ url: '/pages/product/detail?id=' + encodeURIComponent(item.productId) + '&from=cart' })
}
function openStore(id: string) { uni.navigateTo({ url: '/pages/store/detail?id=' + encodeURIComponent(id) }) }
function showService(service: typeof services[number]) {
  uni.showModal({ title: service.label, content: service.note, showCancel: false })
}
function openLogin() { uni.navigateTo({ url: '/pages/auth/login' }) }

function checkout() {
  if (!selectedItems.value.length || loading.value || error.value) return
  if (selectedItems.value.length > MAX_CHECKOUT_PRODUCTS) {
    uni.showToast({ title: '每次最多结算 ' + MAX_CHECKOUT_PRODUCTS + ' 种商品', icon: 'none' })
    return
  }
  uni.navigateTo({
    url: checkoutUrl({ mode: 'cart', productIds: selectedItems.value.map(item => cartLineKey(item.productId, item.specId)) }),
  })
}

onLoad(loadDiscovery)
onShow(() => {
  signedIn.value = isLoggedIn()
  void load()
})
</script>

<style scoped src="./cart.css"></style>
