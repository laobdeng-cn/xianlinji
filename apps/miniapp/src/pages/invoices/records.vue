<template>
  <view class="invoice-page">
    <view class="inv-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="inv-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="inv-nav-back" aria-label="返回" @tap="goBack">
          <view class="inv-back-chevron" aria-hidden="true" />
        </button>
        <text class="inv-nav-title" role="heading">开票记录</text>
        <view class="inv-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="invoice-body">
      <view v-if="demo || access" class="invoice-filters" role="tablist" aria-label="开票状态筛选">
        <button
          v-for="filter in filters"
          :key="filter.key"
          class="record-filter"
          :class="{ active: status === filter.key }"
          role="tab"
          :aria-selected="status === filter.key"
          @tap="status = filter.key"
        >
          <text>{{ filter.label }}</text>
          <view v-if="status === filter.key" class="filter-bar" aria-hidden="true" />
        </button>
      </view>

      <view v-if="filtered.length" class="records-stack">
        <InvoiceRecordCard v-for="record in filtered" :key="record.id" :record="record" @open="openRecord(record.id)" />
      </view>

      <view v-else class="invoice-panel invoice-empty" role="status">
        <view class="invoice-empty-circle" aria-hidden="true">
          <image class="invoice-empty-icon" src="/static/storefront/icons/inv-receipt-dark.svg" mode="aspectFit" />
        </view>
        <text class="invoice-empty-title">
          {{ loading ? '正在读取开票记录…' : error || (demo || access ? '暂无此状态的开票记录' : '登录后查看开票记录') }}
        </text>
        <button v-if="error" class="invoice-outline" @tap="load()">重新加载</button>
        <button v-if="!demo && !access" class="invoice-primary" @tap="login">去登录</button>
      </view>

      <button v-if="more" class="invoice-outline load-more" :disabled="loading" @tap="load(true)">
        {{ loading ? '加载中…' : '加载更多' }}
      </button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import InvoiceRecordCard from '@/components/InvoiceRecordCard.vue'
import { token } from '@/services/consumer'
import {
  invoiceDetailUrl,
  invoiceHome,
  invoicePreview,
  invoiceStates,
  readAccountInvoices,
  readInvoiceRecords,
  type InvoiceRecord,
  type InvoiceStatus,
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

const filters = [
  { key: 'all', label: '全部' },
  ...(['pending', 'issued', 'failed', 'cancelled'] as const).map(key => ({ key, label: invoiceStates[key].label })),
] as const

const status = ref<InvoiceStatus | 'all'>('all')
const records = ref<InvoiceRecord[]>([])
const filtered = computed(() => records.value.filter(record => status.value === 'all' || record.status === status.value))
const access = ref(token())
const loading = ref(false)
const more = ref(false)
const error = ref('')
const demo = computed(() => invoicePreview && !access.value)

async function load(append = false) {
  if (loading.value) return
  const current = token()
  access.value = current
  if (!append) records.value = []
  error.value = ''
  if (demo.value) {
    records.value = readInvoiceRecords()
    return
  }
  if (!current) return
  loading.value = true
  try {
    const reply = await readAccountInvoices(records.value.length)
    if (current === token()) {
      records.value.push(...reply.items)
      more.value = reply.has_more
    }
  } catch {
    if (current === token()) error.value = '开票记录加载失败'
  } finally {
    loading.value = false
  }
}

onShow(() => {
  void load()
})

function login() {
  uni.navigateTo({ url: '/pages/auth/login' })
}

function openRecord(id: string) {
  uni.navigateTo({ url: invoiceDetailUrl(id) })
}
</script>

<style scoped src="./invoice.css"></style>
<style scoped>
.invoice-filters {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  padding: 4px;
  border-radius: 16px;
  background: #ffffff;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
}

.record-filter {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  min-width: 0;
  height: 42px;
  margin: 0;
  padding: 0 2px;
  border: 0;
  background: transparent;
  color: #666666;
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
}

.record-filter::after {
  border: 0;
}

.record-filter.active {
  color: #dc2430;
  font-weight: 700;
}

.filter-bar {
  position: absolute;
  bottom: 2px;
  left: 50%;
  transform: translateX(-50%);
  width: 24px;
  height: 3px;
  border-radius: 999px;
  background: #dc2430;
}

.records-stack {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.load-more {
  align-self: center;
}
</style>
