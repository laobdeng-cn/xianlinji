<template>
  <view class="invoice-page">
    <view class="inv-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="inv-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="inv-nav-back" aria-label="返回" @tap="goBack">
          <view class="inv-back-chevron" aria-hidden="true" />
        </button>
        <text class="inv-nav-title" role="heading">{{ submitted ? '开票结果' : '开票详情' }}</text>
        <view class="inv-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="invoice-body">
      <view v-if="!record" class="invoice-panel invoice-empty" role="status">
        <view class="invoice-empty-circle" aria-hidden="true">
          <image class="invoice-empty-icon" src="/static/storefront/icons/inv-receipt-dark.svg" mode="aspectFit" />
        </view>
        <text class="invoice-empty-title">{{ loading ? '正在读取开票信息…' : failure || '未找到这条开票记录' }}</text>
        <button v-if="failure" class="invoice-outline" @tap="load">重新加载</button>
      </view>

      <template v-else>
        <!-- 提交结果 / 当前状态卡 -->
        <view v-if="submitted" class="invoice-panel confirmation">
          <view class="confirmation-icon" aria-hidden="true">
            <image class="confirmation-svg" src="/static/storefront/icons/inv-check-red.svg" mode="aspectFit" />
          </view>
          <text class="confirmation-title">开票申请已提交</text>
          <text class="invoice-muted">{{ demo ? '演示申请已保存，可在开票记录中查看。' : '商家处理后，可在开票记录查看结果。' }}</text>
        </view>

        <view v-else class="invoice-panel status-hero">
          <view class="status-icon" :class="record.status" aria-hidden="true">
            <image
              class="status-svg"
              :src="record.status === 'issued' ? '/static/storefront/icons/inv-check-red.svg' : '/static/storefront/icons/inv-receipt-red.svg'"
              mode="aspectFit"
            />
          </view>
          <view class="status-copy">
            <text class="status-title" :class="record.status">{{ invoiceStates[record.status].label }}</text>
            <text class="invoice-muted">{{ invoiceStates[record.status].subtitle }}</text>
          </view>
        </view>

        <!-- 发票详情字段卡 -->
        <view class="invoice-panel">
          <view class="invoice-heading">
            <view class="invoice-heading-title">
              <image class="invoice-heading-icon" src="/static/storefront/icons/inv-doc-dark.svg" mode="aspectFit" aria-hidden="true" />
              <text>发票信息</text>
            </view>
          </view>
          <view v-for="(field, idx) in fields" :key="field.label" class="detail-row" :class="{ 'detail-row--first': idx === 0 }">
            <text class="detail-label">{{ field.label }}</text>
            <text class="detail-value" :class="{ 'detail-amount': field.amount }">{{ field.value }}</text>
          </view>
        </view>

        <!-- 电子发票文件卡 -->
        <view v-if="record.status === 'issued'" class="invoice-panel">
          <view class="invoice-heading">
            <view class="invoice-heading-title">
              <image class="invoice-heading-icon" src="/static/storefront/icons/inv-receipt-red.svg" mode="aspectFit" aria-hidden="true" />
              <text>电子发票</text>
            </view>
            <button v-if="demo" class="invoice-link" @tap="showSample = !showSample">
              {{ showSample ? '收起样张' : '查看样张' }}
            </button>
          </view>
          <view v-if="demo && showSample" class="invoice-callout sample">
            <text class="sample-mark">演示样张</text>
            <text>{{ invoiceTypes[record.type] }}</text>
            <text>{{ record.title.name }} · ¥{{ yuan(record.order.amount) }}</text>
          </view>
          <view class="file-actions">
            <button class="invoice-primary file-btn" :disabled="demo || downloading" @tap="download">
              {{ downloading ? '正在下载…' : '下载 PDF' }}
            </button>
            <button v-if="record.delivery === 'email'" class="invoice-outline file-btn" disabled>再次发送邮件</button>
          </view>
          <text v-if="demo" class="invoice-muted file-note">样张仅供演示。</text>
        </view>

        <!-- 失败原因卡 -->
        <view v-if="record.status === 'failed'" class="invoice-panel">
          <view class="invoice-heading">
            <view class="invoice-heading-title">
              <image class="invoice-heading-icon" src="/static/storefront/icons/coupon-info-dark.svg" mode="aspectFit" aria-hidden="true" />
              <text>失败原因</text>
            </view>
          </view>
          <view class="invoice-alert">{{ record.failure || '请核对申请资料。' }}</view>
        </view>

        <view v-if="submitted || record.status === 'failed'" class="detail-actions">
          <button v-if="submitted" class="invoice-outline" @tap="openRecords">查看开票记录</button>
          <button v-if="submitted" class="invoice-primary" @tap="backToOrders">返回订单</button>
          <button v-if="record.status === 'failed'" class="invoice-primary" @tap="retry">重新申请开票</button>
        </view>
      </template>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { yuan } from '@/services/api'
import { token } from '@/services/consumer'
import {
  applyInvoiceUrl,
  downloadInvoicePdf,
  invoiceContents,
  invoiceHome,
  invoicePreview,
  invoiceRecords,
  invoiceStates,
  invoiceTime,
  invoiceTypes,
  readAccountInvoice,
  readInvoiceRecords,
  type InvoiceRecord,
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

const id = ref('')
const record = ref<InvoiceRecord>()
const submitted = ref(false)
const showSample = ref(false)
const access = ref(token())
const loading = ref(false)
const failure = ref('')
const downloading = ref(false)
const demo = computed(() => invoicePreview && !access.value)

const fields = computed(() => {
  const row = record.value
  if (!row) return []
  return [
    { label: '发票类型', value: invoiceTypes[row.type], amount: false },
    { label: '发票抬头', value: row.title.name, amount: false },
    { label: '发票内容', value: invoiceContents[row.content], amount: false },
    { label: '开票金额', value: '¥' + yuan(row.order.amount), amount: true },
    { label: '订单编号', value: row.order.number, amount: false },
    { label: '申请时间', value: invoiceTime(row.submittedAt), amount: false },
    ...(row.issuedAt ? [{ label: '开票时间', value: invoiceTime(row.issuedAt), amount: false }] : []),
    ...(row.invoiceNumber ? [{ label: '发票号码', value: row.invoiceNumber, amount: false }] : []),
    { label: row.delivery === 'email' ? '接收邮箱' : '接收方式', value: row.delivery === 'email' ? row.email : '小程序查看', amount: false },
  ]
})

onLoad(options => {
  id.value = String(options?.id || '')
  submitted.value = options?.submitted === '1'
})

async function load() {
  const current = token()
  access.value = current
  record.value = undefined
  failure.value = ''
  if (demo.value) {
    record.value = readInvoiceRecords().find(row => row.id === id.value)
    return
  }
  if (!current || !id.value) return
  loading.value = true
  try {
    const saved = await readAccountInvoice(id.value)
    if (current === token()) record.value = saved
  } catch (reason) {
    if (current === token()) failure.value = reason instanceof Error ? reason.message : '读取开票记录失败'
  } finally {
    loading.value = false
  }
}

async function download() {
  if (downloading.value || demo.value || record.value?.status !== 'issued') return
  downloading.value = true
  try {
    const current = token()
    const path = await downloadInvoicePdf(id.value)
    if (current !== token()) return
    // #ifdef MP-WEIXIN
    uni.openDocument({ filePath: path, fileType: 'pdf', showMenu: true })
    // #endif
    // #ifdef H5
    const anchor = document.createElement('a')
    anchor.href = path
    anchor.download = '电子发票.pdf'
    anchor.click()
    // #endif
  } catch {
    uni.showToast({ title: '下载失败，请重试', icon: 'none' })
  } finally {
    downloading.value = false
  }
}

onShow(() => {
  void load()
})

function openRecords() {
  uni.redirectTo({ url: invoiceRecords })
}

function backToOrders() {
  uni.redirectTo({ url: '/pages/orders/index' })
}

function retry() {
  uni.navigateTo({ url: applyInvoiceUrl(id.value) })
}
</script>

<style scoped src="./invoice.css"></style>
<style scoped>
.status-hero {
  display: flex;
  align-items: center;
  gap: 13px;
}

.status-icon {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 48px;
  height: 48px;
  border-radius: 50%;
  background: #fff2f3;
}

.status-icon.pending {
  background: #fff5e6;
}

.status-svg {
  width: 24px;
  height: 24px;
}

.status-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.status-title,
.confirmation-title {
  color: #1a1a1a;
  font-size: 19px;
  font-weight: 800;
  line-height: 1.25;
}

.status-title.pending {
  color: #c97a10;
}

.status-title.failed {
  color: #dc2430;
}

.confirmation {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 26px 18px;
  text-align: center;
}

.confirmation-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 64px;
  height: 64px;
  margin-bottom: 4px;
  border-radius: 50%;
  background: #fff2f3;
}

.confirmation-svg {
  width: 34px;
  height: 34px;
}

.detail-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 0;
  border-top: 1px solid #f2f2f5;
}

.detail-row--first {
  border-top: 0;
  padding-top: 2px;
}

.detail-label {
  flex: none;
  color: #8c8c8c;
  font-size: 13.5px;
}

.detail-value {
  color: #1a1a1a;
  font-size: 14px;
  font-weight: 500;
  text-align: right;
  overflow-wrap: anywhere;
  font-variant-numeric: tabular-nums;
}

.detail-amount {
  color: #dc2430;
  font-size: 16px;
  font-weight: 800;
}

.detail-actions,
.file-actions {
  display: flex;
  gap: 10px;
}

.detail-actions button,
.file-actions button {
  flex: 1;
  min-width: 0;
}

.file-btn {
  height: 40px;
  font-size: 14px;
}

.file-note {
  display: block;
  margin-top: 8px;
}

.sample {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-bottom: 12px;
  text-align: center;
}

.sample-mark {
  color: #dc2430;
  font-weight: 700;
}
</style>
