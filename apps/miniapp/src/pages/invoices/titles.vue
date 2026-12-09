<template>
  <view class="invoice-page">
    <view class="inv-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="inv-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="inv-nav-back" aria-label="返回" @tap="goBack">
          <view class="inv-back-chevron" aria-hidden="true" />
        </button>
        <text class="inv-nav-title" role="heading">发票抬头</text>
        <view class="inv-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="invoice-body">
      <view v-if="demo || access" class="invoice-panel">
        <view class="invoice-heading">
          <view class="invoice-heading-title">
            <image class="invoice-heading-icon" src="/static/storefront/icons/inv-card-dark.svg" mode="aspectFit" aria-hidden="true" />
            <text>常用抬头</text>
          </view>
          <button class="invoice-link" @tap="edit()">+ 新增抬头</button>
        </view>

        <view v-if="!titles.length" class="titles-empty">
          <text class="invoice-muted">{{ listError || '暂无常用抬头，可新增个人或企业抬头。' }}</text>
          <button v-if="listError" class="invoice-outline retry-btn" @tap="refresh">重新加载</button>
        </view>

        <view v-else class="title-list">
          <view v-for="(row, idx) in titles" :key="row.id" class="title-row" :class="{ 'title-row--first': idx === 0 }">
            <view class="title-copy">
              <text class="title-name">{{ row.name }}</text>
              <text class="invoice-muted">
                {{ row.kind === 'company' ? '企业单位 · 尾号 ' + row.taxId.slice(-4) : '个人 / 非企业' }}
              </text>
            </view>
            <view class="title-btns">
              <button class="row-chip" @tap="edit(row)">编辑</button>
              <button class="row-chip row-chip--danger" @tap="remove(row.id)">删除</button>
            </view>
          </view>
        </view>
      </view>

      <view v-if="(demo || access) && editing" class="invoice-panel">
        <view class="invoice-heading">
          <view class="invoice-heading-title">
            <image class="invoice-heading-icon" src="/static/storefront/icons/inv-receipt-red.svg" mode="aspectFit" aria-hidden="true" />
            <text>{{ editingId ? '编辑抬头' : '新增抬头' }}</text>
          </view>
        </view>
        <InvoiceTitleFields v-model="draft" />
        <text v-if="error" class="invoice-alert form-alert" role="alert">{{ error }}</text>
        <view class="title-actions">
          <button class="invoice-outline" @tap="closeEditor">取消</button>
          <button class="invoice-primary save-btn" :disabled="busy" @tap="save">{{ busy ? '保存中…' : '保存抬头' }}</button>
        </view>
      </view>

      <view v-else-if="!demo && !access" class="invoice-panel invoice-empty">
        <view class="invoice-empty-circle" aria-hidden="true">
          <image class="invoice-empty-icon" src="/static/storefront/icons/inv-card-dark.svg" mode="aspectFit" />
        </view>
        <text class="invoice-empty-title">登录后可查看常用抬头</text>
        <button class="invoice-primary" @tap="login">去登录</button>
      </view>

      <view v-if="demo" class="invoice-callout">请使用演示资料。常用抬头保存在当前设备。</view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import InvoiceTitleFields from '@/components/InvoiceTitleFields.vue'
import { newRequestId, token } from '@/services/consumer'
import {
  blankInvoiceTitle,
  deleteAccountInvoiceTitle,
  deleteInvoiceTitle,
  invoiceHome,
  invoicePreview,
  readAccountInvoiceTitles,
  readInvoiceTitles,
  saveAccountInvoiceTitle,
  saveInvoiceTitle,
  type SavedInvoiceTitle,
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

const titles = ref<SavedInvoiceTitle[]>([])
const draft = ref(blankInvoiceTitle())
const editing = ref(false)
const editingId = ref('')
const error = ref('')
const listError = ref('')
const busy = ref(false)
const access = ref(token())
const demo = computed(() => invoicePreview && !access.value)

async function refresh() {
  const current = token()
  if (access.value !== current) {
    closeEditor()
    titles.value = []
  }
  access.value = current
  listError.value = ''
  if (demo.value) {
    titles.value = readInvoiceTitles()
    return
  }
  if (!current) return
  try {
    const next = await readAccountInvoiceTitles()
    if (current === token()) titles.value = next
  } catch {
    if (current === token()) listError.value = '常用抬头暂未加载'
  }
}

onShow(() => {
  void refresh()
})

function login() {
  uni.navigateTo({ url: '/pages/auth/login' })
}

function edit(row?: SavedInvoiceTitle) {
  editingId.value = row?.id || ''
  draft.value = row ? { kind: row.kind, name: row.name, taxId: row.taxId } : blankInvoiceTitle()
  error.value = ''
  editing.value = true
}

function closeEditor() {
  editing.value = false
}

async function save() {
  if (busy.value) return
  error.value = ''
  busy.value = true
  try {
    if (demo.value) saveInvoiceTitle(draft.value, editingId.value || newRequestId())
    else await saveAccountInvoiceTitle(draft.value, editingId.value || undefined)
    await refresh()
    closeEditor()
    uni.showToast({ title: '抬头已保存', icon: 'success' })
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '保存失败，请重试'
  } finally {
    busy.value = false
  }
}

function remove(id: string) {
  uni.showModal({
    title: '删除抬头',
    content: demo.value ? '此抬头将从当前设备移除。' : '此常用抬头将从账号移除，已有开票记录可以继续查看。',
    confirmColor: '#DC2430',
    async success(result) {
      if (!result.confirm) return
      try {
        if (demo.value) deleteInvoiceTitle(id)
        else await deleteAccountInvoiceTitle(id)
        if (editingId.value === id) closeEditor()
        await refresh()
        uni.showToast({ title: '抬头已删除', icon: 'none' })
      } catch {
        uni.showToast({ title: '删除失败，请重试', icon: 'none' })
      }
    },
  })
}
</script>

<style scoped src="./invoice.css"></style>
<style scoped>
.titles-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 16px 6px 8px;
  text-align: center;
}

.retry-btn {
  height: 36px;
}

.title-list {
  display: flex;
  flex-direction: column;
}

.title-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 0;
  border-top: 1px solid #f2f2f5;
}

.title-row--first {
  border-top: 0;
  padding-top: 2px;
}

.title-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.title-name {
  color: #1a1a1a;
  font-size: 15px;
  font-weight: 700;
  overflow-wrap: anywhere;
}

.title-btns {
  flex: none;
  display: inline-flex;
  gap: 6px;
}

.row-chip {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 28px;
  margin: 0;
  padding: 0 11px;
  border: 0;
  border-radius: 999px;
  background: #f2f3f5;
  color: #555555;
  font-size: 12px;
  font-weight: 600;
  line-height: 1;
}

.row-chip::after {
  border: 0;
}

.row-chip--danger {
  background: #fff2f3;
  color: #dc2430;
}

.title-actions {
  display: flex;
  gap: 10px;
  margin-top: 14px;
}

.title-actions button {
  flex: 1;
}

.save-btn {
  height: 40px;
  font-size: 14px;
}

.form-alert {
  margin-top: 10px;
}
</style>
