<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { money } from '../api/catalog'
import { deliveryWindowLabel, merchantApi, orderStatusLabel, orderStatuses, type MerchantOrder, type OrderFilter, type OrderPage } from '../api/merchant'
import AppIcon from '../components/AppIcon.vue'
import ActionConfirmDialog from '../components/ActionConfirmDialog.vue'
import CarrierFields from '../components/CarrierFields.vue'
import ProductVisual from '../components/ProductVisual.vue'
import { merchantShippingLabels } from '../api/shipping'

const route = useRoute()
const router = useRouter()
const filters = [
  { key: 'all', label: '全部订单' }, { key: 'ready_to_ship', label: '可发货' },
  { key: 'after_sale_requested', label: '待审核售后' },
  ...Object.entries(orderStatuses).map(([key, label]) => ({ key: key as keyof typeof orderStatuses, label })),
] as const
const workflowFilters = [
  { key: 'ready_to_ship', label: '可发货', icon: 'truck' },
  { key: 'after_sale_requested', label: '待审核售后', icon: 'refresh' },
  { key: 'shipped', label: '配送中', icon: 'location' },
] as const
const pageSize = 12
const loading = ref(true)
const error = ref('')
const notice = ref('')
const keyword = ref('')
const data = ref<OrderPage | null>(null)
const page = computed(() => {
  const value = Number(route.query.page)
  return Number.isSafeInteger(value) && value >= 1 ? Math.min(value, 100000) : 1
})
const pageCount = computed(() => Math.max(1, Math.ceil((data.value?.total ?? 0) / pageSize)))
const defaultFilter = computed(() => route.path === '/fulfillment' ? 'ready_to_ship' : 'all')
const selectedFilter = computed<OrderFilter | 'all'>(() => {
  const fromUrl = route.query.status
  return filters.find(filter => filter.key === fromUrl)?.key ?? defaultFilter.value
})
const appliedSearch = computed(() => typeof route.query.q === 'string' ? route.query.q.slice(0, 80).trim() : '')
const liveSessionId = computed(() => typeof route.query.live === 'string' ? route.query.live : '')
const hasFilters = computed(() => Boolean(appliedSearch.value || liveSessionId.value || selectedFilter.value !== defaultFilter.value))
let sequence = 0

function changeFilter(status: OrderFilter | 'all', nextPage = 1, q = appliedSearch.value, live = liveSessionId.value) {
  void router.push({ path: route.path, query: {
    status, ...(q ? { q } : {}), ...(live ? { live } : {}), ...(nextPage > 1 ? { page: String(nextPage) } : {}),
  } })
}
const statusSelection = computed({
  get: () => selectedFilter.value,
  set: value => changeFilter(value),
})
function search() {
  const q = keyword.value.trim()
  if (page.value === 1 && q === appliedSearch.value) void load()
  else changeFilter(selectedFilter.value, 1, q)
}
function resetFilters() {
  keyword.value = ''
  changeFilter(defaultFilter.value, 1, '', '')
}
async function load() {
  const request = ++sequence
  loading.value = true
  error.value = ''
  try {
    const response = await merchantApi.orders({
      limit: pageSize,
      offset: (page.value - 1) * pageSize,
      status: selectedFilter.value === 'all' ? undefined : selectedFilter.value,
      q: appliedSearch.value,
      liveSessionId: liveSessionId.value,
    })
    if (request !== sequence) return
    data.value = response
    if (page.value > pageCount.value) changeFilter(selectedFilter.value, pageCount.value)
  } catch (reason) {
    if (request === sequence) {
      data.value = null
      error.value = reason instanceof Error ? reason.message : '订单加载失败'
    }
  } finally {
    if (request === sequence) loading.value = false
  }
}
watch(() => route.fullPath, () => {
  keyword.value = appliedSearch.value
  void load()
}, { immediate: true })

function dateText(value: string) {
  return new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })
}
function shipmentBlocked(row: MerchantOrder) {
  return row.shipment_blocked
}
function isPickupOrder(row: MerchantOrder) {
  return row.fulfillment_mode === 'pickup'
}
function isPaidOrder(row: MerchantOrder) {
  return !['pending_payment', 'expired', 'cancelled'].includes(row.status)
}
function canVerifyPickup(row: MerchantOrder) {
  return isPickupOrder(row) && row.status === 'awaiting_fulfillment' && !shipmentBlocked(row) && !row.pickup_verified_at
}
function paymentMethodMeta(method?: MerchantOrder['payment_method']) {
  if (method === 'wallet') return { label: '储值余额支付', cls: 'wallet' }
  if (method === 'wallet_wechat') return { label: '储值+微信', cls: 'wallet-mix' }
  return null
}
function centsText(cents: number) {
  const safe = Math.max(0, Math.round(cents))
  return money(`${Math.floor(safe / 100)}.${String(safe % 100).padStart(2, '0')}`)
}

const confirmDialog = ref<InstanceType<typeof ActionConfirmDialog> | null>(null)
const verifyingId = ref('')
const verifyError = ref('')
async function verifyPickup(row: MerchantOrder) {
  if (verifyingId.value || !canVerifyPickup(row)) return
  const codeText = row.pickup_code ? `（核销码 ${row.pickup_code}）` : ''
  const accepted = await confirmDialog.value?.ask({
    title: '确认核销自提订单',
    description: `请核对提货人与商品${codeText}。确认已完成现场自提交付？`,
    action: '确认核销',
    destructive: false,
  })
  if (!accepted) return
  verifyingId.value = row.id
  verifyError.value = ''
  notice.value = ''
  try {
    await merchantApi.verifyMerchantPickupOrder(row.id, row.pickup_code || undefined)
    notice.value = row.pickup_code ? `已核销自提订单：${row.pickup_code}` : '已核销自提订单。'
    await load()
  } catch (reason) {
    verifyError.value = reason instanceof Error ? reason.message : '核销自提订单失败'
  } finally {
    verifyingId.value = ''
  }
}

const shipmentDialog = ref<HTMLDialogElement | null>(null)
const shipment = ref<MerchantOrder | null>(null)
const carrier = ref('')
const providerCode = ref('')
const tracking = ref('')
const shipError = ref('')
const shipping = ref(false)
function openShipment(row: MerchantOrder) {
  shipment.value = row
  carrier.value = ''
  providerCode.value = ''
  tracking.value = ''
  shipError.value = ''
  shipmentDialog.value?.showModal()
}
async function submitShipment() {
  if (!shipment.value || shipping.value) return
  const localDelivery = !!shipment.value.delivery_slot
  if (!localDelivery && shipment.value.wechat_shipping_enabled && !providerCode.value) {
    shipError.value = '请选择微信支持的快递公司。'
    return
  }
  if (!localDelivery && (carrier.value.trim().length < 2 || !/^[A-Za-z0-9-]{4,100}$/.test(tracking.value.trim()))) {
    shipError.value = '请输入物流公司和有效运单号。'; return
  }
  shipping.value = true
  shipError.value = ''
  notice.value = ''
  try {
    await merchantApi.shipOrder(shipment.value.id, localDelivery ? '商家配送' : carrier.value.trim(), localDelivery ? undefined : tracking.value.trim(), providerCode.value || undefined)
    shipmentDialog.value?.close()
    notice.value = localDelivery ? '已记录开始配送。' : '已记录发货。'
    await load()
  } catch (reason) {
    shipError.value = reason instanceof Error ? reason.message : '发货失败'
  } finally { shipping.value = false }
}
</script>

<template>
  <div class="page-flow orders-page" :class="{ 'fulfillment-page': route.path === '/fulfillment' }">
    <header class="page-heading">
      <div><h1>{{ route.path === '/fulfillment' ? '配送履约' : '订单管理' }}</h1>
        <p>{{ route.path === '/fulfillment' ? '查看可发货订单与配送进度' : '按状态筛选，查询子订单与售后' }}</p></div>
      <button type="button" class="outline-button" :disabled="loading" @click="load"><AppIcon name="refresh" :size="16" />刷新</button>
    </header>
    <p v-if="notice" class="success-notice" role="status">{{ notice }}</p>
    <p v-if="verifyError" class="alert-error" role="alert">{{ verifyError }}</p>
    <section class="panel order-panel">
      <div class="status-strip">
        <div class="status-strip-group" role="group" aria-label="订单状态筛选">
          <button v-for="item in filters" :key="item.key" type="button"
            :aria-pressed="selectedFilter === item.key" @click="changeFilter(item.key)">
            {{ item.label }} <small v-if="data?.status_counts">{{ data.status_counts[item.key] }}</small>
          </button>
        </div>
      </div>
      <div class="order-controls">
        <label class="select-wrap mobile-order-filter"><span>订单状态</span>
          <select v-model="statusSelection">
            <option v-for="item in filters" :key="item.key" :value="item.key">
              {{ item.label }}{{ data ? '（' + data.status_counts[item.key] + '）' : '' }}
            </option>
          </select>
        </label>
        <form class="order-search" role="search" aria-label="订单搜索" @submit.prevent="search">
          <label class="filter-search"><AppIcon name="search" :size="17" /><input v-model="keyword" type="search" maxlength="80" aria-label="搜索订单" placeholder="订单号、商品名称或店铺名称" /></label>
          <button class="primary-button" type="submit">查询</button>
        </form>
        <div v-if="appliedSearch || liveSessionId" class="applied-filters" aria-label="已应用的筛选">
          <button v-if="appliedSearch" class="filter-chip" type="button" aria-label="移除订单搜索"
            @click="keyword = ''; changeFilter(selectedFilter, 1, '')">
            <span>关键词 {{ appliedSearch }}</span><AppIcon name="close" :size="14" />
          </button>
          <button v-if="liveSessionId" class="filter-chip" type="button" aria-label="移除直播场次筛选"
            @click="changeFilter(selectedFilter, 1, appliedSearch, '')">
            <AppIcon name="video" :size="15" /><span>{{ data?.live_filter?.title || '场次 ' + liveSessionId.slice(0, 8) }}</span><AppIcon name="close" :size="14" />
          </button>
        </div>
      </div>
    <section class="order-metrics" aria-label="快捷订单筛选">
      <button v-for="item in workflowFilters" :key="item.key" :class="item.key" type="button" :aria-pressed="selectedFilter === item.key" @click="changeFilter(item.key)">
        <span class="queue-icon"><AppIcon :name="item.icon" :size="18" /></span>
        <span class="queue-copy"><span>{{ item.label }}</span><strong>{{ data?.status_counts[item.key] ?? '—' }}</strong></span>
        <AppIcon class="queue-arrow" name="chevron" :size="15" />
      </button>
    </section>
      <div class="table-scroller" :aria-busy="loading">
        <table class="data-table order-table" role="table" aria-label="店铺订单">
          <thead><tr role="row"><th scope="col">子订单 / 店铺</th><th scope="col">商品信息</th><th scope="col">订单状态</th><th scope="col">应付金额</th><th scope="col">操作</th></tr></thead>
          <tbody role="rowgroup">
            <tr v-if="loading || !data?.items.length" class="list-state-row">
              <td colspan="5">
                <div class="skeleton-stack" v-if="loading" role="status" aria-label="正在加载订单">
                  <div class="skeleton-row" style="height: 44px; width: 100%" />
                  <div class="skeleton-row" style="height: 44px; width: 96%" />
                  <div class="skeleton-row" style="height: 44px; width: 90%" />
                  <div class="skeleton-row" style="height: 44px; width: 84%" />
                </div>
                <div v-else-if="error" class="workspace-list-state" role="alert">
                  <AppIcon class="list-state-icon" name="info" :size="21" /><strong>订单加载失败</strong>
                  <p>{{ error }}</p><button class="outline-button" type="button" @click="load">重新加载</button>
                </div>
                <div v-else class="workspace-list-state">
                  <AppIcon class="list-state-icon" name="bag" :size="21" />
                  <strong>{{ hasFilters ? '暂无符合筛选条件的订单' : selectedFilter === 'ready_to_ship' ? '暂无可发货订单' : '暂无订单' }}</strong>
                  <button v-if="hasFilters" class="outline-button" type="button" @click="resetFilters">重置筛选</button>
                </div>
              </td>
            </tr>
            <tr v-for="row in loading ? [] : data?.items" :key="row.id" class="order-row" role="row">
              <td class="order-identity" role="cell">
                <strong class="order-id" :title="row.id">{{ row.id.slice(0, 8) }}</strong>
                <div v-if="isPickupOrder(row) || paymentMethodMeta(row.payment_method)" class="order-badges">
                  <span v-if="isPickupOrder(row)" class="order-badge pickup">本地自提</span>
                  <span v-if="paymentMethodMeta(row.payment_method)" :class="['order-badge', paymentMethodMeta(row.payment_method)!.cls]">
                    {{ paymentMethodMeta(row.payment_method)!.label }}
                  </span>
                </div>
                <small class="row-meta">{{ row.store_name }}<span class="order-date">{{ dateText(row.created_at) }}</span></small>
                <span v-for="source in row.live_sources" :key="source.id" class="order-source"><AppIcon name="video" :size="14" />{{ source.title }}</span>
                <small v-if="isPickupOrder(row) && row.pickup_point_name" class="row-meta">自提点 {{ row.pickup_point_name }}</small>
                <small v-if="isPickupOrder(row) && isPaidOrder(row) && row.pickup_code" class="row-meta pickup-code-line">核销码 <code>{{ row.pickup_code }}</code></small>
                <small v-else-if="row.delivery_slot" class="row-meta">预约 {{ deliveryWindowLabel(row.delivery_slot) }}</small>
              </td>
              <td class="order-goods" role="cell">
                <div v-for="item in row.items.slice(0, 2)" :key="item.product_id" class="order-line">
                  <ProductVisual class="order-line-thumb" :name="item.name" :image-url="item.image_url" />
                  <div class="order-line-copy"><span>{{ item.name }}</span><small>{{ item.unit }} × {{ item.quantity }}</small></div>
                </div>
                <small v-if="row.items.length > 2" class="row-meta">共 {{ row.items.length }} 种商品</small>
              </td>
              <td class="order-state" role="cell"><span :class="['workflow-status', row.status]">{{ orderStatusLabel(row.status) }}</span>
                <small v-if="isPickupOrder(row) && row.pickup_verified_at" class="row-meta">已核销 {{ dateText(row.pickup_verified_at) }}</small>
                <small v-else-if="isPickupOrder(row) && row.status === 'awaiting_fulfillment'" class="row-meta">待自提核销</small>
                <small v-if="row.after_sale?.status === 'requested'" class="row-meta after-sale">售后待审核</small>
                <small v-else-if="shipmentBlocked(row)" class="row-meta after-sale">{{ row.items.some(item => item.fulfillment_quantity > 0) ? '售后处理中' : '已退款 · 无需发货' }}</small>
                <small v-else-if="row.shipping_tracking" class="row-meta">{{ row.shipping_carrier }} {{ row.shipping_tracking }}</small>
                <small v-if="row.wechat_shipping?.status && row.wechat_shipping.status !== 'disabled' && ['shipped', 'completed'].includes(row.status)" class="row-meta">
                  微信 · {{ merchantShippingLabels[row.wechat_shipping.status] }}
                </small>
              </td>
              <td class="order-subtotal" role="cell">
                {{ money(row.charge_amount) }}
                <small v-if="row.wallet_applied_cents && row.wallet_applied_cents > 0" class="row-meta wallet-meta">储值抵扣 {{ centsText(row.wallet_applied_cents) }}</small>
              </td>
              <td class="order-entry" role="cell"><div class="order-actions">
                <RouterLink class="text-link" :to="{ name: 'order-detail', params: { id: row.id }, query: { returnTo: route.fullPath } }">{{ row.after_sale?.status === 'requested' ? '处理售后' : '订单详情' }}</RouterLink>
                <button v-if="canVerifyPickup(row)" type="button" class="outline-button fulfillment-action pickup-verify-action" :disabled="verifyingId === row.id" @click="verifyPickup(row)">{{ verifyingId === row.id ? '核销中…' : '核销自提' }}</button>
                <button v-else-if="row.status === 'awaiting_fulfillment' && !shipmentBlocked(row) && !isPickupOrder(row)" type="button" class="outline-button fulfillment-action" @click="openShipment(row)">{{ row.delivery_slot ? '开始配送' : '录入发货' }}</button>
              </div></td>
            </tr>
          </tbody>
        </table>
      </div>
      <footer v-if="!loading && data && data.total" class="table-footer">
        <span role="status">共 {{ data.total }} 笔订单</span>
        <div class="page-actions"><button type="button" :disabled="loading || page <= 1" @click="changeFilter(selectedFilter, page - 1)">上一页</button><span>{{ page }} / {{ pageCount }}</span><button type="button" :disabled="loading || page >= pageCount" @click="changeFilter(selectedFilter, page + 1)">下一页</button></div>
      </footer>
    </section>

    <dialog ref="shipmentDialog" class="shipment-dialog" aria-labelledby="shipment-title" @cancel="shipping && $event.preventDefault()">
      <form @submit.prevent="submitShipment">
        <h2 id="shipment-title">{{ shipment?.delivery_slot ? '开始配送' : '录入发货' }}</h2>
        <div v-if="shipment" class="shipment-summary">
          <AppIcon name="truck" :size="20" />
          <div><strong>{{ shipment.items[0]?.name || shipment.store_name }}</strong><small>{{ shipment.store_name }} · 子订单 {{ shipment.id.slice(0, 8) }}</small></div>
        </div>
        <p v-if="shipment?.delivery_slot">预约 {{ deliveryWindowLabel(shipment.delivery_slot) }}。实际出发配送后再确认。</p>
        <template v-else>
        <CarrierFields v-if="shipment" :official="shipment.wechat_shipping_enabled" :disabled="shipping"
          v-model:carrier="carrier" v-model:provider-code="providerCode" v-model:tracking="tracking" />
        <p>请在实际交付承运人后确认。</p>
        </template>
        <p v-if="shipError" class="alert-error" role="alert">{{ shipError }}</p>
        <footer><button type="button" class="outline-button" :disabled="shipping" @click="shipmentDialog?.close()">取消</button><button type="submit" class="primary-button" :disabled="shipping">{{ shipping ? '提交中…' : shipment?.delivery_slot ? '确认配送' : '确认发货' }}</button></footer>
      </form>
    </dialog>
    <ActionConfirmDialog ref="confirmDialog" />
  </div>
</template>

<style scoped>
.order-panel .status-strip { overflow-x: visible; }
.order-panel .status-strip-group { display: flex; flex-wrap: wrap; min-width: 0; padding: 10px 16px; gap: 6px; }
.order-panel .status-strip-group button { border: 0; border-radius: 999px; padding: 5px 11px; margin: 0; font-size: 12px; }
.order-panel .status-strip-group button[aria-pressed="true"] { color: #ffffff; background: #dc2430; }
.order-panel .status-strip-group button[aria-pressed="true"] small { background: rgba(255, 255, 255, 0.24); color: #ffffff; }
.fulfillment-page .order-table th { background:#f8f8fa; }

.order-metrics { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:10px; padding:0 14px 13px; }
.order-metrics button { --queue-bg:#fff2f3; --queue-ink:#dc2430; display:flex; gap:11px; align-items:center; text-align:left; border:1px solid #ececf1; border-radius:12px; background:#fafafa; color:var(--ink); padding:14px 16px; min-width:0; }
.order-metrics button + button { border-left:1px solid var(--border); }
.order-metrics button:focus-visible { outline-offset:-3px; }
.order-metrics .after_sale_requested { --queue-bg:#fbefde; --queue-ink:#945115; }
.order-metrics .shipped { --queue-bg:#fff2f3; --queue-ink:#dc2430; }
.order-metrics button:hover,.order-metrics button[aria-pressed=true] { background:#f8f8fa; }
.order-metrics button[aria-pressed=true] { box-shadow:inset 0 -2px var(--merchant-accent); }
.queue-icon { display:grid; place-items:center; width:38px; height:38px; flex:none; border-radius:7px; background:var(--queue-bg); color:var(--queue-ink); }
.queue-copy { display:grid; gap:3px; color:var(--muted); font-size:12px; font-weight:650; }
.queue-copy strong { font-size:24px; line-height:1.1; color:var(--ink); font-variant-numeric:tabular-nums; }
.queue-arrow { margin-left:auto; color:var(--queue-ink); flex:none; }
.shipment-summary { display:flex; gap:10px; align-items:center; padding:13px; border-radius:7px; background:var(--merchant-accent-soft); color:var(--ink); margin:14px 0 15px; }
.shipment-summary small { display:block; margin-top:4px; font-size:12px; color:var(--muted); }
.shipment-dialog :deep(label + label) { margin-top:12px; }
.after-sale { color:#865123; }
.order-controls { display: grid; gap: 10px; padding: 12px 16px; }
.mobile-order-filter { display: none; }
.order-search { display: flex; align-items: center; gap: 8px; }
.order-search .filter-search { flex: 0 1 360px; min-width: 0; }
.order-search .primary-button { align-self: stretch; }
.applied-filters { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.filter-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 100%;
  padding: 3px 8px;
  background: var(--merchant-accent-soft);
  border: 1px solid #f7c6ca;
  border-radius: 999px;
  color: #dc2430;
  font-size: 12px;
  text-align: left;
}
.filter-chip:hover { border-color: #dc2430; }
.filter-chip span { overflow-wrap: anywhere; }
.filter-chip svg { flex: none; }
.order-table { min-width: 690px; white-space: normal; }
.order-table th, .order-table .order-row td { padding-block:10px; }
.order-table strong { color: var(--ink); }
.row-meta { display: block; color: var(--muted); font-size: 12px; margin-top: 3px; }
.order-date { display: block; margin-top: 2px; font-variant-numeric: tabular-nums; }
.order-id, .order-subtotal { font-variant-numeric: tabular-nums; white-space: nowrap; }
.order-badges { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
.order-badge { display: inline-flex; align-items: center; padding: 1px 7px; border-radius: 999px; font-size: 11px; font-weight: 600; border: 1px solid transparent; white-space: nowrap; }
.order-badge.pickup { background: #eff6ff; color: #1d4ed8; border-color: #bfdbfe; }
.order-badge.wallet { background: #ecfdf3; color: #15803d; border-color: #bbf7d0; }
.order-badge.wallet-mix { background: #fffbeb; color: #b45309; border-color: #fde68a; }
.pickup-code-line code { font-family: ui-monospace, SFMono-Regular, monospace; font-weight: 700; color: var(--ink); background: #f3f4f6; padding: 1px 5px; border-radius: 4px; }
.wallet-meta { color: #15803d; font-weight: 500; }
.order-actions .pickup-verify-action { color: #15803d; border-color: #86efac; background: #f0fdf4; }
.order-source { display: inline-flex; gap: 5px; align-items: center; margin-top: 4px; color: #666666; font-size: 11px; }
.order-source svg { flex: none; color: #dc2430; }
.order-line { display: flex; align-items: center; gap: 9px; font-weight: 650; }
.order-line + .order-line { margin-top: 6px; }
.order-line-thumb { width: 34px !important; height: 34px !important; border-radius: 8px !important; }
.order-line-thumb :deep(span) { font-size: 18px !important; }
.order-line-copy { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 7px; min-width: 0; }
.order-line + .order-line { margin-top: 5px; }
.order-line small { color: var(--muted); white-space: nowrap; font-weight: 500; }
.order-subtotal { font-weight: 750; color: var(--ink); }
.order-actions { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.order-actions .fulfillment-action { padding:5px 9px; min-height:29px; color:var(--merchant-accent); }
.page-actions { align-items: center; }
.shipment-dialog { width: min(440px, calc(100% - 32px)); border: 1px solid var(--border); border-radius: 13px; color: var(--ink); padding: 22px; }
.shipment-dialog::backdrop { background: #1415198c; }
.shipment-dialog h2 { margin: 0; font-size: 19px; }
.shipment-dialog p { font-size: 13px; color: var(--muted); }
.shipment-dialog footer { display: flex; justify-content: flex-end; gap: 9px; margin-top: 20px; }
@media (max-width: 720px) {
  .status-strip { display: none; }
  .order-controls { padding: 11px 12px; gap: 8px; }
  .mobile-order-filter { display: flex; align-items: center; gap: 10px; font-size: 13px; font-weight: 650; }
  .mobile-order-filter span { flex: none; }
  .mobile-order-filter select { flex: 1; min-width: 0; font-size: 13px; }
  .order-search .filter-search { flex: 1; }
  .order-metrics button { padding:9px 8px; gap:6px; }
  .queue-arrow { display:none; }
  .queue-icon { width:27px; height:30px; }
  .queue-copy { font-size:10px; }
  .queue-copy strong { font-size:19px; }
  .order-table { display:block; min-width:0; white-space:normal; }
  .order-table thead { position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%); }
  .order-table tbody { display:block; padding:0 11px; }
  .order-table .list-state-row, .order-table .list-state-row td { display: block; }
  .order-table .order-row { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,auto); margin-bottom:8px; border:1px solid var(--border); border-radius:8px; padding:5px 10px; }
  .order-table .order-row td { min-width:0; border:0; padding:7px 0; }
  .order-table .order-row .order-state { grid-column:2; grid-row:1; text-align:right; padding-left:10px; }
  .order-state .row-meta { max-width:110px; overflow-wrap:anywhere; }
  .order-table .order-row .order-goods { grid-column:1/-1; border-top:1px solid var(--border); }
  .order-table .order-row .order-subtotal,
  .order-table .order-row .order-entry { border-top: 1px solid var(--border); align-content: center; }
  .order-actions { justify-content:flex-end; gap: 7px; }
  .order-actions .text-link, .order-actions .fulfillment-action { min-height: 34px; }
}
</style>
