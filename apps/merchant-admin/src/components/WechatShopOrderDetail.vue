<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { liveDate } from '../api/live'
import { shopAttributionLabel, shopTradeCents, shopTradeStatus, type ShopOrderDetail } from '../api/wechatShopTrade'

defineProps<{ detail: ShopOrderDetail }>()
const emit = defineEmits<{ close: []; viewRefunds: [] }>()
const dialog = ref<HTMLDialogElement | null>(null)
onMounted(() => dialog.value?.showModal())
</script>

<template>
  <dialog ref="dialog" class="shop-order-detail" aria-labelledby="shop-order-title" @close="emit('close')">
    <header>
      <div>
        <h2 id="shop-order-title">微信小店订单详情</h2>
        <p>{{ detail.store_name }} · <code>{{ detail.order_id }}</code></p>
      </div>
      <button class="outline-button" type="button" @click="dialog?.close()">关闭</button>
    </header>

    <dl class="totals">
      <div><dt>订单状态</dt><dd>{{ shopTradeStatus(detail) }}</dd></div>
      <div><dt>订单金额</dt><dd>{{ shopTradeCents(detail.order_amount_cents) }}</dd></div>
      <div><dt>已同步成功退款</dt><dd>{{ shopTradeCents(detail.confirmed_refund_cents) }}</dd></div>
      <div><dt>小店更新时间</dt><dd>{{ liveDate(detail.wechat_updated_at) }}</dd></div>
    </dl>

    <dl class="source">
      <div><dt>直播来源</dt><dd>{{ detail.attribution.session_title || shopAttributionLabel(detail.attribution) }}</dd></div>
      <div v-if="detail.attribution.finder_id"><dt>视频号 ID</dt><dd><code>{{ detail.attribution.finder_id }}</code></dd></div>
      <div v-if="detail.attribution.live_id"><dt>微信直播 ID</dt><dd><code>{{ detail.attribution.live_id }}</code></dd></div>
    </dl>

    <h3>商品明细</h3>
    <div class="table-scroller">
      <table class="data-table">
        <thead><tr><th>小店商品</th><th>规格</th><th>数量</th><th>单价</th><th>商品匹配</th></tr></thead>
        <tbody>
          <tr v-for="(line, index) in detail.items" :key="index">
            <td><strong>{{ line.title || '微信小店商品' }}</strong><small><code>{{ line.product_id }}</code></small></td>
            <td>{{ line.sku_label || '—' }}<small v-if="line.sku_id"><code>{{ line.sku_id }}</code></small></td>
            <td>{{ line.quantity }}<small v-if="line.refunded_quantity">已完成售后 {{ line.refunded_quantity }}</small></td>
            <td>{{ shopTradeCents(line.unit_price_cents) }}</td>
            <td>
              <span v-if="line.local_product_id" class="matched">已匹配</span><span v-else class="warning">待匹配</span>
              <small v-if="line.local_product_name">{{ line.local_product_name }}</small>
            </td>
          </tr>
          <tr v-if="!detail.items.length"><td colspan="5">此订单暂无商品明细。</td></tr>
        </tbody>
      </table>
    </div>

    <div class="refund-heading">
      <h3>退款与售后</h3>
      <button v-if="detail.refund_count" class="outline-button" type="button" @click="emit('viewRefunds')">查看售后记录</button>
    </div>
    <p v-if="!detail.refunds.length" class="muted">暂无已同步的售后单。</p>
    <div v-else class="table-scroller">
      <table class="data-table">
        <thead><tr><th>售后单号</th><th>商品数量</th><th>退款金额</th><th>状态</th></tr></thead>
        <tbody>
          <tr v-for="refund in detail.refunds" :key="refund.id">
            <td><code>{{ refund.refund_id }}</code></td><td>{{ refund.quantity ?? '—' }}</td>
            <td>{{ shopTradeCents(refund.amount_cents) }}</td><td>{{ shopTradeStatus(refund) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </dialog>
</template>

<style scoped>
.shop-order-detail { width:min(890px,calc(100% - 26px)); max-height:calc(100% - 30px); overflow:auto; color:var(--ink);
  border:1px solid var(--border); border-radius:14px; padding:20px; }
.shop-order-detail::backdrop { background:#1415198c; }
header,.refund-heading { display:flex; justify-content:space-between; align-items:start; gap:10px; }
h2 { font-size:19px; margin:0; }
h3 { font-size:15px; margin:16px 0 9px; }
header p,.muted,small,dt { color:var(--muted); font-size:12px; }
header p { margin:6px 0; }
small { display:block; margin-top:3px; }
.totals { display:grid; grid-template-columns:repeat(auto-fit,minmax(135px,1fr)); gap:10px; margin:12px 0; }
.totals div { padding:10px 12px; border:1px solid var(--border); border-radius:8px; }
dd { margin:4px 0 0; font-weight:650; }
.source { display:flex; gap:8px 18px; flex-wrap:wrap; }
.source div:last-child { min-width:0; }
table { min-width:480px; }
code { overflow-wrap:anywhere; }
.matched { color:var(--success); }
.warning { color:var(--warning); }
</style>
