<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { liveDate, liveStatusLabels, type LiveSummary } from '../api/live'

defineProps<{ items: LiveSummary[]; busy: boolean; merchant?: boolean }>()
defineEmits<{ select: [id: string] }>()
</script>

<template>
  <div class="table-scroller" :aria-busy="busy">
    <table class="data-table live-table">
      <thead>
        <tr>
          <th scope="col">场次 / 店铺</th>
          <th scope="col">状态</th>
          <th scope="col" class="num">下单 / 已付</th>
          <th scope="col" class="num">成交额</th>
          <th scope="col" class="num">退款额</th>
          <th scope="col" class="ops-col">操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-if="!items.length && busy">
          <td colspan="6" class="table-empty">
            <div class="skeleton-stack" role="status" aria-label="正在读取场次">
              <div class="skeleton-row" style="height: 38px; width: 100%" />
              <div class="skeleton-row" style="height: 38px; width: 92%" />
              <div class="skeleton-row" style="height: 38px; width: 85%" />
            </div>
          </td>
        </tr>
        <tr v-else-if="!items.length"><td colspan="6" class="table-empty">暂无符合条件的直播场次</td></tr>
        <tr v-for="row in items" :key="row.id">
          <td class="session-cell">
            <strong>{{ row.title }}</strong>
            <small>{{ row.store_name }} · {{ liveDate(row.started_at || row.scheduled_at) }}</small>
          </td>
          <td><span class="live-state" :class="row.status">{{ liveStatusLabels[row.status] }}</span></td>
          <td class="num">{{ row.metrics.orders }} / {{ row.metrics.paid_orders }}</td>
          <td class="num">¥{{ row.metrics.gross_amount }}</td>
          <td class="num">¥{{ row.metrics.refund_amount }}</td>
          <td class="ops-col">
            <div class="live-actions">
              <button class="outline-button" type="button" :disabled="busy" @click="$emit('select', row.id)">详情</button>
              <RouterLink v-if="merchant" class="text-link" :to="{ path: '/orders', query: { live: row.id } }">订单</RouterLink>
            </div>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.live-table { width:100%; min-width:520px; }
.live-table th, .live-table td { padding:11px 12px; font-variant-numeric:tabular-nums; }
.live-table .num { text-align:right; white-space:nowrap; }
.live-table .ops-col { text-align:right; white-space:nowrap; }
.session-cell { max-width:260px; }
.session-cell strong { display:block; overflow-wrap:anywhere; }
.live-table small { display:block; color:var(--muted); margin-top:4px; }
.live-state { padding:4px 8px; border-radius:7px; color:#475569; background:#f1f5f9; font-size:12px; white-space:nowrap; font-weight:600; }
.live-state.live { color:#dc2430; background:#fff2f3; }
.live-state.scheduled { color:#1d4ed8; background:#eff6ff; }
.live-state.ended { color:#64748b; background:#f8fafc; }
.live-actions { display:inline-flex; gap:8px; align-items:center; justify-content:flex-end; white-space:nowrap; }
.live-actions button { padding:5px 10px; }
</style>
