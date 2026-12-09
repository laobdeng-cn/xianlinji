<template>
  <view class="history-page">
    <view class="hist-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="hist-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="hist-nav-back" aria-label="返回" @tap="goBack">
          <view class="hist-back-chevron" aria-hidden="true" />
        </button>
        <text class="hist-nav-title" role="heading">浏览记录</text>
        <view class="hist-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="history-body">
      <!-- 顶部三栏工具白卡 -->
      <view class="hist-tools">
        <view class="tool current">
          <image class="tool-icon" src="/static/storefront/icons/hist-clock-red.svg" mode="aspectFit" aria-hidden="true" />
          <text class="tool-label">浏览记录</text>
          <view class="tool-indicator" aria-hidden="true" />
        </view>
        <button class="tool tool--sep" @tap="openFavorites">
          <image class="tool-icon" src="/static/storefront/icons/hist-heart-gray.svg" mode="aspectFit" aria-hidden="true" />
          <text class="tool-label">商品收藏</text>
        </button>
        <button class="tool tool--sep tool-clear" :disabled="!records.length || editing" @tap="confirmClear">
          <image class="tool-icon" src="/static/storefront/icons/hist-trash-gray.svg" mode="aspectFit" aria-hidden="true" />
          <text class="tool-label">清空记录</text>
        </button>
      </view>

      <!-- 统计行 + 仅看在售自定义开关 -->
      <view class="hist-summary">
        <text class="summary-count">
          {{
            onlyAvailable && visibleCount !== records.length
              ? `共 ${records.length} 条 · 在售 ${visibleCount} 条`
              : `共 ${records.length} 条浏览记录`
          }}
        </text>
        <view
          class="sale-filter"
          role="switch"
          :aria-checked="onlyAvailable"
          aria-label="仅看在售"
          @tap="toggleOnlyAvailable"
        >
          <text class="sale-filter-label">仅看在售</text>
          <view class="hist-switch" :class="{ checked: onlyAvailable }">
            <view class="hist-switch-thumb" />
          </view>
        </view>
      </view>

      <!-- 按日期分组白卡列表 -->
      <view v-if="groups.length" class="group-stack">
        <view v-for="(group, index) in groups" :key="group.key" class="hist-group-card">
          <button
            class="group-heading"
            :aria-expanded="!collapsed.includes(group.key)"
            @tap="toggleGroup(group.key)"
          >
            <image
              class="calendar-icon"
              :src="index === 0 ? '/static/storefront/icons/hist-calendar-red.svg' : '/static/storefront/icons/hist-calendar-gray.svg'"
              mode="aspectFit"
              aria-hidden="true"
            />
            <text class="group-date">{{ group.label }}</text>
            <text class="group-count">({{ group.items.length }})</text>
            <view class="group-chevron" :class="{ collapsed: collapsed.includes(group.key) }" aria-hidden="true" />
          </button>

          <view v-if="!collapsed.includes(group.key)" class="record-grid">
            <view v-for="item in group.items" :key="item.id" class="record-card" @tap="openProduct(item)">
              <view class="record-photo" :class="{ 'record-photo--inactive': item.status !== 'available' }">
                <ProductCover class="record-cover" :src="item.image" :name="item.name" :emoji-size="62" />

                <button
                  v-if="item.storeId || item.sample"
                  class="store-link"
                  :aria-label="'进入' + item.storeName"
                  @tap.stop="openStore(item)"
                >
                  <image class="store-link-icon" src="/static/storefront/icons/hist-store-white.svg" mode="aspectFit" aria-hidden="true" />
                  <text class="store-link-name">{{ item.storeName }}</text>
                </button>

                <button
                  class="record-menu"
                  :aria-label="'管理浏览记录 ' + item.name"
                  @tap.stop="showActions(item)"
                >
                  •••
                </button>

                <text v-if="item.status !== 'available'" class="stock-tag" :class="item.status">
                  {{ item.status === 'sold-out' ? '已售罄' : '已下架' }}
                </text>
              </view>

              <view class="record-copy">
                <text class="record-title">{{ item.name }}</text>
                <view v-if="item.tags.length" class="record-tags">
                  <text v-for="(tag, tagIndex) in item.tags.slice(0, 2)" :key="tagIndex" class="record-tag">{{ tag }}</text>
                </view>
                <view class="record-bottom">
                  <view class="prices">
                    <view v-if="item.price" class="price-main">
                      <text class="price-yen">¥</text>
                      <text class="price-num">{{ yuan(item.price) }}</text>
                    </view>
                    <text v-if="Number(item.listPrice) > Number(item.price)" class="old-price">
                      ¥{{ yuan(item.listPrice || '') }}
                    </text>
                  </view>
                  <button
                    class="add-cart"
                    :disabled="item.status !== 'available' || adding.includes(item.id)"
                    :aria-label="'加入购物车 ' + item.name"
                    @tap.stop="addProduct(item)"
                  >
                    <image class="add-cart-icon" src="/static/storefront/icons/fav-cart-white.svg" mode="aspectFit" aria-hidden="true" />
                  </button>
                </view>
              </view>
            </view>
          </view>
        </view>
      </view>

      <!-- 空态 / 加载态 / 错误态 -->
      <view v-else class="hist-empty" role="status">
        <view class="empty-circle" aria-hidden="true">
          <image class="empty-icon" src="/static/storefront/icons/member-clock-gray.svg" mode="aspectFit" />
        </view>
        <text class="empty-title">
          {{ loading ? '正在加载浏览记录…' : loadError || (records.length ? '暂无在售商品的浏览记录' : '暂无浏览记录') }}
        </text>
        <text v-if="!loading && !loadError" class="empty-note">
          {{ records.length ? '关闭「仅看在售」可查看全部历史足迹。' : '浏览过的应季好物会自动记录在这里。' }}
        </text>
        <button v-if="loadError" class="hist-outline empty-btn" @tap="reload">重新加载</button>
        <button v-else-if="!loading" class="hist-primary empty-btn" @tap="records.length ? (onlyAvailable = false) : browse()">
          {{ records.length ? '查看全部记录' : '去首页逛逛' }}
        </button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow, onUnload } from '@dcloudio/uni-app'
import ProductCover from '@/components/ProductCover.vue'
import { CatalogApiError, fetchProduct, yuan } from '@/services/api'
import { currentProductFields, readBrowsingHistory, saveBrowsingHistory, type BrowsingRecord } from '@/services/browsing-history'
import { addToCart } from '@/services/cart'
import { token } from '@/services/consumer'
import { clearRemoteHistory, fetchLibrary, libraryError, saveLibraryItem } from '@/services/consumer-library'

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

const records = ref<BrowsingRecord[]>([])
const loading = ref(false)
const loadError = ref('')
const editing = ref(false)
const onlyAvailable = ref(false)
const collapsed = ref<string[]>([])
const adding = ref<string[]>([])
let refreshId = 0

function dayKey(date: Date) {
  return [date.getFullYear(), date.getMonth() + 1, date.getDate()].join('-')
}

const groups = computed(() => {
  const today = new Date()
  const yesterday = new Date(today)
  yesterday.setDate(yesterday.getDate() - 1)
  const byDay = new Map<string, { key: string; label: string; items: BrowsingRecord[] }>()
  for (const item of records.value) {
    if (onlyAvailable.value && item.status !== 'available') continue
    const date = new Date(item.visitedAt)
    const key = dayKey(date)
    const dayLabel = date.getFullYear() === today.getFullYear() ? '' : date.getFullYear() + '年'
    const relative = key === dayKey(today) ? '今天 ' : key === dayKey(yesterday) ? '昨天 ' : ''
    if (!byDay.has(key)) {
      byDay.set(key, { key, label: relative + dayLabel + (date.getMonth() + 1) + '月' + date.getDate() + '日', items: [] })
    }
    byDay.get(key)?.items.push(item)
  }
  return [...byDay.values()]
})

const visibleCount = computed(() => groups.value.reduce((sum, group) => sum + group.items.length, 0))

function toast(title: string) {
  uni.showToast({ title, icon: 'none' })
}

function toggleOnlyAvailable() {
  onlyAvailable.value = !onlyAvailable.value
}

function toggleGroup(key: string) {
  collapsed.value = collapsed.value.includes(key)
    ? collapsed.value.filter(item => item !== key)
    : [...collapsed.value, key]
}

function openFavorites() {
  uni.navigateTo({ url: '/pages/mine/favorites' })
}

function browse() {
  uni.reLaunch({ url: '/pages/index/index' })
}

function openProduct(item: BrowsingRecord) {
  if (item.sample) return toast('这条记录用于界面演示')
  if (item.status === 'unlisted') return toast('商品已下架')
  uni.navigateTo({ url: '/pages/product/detail?id=' + encodeURIComponent(item.id) })
}

function openStore(item: BrowsingRecord) {
  if (item.sample) return toast('这条记录用于界面演示')
  uni.navigateTo({ url: '/pages/store/detail?id=' + encodeURIComponent(item.storeId) })
}

async function updateHistory(removed?: string) {
  if (editing.value) return
  const access = token()
  const next = removed ? records.value.filter(record => record.id !== removed) : []
  editing.value = true
  try {
    if (access) {
      if (removed) await saveLibraryItem('history', removed, false)
      else await clearRemoteHistory()
      if (access === token()) await reload()
    } else {
      saveBrowsingHistory(next)
      records.value = next
    }
    toast(removed ? '已删除该条记录' : '已清空浏览记录')
  } catch (reason) {
    toast(libraryError(reason))
  } finally {
    editing.value = false
  }
}

function confirmClear() {
  if (!records.value.length || editing.value) return
  uni.showModal({
    title: '清空浏览记录',
    content: token() ? '将清空当前账号的商品浏览记录。' : '将清空这台设备上的商品浏览记录。',
    confirmText: '清空',
    confirmColor: '#DC2430',
    success: result => {
      if (result.confirm) void updateHistory()
    },
  })
}

function showActions(item: BrowsingRecord) {
  uni.showActionSheet({
    itemList: ['删除这条记录'],
    success: () => {
      void updateHistory(item.id)
    },
  })
}

function updateProduct(id: string, fields: Partial<BrowsingRecord>) {
  records.value = records.value.map(record => (record.id === id ? { ...record, ...fields } : record))
}

async function refreshAvailability() {
  const current = ++refreshId
  const ids = records.value.filter(item => !item.sample).map(item => item.id)
  for (let index = 0; index < ids.length && current === refreshId; index += 6) {
    await Promise.all(
      ids.slice(index, index + 6).map(async id => {
        try {
          const product = await fetchProduct(id)
          if (current === refreshId) updateProduct(id, currentProductFields(product))
        } catch (reason) {
          if (current === refreshId && reason instanceof CatalogApiError && reason.status === 404) {
            updateProduct(id, { status: 'unlisted' })
          }
        }
      }),
    )
  }
}

async function addProduct(item: BrowsingRecord) {
  if (item.sample) return toast('这条记录用于界面演示')
  if (adding.value.includes(item.id)) return
  adding.value = [...adding.value, item.id]
  try {
    const product = await fetchProduct(item.id)
    updateProduct(item.id, currentProductFields(product))
    if (await addToCart(product)) uni.showToast({ title: '已加入购物车', icon: 'success' })
    else toast('商品已售罄')
  } catch (reason) {
    if (reason instanceof CatalogApiError && reason.status === 404) {
      updateProduct(item.id, { status: 'unlisted' })
      toast('商品已下架')
    } else {
      toast('加入购物车失败，请重试')
    }
  } finally {
    adding.value = adding.value.filter(id => id !== item.id)
  }
}

async function reload() {
  const current = ++refreshId
  const access = token()
  loadError.value = ''
  if (!access) {
    loading.value = false
    records.value = readBrowsingHistory()
    void refreshAvailability()
    return
  }
  loading.value = true
  records.value = []
  try {
    const page = await fetchLibrary('history')
    if (current !== refreshId || access !== token()) return
    records.value = page.items.map(item => ({
      id: item.id,
      storeId: item.store?.id ?? '',
      storeName: item.store?.name ?? '',
      visitedAt: Date.parse(item.saved_at),
      ...(item.product
        ? currentProductFields(item.product)
        : { name: item.label, image: '', price: '', tags: [], status: 'unlisted' as const }),
    }))
  } catch (reason) {
    if (current === refreshId && access === token()) loadError.value = libraryError(reason)
  } finally {
    if (current === refreshId) loading.value = false
  }
}

onShow(() => {
  void reload()
})
onUnload(() => {
  refreshId++
})
</script>

<style scoped src="./history.css"></style>
