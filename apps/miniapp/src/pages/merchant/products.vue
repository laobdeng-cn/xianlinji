<template>
  <view class="m-prod-page ui-page">
    <AccountPageHeader title="商品实时快管" />

    <view class="sticky-bar">
      <view class="search-row">
        <input
          v-model="keyword"
          class="search-input"
          placeholder="搜索商品名称"
          confirm-type="search"
          @confirm="load"
        />
        <button class="search-btn" @tap="load">搜索</button>
      </view>

      <view class="tabs">
        <button
          v-for="tab in filterTabs"
          :key="tab.key"
          class="tab-pill"
          :class="{ active: activeFilter === tab.key }"
          @tap="setFilter(tab.key)"
        >
          {{ tab.label }}
        </button>
      </view>
    </view>

    <view class="prod-list">
      <view v-if="loading && !products.length" class="empty-box">正在加载商品列表…</view>
      <view v-else-if="!visibleProducts.length" class="empty-card-box">
        <image class="empty-art" src="/static/storefront/merchant/empty-basket.jpg" mode="aspectFit" aria-hidden="true" />
        <text class="empty-title">当前筛选下暂无商品</text>
        <text class="empty-sub">可切换筛选标签或清除关键词查看全部货品</text>
      </view>

      <view v-for="item in visibleProducts" :key="item.id" class="prod-card">
        <view class="prod-main">
          <view class="prod-thumb">
            <ProductCover :src="coverUrl(item)" :name="item.name" :emoji-size="40" style="display:block;width:100%;height:100%" />
          </view>
          <view class="prod-info">
            <view class="prod-title-row">
              <text class="prod-name">{{ item.name }}</text>
              <text class="state-badge" :class="item.status">
                {{ item.status === 'on_sale' ? '在售' : item.status === 'off_sale' ? '已下架' : '草稿' }}
              </text>
            </view>
            <text class="prod-sku">规格单位：{{ item.unit }} · SKU {{ item.sku }}</text>
            <view class="prod-metrics">
              <text class="prod-price">¥{{ yuan(item.price) }}</text>
              <text class="prod-stock" :class="{ low: item.stock_quantity <= 5 }">
                库存 {{ item.stock_quantity }}
              </text>
              <text v-if="item.review_status !== 'approved'" class="review-pill">
                {{ reviewText(item.review_status) }}
              </text>
            </view>
          </view>
        </view>

        <view class="prod-actions">
          <button
            class="act-btn"
            :disabled="busyId === item.id || item.review_status === 'pending'"
            @tap="toggleStatus(item)"
          >
            {{ item.status === 'on_sale' ? '一键下架' : '一键上架' }}
          </button>
          <button
            class="act-btn warn"
            :disabled="busyId === item.id || item.stock_quantity === 0"
            @tap="markSoldOut(item)"
          >
            瞬时估清
          </button>
          <button class="act-btn primary" :disabled="busyId === item.id" @tap="openEditor(item)">
            改价 / 库存
          </button>
        </view>
      </view>
      <button
        v-if="products.length < productTotal"
        class="load-more-btn"
        :disabled="loadingMore"
        @tap="loadMore"
      >
        {{ loadingMore ? '加载中…' : `加载更多（已展示 ${products.length} / ${productTotal}）` }}
      </button>
    </view>

    <!-- 快捷编辑弹窗 -->
    <view v-if="editing" class="sheet-mask" @tap="closeEditor">
      <view class="sheet-panel" @tap.stop>
        <view class="sheet-head">
          <text class="sheet-title">实时快改 · {{ editing.name }}</text>
          <button class="sheet-close" @tap="closeEditor">关闭</button>
        </view>
        <text class="sheet-tip">降价、调库存与 ±20% 内调价即时生效；仅提交实际修改的字段，库存修改自动开启并发版本校验防超卖。</text>

        <view v-if="loadingSpecs" class="spec-loading">正在读取多规格信息…</view>

        <!-- 多规格编辑区 -->
        <view v-else-if="editSpecs.length" class="spec-editor-list">
          <view v-for="sp in editSpecs" :key="sp.spec_id" class="spec-editor-row">
            <text class="spec-editor-label">{{ sp.label }}（{{ sp.unit }}）</text>
            <view class="spec-editor-inputs">
              <view class="mini-field">
                <text class="mini-label">价格 ¥</text>
                <input v-model="sp.price" class="mini-input" type="digit" />
              </view>
              <view class="mini-field">
                <text class="mini-label">库存</text>
                <input v-model="sp.stock" class="mini-input" type="number" />
              </view>
            </view>
          </view>
        </view>

        <!-- 单规格编辑区 -->
        <view v-else class="single-editor">
          <view class="field-row">
            <text class="field-label">当前售价（元）</text>
            <input v-model="editPrice" class="field-input" type="digit" placeholder="输入价格" />
          </view>
          <view class="field-row">
            <text class="field-label">当前库存（份）</text>
            <input v-model="editStock" class="field-input" type="number" placeholder="输入库存" />
          </view>
        </view>

        <view class="photo-row">
          <button class="photo-btn" :disabled="saving" @tap="pickAndUploadPhoto">
            拍照 / 相册更换主图
          </button>
          <text class="photo-note">换图后将进入平台快速复审</text>
        </view>

        <text v-if="editError" class="edit-error">{{ editError }}</text>

        <button class="save-btn" :disabled="saving || loadingSpecs" @tap="saveEdit">
          {{ saving ? '保存中…' : '立即生效保存' }}
        </button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onPullDownRefresh, onShow } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import ProductCover from '@/components/ProductCover.vue'
import { API_BASE, yuan } from '@/services/api'
import { storefrontPhotos } from '@/services/storefront-media'
import {
  clearMerchantSession,
  fetchMerchantProducts,
  fetchMerchantProductSpecs,
  hasMerchantSession,
  MerchantApiError,
  quickUpdateMerchantProduct,
  uploadMerchantProductImage,
  type MerchantProductItem,
} from '@/services/merchant'

type FilterKey = 'all' | 'on_sale' | 'off_sale' | 'low_stock'

const filterTabs: { key: FilterKey; label: string }[] = [
  { key: 'all', label: '全部' },
  { key: 'on_sale', label: '在售中' },
  { key: 'off_sale', label: '已下架' },
  { key: 'low_stock', label: '低库存' },
]

const activeFilter = ref<FilterKey>('all')
const keyword = ref('')
const loading = ref(false)
const loadingMore = ref(false)
const busyId = ref('')
const products = ref<MerchantProductItem[]>([])
const productTotal = ref(0)
const PRODUCT_PAGE_SIZE = 50

const editing = ref<MerchantProductItem | null>(null)
const loadingSpecs = ref(false)
const editPrice = ref('')
const editStock = ref('')
const origPrice = ref('')
const origStock = ref(0)
const editSpecs = ref<
  { spec_id: string; label: string; unit: string; price: string; stock: string; origPrice: string; origStock: number }[]
>([])
const saving = ref(false)
const editError = ref('')

const visibleProducts = computed(() => {
  if (activeFilter.value === 'low_stock') {
    return products.value.filter(p => p.status === 'on_sale' && p.stock_quantity <= 5)
  }
  return products.value
})

function coverUrl(item: MerchantProductItem): string | null {
  if (item.image_url) {
    return item.image_url.startsWith('http') ? item.image_url : API_BASE + item.image_url
  }
  return storefrontPhotos({ id: item.id, image_url: null, image_urls: [] })[0] || null
}

function reviewText(st: string) {
  if (st === 'pending') return '审核中'
  if (st === 'rejected') return '审核驳回'
  return '待提审'
}

function setFilter(key: FilterKey) {
  activeFilter.value = key
  void load()
}

async function load() {
  if (!hasMerchantSession()) {
    uni.redirectTo({ url: '/pages/merchant/login' })
    return
  }
  loading.value = true
  try {
    const statusParam = activeFilter.value === 'on_sale' || activeFilter.value === 'off_sale'
      ? activeFilter.value
      : undefined
    const res = await fetchMerchantProducts({ status: statusParam, q: keyword.value, limit: PRODUCT_PAGE_SIZE, offset: 0 })
    products.value = res.items
    productTotal.value = res.total
  } catch (err) {
    if (err instanceof MerchantApiError && err.status === 401) {
      clearMerchantSession()
      uni.redirectTo({ url: '/pages/merchant/login' })
      return
    }
    if (err instanceof MerchantApiError && err.status === 403) {
      uni.showToast({ title: err.message || '当前角色无权访问商品管理模块', icon: 'none', duration: 2400 })
      setTimeout(() => uni.redirectTo({ url: '/pages/merchant/index' }), 900)
      return
    }
    uni.showToast({ title: err instanceof Error ? err.message : '加载商品失败', icon: 'none' })
  } finally {
    loading.value = false
  }
}

async function loadMore() {
  if (loading.value || loadingMore.value) return
  loadingMore.value = true
  try {
    const statusParam = activeFilter.value === 'on_sale' || activeFilter.value === 'off_sale'
      ? activeFilter.value
      : undefined
    const res = await fetchMerchantProducts({
      status: statusParam,
      q: keyword.value,
      limit: PRODUCT_PAGE_SIZE,
      offset: products.value.length,
    })
    products.value = [...products.value, ...res.items]
    productTotal.value = res.total
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '加载更多失败', icon: 'none' })
  } finally {
    loadingMore.value = false
  }
}

async function toggleStatus(item: MerchantProductItem) {
  if (busyId.value) return
  const target = item.status === 'on_sale' ? 'off_sale' : 'on_sale'
  busyId.value = item.id
  try {
    const updated = await quickUpdateMerchantProduct(item.id, {
      status: target,
      reason: target === 'on_sale' ? '小程序商家端一键上架' : '小程序商家端一键下架',
    })
    const idx = products.value.findIndex(p => p.id === item.id)
    if (idx >= 0) products.value[idx] = updated
    uni.showToast({ title: target === 'on_sale' ? '已实时上架' : '已实时下架', icon: 'success' })
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '状态切换失败', icon: 'none', duration: 2600 })
  } finally {
    busyId.value = ''
  }
}

async function markSoldOut(item: MerchantProductItem) {
  if (busyId.value) return
  busyId.value = item.id
  try {
    const specs = await fetchMerchantProductSpecs(item.id)
    const updated = specs.length
      ? await quickUpdateMerchantProduct(item.id, {
          specs: specs.map(s => ({
            spec_id: s.id,
            stock_quantity: 0,
            expected_stock_quantity: s.stock_quantity,
          })),
          reason: '小程序商家端瞬时估清',
        })
      : await quickUpdateMerchantProduct(item.id, {
          stock_quantity: 0,
          expected_stock_quantity: item.stock_quantity,
          reason: '小程序商家端瞬时估清',
        })
    const idx = products.value.findIndex(p => p.id === item.id)
    if (idx >= 0) products.value[idx] = updated
    uni.showToast({ title: '已实时估清库存', icon: 'success' })
  } catch (err) {
    if (err instanceof MerchantApiError && err.status === 409) {
      uni.showToast({ title: '库存刚发生变动，已自动刷新最新库存，请再次确认估清', icon: 'none', duration: 2800 })
      void load()
    } else {
      uni.showToast({ title: err instanceof Error ? err.message : '估清失败', icon: 'none', duration: 2600 })
    }
  } finally {
    busyId.value = ''
  }
}

async function openEditor(item: MerchantProductItem) {
  editing.value = item
  const normalizedPrice = Number(item.price).toFixed(2)
  editPrice.value = normalizedPrice
  origPrice.value = normalizedPrice
  editStock.value = String(item.stock_quantity)
  origStock.value = item.stock_quantity
  editSpecs.value = []
  editError.value = ''
  loadingSpecs.value = true
  try {
    const specs = await fetchMerchantProductSpecs(item.id)
    editSpecs.value = specs.map(s => {
      const spPrice = Number(s.price).toFixed(2)
      return {
        spec_id: s.id,
        label: s.label,
        unit: s.unit,
        price: spPrice,
        stock: String(s.stock_quantity),
        origPrice: spPrice,
        origStock: s.stock_quantity,
      }
    })
  } catch {
    editSpecs.value = []
  } finally {
    loadingSpecs.value = false
  }
}

function closeEditor() {
  if (saving.value) return
  editing.value = null
}

async function refreshEditingSnapshot(productId: string) {
  try {
    await load()
    const fresh = products.value.find(p => p.id === productId)
    if (fresh) {
      editing.value = fresh
      const freshPrice = Number(fresh.price).toFixed(2)
      origPrice.value = freshPrice
      origStock.value = fresh.stock_quantity
      editStock.value = String(fresh.stock_quantity)
      if (editSpecs.value.length) {
        const specs = await fetchMerchantProductSpecs(fresh.id)
        const byId = new Map(specs.map(s => [s.id, s]))
        editSpecs.value = editSpecs.value.map(row => {
          const latest = byId.get(row.spec_id)
          if (!latest) return row
          return {
            ...row,
            origPrice: Number(latest.price).toFixed(2),
            origStock: latest.stock_quantity,
            stock: String(latest.stock_quantity),
          }
        })
      }
    }
  } catch {
    // keep current error message visible
  }
}

async function saveEdit() {
  if (!editing.value || saving.value) return
  editError.value = ''
  saving.value = true
  const targetId = editing.value.id
  try {
    let updated: MerchantProductItem | null = null
    if (editSpecs.value.length) {
      const specsPayload: {
        spec_id: string
        price?: string
        stock_quantity?: number
        expected_stock_quantity?: number
      }[] = []
      for (const sp of editSpecs.value) {
        const pNum = Number(sp.price)
        const sNum = Number(sp.stock)
        if (!Number.isFinite(pNum) || pNum <= 0) throw new Error(`规格【${sp.label}】价格无效`)
        if (!Number.isInteger(sNum) || sNum < 0) throw new Error(`规格【${sp.label}】库存须为非负整数`)
        const priceStr = pNum.toFixed(2)
        const priceChanged = priceStr !== sp.origPrice
        const stockChanged = sNum !== sp.origStock
        if (!priceChanged && !stockChanged) continue
        const patch: {
          spec_id: string
          price?: string
          stock_quantity?: number
          expected_stock_quantity?: number
        } = { spec_id: sp.spec_id }
        if (priceChanged) patch.price = priceStr
        if (stockChanged) {
          patch.stock_quantity = sNum
          patch.expected_stock_quantity = sp.origStock
        }
        specsPayload.push(patch)
      }
      if (!specsPayload.length) {
        uni.showToast({ title: '未检测到价格或库存变动', icon: 'none' })
        editing.value = null
        return
      }
      updated = await quickUpdateMerchantProduct(targetId, {
        specs: specsPayload,
        reason: '小程序商家端实时修改多规格价格与库存',
      })
    } else {
      const pNum = Number(editPrice.value)
      const sNum = Number(editStock.value)
      if (!Number.isFinite(pNum) || pNum <= 0) throw new Error('请输入有效售价')
      if (!Number.isInteger(sNum) || sNum < 0) throw new Error('库存须为非负整数')
      const priceStr = pNum.toFixed(2)
      const priceChanged = priceStr !== origPrice.value
      const stockChanged = sNum !== origStock.value
      if (!priceChanged && !stockChanged) {
        uni.showToast({ title: '未检测到价格或库存变动', icon: 'none' })
        editing.value = null
        return
      }
      const payload: {
        price?: string
        stock_quantity?: number
        expected_stock_quantity?: number
        reason: string
      } = {
        reason: priceChanged && stockChanged
          ? '小程序商家端实时改价改库存'
          : priceChanged
            ? '小程序商家端实时改价'
            : '小程序商家端实时调库存',
      }
      if (priceChanged) payload.price = priceStr
      if (stockChanged) {
        payload.stock_quantity = sNum
        payload.expected_stock_quantity = origStock.value
      }
      updated = await quickUpdateMerchantProduct(targetId, payload)
    }
    if (updated) {
      const idx = products.value.findIndex(p => p.id === updated!.id)
      if (idx >= 0) products.value[idx] = updated
    }
    editing.value = null
    uni.showToast({ title: '修改已实时生效', icon: 'success' })
  } catch (err) {
    const msg = err instanceof Error ? err.message : '保存失败'
    editError.value = msg
    if (err instanceof MerchantApiError && err.status === 409 && msg.includes('库存已变动')) {
      await refreshEditingSnapshot(targetId)
      editError.value = `${msg}（已为您刷新最新库存，请核对后再次保存）`
    }
  } finally {
    saving.value = false
  }
}

function pickAndUploadPhoto() {
  if (!editing.value || saving.value) return
  const targetId = editing.value.id
  uni.chooseImage({
    count: 1,
    sizeType: ['compressed'],
    sourceType: ['camera', 'album'],
    success: async res => {
      const path = res.tempFilePaths?.[0]
      if (!path) return
      saving.value = true
      editError.value = ''
      try {
        const updated = await uploadMerchantProductImage(targetId, path)
        const idx = products.value.findIndex(p => p.id === updated.id)
        if (idx >= 0) products.value[idx] = updated
        editing.value = updated
        uni.showToast({ title: '主图已更新', icon: 'success' })
      } catch (err) {
        editError.value = err instanceof Error ? err.message : '图片上传失败'
      } finally {
        saving.value = false
      }
    },
  })
}

onLoad(opts => {
  const f = String(opts?.filter || '')
  if (f === 'on_sale' || f === 'off_sale' || f === 'low_stock' || f === 'all') {
    activeFilter.value = f
  }
})
onShow(() => {
  void load()
})
onPullDownRefresh(async () => {
  await load()
  uni.stopPullDownRefresh()
})
</script>

<style scoped>
.m-prod-page {
  min-height: 100vh;
  background: #f5f5f7;
  padding-bottom: calc(32px + env(safe-area-inset-bottom, 0px));
}
.sticky-bar {
  position: relative;
  z-index: 10;
  background: #f5f5f7;
  padding: 8px 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.search-row {
  display: flex;
  gap: 8px;
}
.search-input {
  flex: 1;
  height: 36px;
  padding: 0 12px;
  border-radius: 999px;
  background: #ffffff;
  border: 1px solid #e4e4e7;
  font-size: 13.5px;
}
.search-btn {
  margin: 0;
  flex: none;
  height: 36px;
  line-height: 36px;
  padding: 0 18px;
  border-radius: 999px;
  background: linear-gradient(90deg, #e83844 0%, #d92431 100%);
  color: #ffffff;
  font-size: 13px;
  font-weight: 700;
}
.search-btn::after {
  border: 0;
}
.tabs {
  display: flex;
  gap: 6px;
}
.tab-pill {
  margin: 0;
  flex: 1;
  height: 30px;
  line-height: 28px;
  padding: 0 6px;
  border-radius: 999px;
  background: #ffffff;
  border: 1px solid #ececf0;
  color: #666666;
  font-size: 12px;
  font-weight: 600;
}
.tab-pill::after {
  border: 0;
}
.tab-pill.active {
  background: #dc2430;
  border-color: #dc2430;
  color: #ffffff;
}
.prod-list {
  padding: 4px 12px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.empty-box {
  padding: 40px 16px;
  text-align: center;
  color: #71717a;
  font-size: 13.5px;
}
.empty-card-box {
  padding: 32px 20px;
  border-radius: 16px;
  background: #ffffff;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.025);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  text-align: center;
}
.empty-art {
  width: 112px;
  height: 112px;
  display: block;
}
.empty-title {
  font-size: 14.5px;
  font-weight: 700;
  color: #1a1a1a;
}
.empty-sub {
  font-size: 12px;
  color: #8c8c8c;
}
.prod-card {
  background: #ffffff;
  border-radius: 16px;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.025);
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.prod-main {
  display: flex;
  gap: 10px;
}
.prod-thumb {
  width: 66px;
  height: 66px;
  border-radius: 10px;
  overflow: hidden;
  flex: none;
  background: #f4f4f5;
}
.prod-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.prod-title-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 6px;
}
.prod-name {
  font-size: 14.5px;
  font-weight: 700;
  color: #18181b;
  line-height: 1.3;
}
.state-badge {
  flex: none;
  padding: 2px 7px;
  border-radius: 999px;
  font-size: 10.5px;
  font-weight: 700;
}
.state-badge.on_sale {
  background: #dcfce7;
  color: #166534;
}
.state-badge.off_sale,
.state-badge.draft {
  background: #f4f4f5;
  color: #71717a;
}
.prod-sku {
  font-size: 11.5px;
  color: #71717a;
}
.prod-metrics {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.prod-price {
  font-size: 16px;
  font-weight: 800;
  color: #dc2430;
}
.prod-stock {
  font-size: 12px;
  font-weight: 600;
  color: #3f3f46;
}
.prod-stock.low {
  color: #d97706;
  font-weight: 700;
}
.review-pill {
  padding: 1px 6px;
  border-radius: 6px;
  background: #fef3c7;
  color: #92400e;
  font-size: 10.5px;
  font-weight: 600;
}
.prod-actions {
  display: flex;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px solid #f4f4f5;
}
.act-btn {
  margin: 0;
  flex: 1;
  height: 32px;
  line-height: 30px;
  padding: 0 8px;
  border-radius: 999px;
  background: #ffffff;
  border: 1px solid #d5d6da;
  color: #333333;
  font-size: 12px;
  font-weight: 600;
}
.act-btn::after {
  border: 0;
}
.act-btn.warn {
  border-color: #f0b2b6;
  color: #dc2430;
  background: #fff4f5;
}
.act-btn.primary {
  border-color: transparent;
  background: linear-gradient(90deg, #e83844 0%, #d92431 100%);
  color: #ffffff;
}
.sheet-mask {
  position: fixed;
  inset: 0;
  z-index: 50;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: flex-end;
}
.sheet-panel {
  width: 100%;
  max-height: 82vh;
  overflow-y: auto;
  background: #ffffff;
  border-radius: 18px 18px 0 0;
  padding: 16px 16px calc(20px + env(safe-area-inset-bottom, 0px));
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.sheet-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.sheet-title {
  font-size: 16px;
  font-weight: 800;
  color: #18181b;
}
.sheet-close {
  margin: 0;
  flex: none;
  padding: 0 12px;
  height: 28px;
  line-height: 28px;
  border-radius: 999px;
  background: #f4f4f5;
  color: #52525b;
  font-size: 12px;
}
.sheet-close::after {
  border: 0;
}
.sheet-tip {
  font-size: 12px;
  color: #71717a;
  line-height: 1.4;
}
.spec-loading {
  padding: 16px 0;
  text-align: center;
  font-size: 13px;
  color: #71717a;
}
.spec-editor-list,
.single-editor {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.spec-editor-row {
  padding: 10px;
  border-radius: 10px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.spec-editor-label {
  font-size: 13px;
  font-weight: 700;
  color: #18181b;
}
.spec-editor-inputs {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}
.mini-field {
  display: flex;
  align-items: center;
  gap: 6px;
}
.mini-label {
  font-size: 12px;
  color: #52525b;
  flex: none;
}
.mini-input {
  flex: 1;
  min-width: 0;
  height: 34px;
  padding: 0 8px;
  border-radius: 8px;
  background: #ffffff;
  border: 1px solid #d4d4d8;
  font-size: 13.5px;
}
.field-row {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.field-label {
  font-size: 12.5px;
  font-weight: 600;
  color: #3f3f46;
}
.field-input {
  height: 40px;
  padding: 0 12px;
  border-radius: 10px;
  background: #f4f4f5;
  font-size: 15px;
  font-weight: 700;
}
.photo-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-top: 4px;
}
.photo-btn {
  margin: 0;
  flex: none;
  height: 34px;
  line-height: 32px;
  padding: 0 14px;
  border-radius: 999px;
  border: 1px solid #e56870;
  background: #fff4f5;
  color: #dc2430;
  font-size: 12px;
  font-weight: 700;
}
.photo-btn::after {
  border: 0;
}
.photo-note {
  font-size: 11px;
  color: #71717a;
}
.edit-error {
  padding: 8px 10px;
  border-radius: 8px;
  background: #fef2f2;
  color: #b91c1c;
  font-size: 12.5px;
}
.save-btn {
  margin: 4px 0 0;
  width: 100%;
  height: 44px;
  line-height: 44px;
  border-radius: 999px;
  background: linear-gradient(90deg, #e83844 0%, #d92431 100%);
  color: #ffffff;
  font-size: 15px;
  font-weight: 700;
}
.save-btn::after {
  border: 0;
}
.load-more-btn {
  margin: 4px 0 12px;
  width: 100%;
  height: 40px;
  line-height: 40px;
  border-radius: 999px;
  background: #ffffff;
  border: 1px solid #e4e4e7;
  color: #3f3f46;
  font-size: 13px;
  font-weight: 600;
}
</style>
