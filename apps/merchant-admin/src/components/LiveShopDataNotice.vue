<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import { liveDate } from '../api/live'
import { tradeHealthLabels, type LiveShopDataStatus } from '../api/wechatShopOperations'
import { tradeKinds, type ShopTradeKind } from '../api/wechatShopTrade'

const props = defineProps<{ status: LiveShopDataStatus; platform?: boolean; sessionId: string }>()
const affectedKinds = computed(() => (Object.keys(tradeKinds) as ShopTradeKind[]).filter(kind => {
  const stream = props.status.trade?.[kind]
  return stream && (stream.state !== 'ready' || stream.behind_end)
}))
const operationsPath = computed(() => props.platform ? '/platform-wechat-shop-operations' : '/wechat-shop-operations')
const livePath = computed(() => props.platform ? '/platform-live' : '/live')
</script>

<template>
  <section v-if="!status.bound || status.historical || affectedKinds.length" class="data-notice" aria-labelledby="live-data-notice">
    <div class="notice-content">
      <template v-if="!status.bound">
        <h2 id="live-data-notice">场次尚未关联微信直播</h2>
        <p>关联该场微信直播后，才能统计对应的小店成交和退款。</p>
      </template>
      <template v-else-if="status.historical">
        <h2 id="live-data-notice">本场关联的是历史小店</h2>
        <p>当前小店的同步进度与本场无关。报表显示原小店已经保存的数据。</p>
      </template>
      <template v-else>
        <h2 id="live-data-notice">直播数据可能尚未齐备</h2>
        <p>当前指标按已同步的小店数据统计，新增订单或售后会在同步后更新。</p>
        <ul v-if="status.trade">
          <li v-for="kind in affectedKinds" :key="kind">
            <strong>{{ tradeKinds[kind] }}</strong>
            <template v-if="status.trade[kind].state !== 'ready'"> · {{ tradeHealthLabels[status.trade[kind].state] }}</template>
            <template v-if="status.trade[kind].behind_end"> · 增量进度尚未覆盖场次结束</template>
            <template v-if="status.trade[kind].checkpoint"> · 已推进至 {{ liveDate(status.trade[kind].checkpoint) }}</template>
          </li>
        </ul>
      </template>
    </div>
    <RouterLink v-if="!status.bound" class="text-link" :to="{ path: livePath, query: { session: sessionId } }">
      {{ platform ? '查看场次配置' : '前往场次关联' }}
    </RouterLink>
    <RouterLink v-else class="text-link" :to="{ path: operationsPath, query: { store: status.store_id } }">查看本店数据进度</RouterLink>
  </section>
</template>

<style scoped>
.data-notice { display: flex; justify-content: space-between; align-items: start; flex-wrap: wrap; gap: 9px 14px;
  background: #fbf7eb; border: 1px solid #ecdfbf; border-radius: 12px; padding: 13px 16px; }
.notice-content h2 { margin: 0; color: #775116; font-size: 15px; }
.notice-content p, .notice-content ul { margin: 5px 0 0; font-size: 13px; color: #504832; }
.notice-content ul { padding-left: 17px; }
.notice-content li + li { margin-top: 3px; }
</style>
