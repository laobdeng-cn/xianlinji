<template>
  <view class="invoice-page">
    <view class="inv-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="inv-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="inv-nav-back" aria-label="返回" @tap="goBack">
          <view class="inv-back-chevron" aria-hidden="true" />
        </button>
        <text class="inv-nav-title" role="heading">发票管理</text>
        <view class="inv-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="invoice-body">
      <!-- 顶部双快捷入口卡片 -->
      <view v-if="demo || signedIn" class="invoice-shortcuts">
        <button class="invoice-shortcut" @tap="startApply">
          <view class="shortcut-icon shortcut-icon--blush" aria-hidden="true">
            <image class="shortcut-svg" src="/static/storefront/icons/inv-receipt-red.svg" mode="aspectFit" />
          </view>
          <text class="shortcut-title">申请开票</text>
          <text class="shortcut-sub">选择订单并填写资料</text>
        </button>

        <button class="invoice-shortcut" @tap="openTitles">
          <view class="shortcut-icon shortcut-icon--gray" aria-hidden="true">
            <image class="shortcut-svg" src="/static/storefront/icons/inv-card-dark.svg" mode="aspectFit" />
          </view>
          <text class="shortcut-title">发票抬头</text>
          <text class="shortcut-sub">管理常用抬头</text>
        </button>
      </view>

      <!-- 未登录态 -->
      <view v-else class="invoice-panel invoice-empty">
        <view class="invoice-empty-circle" aria-hidden="true">
          <image class="invoice-empty-icon" src="/static/storefront/icons/inv-receipt-red.svg" mode="aspectFit" />
        </view>
        <text class="invoice-empty-title">登录后查看发票</text>
        <text class="invoice-muted">管理你的常用开票抬头与电子发票下载记录</text>
        <view class="empty-actions">
          <button class="invoice-primary empty-primary" @tap="login">去登录</button>
          <!-- #ifdef MP-WEIXIN -->
          <button class="invoice-outline" open-type="contact" session-from="consumer-invoice">联系客服</button>
          <!-- #endif -->
        </view>
      </view>

      <!-- 开票记录大白卡 -->
      <view v-if="demo || signedIn" class="invoice-panel recent-panel">
        <view class="invoice-heading">
          <view class="invoice-heading-title">
            <image class="invoice-heading-icon" src="/static/storefront/icons/inv-doc-dark.svg" mode="aspectFit" aria-hidden="true" />
            <text>开票记录</text>
          </view>
          <button class="invoice-link" @tap="openRecords">
            <text>全部记录</text>
            <text class="invoice-link-arrow" aria-hidden="true">›</text>
          </button>
        </view>

        <view v-if="recent.length" class="recent-list">
          <InvoiceRecordCard
            v-for="record in recent"
            :key="record.id"
            :record="record"
            embedded
            @open="openRecord(record.id)"
          />
        </view>
        <view v-else class="recent-empty">
          <image class="recent-empty-icon" src="/static/storefront/icons/inv-receipt-dark.svg" mode="aspectFit" aria-hidden="true" />
          <text class="invoice-muted">{{ failure || '暂无开票记录' }}</text>
        </view>
      </view>

      <!-- 开票说明白卡 -->
      <view class="invoice-panel">
        <view class="invoice-heading">
          <view class="invoice-heading-title">
            <image class="invoice-heading-icon" src="/static/storefront/icons/coupon-info-dark.svg" mode="aspectFit" aria-hidden="true" />
            <text>开票说明</text>
          </view>
          <button class="invoice-link" @tap="openHelp">
            <text>常见问题</text>
            <text class="invoice-link-arrow" aria-hidden="true">›</text>
          </button>
        </view>

        <view class="info-list">
          <view v-for="line in notes" :key="line" class="info-item">
            <view class="info-dot" aria-hidden="true" />
            <text class="info-text">{{ line }}</text>
          </view>
        </view>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import InvoiceRecordCard from '@/components/InvoiceRecordCard.vue'
import { token } from '@/services/consumer'
import {
  invoiceApply,
  invoiceDetailUrl,
  invoicePreview,
  invoiceRecords,
  invoiceTitles,
  readAccountInvoices,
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
  uni.reLaunch({ url: '/pages/mine/index' })
}

const recent = ref<InvoiceRecord[]>([])
const signedIn = ref(!!token())
const failure = ref('')
const demo = computed(() => invoicePreview && !signedIn.value)

const notes = computed(() =>
  demo.value
    ? [
        '可预览电子普通发票、电子专用发票两种申请表单。',
        '完成的订单可用于开票流程演示。企业抬头需要填写示例纳税人识别号。',
        '请使用演示资料。申请与抬头保存在当前设备，电子样张仅供界面预览。',
      ]
    : [
        '已完成且售后处理结束的订单可按店铺申请。',
        '开票金额按该店铺订单实付扣除已退款金额核算。',
        '商家处理后，可在开票记录查看并下载电子发票。',
      ],
)

function login() {
  uni.navigateTo({ url: '/pages/auth/login' })
}

function startApply() {
  uni.navigateTo({ url: invoiceApply })
}

function openTitles() {
  uni.navigateTo({ url: invoiceTitles })
}

function openRecords() {
  uni.navigateTo({ url: invoiceRecords })
}

function openRecord(id: string) {
  uni.navigateTo({ url: invoiceDetailUrl(id) })
}

function openHelp() {
  uni.navigateTo({ url: '/pages/support/help?category=payment' })
}

onShow(async () => {
  const access = token()
  signedIn.value = !!access
  recent.value = []
  failure.value = ''
  if (demo.value) {
    recent.value = readInvoiceRecords().slice(0, 3)
    return
  }
  if (!access) return
  try {
    const page = await readAccountInvoices()
    if (access === token()) recent.value = page.items.slice(0, 3)
  } catch {
    if (access === token()) failure.value = '开票记录暂未加载，点击全部记录可重试。'
  }
})
</script>

<style scoped src="./invoice.css"></style>
<style scoped>
.invoice-shortcuts {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.invoice-shortcut {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  width: 100%;
  min-width: 0;
  padding: 20px 10px 18px;
  margin: 0;
  border: 0;
  border-radius: 16px;
  background: #ffffff;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
  text-align: center;
  line-height: 1.3;
}

.invoice-shortcut::after {
  border: 0;
}

.shortcut-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 52px;
  height: 52px;
  margin-bottom: 4px;
  border-radius: 50%;
}

.shortcut-icon--blush {
  background: #fff2f3;
}

.shortcut-icon--gray {
  background: #f2f3f5;
}

.shortcut-svg {
  width: 26px;
  height: 26px;
}

.shortcut-title {
  color: #1a1a1a;
  font-size: 16px;
  font-weight: 700;
}

.shortcut-sub {
  color: #8c8c8c;
  font-size: 12.5px;
  font-weight: 400;
}

.recent-list {
  display: flex;
  flex-direction: column;
}

.recent-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 22px 10px 12px;
  text-align: center;
}

.recent-empty-icon {
  width: 30px;
  height: 30px;
  opacity: 0.4;
}

.empty-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 10px;
  margin-top: 4px;
}

.empty-primary {
  height: 40px;
  font-size: 14px;
}

.info-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.info-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.info-dot {
  flex: none;
  width: 5px;
  height: 5px;
  margin-top: 7px;
  border-radius: 50%;
  background: #dc2430;
}

.info-text {
  flex: 1;
  min-width: 0;
  color: #666666;
  font-size: 13px;
  line-height: 1.55;
}
</style>
