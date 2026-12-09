<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { platformApi, platformSession } from '../api/qualification'
import { shippingReportLabels, type ShippingReport, type ShippingReportPage, type ShippingReportStatus } from '../api/shipping'

const filters = Object.entries(shippingReportLabels) as [ShippingReportStatus, string][]
const status = ref<ShippingReportStatus | ''>('')
const page = ref(1)
const selectedId = ref('')
const selected = computed(() => result.value?.items.find(row => row.order_id === selectedId.value))
const pageSize = 25
const result = ref<ShippingReportPage | null>(null)
const pages = computed(() => Math.max(1, Math.ceil((result.value?.total ?? 0) / pageSize)))
const busy = ref(false)
const error = ref('')
const notice = ref('')
const explanations: Record<string, string> = {
  payment_identity_missing: '缺少已验证的微信支付资料',
  courier_code_missing: '缺少微信快递公司编码或运单号',
  receiver_contact_missing: '缺少顺丰运单所需的电话后四位',
  duplicate_waybill: '多家店铺记录了同一个运单',
  fulfillment_incomplete: '子订单尚未全部发货',
  fulfillment_layout_unsupported: '本单配送组合不支持自动上报',
  remote_order_mismatch: '微信返回的订单身份不匹配',
  remote_shipping_differs: '微信侧订单状态或运单需核对',
  submission_unconfirmed: '已提交，等待微信侧确认',
  transport_error: '暂时无法连接微信',
  missing_app_credentials: '缺少小程序接口凭据',
}

function time(date: string | null) {
  return date ? new Date(date).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) : '—'
}

async function load(next = page.value) {
  if (!platformSession.token || busy.value) return
  busy.value = true
  error.value = ''
  try {
    result.value = await platformApi.shippingReports(status.value, pageSize, (next - 1) * pageSize)
    page.value = next
    if (page.value > pages.value) {
      const lastPage = pages.value
      result.value = await platformApi.shippingReports(status.value, pageSize, (lastPage - 1) * pageSize)
      page.value = lastPage
    }
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '读取发货同步记录失败'
  } finally {
    busy.value = false
  }
}

async function recheck(row: ShippingReport) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    await platformApi.recheckShipping(row.order_id)
    notice.value = '已重新排队。后台任务会先查询微信侧记录。'
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '重新排队失败'
    return
  } finally {
    busy.value = false
  }
  await load()
}

onMounted(() => load())
</script>

<template>
  <div class="page-flow queue-page">
    <header class="page-heading">
      <div>
        <RouterLink class="platform-local-nav text-link" to="/platform-review">‹ 平台审核中心</RouterLink>
        <h1>微信发货同步</h1>
        <p>按支付单核对发货上报进度与异常</p>
      </div>
      <button v-if="platformSession.token" type="button" class="outline-button" :disabled="busy" @click="load()">刷新</button>
    </header>
    <p v-if="error" role="alert" class="alert-error">{{ error }}</p>
    <p v-if="notice" role="status" class="queue-note">{{ notice }}</p>
    <div v-if="!platformSession.token" class="panel state-placeholder">
      请先到 <RouterLink class="text-link" to="/platform-review">平台审核中心登录</RouterLink>
    </div>
    <div v-else class="shipping-layout">
      <section class="panel shipping-list">
        <div class="shipping-tabs" aria-label="同步状态">
          <button type="button" :aria-pressed="!status" :disabled="busy" @click="status = ''; notice = ''; load(1)">全部</button>
          <button v-for="[value, label] in filters" :key="value" type="button" :aria-pressed="status === value" :disabled="busy"
            @click="status = value; notice = ''; load(1)">{{ label }} <small>{{ result?.status_counts[value] ?? '—' }}</small></button>
        </div>
        <p v-if="result && !result.enabled" class="queue-note queue-paused">当前环境的微信发货同步已暂停。</p>
      <div class="table-scroller" :aria-busy="busy">
        <table class="data-table report-table">
          <thead><tr><th>主订单编号</th><th>状态</th><th>处理说明</th><th>更新时间（北京时间）</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-if="!result?.items.length"><td colspan="5" class="table-empty">{{ busy ? '读取中…' : '没有符合条件的发货同步记录' }}</td></tr>
            <tr v-for="row in result?.items" :key="row.order_id">
              <td class="report-id">{{ row.order_id }}</td>
              <td>{{ shippingReportLabels[row.status] }}<small class="code">{{ row.attempts }} 次处理</small></td>
              <td>
                <span>{{ row.last_code ? (explanations[row.last_code] || row.last_code) : '—' }}</span>
                <small v-if="row.last_code && explanations[row.last_code]" class="code">{{ row.last_code }}</small>
              </td>
              <td>{{ time(row.updated_at) }}</td>
              <td><button type="button" class="outline-button" :aria-pressed="selectedId === row.order_id" @click="selectedId = row.order_id">查看</button></td>
            </tr>
          </tbody>
        </table>
      </div>
      <footer v-if="result" class="queue-toolbar queue-footer">
        <span>共 {{ result.total }} 笔</span>
        <div>
          <button type="button" class="outline-button" :disabled="busy || page <= 1" @click="load(page - 1)">上一页</button>
          <span> {{ page }} / {{ pages }} </span>
          <button type="button" class="outline-button" :disabled="busy || page >= pages" @click="load(page + 1)">下一页</button>
        </div>
      </footer>
      </section>
      <aside class="panel shipping-details">
        <div class="panel-header"><h2>同步记录与恢复</h2></div>
        <p v-if="!selected" class="state-placeholder">选择订单查看同步记录。</p>
        <div v-else class="shipping-detail-content">
          <strong>{{ shippingReportLabels[selected.status] }}</strong>
          <dl>
            <div><dt>主订单编号</dt><dd>{{ selected.order_id }}</dd></div>
            <div><dt>最近更新时间</dt><dd>{{ time(selected.updated_at) }}</dd></div>
            <div><dt>处理次数</dt><dd>{{ selected.attempts }}</dd></div>
            <div><dt>处理说明</dt><dd>{{ selected.last_code ? (explanations[selected.last_code] || selected.last_code) : '—' }}</dd></div>
          </dl>
          <button v-if="result?.enabled && ['needs_review', 'retry_wait'].includes(selected.status)" type="button"
            class="primary-button" :disabled="busy" @click="recheck(selected)">重新核查</button>
        </div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.shipping-layout { display:grid; grid-template-columns:minmax(0,1.9fr) minmax(250px,1fr); gap:14px; align-items:start; }
.shipping-tabs { display:flex; gap:7px; flex-wrap:wrap; padding:12px; }
.shipping-tabs button { padding:6px 8px; border:1px solid #ececf1; border-radius:7px; background:#fafbf7; color:#dc2430; font-size:12px; }
.shipping-tabs [aria-pressed=true] { color:#dc2430; background:#ececf1; border-color:#f7d8dc; }
.shipping-details .panel-header h2 { margin:0; font-size:16px; }
.shipping-detail-content { padding:14px; overflow-wrap:anywhere; }
.shipping-detail-content dl div { padding:8px 0; border-bottom:1px solid var(--border); }
.shipping-detail-content dt { color:var(--muted); font-size:12px; }
.shipping-detail-content dd { margin:4px 0 0; }
.queue-paused { margin:0 12px 12px; }
@media(max-width:900px) { .shipping-layout { grid-template-columns:minmax(0,1fr); } }

.queue-page { max-width:1380px; margin:auto; padding:28px clamp(14px,4vw,48px); }
.queue-toolbar { display:flex; gap:12px; align-items:center; justify-content:space-between; flex-wrap:wrap; padding:14px 18px; }
.queue-toolbar label { display:flex; gap:8px; align-items:center; }
.queue-toolbar select { color:var(--ink); background:white; padding:8px; border:1px solid var(--border); border-radius:7px; }
.queue-note,.queue-footer,.code { color:var(--muted); font-size:13px; }
.queue-footer { border-top:1px solid var(--border); }
.report-table { min-width:545px; }
.report-id { font-variant-numeric:tabular-nums; max-width:24ch; overflow-wrap:anywhere; }
.code { display:block; margin-top:4px; }
</style>
