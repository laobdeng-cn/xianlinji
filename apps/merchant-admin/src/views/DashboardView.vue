<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { money } from '../api/catalog'
import { merchantApi, merchantSession, orderStatusLabel, type MerchantOrder, type OrderPage } from '../api/merchant'
import AppIcon from '../components/AppIcon.vue'
import ProductVisual from '../components/ProductVisual.vue'

const counts = ref<OrderPage['status_counts'] | null>(null)
const orders = ref<MerchantOrder[]>([])
const productCount = ref<number | null>(null)
const loading = ref(true)
const error = ref('')
const storeCount = computed(() => merchantSession.profile?.stores.length ?? 0)
const activeStoreCount = computed(() => merchantSession.profile?.stores.filter(store => store.status === 'active').length ?? 0)
const qualificationStatus = computed(() => merchantSession.profile?.qualification_status ?? '')
const qualification = computed(() => {
  const status = qualificationStatus.value
  return status ? { approved: '资质已通过', pending: '资质待审核', unverified: '资质待提交', rejected: '资质未通过' }[status] : '—'
})
const date = new Intl.DateTimeFormat('zh-CN', {
  month: 'long', day: 'numeric', weekday: 'long', timeZone: 'Asia/Shanghai',
}).format(new Date())
const tasks = computed(() => [
  { label: '可发货', icon: 'package', value: counts.value?.ready_to_ship, to: '/fulfillment', highlight: false },
  { label: '待审核售后', icon: 'headset', value: counts.value?.after_sale_requested, to: '/orders?status=after_sale_requested', highlight: (counts.value?.after_sale_requested ?? 0) > 0 },
  { label: '配送中', icon: 'truck', value: counts.value?.shipped, to: '/orders?status=shipped', highlight: false },
  { label: '已建档商品', icon: 'chart', value: productCount.value, to: '/products', highlight: false },
])
const shortcuts = [
  { label: '发布商品', to: '/products?create=1', icon: 'bag' },
  { label: '处理售后', to: '/orders?status=after_sale_requested', icon: 'headset' },
  { label: '直播带货', to: '/live', icon: 'video' },
  { label: '装修店铺', to: '/store', icon: 'store' },
]
const followups = computed(() => [
  { label: '可发货订单', description: '核对商品和收货信息', icon: 'package', value: counts.value?.ready_to_ship, to: '/fulfillment' },
  { label: '待审核售后', description: '查看消费者提交的售后申请', icon: 'headset', value: counts.value?.after_sale_requested, to: '/orders?status=after_sale_requested' },
  { label: '待支付订单', description: '跟进尚未完成支付的订单', icon: 'wallet', value: counts.value?.pending_payment, to: '/orders?status=pending_payment' },
])
function orderDate(value: string) {
  return new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })
}
async function load() {
  loading.value = true
  error.value = ''
  const [profile, orderPage, products] = await Promise.allSettled([
    merchantApi.me(), merchantApi.orders({ limit: 8 }), merchantApi.products(1),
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
  <main class="page-flow workbench">
    <header class="page-heading workbench-heading">
      <div class="workbench-title-group">
        <h1>经营工作台</h1>
        <p class="workbench-date">{{ merchantSession.profile?.business_name || '商家账户' }} <span>·</span> {{ date }}</p>
      </div>
      <div class="workbench-actions">
        <button class="outline-button pill-btn" type="button" :disabled="loading" @click="load"><AppIcon name="refresh" :size="15" />刷新</button>
        <RouterLink class="primary-button pill-btn" to="/products?create=1"><AppIcon name="plus" :size="16" />新增商品</RouterLink>
      </div>
    </header>
    <div v-if="error" class="alert-error" role="alert">{{ error }}</div>

    <section class="task-panel" aria-labelledby="task-title">
      <div class="task-content">
        <div class="task-banner-head">
          <h2 id="task-title">把新鲜好物，送到邻里餐桌</h2>
          <p>本地种植 · 当季鲜达</p>
        </div>
        <div class="task-grid" :aria-busy="loading">
          <RouterLink v-for="task in tasks" :key="task.label" class="task-card" :class="{ 'task-card--alert': task.highlight }" :to="task.to">
            <span class="task-icon-circle"><AppIcon :name="task.icon" :size="20" /></span>
            <span class="task-meta">
              <span class="task-label">{{ task.label }}</span>
              <strong :class="{ 'is-highlight': task.highlight }">{{ task.value ?? '—' }}</strong>
            </span>
          </RouterLink>
        </div>
      </div>
    </section>

    <div class="workspace-grid">
      <section class="panel order-preview">
        <header class="workspace-header">
          <h2>最近订单</h2>
          <RouterLink class="text-link" to="/orders">查看全部订单 <AppIcon name="chevron" :size="14" /></RouterLink>
        </header>
        <div class="table-scroller">
          <table class="data-table">
            <thead>
              <tr><th>订单号</th><th>下单时间</th><th>商品</th><th>应付金额</th><th>订单状态</th><th>操作</th></tr>
            </thead>
            <tbody>
              <tr v-for="order in orders" :key="order.id">
                <td><span class="order-id" :title="order.id">{{ order.id.slice(0, 8) }}</span></td>
                <td class="order-date">{{ orderDate(order.created_at) }}</td>
                <td>
                  <div class="order-product-cell">
                    <ProductVisual class="order-thumb" :name="order.items[0]?.name || order.store_name" :image-url="order.items[0]?.image_url" />
                    <div class="order-product-copy">
                      <strong class="order-product-title">{{ order.items[0]?.name || order.store_name }}</strong>
                      <small v-if="order.items.length > 1" class="order-meta">共 {{ order.items.length }} 种商品</small>
                      <small v-else-if="order.items[0]" class="order-meta">{{ order.items[0].unit }} × {{ order.items[0].quantity }}</small>
                    </div>
                  </div>
                </td>
                <td class="order-money">{{ money(order.charge_amount) }}</td>
                <td><span class="workflow-status" :class="order.status">{{ orderStatusLabel(order.status) }}</span></td>
                <td><RouterLink class="order-action" :to="'/orders/' + order.id" :aria-label="'查看订单 ' + order.id.slice(0, 8)">查看详情</RouterLink></td>
              </tr>
              <tr v-if="!orders.length && loading">
                <td colspan="6" class="table-empty">
                  <div class="skeleton-stack" role="status" aria-label="正在加载最近订单">
                    <div class="skeleton-row" style="height: 36px; width: 100%" />
                    <div class="skeleton-row" style="height: 36px; width: 92%" />
                    <div class="skeleton-row" style="height: 36px; width: 84%" />
                  </div>
                </td>
              </tr>
              <tr v-else-if="!orders.length">
                <td colspan="6" class="table-empty">{{ counts ? '暂无店铺订单' : '暂未读取到订单' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <aside class="workspace-aside" aria-label="店铺经营">
        <section class="panel shortcuts-panel">
          <header class="workspace-header"><h2>快捷操作</h2></header>
          <div class="shortcut-grid">
            <RouterLink v-for="item in shortcuts" :key="item.label" class="shortcut" :to="item.to">
              <AppIcon :name="item.icon" :size="18" /><span>{{ item.label }}</span>
            </RouterLink>
          </div>
        </section>

        <section class="panel store-overview" aria-labelledby="store-overview-title">
          <header class="workspace-header">
            <h2 id="store-overview-title">店铺状态</h2>
            <RouterLink class="text-link" to="/store">管理店铺 <AppIcon name="chevron" :size="14" /></RouterLink>
          </header>
          <div class="store-overview-identity">
            <span class="store-mark"><AppIcon name="store" :size="22" /></span>
            <div class="store-overview-meta">
              <strong>{{ merchantSession.profile ? activeStoreCount + ' 家营业中' : '正在查看店铺' }}</strong>
              <RouterLink class="store-qualification" to="/qualification">
                <span>共 {{ storeCount }} 家店铺 ·</span>
                <span class="qual-tag" :class="qualificationStatus === 'approved' ? 'qual-tag--ok' : 'qual-tag--warn'">{{ qualification }}</span>
              </RouterLink>
            </div>
          </div>
        </section>

        <section class="panel followups-panel">
          <header class="workspace-header">
            <h2>待办任务</h2>
            <RouterLink class="text-link" to="/orders">全部订单 <AppIcon name="chevron" :size="14" /></RouterLink>
          </header>
          <div class="followup-list">
            <RouterLink v-for="item in followups" :key="item.label" class="followup" :to="item.to">
              <span class="followup-icon"><AppIcon :name="item.icon" :size="17" /></span>
              <span class="followup-text"><strong>{{ item.label }}</strong><small>{{ item.description }}</small></span>
              <span class="followup-count" :class="{ 'is-zero': !item.value }">{{ item.value ?? '—' }}</span>
              <AppIcon class="followup-chevron" name="chevron" :size="13" />
            </RouterLink>
          </div>
        </section>
      </aside>
    </div>
  </main>
</template>

<style scoped>
.workbench-heading { align-items: center; }
.workbench-title-group { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 14px; }
.workbench-title-group h1 { margin: 0; }
.workbench-date { display: flex; align-items: center; gap: 6px; margin: 0; color: #666666; font-size: 13px; }
.workbench-date span { color: #c4c6d0; }
.workbench-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; justify-content: flex-end; }
.pill-btn { border-radius: 999px !important; padding-inline: 16px !important; }

/* Soft blush-crimson hero banner matching approved mockup */
.task-panel {
  position: relative;
  isolation: isolate;
  overflow: hidden;
  padding: 22px 24px 24px;
  border: 1px solid #f5dce0;
  border-radius: 18px;
  background: linear-gradient(112deg, #fff7f8 0%, #ffffff 56%, #ffedf0 100%);
  box-shadow: 0 3px 14px rgba(220, 36, 48, 0.04);
}
.task-panel::before {
  content: '';
  position: absolute;
  z-index: -1;
  width: 380px;
  height: 380px;
  right: -80px;
  top: -180px;
  border-radius: 50%;
  background: radial-gradient(circle, rgba(235, 50, 63, 0.14) 0%, rgba(235, 50, 63, 0.04) 55%, transparent 74%);
}
.task-panel::after {
  content: '';
  position: absolute;
  z-index: -1;
  width: 320px;
  height: 180px;
  right: 16%;
  bottom: -110px;
  border-radius: 50%;
  background: rgba(255, 228, 233, 0.42);
  transform: rotate(-7deg);
}
.task-banner-head { margin-bottom: 18px; }
.task-content h2 { margin: 0; color: #9c1420; font-size: clamp(20px, 1.9vw, 24px); font-weight: 800; letter-spacing: -0.02em; }
.task-content p { margin: 5px 0 0; font-size: 13px; color: #666666; }

.task-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }
.task-card {
  display: flex;
  align-items: center;
  gap: 14px;
  min-height: 82px;
  padding: 16px 18px;
  border: 1px solid rgba(236, 236, 241, 0.9);
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.96);
  box-shadow: 0 4px 14px rgba(15, 23, 42, 0.04);
  transition: transform 0.16s ease, border-color 0.16s ease, box-shadow 0.16s ease;
}
.task-card:hover { transform: translateY(-2px); border-color: #f7c6ca; box-shadow: 0 8px 20px rgba(220, 36, 48, 0.09); }
.task-icon-circle {
  width: 44px;
  height: 44px;
  flex: none;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: #fff2f3;
  color: #dc2430;
}
.task-meta { min-width: 0; }
.task-label { display: block; color: #666666; font-size: 12px; font-weight: 600; white-space: nowrap; }
.task-card strong { display: block; margin-top: 3px; color: #1a1a1a; font-size: 26px; font-weight: 800; font-variant-numeric: tabular-nums; line-height: 1.1; }
.task-card strong.is-highlight { color: #dc2430; }

.workspace-grid { display: grid; grid-template-columns: minmax(0, 2.35fr) minmax(276px, 1fr); align-items: start; gap: 18px; }
.workspace-aside { display: grid; gap: 16px; }
.workspace-header { display: flex; align-items: center; justify-content: space-between; gap: 10px; min-height: 54px; padding: 14px 20px 10px; }
.workspace-header h2 { margin: 0; font-size: 16px; font-weight: 750; color: #1a1a1a; }

.order-preview table { min-width: 520px; }
.order-preview .table-scroller { width: auto; margin: 0 18px 18px; border-radius: 10px; overflow-x: auto; }
.order-preview .data-table th { padding: 11px 12px; border-top: 0; }
.order-preview .data-table td { padding: 14px 12px; }
.order-preview .data-table th:last-child,
.order-preview .data-table td:last-child { text-align: right; padding-right: 14px; }
.order-product-cell { display: flex; align-items: center; gap: 10px; min-width: 150px; }
.order-thumb { width: 38px !important; height: 38px !important; border-radius: 9px !important; }
.order-thumb :deep(span) { font-size: 20px !important; }
.order-product-copy { min-width: 0; }
.order-product-title { color: #1a1a1a; font-weight: 650; }
.order-meta { display: block; margin-top: 3px; color: #8c8c8c; font-size: 12px; }
.order-id, .order-date, .order-money { white-space: nowrap; font-variant-numeric: tabular-nums; }
.order-id { color: #33333b; font-weight: 550; }
.order-date { font-size: 12px; color: #666666; }
.order-money { font-weight: 750; color: #1a1a1a; }
.order-action { display: inline-flex; color: #dc2430; white-space: nowrap; font-size: 13px; font-weight: 650; transition: color 0.15s ease; }
.order-action:hover { color: #a81823; text-decoration: underline; }

.shortcut-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; padding: 4px 18px 18px; }
.shortcut {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 46px;
  padding: 8px 10px;
  border: 1px solid #f0f0f4;
  border-radius: 12px;
  background: #f5f5f7;
  color: #1a1a1a;
  font-size: 13px;
  font-weight: 650;
  transition: all 0.15s ease;
}
.shortcut:hover { border-color: #f7c6ca; background: #fff2f3; color: #dc2430; }
.shortcut svg { color: #dc2430; flex: none; }

.store-overview-identity { display: flex; align-items: center; gap: 14px; padding: 4px 20px 20px; }
.store-overview-meta { display: grid; gap: 5px; min-width: 0; }
.store-overview-meta strong { color: #1a1a1a; font-size: 16px; font-weight: 750; }
.store-mark { display: grid; place-items: center; width: 44px; height: 44px; flex: none; border-radius: 50%; background: #fff2f3; color: #dc2430; }
.store-qualification { display: inline-flex; align-items: center; flex-wrap: wrap; gap: 8px; color: #666666; font-size: 12px; }
.qual-tag { display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; }
.qual-tag--ok { background: #ebf9f1; color: #15803d; }
.qual-tag--warn { background: #fff6e5; color: #b45309; }

.followup-list { padding: 0 18px 10px; }
.followup {
  display: grid;
  grid-template-columns: 28px minmax(0, 1fr) auto 14px;
  align-items: center;
  gap: 10px;
  padding: 12px 2px;
  border-top: 1px solid #f2f2f6;
  transition: color 0.15s ease;
}
.followup:first-child { border-top: 0; }
.followup:hover { color: #dc2430; }
.followup-icon { display: grid; place-items: center; width: 28px; height: 28px; border-radius: 8px; background: #fff2f3; color: #dc2430; }
.followup-text strong, .followup-text small { display: block; }
.followup-text strong { font-size: 13px; font-weight: 650; color: inherit; }
.followup-text small { margin-top: 2px; color: #8c8c8c; font-size: 11px; }
.followup-count { min-width: 28px; text-align: center; padding: 2px 8px; border-radius: 999px; background: #fff2f3; color: #dc2430; font-size: 12px; font-weight: 750; font-variant-numeric: tabular-nums; }
.followup-count.is-zero { background: #f3f4f7; color: #8c8c8c; }
.followup-chevron { color: #b0b3bf; }

@media (max-width: 1120px) {
  .workspace-grid { grid-template-columns: minmax(0, 1fr); }
  .workspace-aside { grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: start; }
  .task-card { padding-inline: 12px; gap: 10px; }
}
@media (max-width: 820px) {
  .task-panel { padding: 18px; }
  .task-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .task-card { min-height: 70px; padding: 12px; }
  .task-icon-circle { width: 36px; height: 36px; }
  .task-card strong { font-size: 22px; }
  .workspace-aside { grid-template-columns: 1fr; }
  .workspace-header { padding-inline: 16px; min-height: 48px; }
}
</style>
