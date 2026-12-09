<script setup lang="ts">
import { RouterLink } from 'vue-router'
import type { DiagnosticCode, OperationsDiagnostics, StoreChoice } from '../api/analyticsDetail'

const props = defineProps<{
  report: OperationsDiagnostics
  threshold: number
  platformScope: boolean
  busy: boolean
}>()
const emit = defineEmits<{ selectStore: [store: StoreChoice] }>()

const labels: Record<DiagnosticCode, { title: string; unit: string; action: string }> = {
  refund_review: { title: '退款结果待核查', unit: '笔退款', action: '打开退款工作台，核对微信侧的退款状态和异常原因。' },
  late_fulfillment: { title: '付款后仍待发货', unit: '笔店铺子单', action: '联系店铺，核对备货进度和预计发货时间。' },
  out_of_stock: { title: '在售商品已售罄', unit: '个商品', action: '联系店铺核对库存，确认到货时间或调整在售状态。' },
  low_stock: { title: '在售商品库存偏低', unit: '个商品', action: '结合可信销量、实际库存和供货周期安排补货。' },
  low_conversion: { title: '成熟订单支付转化偏低', unit: '笔未支付订单', action: '核对超时和取消订单，检查支付入口及异常核查记录。' },
  zero_sales: { title: '在售商品窗口内零销量', unit: '个商品', action: '核对商品展示、价格和配送范围，再决定是否调整经营策略。' },
}

function evidence(code: DiagnosticCode) {
  const { conversion, mature_order_hours: hours, zero_sales: zeroSales } = props.report
  switch (code) {
    case 'refund_review': return '统计窗口内创建，目前已关闭、存在异常或有结果待核查。'
    case 'late_fulfillment': return `窗口内确认付款，已满 ${props.report.fulfillment_grace_hours} 小时，目前仍可发货。`
    case 'out_of_stock': return '当前已审核在售，剩余库存为 0。'
    case 'low_stock': return `当前已审核在售，库存为 1 至 ${props.threshold} 件。`
    case 'low_conversion': return `创建已满 ${hours} 小时的订单，已支付 ${conversion.paid} / ${conversion.created} 笔（${conversion.rate_percent}%），低于 ${conversion.threshold_percent}%。`
    case 'zero_sales': return `所选窗口已覆盖 ${zeroSales.elapsed_days} 天，窗口内可信已付销量为 0，商品在窗口开始前已审核且当前库存高于 ${props.threshold} 件。`
  }
}

function isOrderSignal(code: DiagnosticCode) {
  return code === 'refund_review' || code === 'late_fulfillment'
}
</script>

<template>
  <section class="operations-diagnostics" aria-labelledby="diagnostics-title">
    <header>
      <h3 id="diagnostics-title">经营诊断与运营待办</h3>
      <p>按当前分析范围检查，优先处理退款异常、待发货积压和售罄。</p>
    </header>
    <p v-if="!report.items.length" class="empty">当前范围内，已执行的检查未触发运营待办。</p>
    <div v-else class="signals">
      <article v-for="item in report.items" :key="item.code" class="signal" :data-priority="item.priority">
        <div class="signal-header">
          <h4>{{ labels[item.code].title }}</h4>
          <span class="priority">{{ item.priority === 'high' ? '优先处理' : '建议关注' }}</span>
        </div>
        <p class="count"><strong>{{ item.count }}</strong> {{ labels[item.code].unit }}</p>
        <p>{{ evidence(item.code) }}</p>
        <p>{{ labels[item.code].action }}</p>
        <ul v-if="item.examples.length" class="examples">
          <li v-for="example in item.examples" :key="example.id">
            <span>
              {{ example.name }}
              <small v-if="!isOrderSignal(item.code)">{{ example.store_name }}</small>
            </span>
            <span class="example-value">{{ example.value }} {{ isOrderSignal(item.code) ? '笔' : '件库存' }}</span>
            <button v-if="platformScope" type="button" :disabled="busy"
              :aria-label="`筛选 ${example.store_name}`"
              @click="emit('selectStore', { id: example.store_id, name: example.store_name, status: example.store_status })">
              筛选该店
            </button>
          </li>
        </ul>
        <p v-if="item.examples.length === report.example_limit" class="sample-note">最多列出 {{ report.example_limit }} 条明细。</p>
        <RouterLink v-if="item.code === 'refund_review'" to="/platform-refunds">打开退款工作台</RouterLink>
        <RouterLink v-if="item.code === 'low_conversion'" to="/platform-payments">打开支付异常核查</RouterLink>
      </article>
    </div>
    <ul class="unavailable" v-if="report.conversion.created < report.conversion.minimum_orders || report.zero_sales.elapsed_days < report.zero_sales.minimum_days">
      <li v-if="report.conversion.created < report.conversion.minimum_orders">
        支付转化暂未诊断。创建已满 {{ report.mature_order_hours }} 小时的订单有 {{ report.conversion.created }} 笔，需至少 {{ report.conversion.minimum_orders }} 笔。
      </li>
      <li v-if="report.zero_sales.elapsed_days < report.zero_sales.minimum_days">
        零销量暂未诊断。所选窗口已覆盖 {{ report.zero_sales.elapsed_days }} 天，需至少 {{ report.zero_sales.minimum_days }} 天。
      </li>
    </ul>
  </section>
</template>

<style scoped>
.operations-diagnostics{margin:24px 0;padding:18px;border:1px solid #ececf1;border-radius:14px;background:#f8fbf8}
h3,h4,p{margin:0}h3{font-size:17px}h4{font-size:14px}
p,.unavailable{color:#dc2430;font-size:12px;line-height:1.6}
header p{margin:5px 0 14px}
.signals{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));gap:12px}
.signal{display:grid;align-content:start;gap:8px;min-width:0;padding:15px;border:1px solid #ececf1;border-radius:11px;background:white}
.signal[data-priority=high]{border-color:#dfc2ac}
.signal-header,.examples li{display:flex;gap:9px;align-items:center;justify-content:space-between}
.priority{flex:none;font-size:11px;font-weight:700;border-radius:6px;padding:4px 7px;background:#f8f8fa;color:#dc2430}
[data-priority=high] .priority{background:#f9eadf;color:#8a452a}
.count strong{font-size:24px;font-variant-numeric:tabular-nums;color:#dc2430}
.examples{padding:0;margin:4px 0 0;list-style:none}
.examples li{border-top:1px solid #f8f8fa;padding:6px 0;font-size:12px}
.examples li>span:first-child{flex:1;overflow-wrap:anywhere}
.examples small{display:block;color:#666666;font-size:11px}
.example-value{flex:none;font-variant-numeric:tabular-nums}
button{flex:none;padding:4px 6px;font:inherit;border:1px solid #ececf1;border-radius:6px;color:#dc2430;background:white;cursor:pointer}
button:disabled{opacity:.55;cursor:not-allowed}
a{justify-self:start;color:#dc2430;font-size:12px;font-weight:700}
.sample-note{font-size:11px}
.unavailable{padding-left:17px;margin:10px 0 0}
.empty{padding:10px 0}
</style>
