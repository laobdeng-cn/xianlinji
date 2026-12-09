<script setup lang="ts">
import type { AffiliateLedger } from '../api/affiliate'
import { RouterLink } from 'vue-router'

defineProps<{ ledger: AffiliateLedger | null; busy: boolean; merchant?: boolean }>()

const formatDate = new Intl.DateTimeFormat('zh-CN', {
  dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Shanghai',
})
</script>

<template>
  <div class="ledger-summary">
    <span>累计佣金净额</span><strong>¥{{ ledger?.pending_amount ?? '0.00' }}</strong>
  </div>
  <div class="table-scroller">
    <table class="data-table affiliate-ledger">
      <thead><tr><th>商品 / 店铺</th><th>子订单</th><th>流水类型</th><th>佣金率</th><th>金额</th><th>记录时间</th></tr></thead>
      <tbody>
        <tr v-if="!ledger?.items.length"><td colspan="6" class="table-empty">{{ busy ? '正在读取…' : '暂无佣金流水' }}</td></tr>
        <tr v-for="row in ledger?.items" :key="row.id">
          <td><strong>{{ row.product_name }}</strong><small>{{ row.store_name }}</small></td>
          <td><RouterLink v-if="merchant" class="text-link" :to="'/orders/' + row.merchant_order_id" :title="row.merchant_order_id">{{ row.merchant_order_id.slice(0, 8) }}</RouterLink>
            <span v-else :title="row.merchant_order_id">{{ row.merchant_order_id }}</span></td>
          <td>{{ row.kind === 'earned' ? '支付入账' : '退款冲回' }}</td><td>{{ row.rate_bps / 100 }}%</td>
          <td :class="{ reversal: row.kind === 'reversed' }">{{ row.kind === 'earned' ? '+' : '' }}{{ row.amount }} 元</td>
          <td>{{ formatDate.format(new Date(row.created_at)) }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.ledger-summary { display:flex; align-items:center; gap:16px; padding:18px; color:var(--ink); }
.ledger-summary strong { font-size:22px; color:var(--green); font-variant-numeric:tabular-nums; }
.affiliate-ledger { min-width:750px; }
.affiliate-ledger td { overflow-wrap:anywhere; }
.affiliate-ledger small { display:block; color:var(--muted); margin-top:3px; }
.reversal { color:#9c552e; }
</style>
