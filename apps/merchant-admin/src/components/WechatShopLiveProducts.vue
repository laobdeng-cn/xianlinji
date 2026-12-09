<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { liveDate } from '../api/live'
import { merchantApi, merchantSession } from '../api/merchant'
import { platformApi, platformSession } from '../api/qualification'
import { downloadLiveWorkbook, liveCompareParams, type LiveCompareScope } from '../api/wechatShopLiveCompare'
import {
  isLiveProductEvidence, isLiveProductRow, type LiveProductDetail, type LiveProductEvidence, type LiveProductLevel,
  type LiveProductPage, type LiveProductRow,
} from '../api/wechatShopLiveProducts'
import { shopTradeCents } from '../api/wechatShopTrade'

const props = defineProps<{ platform?: boolean; sessionId?: string; scope?: LiveCompareScope; exportDisabled?: boolean }>()
const api = computed(() => props.platform ? platformApi : merchantApi)
const token = computed(() => props.platform ? platformSession.token : merchantSession.token)
type Drill = { view: LiveProductDetail; row?: LiveProductRow }
const drill = ref<Drill[]>([])
const detail = computed(() => drill.value.at(-1))
const level = ref<LiveProductLevel>('product')
const report = ref<LiveProductPage | null>(null)
const products = computed(() => report.value?.items.filter(isLiveProductRow) ?? [])
const evidence = computed(() => report.value?.items.filter(isLiveProductEvidence) ?? [])
const quality = computed(() => report.value?.quality)
const busy = ref(false)
const exporting = ref(false)
const error = ref('')
const downloadNotice = ref('')
const page = ref(1)
const pageSize = 20
const pages = computed(() => Math.max(1, Math.ceil((report.value?.total ?? 0) / pageSize)))
const headers: Record<LiveProductDetail, string> = {
  sessions: '分场次表现', orders: '成交订单', refunds: '成功退款', unassigned: '订单层退款',
}
const attribution = { sku: '匹配规格', product: '仅匹配商品', unassigned: '留在订单层' }
let version = 0

function scopeParams(session = props.sessionId) {
  const params = props.scope ? liveCompareParams(props.scope) : new URLSearchParams()
  if (session) params.set('session_id', session)
  return params
}

async function load(next = 1): Promise<void> {
  if (!token.value) return
  const current = ++version
  const picked = detail.value
  const params = scopeParams(picked?.row?.session_id ?? props.sessionId)
  params.set('view', picked?.view ?? 'summary')
  params.set('level', level.value)
  params.set('limit', String(pageSize))
  params.set('offset', String((next - 1) * pageSize))
  if (picked?.row) {
    params.set('product_store_id', picked.row.store_id)
    params.set('shop_appid', picked.row.shop_appid)
    params.set('product_id', picked.row.product_id)
    if (level.value === 'sku') params.set('sku_id', picked.row.sku_id ?? '')
  }
  busy.value = true
  error.value = ''
  try {
    const found = await api.value.shopLiveProducts(params)
    if (current !== version) return
    const lastPage = Math.max(1, Math.ceil(found.total / pageSize))
    if (next > lastPage) {
      await load(lastPage)
      return
    }
    report.value = found
    page.value = next
  } catch (reason) {
    if (current === version) error.value = reason instanceof Error ? reason.message : '读取商品复盘失败'
  } finally {
    if (current === version) busy.value = false
  }
}

function reset() {
  drill.value = []
  report.value = null
  downloadNotice.value = ''
  void load()
}

function selectLevel(next: LiveProductLevel) {
  level.value = next
  reset()
}

function open(view: LiveProductDetail, row?: LiveProductRow) {
  drill.value.push({ view, row })
  report.value = null
  void load()
}

function back() {
  drill.value.pop()
  report.value = null
  void load()
}

function rowKey(row: LiveProductRow) {
  return [row.store_id, row.shop_appid, row.product_id, row.sku_id, row.session_id].join(':')
}

function linkFor(row: LiveProductEvidence) {
  return { path: props.platform ? '/platform-wechat-shop-orders' : '/wechat-shop-orders', query: {
    store: row.store_id, live: row.session_id, order: row.refund_id ?? row.order_id,
    detail: row.refund_id ? undefined : row.order_snapshot_id, kind: row.refund_id ? 'refunds' : undefined,
  } }
}

async function exportReport() {
  if (!token.value || props.exportDisabled || exporting.value) return
  exporting.value = true
  downloadNotice.value = error.value = ''
  try {
    await downloadLiveWorkbook(props.platform ? 'platform' : 'merchant', token.value, 'shop-products',
      scopeParams(), '微信小店直播商品复盘.xlsx')
    downloadNotice.value = '已发起商品报表下载'
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '导出商品报表失败'
  } finally {
    exporting.value = false
  }
}

watch(() => [props.sessionId, props.scope], reset, { immediate: true })
</script>

<template>
  <section class="panel product-report" aria-labelledby="live-products-heading" :aria-busy="busy">
    <header class="product-heading">
      <div>
        <h2 id="live-products-heading">{{ sessionId ? '直播商品与 SKU 复盘' : '跨场次商品与 SKU 对比' }}</h2>
        <p class="muted">按已归因的微信小店订单统计销量。退款金额为关联的成功售后单金额。</p>
      </div>
      <button type="button" class="outline-button" :disabled="busy || exporting || exportDisabled || !report"
        @click="exportReport">{{ exporting ? '正在导出…' : '导出商品 Excel' }}</button>
    </header>
    <p v-if="error" class="alert-error report-message" role="alert">{{ error }}</p>
    <p v-if="downloadNotice" class="report-message download-notice" role="status">{{ downloadNotice }}</p>

    <div v-if="!detail" class="report-controls">
      <div class="switches" role="group" aria-label="商品统计层级">
        <button type="button" class="outline-button" :aria-pressed="level === 'product'" @click="selectLevel('product')">按商品</button>
        <button type="button" class="outline-button" :aria-pressed="level === 'sku'" @click="selectLevel('sku')">按 SKU</button>
      </div>
      <span v-if="report" class="muted">{{ report.total }} {{ level === 'sku' ? '个规格分组' : '款商品' }}</span>
    </div>
    <div v-else class="report-controls">
      <button type="button" class="text-link" @click="back">‹ {{ drill.length > 1 ? '返回分场次表现' : '返回商品榜' }}</button>
      <span class="drill-title">{{ headers[detail.view] }}
        <template v-if="detail.row"> · {{ detail.row.title || detail.row.product_id }}</template>
        <template v-if="detail.row && level === 'sku'"> · {{ detail.row.sku_label || detail.row.sku_id || '规格未记录' }}</template>
        <template v-if="detail.row?.session_title"> · {{ detail.row.session_title }}</template>
      </span>
    </div>

    <div v-if="quality && (quality.unassigned_refunds || quality.product_only_refunds)" class="quality-strip">
      <button v-if="quality.unassigned_refunds" type="button" class="text-link" @click="open('unassigned')">
        {{ quality.unassigned_refunds }} 笔成功退款留在订单层 · 已知金额 {{ shopTradeCents(quality.unassigned_refund_cents) }}
        <span v-if="quality.unassigned_unknown_cents"> · {{ quality.unassigned_unknown_cents }} 笔缺少金额</span>
      </button>
      <span v-if="quality.product_only_refunds" class="muted">{{ quality.product_only_refunds }} 笔退款仅匹配商品</span>
    </div>

    <p v-if="busy || !report?.items.length" class="empty muted" role="status">
      {{ busy ? '正在读取商品复盘…' : error ? '读取失败，可刷新页面重试。' : '当前范围暂无符合条件的记录。' }}
    </p>
    <div v-else class="table-scroller">
      <table v-if="products.length" class="data-table product-table">
        <thead><tr>
          <th scope="col">{{ detail?.view === 'sessions' ? '直播场次' : level === 'sku' ? '商品 / SKU' : '商品' }}</th>
          <th scope="col">已售件数</th><th scope="col">成交订单</th><th scope="col">成功退款</th>
          <th scope="col">已知退款件数</th><th scope="col">已知关联退款金额</th><th scope="col">操作</th>
        </tr></thead>
        <tbody>
          <tr v-for="row in products" :key="rowKey(row)">
            <td class="product-name">
              <strong>{{ row.session_title || row.title || row.product_id }}</strong>
              <small v-if="row.session_title && row.started_at">{{ liveDate(row.started_at) }} 开播</small>
              <template v-if="!row.session_title">
                <small v-if="level === 'sku'">{{ row.sku_label || row.sku_id || '规格未记录' }}</small>
                <small>{{ row.store_name }} · {{ row.product_id }}<template v-if="row.sku_label && row.sku_id"> / {{ row.sku_id }}</template></small>
                <small v-if="!sessionId">{{ row.session_count }} 场有记录 · {{ row.shop_appid }}</small>
              </template>
            </td>
            <td><strong>{{ row.paid_quantity }} 件</strong></td>
            <td>{{ row.paid_orders }} 笔</td>
            <td>{{ row.refunds }} 笔</td>
            <td>{{ row.refund_quantity === null ? '—' : row.refund_quantity + ' 件' }}
              <small v-if="row.unknown_refund_quantity">{{ row.unknown_refund_quantity }} 笔待补齐</small>
            </td>
            <td>{{ shopTradeCents(row.refund_cents) }}<small v-if="row.unknown_refund_cents">{{ row.unknown_refund_cents }} 笔待补齐</small></td>
            <td>
              <div class="row-actions">
                <button v-if="!sessionId && !row.session_id" type="button" class="text-link" @click="open('sessions', row)">按场次</button>
                <button v-if="row.paid_orders" type="button" class="text-link" @click="open('orders', row)">订单</button>
                <button v-if="row.refunds" type="button" class="text-link" @click="open('refunds', row)">退款</button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
      <table v-else class="data-table product-table">
        <thead><tr>
          <th scope="col">微信小店单据</th><th scope="col">直播场次</th><th scope="col">商品 / SKU</th>
          <th scope="col">件数</th><th v-if="detail?.view !== 'orders'" scope="col">售后单金额</th>
          <th scope="col">{{ detail?.view === 'orders' ? '支付时间' : '售后更新时间' }}</th><th scope="col">操作</th>
        </tr></thead>
        <tbody>
          <tr v-for="row in evidence" :key="row.refund_snapshot_id ?? row.order_snapshot_id + ':' + row.product_id + ':' + row.sku_id">
            <td><strong>{{ row.refund_id || row.order_id }}</strong><small v-if="row.refund_id">订单 {{ row.order_id }}</small></td>
            <td>{{ row.session_title }}<small>{{ row.store_name }}</small></td>
            <td>{{ row.title || row.product_id || '商品未记录' }}
              <small v-if="row.sku_label || row.sku_id">{{ row.sku_label || row.sku_id }}</small>
              <small v-if="row.attribution">{{ attribution[row.attribution] }}</small>
            </td>
            <td>{{ row.quantity === null ? '—' : row.quantity + ' 件' }}</td>
            <td v-if="detail?.view !== 'orders'">{{ shopTradeCents(row.amount_cents ?? null) }}</td>
            <td>{{ row.paid_at || row.wechat_updated_at ? liveDate((row.paid_at || row.wechat_updated_at)!) : '—' }}</td>
            <td><RouterLink class="text-link" :to="linkFor(row)">{{ row.refund_id ? '查看售后' : '查看原单' }}</RouterLink></td>
          </tr>
        </tbody>
      </table>
    </div>
    <footer v-if="pages > 1" class="pager">
      <button type="button" class="outline-button" :disabled="busy || page === 1" @click="load(page - 1)">上一页</button>
      <span>{{ page }} / {{ pages }}</span>
      <button type="button" class="outline-button" :disabled="busy || page >= pages" @click="load(page + 1)">下一页</button>
    </footer>
  </section>
</template>

<style scoped>
.product-report { overflow: hidden; }
.product-heading, .report-controls, .quality-strip, .pager { display: flex; align-items: center; flex-wrap: wrap; gap: 10px 16px; padding: 13px 18px; }
.product-heading, .report-controls { justify-content: space-between; }
.product-heading h2 { margin: 0; font-size: 18px; }
.product-heading p { margin: 5px 0 0; font-size: 13px; }
.report-controls { border-top: 1px solid var(--border); }
.drill-title { font-size: 13px; font-weight: 700; overflow-wrap: anywhere; }
.switches, .row-actions { white-space: nowrap; }
.switches button + button { margin-left: 8px; }
.switches [aria-pressed="true"] { color: var(--accent); border-color: var(--accent); }
.quality-strip { background: var(--surface-tint, #f8f8fa); font-size: 12px; }
.report-controls > .text-link, .quality-strip .text-link {
  padding: 0; border: 0; background: transparent; font: inherit; font-weight: 700; white-space: normal; text-align: start;
}
.product-table { min-width: 840px; margin: 0; font-variant-numeric: tabular-nums; }
.product-table td, .product-table th { padding: 10px 12px; }
.product-table small { display: block; margin-top: 3px; color: var(--muted); font-size: 11px; }
.product-name { min-width: 180px; overflow-wrap: anywhere; }
.empty { padding: 20px 18px; margin: 0; }
.report-message { margin: 8px 18px; }
.download-notice { color: var(--accent); }
.pager { justify-content: end; font-size: 13px; }
</style>
