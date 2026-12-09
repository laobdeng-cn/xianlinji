<template>
  <view class="after-sale-page return-page ui-page" :class="{ 'ui-dock-page': available }">
    <AccountPageHeader title="退货寄回" banner :preview="demo" />
    <view class="sale-body regular">
      <template v-if="available && address">
        <AfterSaleStatus :title="record.status" :description="returnDescription" :tone="record.tone"
          :icon="tracking ? 'mine-package' : 'truck'">
          <view class="return-case"><text>售后单号</text><text>{{ record.id }}</text></view>
        </AfterSaleStatus>
        <view class="sale-panel">
          <view class="sale-heading">
            <view class="sale-heading-title"><MarketIcon name="pin" :size="38" /><text>退货寄回地址</text></view>
            <button class="sale-outline copy-address" @tap="copyAddress">复制地址</button>
          </view>
          <view class="address-block">
            <view><text>收件人</text><text>{{ address.name }}</text></view>
            <view><text>联系电话</text><text>{{ address.phone }}</text></view>
            <view><text>寄回地址</text><text>{{ address.address }}</text></view>
          </view>
          <view v-if="demo" class="sale-callout return-preview-note"><MarketIcon name="settings-info" :size="25" /><text>此地址仅供演示，请勿寄件。</text></view>
        </view>

        <view class="sale-panel">
          <view class="sale-heading"><view class="sale-heading-title"><MarketIcon name="mine-package" :size="36" /><text>退货商品</text></view></view>
          <AfterSaleProducts :products="record.products" />
        </view>

        <view id="return-waybill" class="sale-panel">
          <view class="sale-heading">
            <view class="sale-heading-title"><MarketIcon name="truck" :size="37" /><text>寄回物流信息</text></view>
            <text class="sale-pill">{{ editing ? '编辑中' : tracking ? '运单已填写' : '待填写运单' }}</text>
          </view>
          <template v-if="tracking && !editing">
            <view class="waybill-saved">
              <view class="saved-info"><text>{{ tracking.carrier }}</text><text>运单号 {{ tracking.number }}</text></view>
              <button class="sale-outline copy-address" @tap="copy(tracking.number)">复制运单</button>
            </view>
            <text class="sale-muted">填写时间 {{ displaySaleTime(tracking.savedAt) }}{{ demo ? ' · 已保存在当前设备' : '' }}</text>
            <view v-if="!demo && returnCarrierEvents.length" class="return-carrier-list">
              <view v-for="ev in returnCarrierEvents" :key="ev.id" class="return-carrier-item">
                <text class="return-carrier-desc">{{ ev.description }}</text>
                <text class="sale-muted">{{ displaySaleTime(ev.created_at) }}</text>
              </view>
            </view>
            <button v-if="!demo" class="sale-outline waybill-action" :disabled="refreshingTrack" @tap="refreshTrack">
              {{ refreshingTrack ? '正在刷新物流…' : '刷新寄回物流' }}
            </button>
            <button v-if="demo" class="sale-outline waybill-action" @tap="editing = true">编辑运单</button>
          </template>
          <template v-else-if="canSubmit">
            <view class="waybill-form">
              <view class="field">
                <text class="field-label">物流公司 <text class="required">*</text></text>
                <picker class="field-control" mode="selector" :range="returnCarriers" :value="Math.max(carrierIndex,0)" @change="chooseCarrier">
                  <view class="picker-box" :class="{ placeholder:carrierIndex < 0 }">
                    <text>{{ returnCarriers[carrierIndex] || '请选择物流公司' }}</text><MarketIcon name="chevron" :size="23" />
                  </view>
                </picker>
              </view>
              <view v-if="otherCarrier" class="field">
                <text class="field-label">公司名称</text>
                <input v-model="carrierName" class="field-control field-input" maxlength="40" aria-label="物流公司名称" placeholder="请填写物流公司名称" />
              </view>
              <view class="field">
                <text class="field-label">运单号 <text class="required">*</text></text>
                <view class="field-control number-control">
                  <input v-model="number" class="field-input" maxlength="48" aria-label="退货运单号" placeholder="请输入快递运单号" confirm-type="done" />
                  <!-- #ifdef MP-WEIXIN -->
                  <button class="scan-button" aria-label="扫码录入运单" @tap="scan"><MarketIcon name="grid" :size="24" /><text>扫码</text></button>
                  <!-- #endif -->
                </view>
              </view>
            </view>
            <text v-if="error" class="waybill-error" role="alert">{{ error }}</text>
            <view class="waybill-note sale-muted"><MarketIcon name="settings-info" :size="23" /><text>{{ demo ? '演示运单保存在当前设备。' : '请在寄出后核对运单号再提交。商家会按该运单签收。' }}</text></view>
            <view class="form-actions">
              <button v-if="tracking" class="sale-outline" @tap="cancelEdit">取消编辑</button>
              <button class="sale-primary" :disabled="submitting" @tap="submit">{{ submitting ? '正在提交…' : '提交运单信息' }}</button>
            </view>
          </template>
          <text v-else class="sale-muted">当前状态无需填写运单。</text>
        </view>

        <view id="return-progress" class="sale-panel">
          <view class="sale-heading"><view class="sale-heading-title"><MarketIcon name="mine-orders" :size="37" /><text>退货寄回进度</text></view></view>
          <AfterSaleTimeline :entries="progress" />
        </view>
      </template>
      <view v-else class="sale-panel sale-empty">
        <MarketIcon name="truck" :size="58" /><text>{{ loading ? '正在查询退货信息…' : '退货寄回信息暂不可查看' }}</text>
        <text v-if="!loading" class="sale-muted">{{ loadError || '商家同意退货后会在售后记录提供寄回地址。' }}</text>
        <button v-if="!loading && !demo && caseId" class="sale-outline" @tap="reload">重新加载</button>
        <button class="sale-outline" @tap="openCenter">查看退款 / 售后</button>
      </view>
    </view>

    <view v-if="available" class="sale-footer ui-fixed">
      <button class="sale-outline" @tap="openHelp"><MarketIcon name="headset" :size="30" />售后帮助</button>
      <button class="sale-primary" @tap="showNext"><view class="white-icon"><MarketIcon name="truck" :size="29" /></view>{{ canSubmit && (!tracking || editing) ? '填写运单' : '查看寄回进度' }}</button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import AfterSaleProducts from '@/components/AfterSaleProducts.vue'
import AfterSaleStatus from '@/components/AfterSaleStatus.vue'
import AfterSaleTimeline from '@/components/AfterSaleTimeline.vue'
import MarketIcon from '@/components/MarketIcon.vue'
import { fetchAfterSaleCase, fetchOrder, refreshReturnTracking, submitReturnWaybill, token, type AfterSaleRequest, type ConsumerOrder, type LogisticsMilestone } from '@/services/consumer'
import { afterSalePreview, caseUrl, cleanTrackingNumber, demoReturnCase, displaySaleTime, isTrackingNumber, readReturnTracking, returnCarriers,
  returnDemoAddress, saveReturnTracking, toRefundCase, type ReturnTracking, type SaleTimelineEntry } from '@/services/after-sale-ui'

const demo = ref(false)
const sampleTracking = ref<ReturnTracking>()
const order = ref<ConsumerOrder>()
const sale = ref<AfterSaleRequest>()
const orderId = ref(''), shopId = ref(''), caseId = ref('')
const loading = ref(false), submitting = ref(false), loadError = ref('')
const refreshingTrack = ref(false)
const refreshedReturnEvents = ref<LogisticsMilestone[] | null>(null)
const returnCarrierEvents = computed(() => refreshedReturnEvents.value ?? sale.value?.return_tracking ?? [])
let loadRevision = 0
const carrierIndex = ref(-1)
const carrierName = ref('')
const number = ref('')
const error = ref('')
const editing = ref(false)
const otherCarrier = computed(() => returnCarriers[carrierIndex.value] === '其他物流')
const realRecord = computed(() => {
  const shop = order.value?.stores.find(row => row.id === shopId.value)
  if (shop && order.value && sale.value?.kind === 'return_refund') return toRefundCase(order.value, shop, sale.value)
})
const record = computed(() => realRecord.value || demoReturnCase(sampleTracking.value))
const tracking = computed(() => demo.value ? sampleTracking.value : realRecord.value?.tracking)
const canSubmit = computed(() => demo.value || sale.value?.status === 'awaiting_return')
const address = computed(() => {
  if (demo.value) return returnDemoAddress
  const value = realRecord.value?.returnAddress
  if (value) return { name:value.recipient, phone:value.phone, address:value.detail }
})
const available = computed(() => !!address.value)
const returnDescription = computed(() => {
  if (record.value.phase === 'return') return '先核对收件地址，打包寄出后，再填写物流公司和运单号。'
  if (record.value.phase === 'inspect') return '商家已签收。验货通过后进入退款处理。'
  if (record.value.phase === 'receive') return '运单已填写，等待商家确认签收。'
  return '可在下方查看寄回记录和售后处理进度。'
})
const progress = computed<SaleTimelineEntry[]>(() => !demo.value ? [...record.value.history].reverse() : [
  { id:'applied', title:'已提交退货申请', note:'商家审核已通过', at:record.value.createdAt, tone:'complete' },
  { id:'shipped', title:tracking.value ? '已填写寄回运单' : '待寄回商品',
    note:tracking.value ? tracking.value.carrier + ' · ' + tracking.value.number : '请按要求打包寄回，并在上方填写运单号。',
    at:tracking.value?.savedAt, tone:tracking.value ? 'complete' : 'active' },
  { id:'received', title:'待商家签收', note:'商家收到包裹后可确认签收。', tone:tracking.value ? 'active' : 'pending' },
  { id:'refund', title:'待处理退款', note:'签收后进入退款流程，实际进度以售后单为准。', tone:'pending' },
])

function chooseCarrier(event: Event) {
  const candidate = Number((event as CustomEvent<{ value: string | number }>).detail.value)
  if (returnCarriers[candidate]) carrierIndex.value = candidate
  error.value = ''
}
function hydrate() {
  const value = tracking.value
  if (!value) return
  const index = returnCarriers.indexOf(value.carrier)
  carrierIndex.value = index >= 0 ? index : returnCarriers.length - 1
  carrierName.value = index < 0 ? value.carrier : ''
  number.value = value.number
}
function cancelEdit() {
  hydrate()
  error.value = ''
  editing.value = false
}
function copy(data: string) { uni.setClipboardData({ data }) }
function copyAddress() {
  const value = address.value
  if (value) copy([value.name,value.phone,value.address].join('\n'))
}
function toast(title: string) { uni.showToast({ title, icon:'none' }) }

async function refreshTrack() {
  if (demo.value || !shopId.value || !caseId.value || refreshingTrack.value) return
  refreshingTrack.value = true
  try {
    const res = await refreshReturnTracking(shopId.value, caseId.value)
    refreshedReturnEvents.value = res.items
    const tips: Record<string, string> = {
      updated: '退货物流已更新',
      recent: '刚刚已查询，请稍后再试',
      manual: '暂未接入快递自动查询，以承运商官网为准',
      unavailable: '快递查询服务暂不可用，请稍后重试',
    }
    toast(tips[res.refresh] || '已刷新')
  } catch (err) {
    toast(err instanceof Error ? err.message : '刷新物流失败')
  } finally {
    refreshingTrack.value = false
  }
}

async function reload() {
  if (!orderId.value || !shopId.value || !caseId.value || demo.value || submitting.value) return
  const account = token(), revision = ++loadRevision
  sale.value = undefined
  loadError.value = ''
  if (!account) { loadError.value = '请登录申请售后的账号后再查看。'; return }
  loading.value = true
  try {
    const [parent, current] = await Promise.all([fetchOrder(orderId.value), fetchAfterSaleCase(shopId.value, caseId.value)])
    if (revision !== loadRevision || account !== token()) return
    order.value = parent
    sale.value = current
  } catch (reason) {
    if (revision === loadRevision) loadError.value = reason instanceof Error ? reason.message : '读取寄回信息失败'
  } finally {
    if (revision === loadRevision) loading.value = false
  }
}

async function submit() {
  if (!canSubmit.value || submitting.value) return
  const carrier = otherCarrier.value ? carrierName.value : returnCarriers[carrierIndex.value] || ''
  error.value = ''
  const code = cleanTrackingNumber(number.value)
  if (carrier.trim().length < 2) { error.value = '请选择或填写实际物流公司'; return }
  if (!isTrackingNumber(code)) { error.value = '请输入 6–40 位有效运单号'; return }
  const account = token()
  submitting.value = true
  try {
    if (demo.value) sampleTracking.value = saveReturnTracking(carrier, code)
    else {
      const result = await submitReturnWaybill(shopId.value, caseId.value, carrier.trim(), code)
      if (token() !== account) { sale.value = undefined; return }
      sale.value = result
    }
    cancelEdit()
    uni.showToast({ title:demo.value ? '演示运单已保存' : '寄回运单已提交', icon:'success' })
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '运单保存失败，请重试'
  } finally {
    submitting.value = false
  }
}
function scan() {
  // #ifdef MP-WEIXIN
  uni.scanCode({
    scanType:['barCode'],
    success(result) {
      const value = cleanTrackingNumber(result.result || '')
      if (!isTrackingNumber(value)) return toast('未识别到有效运单号，可手动输入')
      number.value = value
      error.value = ''
    },
    fail(reason) { if (!/cancel/i.test(reason.errMsg || '')) toast('扫码未完成，可手动输入') },
  })
  // #endif
}
function showNext() {
  uni.pageScrollTo({ selector:tracking.value && !editing.value ? '#return-progress' : '#return-waybill', offsetTop:-105, duration:220 })
}
function openHelp() { uni.navigateTo({ url:'/pages/support/help?category=refund' }) }
function openCenter() { uni.redirectTo({ url:caseUrl(orderId.value,shopId.value,caseId.value) }) }

onLoad(options => {
  demo.value = afterSalePreview && options?.demo === '1'
  orderId.value = String(options?.order || '')
  shopId.value = String(options?.shop || '')
  caseId.value = String(options?.case || '')
  if (demo.value) sampleTracking.value = readReturnTracking()
  hydrate()
})
onShow(() => { if (!demo.value) void reload() })
</script>

<style scoped src="./sale.css"></style>
<style scoped>
.return-case { display:flex; flex-wrap:wrap; align-items:baseline; gap:4px 10px; margin-top:12px; padding-top:10px; border-top:1px solid var(--status-border,#dbead8); color:#3c5742; font-size:12px; overflow-wrap:anywhere; }
.return-case text:last-child { color:#214c2e; font-weight:750; }
.copy-address { min-height:36px; padding-inline:10px; font-size:13px; }
.address-block { display:grid; gap:9px; padding:12px; border-radius:12px; background:#eef6eb; }
.address-block view { display:grid; grid-template-columns:68px minmax(0,1fr); gap:3px 6px; color:#233c2b; font-size:clamp(13px,3.8vw,16px); line-height:1.4; }
.address-block view text:first-child { color:#53695a; }
.address-block view text:last-child { min-width:0; overflow-wrap:anywhere; font-weight:680; }
.return-preview-note { margin-top:8px; background:#f7f4e9; color:#5a4c26; }
.waybill-form { display:grid; gap:10px; }
.field { display:grid; grid-template-columns:clamp(68px,23%,112px) minmax(0,1fr); align-items:center; gap:7px; min-width:0; }
.field-label { color:#24362b; font-size:clamp(12px,3.5vw,15px); font-weight:780; }
.required { color:#c02e2a; }
.field-control { min-width:0; border:1px solid #dce6dc; border-radius:9px; background:#fcfdfb; }
.picker-box { display:flex; align-items:center; justify-content:space-between; min-height:44px; padding:4px 10px; font-size:14px; }
.picker-box.placeholder { color:#607165; }
.number-control { display:flex; align-items:center; }
.field-input { flex:1; box-sizing:border-box; min-width:0; min-height:44px; padding:0 8px 0 10px; color:#263b2c; font-size:14px; }
.scan-button { display:flex; align-items:center; flex:none; gap:3px; min-height:44px; margin:0; padding:0 7px; border-left:1px solid #e8ede6; border-radius:0; background:transparent; color:#246c2c; font-size:12px; line-height:1.25; }
.waybill-error { display:block; margin:7px 0 0; color:#ac302b; font-size:12px; }
.waybill-note { display:flex; align-items:flex-start; gap:5px; margin-top:9px; }
.form-actions { display:flex; gap:7px; margin-top:11px; }
.form-actions .sale-primary,.waybill-action { flex:1; }
.waybill-action { width:100%; margin-top:11px; }
.waybill-saved { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:5px; padding:8px; margin-bottom:5px; border-radius:9px; background:#edf6eb; }
.saved-info { display:flex; flex-wrap:wrap; gap:5px 7px; min-width:0; color:#294b32; font-size:14px; overflow-wrap:anywhere; }
.saved-info text:first-child { font-weight:770; }
.return-carrier-list { display:grid; gap:6px; margin-top:8px; padding:8px 10px; border-radius:9px; background:#f7f8f7; }
.return-carrier-item { display:flex; flex-direction:column; gap:2px; padding-top:6px; border-top:1px solid #eceeed; }
.return-carrier-item:first-child { padding-top:0; border-top:0; }
.return-carrier-desc { color:#233c2b; font-size:13px; line-height:1.45; }
.white-icon { filter:brightness(0) invert(1); }
@media (max-width:360px) {
  .field { grid-template-columns:minmax(0,1fr); gap:5px; }
}
</style>
