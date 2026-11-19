<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { money } from '../api/catalog'
import { merchantApi, orderStatuses, type MerchantOrder, type OrderFilter, type OrderPage } from '../api/merchant'
import AppIcon from '../components/AppIcon.vue'

const route = useRoute()
const router = useRouter()
const filters = [
  { key: 'all', label: '全部订单' }, { key: 'ready_to_ship', label: '可发货' },
  { key: 'after_sale_requested', label: '待审核售后' },
  ...Object.entries(orderStatuses).map(([key, label]) => ({ key: key as keyof typeof orderStatuses, label })),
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
const selectedFilter = computed<OrderFilter | 'all'>(() => {
  const fromUrl = route.query.status
  return filters.find(filter => filter.key === fromUrl)?.key ??
    (route.path === '/fulfillment' ? 'ready_to_ship' : 'all')
})
const appliedSearch = computed(() => typeof route.query.q === 'string' ? route.query.q.slice(0, 80).trim() : '')
let sequence = 0

function changeFilter(status: OrderFilter | 'all', nextPage = 1, q = appliedSearch.value) {
  void router.push({ path: route.path, query: {
    status, ...(q ? { q } : {}), ...(nextPage > 1 ? { page: String(nextPage) } : {}),
  } })
}
function search() { changeFilter(selectedFilter.value, 1, keyword.value.trim()) }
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
function statusLabel(status: string) {
  return orderStatuses[status as keyof typeof orderStatuses] || status
}
function shipmentBlocked(row: MerchantOrder) {
  return row.after_sale?.status === 'requested' || row.after_sale?.status === 'approved_pending_refund'
}

const shipmentDialog = ref<HTMLDialogElement | null>(null)
const shipment = ref<MerchantOrder | null>(null)
const carrier = ref('')
const tracking = ref('')
const shipError = ref('')
const shipping = ref(false)
function openShipment(row: MerchantOrder) {
  shipment.value = row
  carrier.value = ''
  tracking.value = ''
  shipError.value = ''
  shipmentDialog.value?.showModal()
}
async function submitShipment() {
  if (!shipment.value || shipping.value) return
  if (carrier.value.trim().length < 2 || !/^[A-Za-z0-9-]{4,100}$/.test(tracking.value.trim())) {
    shipError.value = '请输入物流公司和有效运单号。'; return
  }
  shipping.value = true
  shipError.value = ''
  notice.value = ''
  try {
    await merchantApi.shipOrder(shipment.value.id, carrier.value.trim(), tracking.value.trim())
    shipmentDialog.value?.close()
    notice.value = '已记录发货。'
    await load()
  } catch (reason) {
    shipError.value = reason instanceof Error ? reason.message : '发货失败'
  } finally { shipping.value = false }
}
</script>

<template>
  <div class="page-flow orders-page">
    <header class="page-heading">
      <div><h1>{{ route.path === '/fulfillment' ? '配送履约' : '订单管理' }}</h1><p>查看店铺订单、录入发货和处理售后</p></div>
      <button type="button" class="outline-button" :disabled="loading" @click="load"><AppIcon name="refresh" :size="16" />刷新</button>
    </header>
    <p v-if="notice" class="success-notice" role="status">{{ notice }}</p>
    <section class="panel order-panel">
      <div class="tabs-scroll">
        <div class="order-tabs" aria-label="订单状态筛选">
          <button v-for="item in filters" :key="item.key" type="button"
            :aria-pressed="selectedFilter === item.key" @click="changeFilter(item.key)">
            {{ item.label }} <small v-if="data?.status_counts">{{ data.status_counts[item.key] }}</small>
          </button>
        </div>
      </div>
      <form class="filter-bar order-search" @submit.prevent="search">
        <label class="filter-search"><AppIcon name="search" :size="17" /><input v-model="keyword" type="search" maxlength="80" aria-label="搜索订单" placeholder="订单号、商品名称或店铺名称" /></label>
        <button class="primary-button" type="submit">查询</button>
        <button v-if="keyword || appliedSearch" class="outline-button" type="button" @click="keyword = ''; changeFilter(selectedFilter, 1, '')">清空</button>
      </form>
      <p v-if="error" class="alert-error inside-alert" role="alert">{{ error }}</p>
      <div class="table-scroller" :aria-busy="loading">
        <table class="data-table order-table">
          <thead><tr><th>店铺 / 子订单</th><th>商品</th><th>订单状态</th><th>订单小计</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-if="loading || !data?.items.length"><td colspan="5" class="table-empty">{{ loading ? '正在加载订单…' : error ? '暂未读取到订单' : '暂无符合条件的订单' }}</td></tr>
            <tr v-for="row in loading ? [] : data?.items" :key="row.id">
              <td><strong>{{ row.store_name }}</strong><small class="row-meta order-id" :title="row.id">{{ row.id.slice(0, 8) }}</small><small class="row-meta">{{ dateText(row.created_at) }}</small></td>
              <td><div v-for="item in row.items.slice(0, 2)" :key="item.product_id" class="order-line">{{ item.name }}<small>{{ item.unit }} × {{ item.quantity }}</small></div><small v-if="row.items.length > 2" class="row-meta">共 {{ row.items.length }} 种商品</small></td>
              <td><span :class="['order-status', row.status]">{{ statusLabel(row.status) }}</span>
                <small v-if="row.after_sale?.status === 'requested'" class="row-meta after-sale">售后待审核</small>
                <small v-else-if="shipmentBlocked(row)" class="row-meta after-sale">售后已同意</small>
                <small v-else-if="row.shipping_tracking" class="row-meta">{{ row.shipping_carrier }} {{ row.shipping_tracking }}</small>
              </td>
              <td class="order-subtotal">{{ money(row.subtotal_amount) }}</td>
              <td><div class="order-actions">
                <RouterLink class="text-link" :to="'/orders/' + row.id">{{ row.after_sale?.status === 'requested' ? '处理售后' : '订单详情' }}</RouterLink>
                <button v-if="row.status === 'awaiting_fulfillment' && !shipmentBlocked(row)" type="button" class="outline-button" @click="openShipment(row)">录入发货</button>
              </div></td>
            </tr>
          </tbody>
        </table>
      </div>
      <footer v-if="data" class="table-footer">
        <span>共 {{ data.total }} 笔订单</span>
        <div class="page-actions"><button type="button" :disabled="loading || page <= 1" @click="changeFilter(selectedFilter, page - 1)">上一页</button><span>{{ page }} / {{ pageCount }}</span><button type="button" :disabled="loading || page >= pageCount" @click="changeFilter(selectedFilter, page + 1)">下一页</button></div>
      </footer>
    </section>

    <dialog ref="shipmentDialog" class="shipment-dialog" aria-labelledby="shipment-title" @cancel="shipping && $event.preventDefault()">
      <form @submit.prevent="submitShipment">
        <h2 id="shipment-title">录入发货</h2>
        <p>{{ shipment?.store_name }} · {{ shipment?.id.slice(0, 8) }}</p>
        <label>物流公司<input v-model="carrier" required maxlength="80" placeholder="例如 顺丰速运" /></label>
        <label>运单号<input v-model="tracking" required maxlength="100" placeholder="4–100 位字母、数字或横线" /></label>
        <p>请在实际交付承运人后确认。</p>
        <p v-if="shipError" class="alert-error" role="alert">{{ shipError }}</p>
        <footer><button type="button" class="outline-button" :disabled="shipping" @click="shipmentDialog?.close()">取消</button><button type="submit" class="primary-button" :disabled="shipping">{{ shipping ? '提交中…' : '确认发货' }}</button></footer>
      </form>
    </dialog>
  </div>
</template>

<style scoped>
.tabs-scroll { overflow-x: auto; border-bottom: 1px solid var(--border); }
.order-tabs { display: flex; min-width: max-content; padding: 0 14px; }
.order-tabs button { background: transparent; border: 0; border-bottom: 3px solid transparent; color: var(--muted); padding: 15px 11px 12px; font-size: 13px; white-space: nowrap; }
.order-tabs button[aria-pressed=true] { color: var(--green); border-bottom-color: var(--green); font-weight: 750; }
.order-tabs small { font-variant-numeric: tabular-nums; color: inherit; opacity: .85; margin-left: 3px; }
.order-search { margin: 15px 16px; }
.order-search .filter-search { flex: 0 1 340px; }
.order-search .primary-button { min-height: 42px; }
.order-table { min-width: 690px; }
.order-table strong { color: var(--ink); }
.row-meta { display: block; color: var(--muted); font-size: 11px; margin-top: 4px; }
.order-id, .order-subtotal { font-variant-numeric: tabular-nums; }
.order-line + .order-line { margin-top: 5px; }
.order-line small { color: var(--muted); margin-left: 7px; }
.order-status { display: inline-block; border-radius: 5px; padding: 4px 7px; font-size: 11px; font-weight: 650; background: #eef0ef; color: #54615a; }
.order-status.pending_payment, .order-status.awaiting_fulfillment, .after-sale { color: #8b510c; }
.order-status.pending_payment, .order-status.awaiting_fulfillment { background: #fff0d9; }
.order-status.shipped { background: #e4eef9; color: #255d96; }
.order-status.completed { background: #e6f4ea; color: #23613d; }
.order-subtotal { font-weight: 750; color: var(--ink); }
.order-actions { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.page-actions { align-items: center; }
.shipment-dialog { width: min(440px, calc(100% - 32px)); border: 1px solid var(--border); border-radius: 13px; color: var(--ink); padding: 22px; }
.shipment-dialog::backdrop { background: #101f18a3; }
.shipment-dialog h2 { margin: 0; font-size: 19px; }
.shipment-dialog p { font-size: 13px; color: var(--muted); }
.shipment-dialog label { display: grid; gap: 7px; font-size: 13px; margin-top: 14px; }
.shipment-dialog input { min-width: 0; padding: 10px; border: 1px solid var(--border); border-radius: 7px; }
.shipment-dialog footer { display: flex; justify-content: flex-end; gap: 9px; margin-top: 20px; }
@media (max-width: 580px) { .order-search .filter-search { flex: 1 1 100%; } }
</style>
