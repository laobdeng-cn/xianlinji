<template>
  <view class="application-page ui-page" :class="{ 'ui-dock-page': canApply && !submitted }">
    <view class="application-nav"><AccountPageHeader title="申请售后" custom-back @back="back" /></view>
    <view class="application-body">
      <view v-if="submitted" class="application-panel state-panel" role="status">
        <view class="result-mark" aria-hidden="true">✓</view>
        <text class="state-title">申请已提交</text>
        <text class="application-muted">{{ demo ? '演示申请已保存，可查看结果。' : '可查看退款申请结果及后续处理进度。' }}</text>
        <button class="application-primary" @tap="openResult">查看提交结果</button>
      </view>
      <view v-else-if="loading || error || !order || !shop || !canApply" class="application-panel state-panel" role="status">
        <MarketIcon name="mine-refund" :size="56" />
        <text class="state-title">{{ loading ? '正在核对可退商品…' : needsLogin ? '请先登录' : '暂时无法申请售后' }}</text>
        <text v-if="!loading" class="application-muted">{{ error || blockedReason }}</text>
        <button v-if="!loading && needsLogin" class="application-primary" @tap="login">去登录</button>
        <button v-else-if="!loading && error && retryable" class="application-primary" @tap="load">重新加载</button>
        <button v-else-if="!loading && activeCase && !demo" class="application-primary" @tap="openCase">查看售后进度</button>
        <button v-if="!loading" class="application-outline" @tap="back">返回</button>
      </view>
      <template v-else>
        <view class="application-panel application-hero">
          <view class="application-heading"><MarketIcon name="store" :size="34" /><text>{{ shop.store_name }}</text><text v-if="demo" class="application-badge">演示订单</text></view>
          <text class="application-muted">订单号 {{ order.id }}</text>
          <text class="application-muted">退款按店铺订单处理。</text>
        </view>

        <view v-if="canReturn" class="application-panel">
          <view class="application-heading"><MarketIcon name="truck" :size="31" /><text>售后类型</text></view>
          <view class="scope-options" role="group" aria-label="售后类型">
            <button class="scope-option" :class="{ selected: kind === 'refund_only' }" :aria-pressed="kind === 'refund_only'" :disabled="submitting" @tap="kind = 'refund_only'">
              <text class="option-title">仅退款</text><text class="application-muted">提交后等待审核</text>
            </button>
            <button class="scope-option" :class="{ selected: kind === 'return_refund' }" :aria-pressed="kind === 'return_refund'" :disabled="submitting" @tap="kind = 'return_refund'">
              <text class="option-title">退货退款</text><text class="application-muted">同意后寄回商品</text>
            </button>
          </view>
        </view>

        <view class="application-panel">
          <view class="application-heading"><MarketIcon name="mine-refund" :size="31" /><text>退款方式</text></view>
          <view class="scope-options" role="group" aria-label="退款方式">
            <button v-if="shop.after_sale_options.items_available" class="scope-option" :class="{ selected: scope === 'items' }"
              :aria-pressed="scope === 'items'" :disabled="submitting" @tap="setScope('items')">
              <text class="option-title">按商品退款</text><text class="application-muted">选择商品与数量</text>
            </button>
            <button v-if="shop.after_sale_options.whole_order_available" class="scope-option" :class="{ selected: scope === 'whole_order' }"
              :aria-pressed="scope === 'whole_order'" :disabled="submitting" @tap="setScope('whole_order')">
              <text class="option-title">整笔退款</text><text class="application-muted">本店全部商品及配送费</text>
            </button>
          </view>
        </view>

        <view class="application-panel">
          <view class="application-heading"><MarketIcon name="mine-package" :size="31" /><text>退款商品</text><text class="application-aside">已选 {{ draft.pieces }} 件</text></view>
          <view v-for="item in shop.items" :key="item.id" class="refund-product" :class="{ unrefundable: scope === 'items' && !canChoose(item) }">
            <button v-if="scope === 'items'" class="select-item" :class="{ selected: quantity(item) > 0 }" :disabled="submitting || !canChoose(item)"
              :aria-label="(quantity(item) ? '取消选择' : '选择') + item.name" :aria-pressed="quantity(item) > 0" @tap="toggleItem(item)">{{ quantity(item) ? '✓' : '' }}</button>
            <view class="refund-thumb"><ProductCover :src="images[item.product_id]" :name="item.name" :emoji-size="46" style="display:block;width:100%;height:100%" /></view>
            <view class="refund-product-copy">
              <text class="refund-product-name">{{ item.name }}</text>
              <text class="application-muted">{{ item.unit }} · 可退 {{ scope === 'whole_order' || canChoose(item) ? item.refundable_quantity : 0 }} 件</text>
              <text class="refund-item-price">¥{{ yuan(item.unit_price) }}</text>
            </view>
            <view v-if="scope === 'items' && canChoose(item)" class="quantity-control">
              <button :disabled="submitting || !quantity(item)" :aria-label="'减少' + item.name + '退款数量'" @tap="setQuantity(item, quantity(item) - 1)">−</button>
              <text>{{ quantity(item) }}</text>
              <button :disabled="submitting || quantity(item) >= item.refundable_quantity" :aria-label="'增加' + item.name + '退款数量'" @tap="setQuantity(item, quantity(item) + 1)">＋</button>
            </view>
            <text v-else class="product-extra">{{ scope === 'whole_order' ? '×' + item.quantity : '不可单独退款' }}</text>
          </view>
        </view>

        <view class="application-panel">
          <view class="application-heading"><MarketIcon name="mine-feedback" :size="31" /><text>申请原因</text><text class="required-mark">必填</text></view>
          <textarea v-model="reason" class="reason-input" :maxlength="maximumRefundReason" :disabled="submitting"
            placeholder="请描述遇到的问题，至少填写 8 个字" aria-label="申请原因" :show-confirm-bar="false"
            @focus="editingReason = true" @blur="editingReason = false" />
          <view class="reason-footer"><text v-if="reasonError" class="reason-error" role="alert">{{ reasonError }}</text><text class="application-aside">{{ reasonLength }}/{{ maximumRefundReason }}</text></view>
        </view>

        <view class="application-panel refund-summary">
          <view class="application-heading"><MarketIcon name="mine-wallet" :size="31" /><text>金额明细</text></view>
          <view class="amount-line"><text>商品退款</text><text>¥{{ yuan(draft.goods / 100) }}</text></view>
          <view class="amount-line"><text>配送费</text><text>{{ scope === 'whole_order' ? '¥' + yuan(draft.delivery / 100) : '不计入本次退款' }}</text></view>
          <view v-if="draft.points" class="amount-line"><text>预计返还抵扣积分</text><text>{{ draft.points }} 积分（以有效期为准）</text></view>
          <view class="amount-line total"><text>预计退款</text><text class="refund-amount">¥{{ yuan(draft.total / 100) }}</text></view>
        </view>
        <view v-if="submitError" class="application-alert" role="alert">
          <text>{{ submitError }}</text><button v-if="conflict" class="application-link" @tap="load">重新核对</button>
        </view>
      </template>
    </view>

    <view v-if="canApply && !submitted && !loading && !error && !editingReason" class="application-dock ui-fixed">
      <view class="dock-total"><text>预计退款</text><text class="refund-amount">¥{{ yuan(draft.total / 100) }}</text></view>
      <button class="application-primary" :disabled="submitting || !draft.total || conflict" @tap="submit">{{ submitting ? '提交中…' : '提交售后申请' }}</button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { onLoad, onShow, onUnload } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import MarketIcon from '@/components/MarketIcon.vue'
import ProductCover from '@/components/ProductCover.vue'
import { fetchProduct, yuan } from '@/services/api'
import { ConsumerApiError, fetchOrder, newRequestId, requestAfterSale, token, type AfterSaleKind, type AfterSaleRequest, type ConsumerOrder, type OrderItem } from '@/services/consumer'
import { afterSaleResultUrl, caseUrl, hasRefundOption } from '@/services/after-sale-ui'
import { applicationPreview, maximumRefundReason, minimumRefundReason, refundableLines, refundDraft, submitSampleRefund, type RefundScope } from '@/services/after-sale-application'
import { requestWechatSubscribe } from '@/services/notifications'
import { storefrontPhotos } from '@/services/storefront-media'

const orderId = ref('')
const shopId = ref('')
const order = ref<ConsumerOrder>()
const demo = ref(false)
const loading = ref(true)
const error = ref('')
const retryable = ref(false)
const needsLogin = ref(false)
const conflict = ref(false)
const editingReason = ref(false)
const reason = ref('')
const reasonError = ref('')
const submitError = ref('')
const submitting = ref(false)
const scope = ref<RefundScope>('items')
const kind = ref<AfterSaleKind>('refund_only')
const quantities = ref<Record<string, number>>({})
const images = ref<Record<string, string>>({})
const submitted = ref<AfterSaleRequest>()
const requestIds = new Map<string, string>()
let active = true
let owner = ''
let shown = false
let returnFromLogin = false
let loadSequence = 0

const shop = computed(() => order.value?.stores.find(row => row.id === shopId.value))
const canReturn = computed(() => !demo.value && ['shipped','completed'].includes(shop.value?.status || ''))
const canApply = computed(() => !!shop.value && hasRefundOption(shop.value))
const activeCase = computed(() => shop.value?.after_sale || shop.value?.after_sales[0])
const blockedReason = computed(() => !shop.value ? '没有找到这家店铺的订单。'
  : shop.value.after_sale_options.in_progress ? '此店铺已有售后申请正在处理。'
  : '这笔店铺订单当前没有可申请退款的商品。')
const eligibleIds = computed(() => new Set((shop.value ? refundableLines(shop.value) : []).map(item => item.id)))
const draft = computed(() => refundDraft(shop.value,scope.value,quantities.value))
const reasonLength = computed(() => Array.from(reason.value).length)

watch(reason, () => { reasonError.value = '' })
function canChoose(item: OrderItem) { return eligibleIds.value.has(item.id) }
function quantity(item: OrderItem) { return Math.min(quantities.value[item.id] || 0, item.refundable_quantity) }
function setQuantity(item: OrderItem, amount: number) {
  if (!submitting.value && canChoose(item)) quantities.value[item.id] = Math.max(0, Math.min(amount, item.refundable_quantity))
}
function toggleItem(item: OrderItem) { setQuantity(item, quantity(item) ? 0 : 1) }
function setScope(value: RefundScope) {
  if (!submitting.value) scope.value = value
}

async function load() {
  if (!active || submitting.value) return
  error.value = ''
  retryable.value = false
  needsLogin.value = false
  loading.value = true
  const sequence = ++loadSequence
  const account = token()
  if (account !== owner) {
    order.value = undefined
    submitted.value = undefined
    reason.value = ''
    quantities.value = {}
    requestIds.clear()
  }
  owner = account
  try {
    if (!orderId.value || !shopId.value) {
      error.value = '缺少订单或店铺信息，请从原订单重新发起。'
      return
    }
    const preview = applicationPreview(orderId.value)
    demo.value = !!preview
    if (!preview && !account) {
      needsLogin.value = true
      error.value = '登录后可申请自己订单的退款。'
      return
    }
    const value = preview?.order || await fetchOrder(orderId.value)
    if (!active || sequence !== loadSequence || (!preview && token() !== account)) return
    order.value = value
    const current = shop.value
    if (current) {
      const options = current.after_sale_options
      if (!options.items_available) scope.value = 'whole_order'
      else if (!options.whole_order_available) scope.value = 'items'
      quantities.value = Object.fromEntries(refundableLines(current).map(item => [item.id,quantity(item)]))
      if (preview) images.value = preview.images
      else for (const id of new Set(current.items.map(item => item.product_id))) {
        if (id in images.value) continue
        void fetchProduct(id)
          .then(product => { if (active) images.value[id] = storefrontPhotos(product)[0] || '' })
          .catch(() => {})
      }
    }
    conflict.value = false
    submitError.value = ''
  } catch (reason) {
    if (!active || sequence !== loadSequence) return
    if (token() !== account) return
    if (reason instanceof ConsumerApiError && (reason.status === 403 || reason.status === 404)) {
      order.value = undefined
      error.value = '这笔订单暂不可查看，请返回订单列表。'
    } else {
      retryable.value = true
      error.value = '暂时无法核对订单，请重新加载。'
    }
  } finally {
    if (active && sequence === loadSequence) {
      if (!demo.value && token() !== account) {
        order.value = undefined
        needsLogin.value = !token()
        retryable.value = !needsLogin.value
        error.value = needsLogin.value ? '登录已过期，请重新登录。' : '账号已切换，请重新加载。'
      }
      loading.value = false
    }
  }
}

async function submit() {
  if (submitting.value || submitted.value || conflict.value || loading.value || error.value || !draft.value.total || !shop.value || !order.value) return
  const value = order.value
  const store = shop.value
  const memo = reason.value.trim()
  if (Array.from(memo).length < minimumRefundReason) {
    reasonError.value = '请填写至少 8 个字的申请原因。'
    uni.pageScrollTo({ selector:'.reason-input', duration:180 })
    return
  }
  const account = token()
  if (!demo.value && (!account || account !== owner)) return void load()
  const selection = draft.value
  const mode = scope.value
  const requestedKind = canReturn.value ? kind.value : 'refund_only'
  const items = mode === 'items' ? selection.items : undefined
  const signature = JSON.stringify([requestedKind,mode,memo,items])
  const requestId = requestIds.get(signature) || newRequestId()
  submitting.value = true
  submitError.value = ''
  try {
    const confirmed = await new Promise<boolean>(resolve => uni.showModal({
      title:'提交售后申请',
      content:(requestedKind === 'return_refund' ? '申请退货退款 ¥' : '申请仅退款 ¥') + yuan(selection.total / 100)
        + '，' + (mode === 'whole_order' ? '含配送费 ¥' + yuan(selection.delivery / 100) : '不含配送费') + '。提交后等待商家审核。',
      confirmText:'确认提交', cancelText:'返回核对',
      success:result => resolve(result.confirm), fail:() => resolve(false),
    }))
    if (!confirmed || !active) return
    if (!demo.value && token() !== account) { submitting.value = false; await load(); return }
    if (!demo.value) await requestWechatSubscribe(['refund_updated'])
    requestIds.set(signature,requestId)
    const record = demo.value ? submitSampleRefund(orderId.value,value,store,memo,mode,selection)
      : await requestAfterSale(store.id,memo,requestId,items,requestedKind)
    if (!active) return
    if (!demo.value && token() !== account) { submitting.value = false; await load(); return }
    submitted.value = record
    openResult()
  } catch (reason) {
    if (!active) return
    if (!demo.value && token() !== account) { submitting.value = false; await load(); return }
    if (reason instanceof ConsumerApiError && [403,404,409,422].includes(reason.status)) {
      conflict.value = true
      submitError.value = reason.message
    } else {
      submitError.value = '暂时无法确认提交结果。重试相同内容会沿用原申请编号。'
    }
  } finally {
    if (active) submitting.value = false
  }
}

function login() {
  returnFromLogin = true
  uni.navigateTo({ url:'/pages/auth/login' })
}
function openCase() {
  if (activeCase.value) uni.navigateTo({ url:caseUrl(orderId.value,shopId.value,activeCase.value.id) })
}
function openResult() {
  if (submitted.value) uni.redirectTo({ url:afterSaleResultUrl(orderId.value,shopId.value,submitted.value.id) })
}
function back() {
  if (submitting.value) return
  uni.navigateBack({ fail:() => uni.redirectTo({ url:caseUrl() }) })
}
onLoad(options => {
  orderId.value = typeof options?.order === 'string' ? options.order : ''
  shopId.value = typeof options?.shop === 'string' ? options.shop : ''
})
onShow(() => {
  if (!shown || returnFromLogin || (!demo.value && token() !== owner)) void load()
  shown = true
  returnFromLogin = false
})
onUnload(() => { active = false })
</script>

<style scoped src="./application.css"></style>
