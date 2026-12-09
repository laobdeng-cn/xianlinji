<template>
  <view class="invoice-page">
    <view class="inv-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="inv-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="inv-nav-back" aria-label="返回" @tap="goBack">
          <view class="inv-back-chevron" aria-hidden="true" />
        </button>
        <text class="inv-nav-title" role="heading">申请开票</text>
        <view class="inv-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="invoice-body" :class="{ 'with-dock': demo || !!access }">
      <view v-if="!demo && !access" class="invoice-panel invoice-empty">
        <view class="invoice-empty-circle" aria-hidden="true">
          <image class="invoice-empty-icon" src="/static/storefront/icons/inv-receipt-red.svg" mode="aspectFit" />
        </view>
        <text class="invoice-empty-title">登录后可为已完成订单申请开票</text>
        <view class="empty-btns">
          <button class="invoice-primary" @tap="login">去登录</button>
          <button class="invoice-outline" @tap="openHome">返回发票管理</button>
        </view>
      </view>

      <template v-else>
        <!-- 选择订单 -->
        <view class="invoice-panel">
          <view class="invoice-heading">
            <view class="invoice-heading-title">
              <image class="invoice-heading-icon" src="/static/storefront/icons/inv-doc-dark.svg" mode="aspectFit" aria-hidden="true" />
              <text>选择订单</text>
            </view>
            <button class="invoice-link" :disabled="orders.length < 2" @tap="selectOrder()">
              <text>{{ order ? '更换订单' : '选择订单' }}</text>
              <text class="invoice-link-arrow" aria-hidden="true">›</text>
            </button>
          </view>

          <view v-if="order" class="order-preview">
            <view class="preview-picture">
              <ProductCover class="preview-cover" :src="order.image" :name="order.name" :emoji-size="44" />
            </view>
            <view class="order-copy">
              <text class="order-name">{{ order.name }}</text>
              <text class="invoice-muted order-number">{{ order.number }}</text>
              <text class="invoice-muted order-meta">
                共 {{ order.quantity }} 件 · 开票金额 <text class="order-amount">¥{{ yuan(order.amount) }}</text>
              </text>
            </view>
            <image class="order-check" src="/static/storefront/icons/inv-check-red.svg" mode="aspectFit" aria-hidden="true" />
          </view>
          <view v-else class="invoice-callout">
            {{ loading ? '正在核对可开票订单…' : demo ? '当前没有可演示的订单，请查看开票记录。' : '暂无可开票的店铺订单。' }}
          </view>
        </view>

        <!-- 发票信息 -->
        <view class="invoice-panel">
          <view class="invoice-heading">
            <view class="invoice-heading-title">
              <image class="invoice-heading-icon" src="/static/storefront/icons/inv-receipt-red.svg" mode="aspectFit" aria-hidden="true" />
              <text>发票信息</text>
            </view>
          </view>

          <view class="radio-row">
            <text class="radio-label">发票类型</text>
            <view class="radio-options">
              <button
                v-for="type in types"
                :key="type.key"
                class="radio-choice"
                :aria-pressed="invoiceType === type.key"
                @tap="changeType(type.key)"
              >
                <view class="radio-mark" :class="{ selected: invoiceType === type.key }" />
                <text>{{ type.label }}</text>
              </button>
            </view>
          </view>

          <view class="title-tools">
            <text class="radio-label">发票抬头</text>
            <button class="invoice-link" @tap="chooseTitle">
              <text>使用常用抬头</text>
              <text class="invoice-link-arrow" aria-hidden="true">›</text>
            </button>
          </view>

          <InvoiceTitleFields v-model="title" :company-only="invoiceType === 'special'" />
        </view>

        <!-- 发票内容 -->
        <view class="invoice-panel">
          <view class="invoice-heading">
            <view class="invoice-heading-title">
              <image class="invoice-heading-icon" src="/static/storefront/icons/inv-doc-dark.svg" mode="aspectFit" aria-hidden="true" />
              <text>发票内容</text>
            </view>
          </view>
          <view class="radio-options">
            <button
              v-for="option in contents"
              :key="option.key"
              class="radio-choice"
              :aria-pressed="content === option.key"
              @tap="content = option.key"
            >
              <view class="radio-mark" :class="{ selected: content === option.key }" />
              <text>{{ option.label }}</text>
            </button>
          </view>
        </view>

        <!-- 接收方式 -->
        <view class="invoice-panel">
          <view class="invoice-heading">
            <view class="invoice-heading-title">
              <image class="invoice-heading-icon" src="/static/storefront/icons/inv-card-dark.svg" mode="aspectFit" aria-hidden="true" />
              <text>接收方式</text>
            </view>
          </view>
          <view class="delivery-options">
            <button
              v-for="option in (demo ? deliveries : deliveries.slice(1))"
              :key="option.key"
              class="delivery-pill"
              :class="{ selected: delivery === option.key }"
              :aria-pressed="delivery === option.key"
              @tap="delivery = option.key"
            >
              {{ option.label }}
            </button>
          </view>
          <view v-if="delivery === 'email'" class="invoice-field">
            <text class="invoice-field-label">邮箱地址 <text class="invoice-required">*</text></text>
            <input
              v-model="email"
              class="invoice-input"
              maxlength="120"
              aria-label="接收邮箱"
              placeholder="如 invoice@example.com"
              placeholder-style="color:#999999"
            />
          </view>
        </view>

        <view class="invoice-callout">
          {{ demo ? '请填写演示资料，提交会生成本机演示记录。' : '按店铺申请，商家开具后可从开票记录下载。' }}
        </view>
        <text v-if="error" class="invoice-alert" role="alert">{{ error }}</text>
      </template>
    </view>

    <view v-if="demo || access" class="invoice-footer">
      <button class="invoice-primary" :disabled="!order || sending" @tap="submit">
        {{ sending ? '正在保存…' : '提交开票申请' }}
      </button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import InvoiceTitleFields from '@/components/InvoiceTitleFields.vue'
import ProductCover from '@/components/ProductCover.vue'
import { yuan } from '@/services/api'
import { newRequestId, token } from '@/services/consumer'
import {
  blankInvoiceTitle,
  invoiceDetailUrl,
  invoiceHome,
  invoicePreview,
  invoiceTitles,
  readAccountInvoice,
  readAccountInvoiceTitles,
  readInvoiceOrders,
  readInvoiceRecords,
  readInvoiceTitles,
  sampleInvoiceOrders,
  submitAccountInvoice,
  submitInvoice,
  type InvoiceDraft,
  type InvoiceOrder,
  type InvoiceRecord,
  type InvoiceTitle,
  type InvoiceType,
} from '@/services/invoices-ui'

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
  uni.redirectTo({ url: invoiceHome })
}

const types = [
  { key: 'ordinary', label: '电子普通发票' },
  { key: 'special', label: '电子专用发票' },
] as const
const contents = [
  { key: 'items', label: '商品明细' },
  { key: 'category', label: '商品类别' },
] as const
const deliveries = [
  { key: 'email', label: '发送至邮箱' },
  { key: 'miniapp', label: '小程序查看' },
] as const

const invoiceType = ref<InvoiceType>('ordinary')
const title = ref<InvoiceTitle>(blankInvoiceTitle())
const content = ref<InvoiceDraft['content']>('items')
const delivery = ref<InvoiceDraft['delivery']>('miniapp')
const email = ref('')
const orders = ref<InvoiceOrder[]>([])
const selected = ref('')
const order = computed(() => orders.value.find(row => row.id === selected.value))
const sending = ref(false)
const access = ref(token())
const loading = ref(false)
const demo = computed(() => invoicePreview && !access.value)
const error = ref('')
let submittedRecord = ''
let queryOrder = ''
let retryId = ''
let lastRequest = ''
let signature = ''

onLoad(options => {
  queryOrder = String(options?.order || '')
  retryId = String(options?.retry || '')
})
onShow(() => {
  void load()
})

function usePrevious(retry?: InvoiceRecord) {
  if (!retry || retry.status !== 'failed') return
  invoiceType.value = retry.type
  title.value = { ...retry.title }
  content.value = retry.content
  delivery.value = demo.value ? retry.delivery : 'miniapp'
  email.value = demo.value ? retry.email : ''
  selected.value = orders.value.some(row => row.id === retry.order.id) ? retry.order.id : selected.value
}

async function load() {
  if (loading.value || sending.value) return
  const current = token()
  if (current !== access.value) {
    orders.value = []
    selected.value = ''
    title.value = blankInvoiceTitle()
    submittedRecord = ''
  }
  access.value = current
  error.value = ''
  if (demo.value) {
    const records = readInvoiceRecords()
    const used = new Set(records.filter(row => row.status === 'pending' || row.status === 'issued').map(row => row.order.id))
    const retry = records.find(row => row.id === retryId)
    orders.value = sampleInvoiceOrders.filter(row => !used.has(row.id))
    selected.value = selected.value || orders.value[0]?.id || ''
    usePrevious(retry)
    retryId = ''
    return
  }
  if (!current) return
  loading.value = true
  try {
    const retry = retryId ? await readAccountInvoice(retryId).catch(() => undefined) : undefined
    const eligible: InvoiceOrder[] = []
    let offset = 0
    while (true) {
      const page = await readInvoiceOrders(queryOrder || retry?.order.parentId, offset)
      if (current !== token()) return
      eligible.push(...page.items)
      if (!page.has_more || page.next_offset <= offset) break
      offset = page.next_offset
    }
    orders.value = eligible
    if (!eligible.some(row => row.id === selected.value)) selected.value = eligible[0]?.id || ''
    usePrevious(retry)
    retryId = ''
  } catch (reason) {
    if (current === token()) error.value = reason instanceof Error ? reason.message : '可开票订单加载失败'
  } finally {
    loading.value = false
  }
}

function login() {
  uni.navigateTo({ url: '/pages/auth/login' })
}

function selectOrder(page = 0) {
  const available = orders.value
  const items = available.slice(page * 4, page * 4 + 4)
  const previous = page > 0
  const next = available.length > (page + 1) * 4
  uni.showActionSheet({
    itemList: [...items.map(row => row.name.slice(0, 15) + ' · ¥' + yuan(row.amount)), ...(previous ? ['上一页'] : []), ...(next ? ['下一页'] : [])],
    success(result) {
      if (result.tapIndex < items.length) {
        selected.value = items[result.tapIndex]?.id || selected.value
        error.value = ''
        return
      }
      selectOrder(page + (previous && result.tapIndex === items.length ? -1 : 1))
    },
  })
}

function changeType(type: InvoiceType) {
  invoiceType.value = type
  if (type === 'special' && title.value.kind !== 'company') title.value = { kind: 'company', name: '', taxId: '' }
}

async function chooseTitle() {
  const values = demo.value ? readInvoiceTitles() : await readAccountInvoiceTitles().catch(() => [])
  const titles = values.filter(row => invoiceType.value !== 'special' || row.kind === 'company')
  if (!titles.length) return uni.navigateTo({ url: invoiceTitles })
  const options = titles.slice(0, 5)
  uni.showActionSheet({
    itemList: [...options.map(row => row.name.slice(0, 22)), '管理常用抬头'],
    success: result => {
      const row = options[result.tapIndex]
      if (row) title.value = { kind: row.kind, name: row.name, taxId: row.taxId }
      else uni.navigateTo({ url: invoiceTitles })
    },
  })
}

function openHome() {
  uni.redirectTo({ url: invoiceHome })
}

function openResult(id: string) {
  uni.redirectTo({
    url: invoiceDetailUrl(id, true),
    fail: () => {
      sending.value = false
      error.value = '申请已保存，点击提交可查看结果。'
    },
  })
}

async function submit() {
  if (sending.value || !order.value) return
  if (submittedRecord) return openResult(submittedRecord)
  error.value = ''
  sending.value = true
  try {
    const draft = {
      order: order.value,
      type: invoiceType.value,
      title: title.value,
      content: content.value,
      delivery: delivery.value,
      email: email.value,
    }
    const key = JSON.stringify(draft)
    if (signature !== key || !lastRequest) {
      signature = key
      lastRequest = newRequestId()
    }
    const result = demo.value ? submitInvoice(draft, lastRequest) : await submitAccountInvoice(draft, lastRequest)
    submittedRecord = result.id
    openResult(result.id)
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '申请保存失败，请重试'
    uni.showToast({ title: error.value, icon: 'none' })
    sending.value = false
  }
}
</script>

<style scoped src="./invoice.css"></style>
<style scoped>
.empty-btns {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 10px;
  margin-top: 4px;
}

.order-preview {
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 10px;
  border-radius: 12px;
  background: #f7f7f9;
}

.preview-picture {
  flex: none;
  width: 64px;
  height: 64px;
  overflow: hidden;
  border-radius: 10px;
  background: #ececf1;
}

.preview-cover {
  display: block;
  width: 100%;
  height: 100%;
}

.order-copy {
  flex: 1;
  min-width: 0;
}

.order-copy text {
  display: block;
  overflow-wrap: anywhere;
}

.order-name {
  color: #1a1a1a;
  font-size: 14.5px;
  font-weight: 700;
  line-height: 1.32;
}

.order-number {
  margin: 3px 0;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.order-meta .order-amount {
  display: inline;
  color: #dc2430;
  font-size: 15px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}

.order-check {
  flex: none;
  width: 20px;
  height: 20px;
}

.radio-row,
.title-tools {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  margin: 8px 0;
}

.title-tools {
  border-top: 1px solid #f2f2f5;
  padding-top: 10px;
}

.radio-label {
  color: #1a1a1a;
  font-size: 13.5px;
  font-weight: 600;
  white-space: nowrap;
}

.radio-options {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 18px;
  min-width: 0;
}

.radio-choice {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 36px;
  margin: 0;
  padding: 2px 0;
  border: 0;
  background: transparent;
  color: #333333;
  font-size: 13.5px;
  font-weight: 500;
  line-height: 1.25;
}

.radio-choice::after,
.delivery-pill::after {
  border: 0;
}

.radio-mark {
  flex: none;
  width: 17px;
  height: 17px;
  border: 1.5px solid #c5c5ce;
  border-radius: 50%;
  background: #ffffff;
}

.radio-mark.selected {
  border-color: #dc2430;
  background: #dc2430;
  box-shadow: inset 0 0 0 3.5px #ffffff;
}

.delivery-options {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.delivery-pill {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 38px;
  margin: 0;
  padding: 0 12px;
  border: 1px solid #ececf1;
  border-radius: 999px;
  background: #f7f7f9;
  color: #555555;
  font-size: 13.5px;
  font-weight: 600;
}

.delivery-pill.selected {
  border-color: #f0b1b8;
  background: #fff2f3;
  color: #dc2430;
  font-weight: 700;
}
</style>
