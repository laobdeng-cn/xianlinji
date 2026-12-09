<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { liveDate, liveStatusLabels, type LiveSummary } from '../api/live'
import { shopTradeCents } from '../api/wechatShopTrade'

defineProps<{ items: LiveSummary[]; busy: boolean; merchant?: boolean }>()
defineEmits<{ select: [id: string] }>()
</script>

<template>
  <div class="table-scroller" :aria-busy="busy">
    <table class="data-table live-table">
      <thead><tr><th scope="col">场次 / 店铺</th><th scope="col">状态</th><th scope="col">站内下单</th><th scope="col">站内已支付</th><th scope="col">站内成交</th><th scope="col">站内退款</th><th scope="col">小店归因成交</th><th scope="col">操作</th></tr></thead>
      <tbody>
        <tr v-if="!items.length"><td colspan="8" class="table-empty">{{ busy ? '正在读取场次…' : '暂无符合条件的直播场次' }}</td></tr>
        <tr v-for="row in items" :key="row.id">
          <td><strong>{{ row.title }}</strong><small>{{ row.store_name }} · {{ liveDate(row.started_at || row.scheduled_at) }}</small></td>
          <td><span class="live-state" :class="row.status">{{ liveStatusLabels[row.status] }}</span></td>
          <td>{{ row.metrics.orders }}</td><td>{{ row.metrics.paid_orders }}</td>
          <td>¥{{ row.metrics.gross_amount }}</td><td>¥{{ row.metrics.refund_amount }}</td>
          <td>
            <template v-if="row.shop_metrics.orders">
              <RouterLink class="text-link" :to="{ path: merchant ? '/wechat-shop-orders' : '/platform-wechat-shop-orders', query: { live: row.id, store: row.store_id } }">
                {{ row.shop_metrics.paid_orders }} 笔已支付 · {{ shopTradeCents(row.shop_metrics.gross_cents) }}
              </RouterLink>
              <small>已退款 {{ shopTradeCents(row.shop_metrics.refund_cents) }}</small>
            </template>
            <span v-else>—</span>
          </td>
          <td>
            <div class="live-actions"><button class="outline-button" type="button" :disabled="busy" @click="$emit('select', row.id)">详情</button>
            <RouterLink v-if="merchant" class="text-link" :to="{ path: '/orders', query: { live: row.id } }">站内订单</RouterLink></div>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.live-table { min-width:810px; }
.live-table td { font-variant-numeric:tabular-nums; }
.live-table small { display:block; color:var(--muted); margin-top:4px; }
.live-state { padding:4px 8px; border-radius:7px; color:#dc2430; background:#f8f8fa; font-size:12px; white-space:nowrap; }
.live-state.live { color:#9a452c; background:#f9e7db; }
.live-actions { display:flex; gap:8px; align-items:center; white-space:nowrap; }
.live-actions button { padding:6px 9px; }
</style>
