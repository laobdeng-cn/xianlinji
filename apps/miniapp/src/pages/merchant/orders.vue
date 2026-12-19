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

    <!-- 订单列表 -->
    <view class="ord-list">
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

        <view v-if="ord.recipient" class="recipient-box">
          <text class="recipient-line">{{ ord.recipient.name }} · {{ ord.recipient.phone }}</text>
          <text class="recipient-addr">{{ ord.recipient.address }}</text>
          <text v-if="ord.recipient.buyer_note" class="buyer-note">备注：{{ ord.recipient.buyer_note }}</text>
        </view>

        <view class="items-box">
          <view v-for="line in ord.items" :key="line.id" class="item-row">
            <text class="item-name">{{ line.name }}（{{ line.unit }}）</text>
            <text class="item-qty">×{{ line.quantity }} · ¥{{ yuan(line.line_total) }}</text>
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
              v-else-if="ord.status === 'awaiting_fulfillment' && ord.delivery_slot && !ord.shipment_blocked"
              class="act-btn primary"
              :disabled="busyId === ord.id"
              @tap="dispatchLocal(ord)"
            >
              {{ busyId === ord.id ? '处理中…' : '开始本地配送' }}
            </button>
          </view>
        </view>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { onLoad, onPullDownRefresh, onShow } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import { yuan } from '@/services/api'
import {
  clearMerchantSession,
  fetchMerchantOrders,
  hasMerchantSession,
  MerchantApiError,
  shipMerchantOrder,
  verifyMerchantPickupCode,
  type MerchantOrderRow,
} from '@/services/merchant'

const statusTabs = [
  { key: 'all', label: '全部' },
  { key: 'awaiting_fulfillment', label: '待履约' },
  { key: 'ready_to_ship', label: '待发货' },
  { key: 'after_sale_requested', label: '待售后' },
  { key: 'completed', label: '已完成' },
]

const activeStatus = ref('all')
const loading = ref(false)
const busyId = ref('')
const orders = ref<MerchantOrderRow[]>([])

const pickupCodeInput = ref('')
const verifying = ref(false)
const verifyMsg = ref('')
const verifyErr = ref('')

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

function switchStatus(key: string) {
  activeStatus.value = key
  void load()
}

async function load() {
  if (!hasMerchantSession()) {
    uni.redirectTo({ url: '/pages/merchant/login' })
    return
  }
  loading.value = true
  try {
    const res = await fetchMerchantOrders({ status: activeStatus.value, limit: 40 })
    orders.value = res.items
  } catch (err) {
    if (err instanceof MerchantApiError && (err.status === 401 || err.status === 403)) {
      clearMerchantSession()
      uni.redirectTo({ url: '/pages/merchant/login' })
      return
    }
    uni.showToast({ title: err instanceof Error ? err.message : '加载订单失败', icon: 'none' })
  } finally {
    loading.value = false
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
    const res = await verifyMerchantPickupCode(cleaned)
    pickupCodeInput.value = ''
    verifyMsg.value = `核销成功：${res.pickup_code}（${res.recipient_name} · ¥${res.total_amount}）`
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

onLoad(opts => {
  const st = String(opts?.status || '')
  if (statusTabs.some(t => t.key === st)) {
    activeStatus.value = st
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
  padding-bottom: 32px;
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
.scan-pill::after {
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
.verify-btn::after {
  border: 0;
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
}
.tab-pill::after {
  border: 0;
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
.act-btn.primary {
  margin: 0;
  flex: none;
  height: 32px;
  line-height: 32px;
  padding: 0 14px;
  border-radius: 999px;
  background: linear-gradient(90deg, #e83844 0%, #d92431 100%);
  color: #ffffff;
  font-size: 12px;
  font-weight: 700;
}
.act-btn.primary::after {
  border: 0;
}
</style>
