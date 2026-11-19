<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { money } from '../api/catalog'
import { merchantApi, merchantSession, orderStatuses, type MerchantOrder, type OrderPage } from '../api/merchant'
import AppIcon from '../components/AppIcon.vue'

const counts = ref<OrderPage['status_counts'] | null>(null)
const orders = ref<MerchantOrder[]>([])
const productCount = ref<number | null>(null)
const loading = ref(true)
const error = ref('')
const storeCount = computed(() => merchantSession.profile?.stores.length ?? 0)
const qualification = computed(() => {
  const status = merchantSession.profile?.qualification_status
  return status ? { approved: '已通过', pending: '待审核', unverified: '待提交', rejected: '未通过' }[status] : '—'
})
const date = new Intl.DateTimeFormat('zh-CN', {
  month: 'long', day: 'numeric', weekday: 'long', timeZone: 'Asia/Shanghai',
}).format(new Date())
const tasks = computed(() => [
  { label: '可发货', icon: 'truck', value: counts.value?.ready_to_ship,
    to: '/fulfillment', detail: '已支付 · 可录入运单', urgent: true },
  { label: '待审核售后', icon: 'refresh', value: counts.value?.after_sale_requested,
    to: '/orders?status=after_sale_requested', detail: '查看消费者申请', urgent: true },
  { label: '配送中', icon: 'location', value: counts.value?.shipped,
    to: '/orders?status=shipped', detail: '查看物流进度', urgent: false },
  { label: '已建档商品', icon: 'package', value: productCount.value,
    to: '/products', detail: '管理商品、价格和状态', urgent: false },
])
const shortcuts = [
  { label: '新增商品', to: '/products?create=1', icon: 'plus' },
  { label: '调整库存', to: '/inventory', icon: 'chart' },
  { label: '查看店铺', to: '/store', icon: 'store' },
  { label: '资质认证', to: '/qualification', icon: 'check' },
]
function statusLabel(status: string) {
  return orderStatuses[status as keyof typeof orderStatuses] || status
}
function orderDate(value: string) {
  return new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })
}
async function load() {
  loading.value = true
  error.value = ''
  const [profile, orderPage, products] = await Promise.allSettled([
    merchantApi.me(), merchantApi.orders({ limit: 5 }), merchantApi.products(1),
  ])
  if (profile.status === 'fulfilled') merchantSession.profile = profile.value
  if (orderPage.status === 'fulfilled') {
    counts.value = orderPage.value.status_counts
    orders.value = orderPage.value.items
  }
  if (products.status === 'fulfilled') productCount.value = products.value.total
  if ([profile, orderPage, products].some(result => result.status === 'rejected')) {
    error.value = '部分经营数据暂时无法加载。'
  }
  loading.value = false
}
onMounted(load)
</script>

<template>
  <div class="page-flow workbench">
    <header class="page-heading">
      <div><h1>工作台</h1><p>{{ date }} <span v-if="merchantSession.profile">· {{ merchantSession.profile.business_name }}</span></p></div>
      <button type="button" class="outline-button" :disabled="loading" @click="load"><AppIcon name="refresh" :size="16" />刷新</button>
    </header>
    <div v-if="error" class="alert-error" role="alert">{{ error }}</div>
    <section class="task-panel" aria-labelledby="task-title">
      <div class="task-heading">
        <div><h2 id="task-title">经营待办</h2><p>查看店铺订单和待处理事项</p></div>
        <RouterLink to="/orders">全部订单 <AppIcon name="arrow" :size="16" /></RouterLink>
      </div>
      <div class="task-grid">
        <RouterLink v-for="task in tasks" :key="task.label" class="task-link" :to="task.to">
          <span class="task-label"><AppIcon :name="task.icon" :size="17" />{{ task.label }}</span>
          <strong :class="{ 'task-urgent': task.urgent && task.value }">{{ task.value ?? '—' }}</strong>
          <small>{{ task.detail }}<AppIcon name="chevron" :size="15" /></small>
        </RouterLink>
      </div>
    </section>

    <div class="workspace-grid">
      <section class="panel order-preview">
        <header class="workspace-header"><h2>最近订单</h2><RouterLink class="text-link" to="/orders">查看全部 <AppIcon name="arrow" :size="15" /></RouterLink></header>
        <div class="table-scroller">
          <table class="data-table">
            <thead><tr><th>店铺 / 子订单</th><th>订单状态</th><th>订单小计</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-for="order in orders" :key="order.id">
                <td><strong>{{ order.store_name }}</strong><small class="order-meta">{{ order.id.slice(0, 8) }} · {{ orderDate(order.created_at) }}</small></td>
                <td><span class="status-pill" :class="{ 'status-pill--muted': ['cancelled', 'expired'].includes(order.status) }">{{ statusLabel(order.status) }}</span></td>
                <td class="order-money">{{ money(order.subtotal_amount) }}</td>
                <td><RouterLink class="text-link" :to="'/orders/' + order.id">查看详情</RouterLink></td>
              </tr>
              <tr v-if="!orders.length"><td colspan="4" class="table-empty">{{ loading ? '正在加载…' : counts ? '暂无店铺订单' : '暂未读取到订单' }}</td></tr>
            </tbody>
          </table>
        </div>
      </section>

      <aside class="workspace-aside">
        <section class="panel">
          <header class="workspace-header"><h2>快捷入口</h2></header>
          <div class="shortcut-grid">
            <RouterLink v-for="item in shortcuts" :key="item.label" class="shortcut" :to="item.to">
              <span><AppIcon :name="item.icon" :size="20" /></span>{{ item.label }}
            </RouterLink>
          </div>
        </section>
        <section class="panel">
          <header class="workspace-header"><h2>店铺状态</h2><RouterLink class="text-link" to="/store">店铺信息</RouterLink></header>
          <dl class="store-facts">
            <div><dt>名下店铺</dt><dd>{{ merchantSession.profile ? storeCount + ' 家' : '—' }}</dd></div>
            <div><dt>商家资质</dt><dd><RouterLink to="/qualification">{{ qualification }}</RouterLink></dd></div>
          </dl>
        </section>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.task-panel { background: #14382e; color: #fff; border-radius: 14px; padding: 21px 23px; }
.task-heading, .workspace-header { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.task-heading { margin-bottom: 16px; }
.task-heading h2, .workspace-header h2 { font-size: 16px; margin: 0; font-weight: 750; }
.task-heading p { color: #bcd3c9; margin: 5px 0 0; font-size: 12px; }
.task-heading a { display: inline-flex; align-items: center; gap: 7px; color: #e2f4e8; font-size: 12px; white-space: nowrap; }
.task-grid { display: grid; grid-template-columns: repeat(4,minmax(0,1fr)); gap: 9px; }
.task-link { display: grid; align-content: start; gap: 12px; min-width: 0; border: 1px solid #396052; background: #20483b; padding: 14px; border-radius: 9px; }
.task-link:hover { background: #2b5547; }
.task-label, .task-link small { display: flex; align-items: center; gap: 7px; font-size: 12px; }
.task-label { color: #eaf6ee; }
.task-link small { justify-content: space-between; color: #c2d6cc; line-height: 1.45; }
.task-link strong { font-size: 32px; line-height: 1; font-variant-numeric: tabular-nums; }
.task-link .task-urgent { color: #ffd299; }
.workspace-grid { display: grid; grid-template-columns: minmax(0, 1.9fr) minmax(248px, 1fr); gap: 16px; align-items: start; }
.workspace-aside { display: grid; gap: 16px; min-width: 0; }
.workspace-header { min-height: 57px; padding: 14px 17px; }
.order-meta { display: block; margin-top: 4px; color: var(--muted); font-size: 11px; }
.order-money { font-variant-numeric: tabular-nums; font-weight: 700; }
.shortcut-grid { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 9px; padding: 0 16px 16px; }
.shortcut { display: flex; align-items: center; gap: 8px; font-size: 12px; font-weight: 650; padding: 9px; border: 1px solid var(--border); border-radius: 8px; }
.shortcut:hover { border-color: #abc6b6; background: var(--green-soft); }
.shortcut span { display: grid; place-items: center; width: 32px; height: 32px; border-radius: 7px; background: var(--green-soft); color: var(--green); flex: none; }
.store-facts { margin: 0; padding: 0 17px 10px; }
.store-facts div { display: flex; justify-content: space-between; border-top: 1px solid var(--border); padding: 12px 0; font-size: 13px; }
.store-facts dt { color: var(--muted); }
.store-facts dd { margin: 0; font-weight: 700; }
.store-facts a { color: var(--green); }
@media (max-width: 1020px) { .workspace-grid { grid-template-columns: minmax(0,1fr); } .workspace-aside { grid-template-columns: repeat(2,minmax(0,1fr)); } }
@media (max-width: 610px) { .task-panel { padding: 15px; } .task-grid, .workspace-aside { grid-template-columns: repeat(2,minmax(0,1fr)); } .workspace-aside { grid-template-columns: minmax(0,1fr); } }
</style>
