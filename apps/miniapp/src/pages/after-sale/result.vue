<template>
  <view class="application-page ui-page">
    <view class="application-nav"><AccountPageHeader title="申请结果" custom-back @back="back" /></view>
    <view class="application-body">
      <template v-if="result">
        <view class="application-panel state-panel result-hero" role="status">
          <view class="result-mark" aria-hidden="true">✓</view>
          <text class="state-title">申请已提交</text>
          <text class="application-muted">{{ result.awaitingReview ? '等待商家审核，处理结果会更新到售后进度。' : '审核或退款状态已更新，可查看最新进度。' }}</text>
          <text v-if="demo" class="application-badge">演示申请</text>
        </view>

        <view class="application-panel">
          <view class="application-heading"><MarketIcon name="mine-orders" :size="33" /><text>申请信息</text><text class="result-status">{{ result.status }}</text></view>
          <view class="result-line"><text>售后单号</text><text>{{ result.id }}</text></view>
          <view class="result-line"><text>店铺</text><text>{{ result.shopName }}</text></view>
          <view class="result-line"><text>申请类型</text><text>{{ result.scope === 'whole_order' ? '整笔退款' : '按商品退款' }}</text></view>
          <view class="result-line"><text>配送费</text><text>{{ result.scope === 'whole_order' ? '已计入 ¥' + yuan(result.deliveryFee) : '未计入本次退款' }}</text></view>
          <view class="result-line"><text>申请退款</text><text class="refund-amount">¥{{ yuan(result.amount) }}</text></view>
        </view>

        <view class="application-panel">
          <view class="application-heading"><MarketIcon name="mine-package" :size="31" /><text>退款商品</text></view>
          <AfterSaleProducts :products="result.products" :catalog="images" />
        </view>

        <view class="result-actions">
          <button class="application-primary" @tap="openProgress">查看售后进度</button>
          <button class="application-outline" @tap="openOrder">返回订单</button>
        </view>
      </template>

      <view v-else class="application-panel state-panel">
        <MarketIcon name="mine-orders" :size="52" />
        <text class="state-title">{{ loading ? '正在读取申请结果…' : '暂时无法查看申请结果' }}</text>
        <text v-if="!loading" class="application-muted">{{ error }}</text>
        <button v-if="!loading && needsLogin" class="application-primary" @tap="login">去登录</button>
        <button v-else-if="!loading && retryable" class="application-primary" @tap="load">重新加载</button>
        <button v-if="!loading" class="application-outline" @tap="openOrder">返回订单</button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { onLoad, onShow, onUnload } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import AfterSaleProducts from '@/components/AfterSaleProducts.vue'
import MarketIcon from '@/components/MarketIcon.vue'
import { fetchProduct, yuan } from '@/services/api'
import { ConsumerApiError, fetchOrder, token, type AfterSaleRequest, type ConsumerOrder, type StoreOrder } from '@/services/consumer'
import { caseUrl, findShopSale, toRefundCase, type RefundCase } from '@/services/after-sale-ui'
import { applicationPreview, sampleRefund } from '@/services/after-sale-application'
import { storefrontPhotos } from '@/services/storefront-media'

const orderId = ref('')
const shopId = ref('')
const saleId = ref('')
const demo = ref(false)
const result = ref<RefundCase & { deliveryFee: string; awaitingReview: boolean }>()
const images = ref<Record<string, string>>({})
const loading = ref(true)
const error = ref('')
const retryable = ref(false)
const needsLogin = ref(false)
let active = true
let shown = false
let owner = ''
let sequence = 0
let returnFromLogin = false

async function load() {
  const request = ++sequence
  const account = token()
  owner = account
  result.value = undefined
  loading.value = true
  retryable.value = false
  needsLogin.value = false
  error.value = ''
  const stillCurrent = () => active && request === sequence && (demo.value || token() === account)
  try {
    if (!orderId.value || !shopId.value || !saleId.value) {
      error.value = '缺少申请信息，请从售后记录查看。'
      return
    }
    const preview = applicationPreview(orderId.value)
    demo.value = !!preview
    let order: ConsumerOrder
    let shop: StoreOrder | undefined
    let sale: AfterSaleRequest | undefined
    if (preview) {
      const saved = sampleRefund(orderId.value,shopId.value,saleId.value)
      if (!saved) { error.value = '本次演示记录已结束，可从申请页重新演示。'; return }
      order = saved.order
      shop = saved.shop
      sale = saved.sale
      images.value = preview.images
    } else {
      if (!account) {
        needsLogin.value = true
        error.value = '登录后可查看自己的售后申请。'
        return
      }
      order = await fetchOrder(orderId.value)
      if (!stillCurrent()) return
      shop = order.stores.find(row => row.id === shopId.value)
      sale = shop ? await findShopSale(shop,saleId.value,stillCurrent) : undefined
    }
    if (!stillCurrent()) return
    if (!shop || !sale) { error.value = '这条售后申请暂不可查看。'; return }
    const view = toRefundCase(order,shop,sale)
    result.value = { ...view, deliveryFee:shop.delivery_fee, awaitingReview:sale.status === 'requested' }
    if (!demo.value) for (const id of new Set(view.products.flatMap(item => item.productId ? [item.productId] : []))) {
      void fetchProduct(id).then(product => {
        if (stillCurrent()) images.value[id] = storefrontPhotos(product)[0] || ''
      }).catch(() => {})
    }
  } catch (reason) {
    if (!stillCurrent()) return
    retryable.value = !(reason instanceof ConsumerApiError && [403,404].includes(reason.status))
    error.value = retryable.value ? '网络或服务暂不可用，请重新加载。' : '这条售后申请暂不可查看。'
  } finally {
    if (active && request === sequence) {
      if (!demo.value && token() !== account) {
        result.value = undefined
        needsLogin.value = !token()
        retryable.value = !needsLogin.value
        error.value = needsLogin.value ? '登录已过期，请重新登录。' : '账号已切换，请重新加载。'
      }
      loading.value = false
    }
  }
}

function openProgress() {
  if (result.value && (demo.value || token() === owner))
    uni.navigateTo({ url:caseUrl(orderId.value,shopId.value,saleId.value) })
}
function login() {
  returnFromLogin = true
  uni.navigateTo({ url:'/pages/auth/login' })
}
function openOrder() {
  const previous = getCurrentPages().slice(-2,-1)[0]?.route
  if (previous === 'pages/orders/index' || previous === 'pages/orders/detail') return uni.navigateBack()
  const url = orderId.value && !demo.value ? '/pages/orders/detail?id=' + encodeURIComponent(orderId.value) : '/pages/orders/index'
  uni.redirectTo({ url })
}
function back() { uni.navigateBack({ fail:openOrder }) }
onLoad(options => {
  orderId.value = typeof options?.order === 'string' ? options.order : ''
  shopId.value = typeof options?.shop === 'string' ? options.shop : ''
  saleId.value = typeof options?.case === 'string' ? options.case : ''
})
onShow(() => {
  if (!shown || returnFromLogin || (!demo.value && owner !== token())) void load()
  shown = true
  returnFromLogin = false
})
onUnload(() => { active = false })
</script>

<style scoped src="./application.css"></style>
