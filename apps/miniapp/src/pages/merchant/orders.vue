<template>
  <view class="m-ord-page ui-page">
    <AccountPageHeader title="订单履约与核销" />

    <!-- 快捷核销自提条（支持扫码 + 手输 ZT-XXXXXX） -->
    <view class="verify-card">
      <view class="verify-head">
        <text class="verify-title">自提核销（扫码 / 输码）</text>
        <button class="scan-pill" :disabled="verifying" @tap="scanCode">扫一扫核销</button>
      </view>
      <view class="verify-row">
        <input
          v-model="pickupCodeInput"
          class="verify-input"
          maxlength="24"
          placeholder="输入会员出示的 ZT-XXXXXX"
          :disabled="verifying"
          confirm-type="done"
          @confirm="submitVerifyCode"
        />
        <button class="verify-btn" :disabled="verifying" @tap="submitVerifyCode">
          {{ verifying ? '核销中…' : '核销' }}
        </button>
      </view>
      <text v-if="verifyMsg" class="verify-ok">{{ verifyMsg }}</text>
      <text v-if="verifyErr" class="verify-err">{{ verifyErr }}</text>
    </view>

    <!-- 状态切换 -->
    <view class="tabs">
      <button
        v-for="tab in statusTabs"
        :key="tab.key"
        class="tab-pill"
        :class="{ active: activeStatus === tab.key }"
        @tap="switchStatus(tab.key)"
      >
        {{ tab.label }}
      </button>
    </view>

    <!-- 售后审核专属视图（Phase M2 手机端售后闭环） -->
    <view v-if="activeStatus === 'after_sale_requested'" class="ord-list">
      <view v-if="loading && !afterSales.length" class="empty-box">正在加载售后工单…</view>
      <view v-else-if="!afterSales.length" class="empty-card-box">
        <image class="empty-art" src="/static/storefront/merchant/empty-basket.jpg" mode="aspectFit" aria-hidden="true" />
        <text class="empty-title">当前暂无售后申请</text>
        <text class="empty-sub">会员提交退款或退货申请后将第一时间出现在这里</text>
      </view>

      <view v-for="as in afterSales" :key="as.id" class="ord-card">
        <view class="ord-head">
          <view class="ord-badges">
            <text class="mode-badge" :class="as.kind === 'return_refund' ? 'delivery' : 'pickup'">
              {{ as.kind === 'return_refund' ? '退货退款' : '仅退款' }}
            </text>
            <text v-if="as.funds_settled" class="pay-badge">已退款到账</text>
          </view>
          <text class="ord-status" :class="as.status === 'requested' || as.status === 'return_in_transit' || as.status === 'return_received' ? 'awaiting_fulfillment' : 'completed'">
            {{ afterSaleStatusLabel(as.status) }}
          </text>
        </view>

        <view class="as-reason-box">
          <text class="as-reason-label">申请原因</text>
          <text class="as-reason-text">{{ as.reason }}</text>
        </view>

        <view v-if="as.items.length" class="items-box">
          <view v-for="line in as.items" :key="line.order_item_id" class="item-row">
            <text class="item-name">{{ line.name }}（{{ line.unit }}）</text>
            <text class="item-qty">×{{ line.quantity }} · ¥{{ yuan(line.amount) }}</text>
          </view>
        </view>

        <view v-if="as.return_waybill" class="pickup-info">
          <text class="pickup-point">买家寄回运单：{{ as.return_waybill.carrier }} · {{ as.return_waybill.number }}</text>
        </view>
        <view v-if="as.review_note" class="recipient-box">
          <text class="buyer-note">审核意见：{{ as.review_note }}</text>
        </view>

        <view class="ord-foot">
          <text class="ord-total">申请金额 ¥{{ yuan(as.requested_amount) }}</text>
          <view v-if="canReviewAfterSales" class="ord-actions">
            <template v-if="as.status === 'requested'">
              <button class="act-btn outline" :disabled="busyId === as.id" @tap="openReviewSheet(as, 'rejected')">
                驳回
              </button>
              <button class="act-btn primary" :disabled="busyId === as.id" @tap="openReviewSheet(as, 'approved')">
                同意售后
              </button>
            </template>
            <button
              v-else-if="as.status === 'return_in_transit'"
              class="act-btn primary"
              :disabled="busyId === as.id"
              @tap="doReturnReceive(as)"
            >
              {{ busyId === as.id ? '处理中…' : '确认签收退货' }}
            </button>
            <template v-else-if="as.status === 'return_received'">
              <button class="act-btn outline" :disabled="busyId === as.id" @tap="openInspectSheet(as, 'reject')">
                验货驳回
              </button>
              <button class="act-btn primary" :disabled="busyId === as.id" @tap="openInspectSheet(as, 'accept')">
                验货通过退款
              </button>
            </template>
          </view>
          <text v-else class="role-readonly-tip">仅店主可审核售后 · 当前角色仅查看履约提醒</text>
        </view>
      </view>
      <button
        v-if="afterSales.length < afterSaleTotal"
        class="load-more-btn"
        :disabled="loadingMore"
        @tap="loadMore"
      >
        {{ loadingMore ? '加载中…' : `加载更多（已展示 ${afterSales.length} / ${afterSaleTotal}）` }}
      </button>
    </view>

    <!-- 常规订单列表 -->
    <view v-else class="ord-list">
      <view v-if="loading && !orders.length" class="empty-box">正在加载门店订单…</view>
      <view v-else-if="!orders.length" class="empty-card-box">
        <image class="empty-art" src="/static/storefront/merchant/empty-basket.jpg" mode="aspectFit" aria-hidden="true" />
        <text class="empty-title">当前状态下暂无订单</text>
        <text class="empty-sub">会员下单或预约自提后将实时同步到这里</text>
      </view>

      <view v-for="ord in orders" :key="ord.id" class="ord-card">
        <view class="ord-head">
          <view class="ord-badges">
            <text class="mode-badge" :class="ord.fulfillment_mode === 'pickup' ? 'pickup' : 'delivery'">
              {{ ord.fulfillment_mode === 'pickup' ? '本地自提' : '快递/配送' }}
            </text>
            <text v-if="ord.payment_method === 'wallet'" class="pay-badge">储值支付</text>
            <text v-else-if="ord.payment_method === 'wallet_wechat'" class="pay-badge">储值+微信</text>
          </view>
          <text class="ord-status" :class="ord.status">{{ statusLabel(ord.status) }}</text>
        </view>

        <view v-if="ord.fulfillment_mode === 'pickup'" class="pickup-info">
          <text class="pickup-point">自提点：{{ ord.pickup_point_name || '本地自提点' }}</text>
          <text v-if="ord.pickup_code" class="pickup-code-hint">
            核销码：{{ ord.pickup_code }}{{ ord.pickup_verified_at ? '（已核销）' : '（请向会员核对完整码）' }}
          </text>
        </view>

        <view v-if="ord.shipping_carrier || ord.shipping_tracking" class="waybill-strip">
          <text class="waybill-text">
            物流：{{ [ord.shipping_carrier, ord.shipping_tracking].filter(Boolean).join(' · ') }}
          </text>
        </view>

        <view v-if="ord.recipient" class="recipient-box">
          <text class="recipient-line">{{ ord.recipient.name }} · {{ ord.recipient.phone }}</text>
          <text class="recipient-addr">{{ ord.recipient.address }}</text>
          <text v-if="ord.recipient.buyer_note" class="buyer-note">备注：{{ ord.recipient.buyer_note }}</text>
        </view>

        <view class="items-box">
          <view v-for="line in ord.items" :key="line.id" class="item-row">
            <text class="item-name">
              {{ line.name }}{{ line.spec_label ? ` · ${line.spec_label}` : '' }}（{{ line.unit }}{{ line.sku ? ` · ${line.sku}` : '' }}）
            </text>
            <text class="item-qty">
              ×{{ line.quantity }}{{ line.fulfillment_quantity !== undefined && line.fulfillment_quantity !== line.quantity ? `（待发 ${line.fulfillment_quantity}）` : '' }} · ¥{{ yuan(line.line_total) }}
            </text>
          </view>
        </view>

        <view class="ord-foot">
          <text class="ord-total">订单金额 ¥{{ yuan(ord.charge_amount) }}</text>
          <view class="ord-actions">
            <button
              v-if="ord.status === 'awaiting_fulfillment' && ord.fulfillment_mode === 'pickup' && !ord.pickup_verified_at && !ord.shipment_blocked"
              class="act-btn primary"
              @tap="scanCode"
            >
              扫码核销自提
            </button>
            <button
              v-else-if="canShipOrders && ord.status === 'awaiting_fulfillment' && ord.delivery_slot && !ord.shipment_blocked"
              class="act-btn primary"
              :disabled="busyId === ord.id"
              @tap="dispatchLocal(ord)"
            >
              {{ busyId === ord.id ? '处理中…' : '开始本地配送' }}
            </button>
            <button
              v-else-if="canShipOrders && ord.status === 'awaiting_fulfillment' && !ord.shipment_blocked"
              class="act-btn primary"
              :disabled="busyId === ord.id"
              @tap="openShipSheet(ord)"
            >
              扫码 / 录单发货
            </button>
          </view>
        </view>
      </view>
      <button
        v-if="orders.length < orderTotal"
        class="load-more-btn"
        :disabled="loadingMore"
        @tap="loadMore"
      >
        {{ loadingMore ? '加载中…' : `加载更多（已展示 ${orders.length} / ${orderTotal}）` }}
      </button>
    </view>

    <!-- 快递扫码 / 录单发货抽屉 -->
    <view v-if="shippingOrder" class="sheet-mask" @tap="shippingOrder = null">
      <view class="sheet-panel" @tap.stop>
        <view class="sheet-head">
          <text class="sheet-title">快递录单发货</text>
          <button class="sheet-close" @tap="shippingOrder = null">关闭</button>
        </view>
        <text v-if="shippingOrder.recipient" class="sheet-hint">
          收件人：{{ shippingOrder.recipient.name }} · {{ shippingOrder.recipient.phone }}
        </text>

        <view class="field-row">
          <text class="field-label">快捷选择快递公司</text>
          <view class="carrier-chips">
            <button
              v-for="c in carrierPresets"
              :key="c"
              class="carrier-chip"
              :class="{ active: shipCarrier === c }"
              @tap="shipCarrier = c"
            >
              {{ c }}
            </button>
          </view>
          <input v-model="shipCarrier" class="field-input" placeholder="或输入其他快递公司名称" />
        </view>

        <view class="field-row">
          <view class="field-label-row">
            <text class="field-label">快递运单号</text>
            <button class="scan-pill sm" @tap="scanTrackingBarcode">扫条码录单号</button>
          </view>
          <input
            v-model="shipTracking"
            class="field-input"
            placeholder="扫描或输入快递单号（如 SF1234567890）"
            confirm-type="done"
            @confirm="submitExpressShip"
          />
        </view>

        <text v-if="sheetErr" class="sheet-err">{{ sheetErr }}</text>

        <button class="sheet-primary-btn" :disabled="submittingSheet" @tap="submitExpressShip">
          {{ submittingSheet ? '发货中…' : '确认发货并同步物流' }}
        </button>
      </view>
    </view>

    <!-- 售后审核抽屉（同意 / 驳回 / 退货验货） -->
    <view v-if="reviewingTicket" class="sheet-mask" @tap="closeReviewSheet">
      <view class="sheet-panel" @tap.stop>
        <view class="sheet-head">
          <text class="sheet-title">{{ reviewSheetTitle }}</text>
          <button class="sheet-close" @tap="closeReviewSheet">关闭</button>
        </view>
        <text class="sheet-hint">
          申请类型：{{ reviewingTicket.kind === 'return_refund' ? '退货退款' : '仅退款' }} · 申请金额 ¥{{ yuan(reviewingTicket.requested_amount) }}
        </text>

        <template v-if="reviewMode === 'review' && reviewDecision === 'approved' && reviewingTicket.kind === 'return_refund'">
          <view class="field-row">
            <text class="field-label">退货收件人</text>
            <input v-model="retRecipient" class="field-input" placeholder="如：青禾农场售后部" />
          </view>
          <view class="field-row">
            <text class="field-label">退货联系电话</text>
            <input v-model="retPhone" class="field-input" placeholder="如：13800138000" />
          </view>
          <view class="field-row">
            <text class="field-label">退货详细地址（至少 8 字）</text>
            <input v-model="retDetail" class="field-input" placeholder="省市区 + 街道门牌号" />
          </view>
        </template>

        <view class="field-row">
          <text class="field-label">审核说明（至少 5 个字）</text>
          <input
            v-model="reviewNote"
            class="field-input"
            maxlength="200"
            placeholder="请输入给买家的审核或验货说明"
          />
        </view>

        <text v-if="sheetErr" class="sheet-err">{{ sheetErr }}</text>

        <button class="sheet-primary-btn" :disabled="submittingSheet" @tap="submitAfterSaleReview">
          {{ submittingSheet ? '提交中…' : '确认提交审核' }}
        </button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onPullDownRefresh, onShow } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import { yuan } from '@/services/api'
import {
  clearMerchantSession,
  fetchMerchantAfterSales,
  fetchMerchantOrders,
  fetchMerchantOverview,
  hasMerchantSession,
  merchantAfterSaleReturnAction,
  MerchantApiError,
  previewMerchantPickupCode,
  reviewMerchantAfterSale,
  shipMerchantOrder,
  verifyMerchantPickupCode,
  type MerchantAfterSaleTicket,
  type MerchantOrderRow,
} from '@/services/merchant'

const allStatusTabs = [
  { key: 'all', label: '全部' },
  { key: 'pending_pickup', label: '待核销' },
  { key: 'ready_to_ship', label: '待发货' },
  { key: 'after_sale_requested', label: '待处理售后' },
  { key: 'completed', label: '已完成' },
]

const statusTabs = computed(() =>
  allStatusTabs.filter(tab => {
    if (tab.key === 'after_sale_requested') return canReviewAfterSales.value
    if (tab.key === 'ready_to_ship') return canShipOrders.value
    return true
  }),
)

const carrierPresets = ['顺丰冷链', '京东快递', '中通快递', '圆通快递', '申通快递', '邮政EMS']

const activeStatus = ref('all')
const pendingEntryStatus = ref('')
const loading = ref(false)
const loadingMore = ref(false)
const busyId = ref('')
const canReviewAfterSales = ref(false)
const canShipOrders = ref(false)
const orders = ref<MerchantOrderRow[]>([])
const orderTotal = ref(0)
const afterSales = ref<MerchantAfterSaleTicket[]>([])
const afterSaleTotal = ref(0)
const PAGE_SIZE = 30
let loadRequestSeq = 0
let loadMoreRequestSeq = 0

const pickupCodeInput = ref('')
const verifying = ref(false)
const verifyMsg = ref('')
const verifyErr = ref('')

// Express shipping drawer state
const shippingOrder = ref<MerchantOrderRow | null>(null)
const shipCarrier = ref('顺丰冷链')
const shipTracking = ref('')
const submittingSheet = ref(false)
const sheetErr = ref('')

// After-sale review drawer state
const reviewingTicket = ref<MerchantAfterSaleTicket | null>(null)
const reviewMode = ref<'review' | 'inspect'>('review')
const reviewDecision = ref<'approved' | 'rejected'>('approved')
const inspectAction = ref<'accept' | 'reject'>('accept')
const reviewNote = ref('')
const retRecipient = ref('')
const retPhone = ref('')
const retDetail = ref('')

const reviewSheetTitle = computed(() => {
  if (reviewMode.value === 'inspect') {
    return inspectAction.value === 'accept' ? '退货验货通过并退款' : '退货验货驳回'
  }
  return reviewDecision.value === 'approved' ? '同意售后申请' : '驳回售后申请'
})

function statusLabel(st: string) {
  const map: Record<string, string> = {
    pending_payment: '待付款',
    awaiting_fulfillment: '待履约',
    shipped: '已发货',
    completed: '已完成',
    cancelled: '已取消',
    expired: '已超时',
  }
  return map[st] || st
}

function afterSaleStatusLabel(st: string) {
  const map: Record<string, string> = {
    requested: '待商家审核',
    awaiting_return: '待买家寄回',
    return_in_transit: '退货在途·待签收',
    return_received: '已签收·待验货',
    approved_pending_refund: '已同意·待退款',
    rejected: '已驳回',
  }
  return map[st] || st
}

function switchStatus(key: string) {
  if (key === activeStatus.value) return
  activeStatus.value = key
  loadMoreRequestSeq += 1
  loadingMore.value = false
  void load()
}

async function load() {
  if (!hasMerchantSession()) {
    uni.redirectTo({ url: '/pages/merchant/login' })
    return
  }
  const seq = ++loadRequestSeq
  loadMoreRequestSeq += 1
  loadingMore.value = false
  loading.value = true
  try {
    const ov = await fetchMerchantOverview().catch(() => null)
    if (seq !== loadRequestSeq) return
    if (ov) {
      canReviewAfterSales.value = Boolean(ov.capabilities?.review_after_sales ?? ov.role === 'owner')
      canShipOrders.value = Boolean(ov.capabilities?.ship_orders ?? ov.role === 'owner')
      if (pendingEntryStatus.value) {
        const wanted = pendingEntryStatus.value
        pendingEntryStatus.value = ''
        activeStatus.value = statusTabs.value.some((t: { key: string }) => t.key === wanted)
          ? wanted
          : 'pending_pickup'
      } else if (!statusTabs.value.some((t: { key: string }) => t.key === activeStatus.value)) {
        activeStatus.value = 'pending_pickup'
      }
    }
    const requestedStatus = activeStatus.value
    if (requestedStatus === 'after_sale_requested') {
      const res = await fetchMerchantAfterSales(PAGE_SIZE, 0, 'open')
      if (seq !== loadRequestSeq || activeStatus.value !== requestedStatus) return
      afterSales.value = res.items
      afterSaleTotal.value = res.total
    } else {
      const res = await fetchMerchantOrders({ status: requestedStatus, limit: PAGE_SIZE, offset: 0 })
      if (seq !== loadRequestSeq || activeStatus.value !== requestedStatus) return
      orders.value = res.items
      orderTotal.value = res.total
    }
  } catch (err) {
    if (seq !== loadRequestSeq) return
    if (err instanceof MerchantApiError && err.status === 401) {
      clearMerchantSession()
      uni.redirectTo({ url: '/pages/merchant/login' })
      return
    }
    if (err instanceof MerchantApiError && err.status === 403) {
      uni.showToast({ title: err.message || '当前角色无权访问订单履约模块', icon: 'none', duration: 2400 })
      setTimeout(() => uni.redirectTo({ url: '/pages/merchant/index' }), 900)
      return
    }
    uni.showToast({ title: err instanceof Error ? err.message : '加载订单失败', icon: 'none' })
  } finally {
    if (seq === loadRequestSeq) {
      loading.value = false
    }
  }
}

async function loadMore() {
  if (loading.value || loadingMore.value) return
  const baseLoadSeq = loadRequestSeq
  const moreSeq = ++loadMoreRequestSeq
  const requestedStatus = activeStatus.value
  loadingMore.value = true
  try {
    if (requestedStatus === 'after_sale_requested') {
      const res = await fetchMerchantAfterSales(PAGE_SIZE, afterSales.value.length, 'open')
      if (baseLoadSeq !== loadRequestSeq || moreSeq !== loadMoreRequestSeq || activeStatus.value !== requestedStatus) return
      afterSales.value = [...afterSales.value, ...res.items]
      afterSaleTotal.value = res.total
    } else {
      const res = await fetchMerchantOrders({ status: requestedStatus, limit: PAGE_SIZE, offset: orders.value.length })
      if (baseLoadSeq !== loadRequestSeq || moreSeq !== loadMoreRequestSeq || activeStatus.value !== requestedStatus) return
      orders.value = [...orders.value, ...res.items]
      orderTotal.value = res.total
    }
  } catch (err) {
    if (baseLoadSeq !== loadRequestSeq || moreSeq !== loadMoreRequestSeq) return
    uni.showToast({ title: err instanceof Error ? err.message : '加载更多失败', icon: 'none' })
  } finally {
    if (moreSeq === loadMoreRequestSeq) {
      loadingMore.value = false
    }
  }
}

async function doVerify(code: string) {
  const cleaned = code.trim().toUpperCase()
  if (cleaned.length < 4) {
    verifyErr.value = '请输入完整的自提核销码（如 ZT-XXXXXX）'
    return
  }
  verifying.value = true
  verifyMsg.value = ''
  verifyErr.value = ''
  try {
    const preview = await previewMerchantPickupCode(cleaned)
    const isOffline = preview.requires_offline_payment_confirm || !preview.is_paid_online
    const confirmed = await new Promise<boolean>(resolve => {
      const lines = [
        `核销码：${preview.pickup_code}`,
        `提货点：${preview.pickup_point_name}`,
        `取货人：${preview.recipient_name}（${preview.recipient_phone}）`,
        `商品：${preview.items_summary}`,
        isOffline ? `应收金额：¥${preview.total_amount}（未线上付款）` : `已付金额：¥${preview.total_amount}`,
        preview.payment_notice,
      ].filter(Boolean)
      uni.showModal({
        title: isOffline ? '尚未付款 · 请先现场收款' : '确认核销 · 已线上付款',
        content: lines.join('\n'),
        confirmText: isOffline ? '已现场收款并交付' : '确认核销交付',
        confirmColor: isOffline ? '#dc2626' : '#16a34a',
        cancelText: '取消',
        success: res => resolve(Boolean(res.confirm)),
        fail: () => resolve(false),
      })
    })
    if (!confirmed) {
      return
    }
    const res = await verifyMerchantPickupCode(preview.pickup_code, isOffline)
    pickupCodeInput.value = ''
    verifyMsg.value = isOffline
      ? `已确认现场收款并核销：${res.pickup_code}（${res.recipient_name} · 应收 ¥${res.total_amount}）`
      : `核销成功：${res.pickup_code}（${res.recipient_name} · 已付 ¥${res.total_amount}）`
    uni.showToast({ title: '核销完成', icon: 'success' })
    await load()
  } catch (err) {
    verifyErr.value = err instanceof Error ? err.message : '核销失败'
  } finally {
    verifying.value = false
  }
}

function submitVerifyCode() {
  void doVerify(pickupCodeInput.value)
}

function scanCode() {
  // #ifdef MP-WEIXIN
  uni.scanCode({
    onlyFromCamera: false,
    scanType: ['qrCode'],
    success: res => {
      const code = String(res.result || '').trim().toUpperCase()
      if (!code) return
      pickupCodeInput.value = code
      void doVerify(code)
    },
  })
  // #endif
  // #ifndef MP-WEIXIN
  uni.showToast({ title: 'H5 预览请直接输入 ZT-XXXXXX 核销码', icon: 'none' })
  // #endif
}

async function dispatchLocal(ord: MerchantOrderRow) {
  if (busyId.value) return
  busyId.value = ord.id
  try {
    await shipMerchantOrder(ord.id, '商家配送')
    uni.showToast({ title: '已标记开始本地配送', icon: 'success' })
    await load()
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '发货操作失败', icon: 'none' })
  } finally {
    busyId.value = ''
  }
}

function openShipSheet(ord: MerchantOrderRow) {
  shippingOrder.value = ord
  shipCarrier.value = '顺丰冷链'
  shipTracking.value = ''
  sheetErr.value = ''
}

function scanTrackingBarcode() {
  // #ifdef MP-WEIXIN
  uni.scanCode({
    onlyFromCamera: false,
    scanType: ['barCode', 'qrCode'],
    success: res => {
      const val = String(res.result || '').trim()
      if (val) shipTracking.value = val
    },
  })
  // #endif
  // #ifndef MP-WEIXIN
  uni.showToast({ title: 'H5 预览请手动输入或粘贴快递单号', icon: 'none' })
  // #endif
}

async function submitExpressShip() {
  if (!shippingOrder.value || submittingSheet.value) return
  if (!shipCarrier.value.trim()) {
    sheetErr.value = '请选择或填写快递公司名称'
    return
  }
  if (shipTracking.value.trim().length < 6) {
    sheetErr.value = '请输入有效的快递单号（至少 6 位）'
    return
  }
  submittingSheet.value = true
  sheetErr.value = ''
  try {
    await shipMerchantOrder(shippingOrder.value.id, shipCarrier.value, shipTracking.value)
    shippingOrder.value = null
    uni.showToast({ title: '已录入运单并发货', icon: 'success' })
    await load()
  } catch (err) {
    sheetErr.value = err instanceof Error ? err.message : '发货失败'
  } finally {
    submittingSheet.value = false
  }
}

function openReviewSheet(ticket: MerchantAfterSaleTicket, decision: 'approved' | 'rejected') {
  reviewingTicket.value = ticket
  reviewMode.value = 'review'
  reviewDecision.value = decision
  reviewNote.value =
    decision === 'approved'
      ? ticket.kind === 'return_refund'
        ? '已同意退货退款，请按下方退货地址寄回商品'
        : '已核实订单情况，同意仅退款申请'
      : ''
  retRecipient.value = ticket.return_address?.recipient || ''
  retPhone.value = ticket.return_address?.phone || ''
  retDetail.value = ticket.return_address?.detail || ''
  sheetErr.value = ''
}

function openInspectSheet(ticket: MerchantAfterSaleTicket, action: 'accept' | 'reject') {
  reviewingTicket.value = ticket
  reviewMode.value = 'inspect'
  inspectAction.value = action
  reviewNote.value = action === 'accept' ? '退货包裹已验货完好，同意办理退款' : ''
  sheetErr.value = ''
}

function closeReviewSheet() {
  reviewingTicket.value = null
  sheetErr.value = ''
}

async function doReturnReceive(ticket: MerchantAfterSaleTicket) {
  if (busyId.value) return
  busyId.value = ticket.id
  try {
    await merchantAfterSaleReturnAction(ticket.id, { action: 'receive', note: '商家手机端已确认签收退货包裹' })
    uni.showToast({ title: '已确认签收，请验货', icon: 'success' })
    await load()
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '签收失败', icon: 'none' })
  } finally {
    busyId.value = ''
  }
}

async function submitAfterSaleReview() {
  if (!reviewingTicket.value || submittingSheet.value) return
  if (reviewNote.value.trim().length < 5) {
    sheetErr.value = '审核说明至少填写 5 个字'
    return
  }
  const ticket = reviewingTicket.value
  let returnAddress: { recipient: string; phone: string; detail: string } | null = null
  if (reviewMode.value === 'review' && reviewDecision.value === 'approved' && ticket.kind === 'return_refund') {
    if (retRecipient.value.trim().length < 2 || retPhone.value.trim().length < 7 || retDetail.value.trim().length < 8) {
      sheetErr.value = '同意退货时请完整填写收件人、联系电话和详细地址（至少 8 字）'
      return
    }
    returnAddress = {
      recipient: retRecipient.value.trim(),
      phone: retPhone.value.trim(),
      detail: retDetail.value.trim(),
    }
  }
  submittingSheet.value = true
  sheetErr.value = ''
  try {
    if (reviewMode.value === 'inspect') {
      await merchantAfterSaleReturnAction(ticket.id, {
        action: inspectAction.value,
        note: reviewNote.value.trim(),
      })
    } else {
      await reviewMerchantAfterSale(ticket.id, {
        decision: reviewDecision.value,
        note: reviewNote.value.trim(),
        return_address: returnAddress,
      })
    }
    closeReviewSheet()
    uni.showToast({ title: '售后审核已提交', icon: 'success' })
    await load()
  } catch (err) {
    sheetErr.value = err instanceof Error ? err.message : '提交审核失败'
  } finally {
    submittingSheet.value = false
  }
}

onLoad(opts => {
  const st = String(opts?.status || '')
  if (allStatusTabs.some(t => t.key === st)) {
    pendingEntryStatus.value = st
    if (statusTabs.value.some((t: { key: string }) => t.key === st)) {
      activeStatus.value = st
    }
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
.m-ord-page {
  min-height: 100vh;
  background: #f5f5f7;
  padding-bottom: calc(32px + env(safe-area-inset-bottom, 0px));
}
.verify-card {
  margin: 10px 12px 8px;
  padding: 14px 16px;
  border-radius: 16px;
  background: #ffffff;
  border: 1px solid rgba(220, 36, 48, 0.14);
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.025);
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.verify-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.verify-title {
  font-size: 14.5px;
  font-weight: 800;
  color: #1a1a1a;
}
.scan-pill {
  margin: 0;
  flex: none;
  height: 28px;
  line-height: 26px;
  padding: 0 12px;
  border-radius: 999px;
  border: 1px solid #e56870;
  background: #fff4f5;
  color: #dc2430;
  font-size: 12px;
  font-weight: 700;
}
.scan-pill.sm {
  height: 26px;
  line-height: 24px;
  padding: 0 10px;
  font-size: 11.5px;
}
.scan-pill::after,
.verify-btn::after,
.tab-pill::after,
.act-btn::after,
.sheet-close::after,
.carrier-chip::after,
.sheet-primary-btn::after {
  border: 0;
}
.verify-row {
  display: flex;
  gap: 8px;
}
.verify-input {
  flex: 1;
  height: 38px;
  padding: 0 12px;
  border-radius: 10px;
  background: #f6f7f9;
  border: 1px solid #ececf0;
  font-size: 14px;
  font-weight: 700;
  text-transform: uppercase;
}
.verify-btn {
  margin: 0;
  flex: none;
  height: 38px;
  line-height: 38px;
  padding: 0 18px;
  border-radius: 999px;
  background: linear-gradient(90deg, #e83844 0%, #d92431 100%);
  color: #ffffff;
  font-size: 13.5px;
  font-weight: 700;
}
.verify-ok {
  font-size: 12px;
  color: #15803d;
  font-weight: 600;
}
.verify-err {
  font-size: 12px;
  color: #b91c1c;
}
.tabs {
  display: flex;
  gap: 6px;
  padding: 4px 12px 8px;
}
.tab-pill {
  margin: 0;
  flex: 1;
  height: 30px;
  line-height: 28px;
  padding: 0 4px;
  border-radius: 999px;
  background: #ffffff;
  border: 1px solid #ececf0;
  color: #666666;
  font-size: 11.5px;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.tab-pill.active {
  background: #dc2430;
  border-color: #dc2430;
  color: #ffffff;
}
.ord-list {
  padding: 2px 12px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.empty-box {
  padding: 36px 16px;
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
.ord-card {
  background: #ffffff;
  border-radius: 16px;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.025);
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.ord-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.ord-badges {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.mode-badge {
  padding: 2px 7px;
  border-radius: 999px;
  font-size: 10.5px;
  font-weight: 700;
}
.mode-badge.pickup {
  background: #dcfce7;
  color: #166534;
}
.mode-badge.delivery {
  background: #eff6ff;
  color: #1d4ed8;
}
.pay-badge {
  padding: 2px 7px;
  border-radius: 999px;
  background: #fef3c7;
  color: #92400e;
  font-size: 10.5px;
  font-weight: 700;
}
.ord-status {
  font-size: 12.5px;
  font-weight: 700;
  color: #52525b;
}
.ord-status.awaiting_fulfillment {
  color: #dc2430;
}
.ord-status.completed {
  color: #15803d;
}
.pickup-info {
  padding: 8px 10px;
  border-radius: 10px;
  background: #f0fdf4;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.pickup-point {
  font-size: 12.5px;
  font-weight: 700;
  color: #14532d;
}
.pickup-code-hint {
  font-size: 11.5px;
  color: #166534;
}
.waybill-strip {
  padding: 7px 10px;
  border-radius: 9px;
  background: #f6f7f9;
}
.waybill-text {
  font-size: 12px;
  color: #333333;
  font-weight: 600;
}
.as-reason-box {
  padding: 8px 10px;
  border-radius: 10px;
  background: #fff4f5;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.as-reason-label {
  font-size: 11px;
  color: #dc2430;
  font-weight: 700;
}
.as-reason-text {
  font-size: 12.5px;
  color: #1a1a1a;
  line-height: 1.45;
}
.recipient-box {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 12px;
  color: #52525b;
}
.recipient-line {
  font-weight: 600;
  color: #18181b;
}
.buyer-note {
  color: #b45309;
}
.items-box {
  padding: 8px 0;
  border-top: 1px dashed #e4e4e7;
  border-bottom: 1px dashed #e4e4e7;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.item-row {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  font-size: 12.5px;
  color: #18181b;
}
.item-qty {
  flex: none;
  color: #52525b;
  font-weight: 600;
}
.ord-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.ord-total {
  font-size: 14.5px;
  font-weight: 800;
  color: #18181b;
}
.ord-actions {
  display: flex;
  gap: 8px;
  flex: none;
}
.act-btn {
  margin: 0;
  flex: none;
  height: 32px;
  line-height: 30px;
  padding: 0 14px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 700;
}
.act-btn.primary {
  background: linear-gradient(90deg, #e83844 0%, #d92431 100%);
  color: #ffffff;
  border: 0;
  line-height: 32px;
}
.act-btn.outline {
  background: #ffffff;
  color: #52525b;
  border: 1px solid #d4d4d8;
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
  max-height: 84vh;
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
  color: #1a1a1a;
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
.sheet-hint {
  font-size: 12px;
  color: #8c8c8c;
}
.field-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.field-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.field-label {
  font-size: 12.5px;
  font-weight: 700;
  color: #333333;
}
.field-input {
  height: 40px;
  padding: 0 12px;
  border-radius: 10px;
  background: #f6f7f9;
  font-size: 14px;
}
.carrier-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.carrier-chip {
  margin: 0;
  height: 28px;
  line-height: 26px;
  padding: 0 11px;
  border-radius: 999px;
  background: #f6f7f9;
  border: 1px solid #e4e4e7;
  color: #555555;
  font-size: 12px;
}
.carrier-chip.active {
  background: #fff4f5;
  border-color: #dc2430;
  color: #dc2430;
  font-weight: 700;
}
.sheet-err {
  padding: 8px 10px;
  border-radius: 8px;
  background: #fef2f2;
  color: #b91c1c;
  font-size: 12px;
}
.sheet-primary-btn {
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
.role-readonly-tip {
  font-size: 11.5px;
  color: #71717a;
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
