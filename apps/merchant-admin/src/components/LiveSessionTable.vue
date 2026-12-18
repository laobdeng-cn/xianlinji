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
        <tr v-if="!items.length && busy">
          <td colspan="8" class="table-empty">
            <div class="skeleton-stack" role="status" aria-label="正在读取场次">
              <div class="skeleton-row" style="height: 38px; width: 100%" />
              <div class="skeleton-row" style="height: 38px; width: 92%" />
              <div class="skeleton-row" style="height: 38px; width: 85%" />
            </div>
          </td>
        </tr>
        <tr v-else-if="!items.length"><td colspan="8" class="table-empty">暂无符合条件的直播场次</td></tr>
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
.live-state { padding:4px 8px; border-radius:7px; color:#475569; background:#f1f5f9; font-size:12px; white-space:nowrap; font-weight:600; }
.live-state.live { color:#dc2430; background:#fff2f3; }
.live-state.scheduled { color:#1d4ed8; background:#eff6ff; }
.live-state.ended { color:#64748b; background:#f8fafc; }
.live-actions { display:flex; gap:8px; align-items:center; white-space:nowrap; }
.live-actions button { padding:6px 9px; }
</style>
