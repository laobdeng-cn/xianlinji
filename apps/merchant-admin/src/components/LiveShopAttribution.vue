<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { liveDate, type LiveDetail, type ShopLiveCandidate, type ShopLiveLookup } from '../api/live'
import { merchantApi } from '../api/merchant'
import { shopTradeCents } from '../api/wechatShopTrade'

const props = defineProps<{ detail: LiveDetail; merchant?: boolean; connected?: boolean; disabled?: boolean }>()
const emit = defineEmits<{ updated: [detail: LiveDetail] }>()
const dialog = ref<HTMLDialogElement | null>(null)
const mode = ref<'day' | 'order'>('day')
const day = ref('')
const orderId = ref('')
const found = ref<ShopLiveCandidate[] | null>(null)
const selected = ref('')
const evidence = ref<ShopLiveLookup | null>(null)
const busy = ref(false)
const error = ref('')
const canChoose = computed(() => props.connected && !!props.detail.wechat_channels?.finder_id)
const binding = computed(() => props.detail.wechat_shop_attribution)
const metrics = computed(() => props.detail.shop_metrics)
const selectedCandidate = computed(() => found.value?.find(item => item.live_id === selected.value))
const reportRoute = computed(() => props.merchant ? 'live-shop-report' : 'platform-live-shop-report')
const ordersPath = computed(() => props.merchant ? '/wechat-shop-orders' : '/platform-wechat-shop-orders')
const settlementPath = computed(() => props.merchant ? '/wechat-shop-settlement' : '/platform-wechat-shop-settlement')
const calendar = new Intl.DateTimeFormat('en-CA', { year: 'numeric', month: '2-digit', day: '2-digit', timeZone: 'Asia/Shanghai' })

function clearSearch() {
  found.value = null
  selected.value = ''
  evidence.value = null
  error.value = ''
}

function open() {
  const defaultDate = new Date(props.detail.started_at || props.detail.scheduled_at || Date.now())
  day.value = calendar.format(defaultDate)
  orderId.value = binding.value?.evidence_order_id || ''
  mode.value = orderId.value ? 'order' : 'day'
  clearSearch()
  dialog.value?.showModal()
}

async function act(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await action()
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '暂时无法核验微信直播来源'
  } finally {
    busy.value = false
  }
}

async function lookup() {
  const filter = mode.value === 'day' ? { day: day.value } : { order_id: orderId.value }
  if (!canChoose.value || !(day.value && mode.value === 'day' || orderId.value && mode.value === 'order')) return
  clearSearch()
  await act(async () => {
    found.value = (await merchantApi.shopLiveCandidates(props.detail.id, filter)).items
    evidence.value = filter
    selected.value = found.value.length === 1 ? found.value[0]?.live_id || '' : ''
  })
}

async function persist(remove = false) {
  const filter = evidence.value
  if (!remove && (!filter || !selected.value || !canChoose.value)) return
  await act(async () => {
    const updated = remove ? await merchantApi.removeShopLiveSource(props.detail.id)
      : await merchantApi.saveShopLiveSource(props.detail.id, filter!, selected.value)
    emit('updated', updated)
    dialog.value?.close()
  })
}
</script>

<template>
  <section class="live-shop" aria-label="微信小店直播归因">
    <header>
      <div>
        <h3>微信小店直播归因</h3>
        <p v-if="binding">已关联 · {{ binding.title || binding.finder_id }}<template v-if="binding.started_at"> · {{ liveDate(binding.started_at) }}</template></p>
        <p v-else>待关联微信直播场次</p>
      </div>
      <div class="actions">
        <RouterLink v-if="binding || detail.wechat_channels?.finder_id" class="text-link"
          :to="{ name: reportRoute, params: { sessionId: detail.id } }">{{ binding ? '查看经营复盘' : '查看复盘状态' }}</RouterLink>
        <RouterLink v-if="binding" class="text-link" :to="{ path: ordersPath, query: { live: detail.id, store: detail.store_id } }">查看小店订单</RouterLink>
        <RouterLink v-if="binding" class="text-link" :to="{ path: settlementPath, query: { live: detail.id, store: detail.store_id } }">查看结算对账</RouterLink>
        <button v-if="merchant && (canChoose || binding)" type="button" class="outline-button" :disabled="disabled" @click="open">
          {{ binding ? '编辑归因关联' : '关联微信直播' }}
        </button>
      </div>
    </header>
    <p v-if="merchant && !binding && !canChoose" class="hint">保存视频号 ID 并验证小店连接后即可关联。</p>
    <template v-if="binding">
      <dl class="metrics">
        <div><dt>小店订单</dt><dd>{{ metrics.orders }}</dd></div>
        <div><dt>已支付</dt><dd>{{ metrics.paid_orders }}</dd></div>
        <div><dt>成交额</dt><dd>{{ shopTradeCents(metrics.gross_cents) }}</dd></div>
        <div><dt>已成功退款</dt><dd>{{ shopTradeCents(metrics.refund_cents) }}</dd></div>
      </dl>
      <details>
        <summary>查看归因凭据</summary>
        <dl class="evidence">
          <div><dt>小店 AppID</dt><dd><code>{{ binding.shop_appid }}</code></dd></div>
          <div><dt>视频号 ID</dt><dd><code>{{ binding.finder_id }}</code></dd></div>
          <div><dt>微信直播 ID</dt><dd><code>{{ binding.live_id }}</code></dd></div>
          <div><dt>凭据</dt><dd>
            <RouterLink v-if="binding.evidence_order_id" class="text-link"
              :to="{ path: ordersPath, query: { order: binding.evidence_order_id, store: detail.store_id } }">{{ binding.evidence_order_id }}</RouterLink>
            <template v-else>微信小店开播记录</template>
          </dd></div>
          <div><dt>核验时间</dt><dd>{{ liveDate(binding.verified_at) }}</dd></div>
        </dl>
      </details>
    </template>

    <dialog v-if="merchant" ref="dialog" class="attribution-dialog" aria-labelledby="shop-live-title" @cancel="busy && $event.preventDefault()">
      <header>
        <div><h3 id="shop-live-title">关联微信直播</h3><p>{{ detail.title }} · {{ detail.wechat_channels?.finder_id }}</p></div>
        <button class="outline-button" type="button" :disabled="busy" @click="dialog?.close()">关闭</button>
      </header>
      <form v-if="canChoose" class="lookup" @submit.prevent="lookup">
        <label>核验方式
          <select v-model="mode" :disabled="busy" @change="clearSearch">
            <option value="day">小店开播记录</option>
            <option value="order">已同步的直播订单</option>
          </select>
        </label>
        <label v-if="mode === 'day'">开播日期（北京时间）
          <input v-model="day" type="date" required :disabled="busy" @input="clearSearch" />
        </label>
        <label v-else>小店订单号
          <input v-model.trim="orderId" required maxlength="64" :disabled="busy" @input="clearSearch" />
        </label>
        <button class="outline-button" :disabled="busy">{{ busy ? '处理中…' : '查询来源' }}</button>
      </form>
      <p v-else class="hint">验证小店连接并保存视频号 ID 后可更新关联。</p>
      <p v-if="found && !found.length" class="hint">所选日期暂无可关联的开播记录。</p>
      <div v-if="found?.length" class="candidate">
        <label>微信直播场次
          <select v-model="selected" :disabled="busy">
            <option value="">请选择场次</option>
            <option v-for="item in found" :key="item.live_id" :value="item.live_id">
              {{ item.title || (item.evidence_order_id ? '订单 ' + item.evidence_order_id : '微信直播') }}
              {{ item.started_at ? ' · ' + liveDate(item.started_at) : '' }}
            </option>
          </select>
        </label>
        <p v-if="selectedCandidate"><code>{{ selectedCandidate.live_id }}</code></p>
      </div>
      <p v-if="binding" class="hint">更新或解除关联后，报表会按当前关联重新统计。</p>
      <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
      <div class="actions dialog-actions">
        <button v-if="binding" type="button" class="outline-button" :disabled="busy" @click="persist(true)">解除关联</button>
        <button v-if="canChoose" type="button" class="primary-button" :disabled="busy || !selected" @click="persist()">保存归因关联</button>
      </div>
    </dialog>
  </section>
</template>

<style scoped>
.live-shop { border-top:1px solid var(--border); padding-top:13px; margin-top:16px; }
header,.actions,.lookup { display:flex; gap:8px 12px; align-items:center; flex-wrap:wrap; }
header { justify-content:space-between; }
h3 { font-size:15px; margin:0; }
p,summary { margin:5px 0; color:var(--muted); font-size:13px; }
.metrics { display:grid; grid-template-columns:repeat(auto-fit,minmax(106px,1fr)); gap:8px; margin:12px 0; }
.metrics div { padding:8px 11px; border:1px solid var(--border); border-radius:8px; }
dt { font-size:12px; color:var(--muted); }
dd { margin:3px 0 0; font-weight:650; overflow-wrap:anywhere; }
.evidence div { display:grid; grid-template-columns:90px minmax(0,1fr); align-items:start; margin:5px 0; }
.evidence dd { margin:0; font-size:12px; font-weight:400; }
.attribution-dialog { width:min(640px,calc(100% - 24px)); max-height:calc(100% - 24px); overflow:auto;
  border:1px solid var(--border); border-radius:14px; padding:20px; color:var(--ink); }
.attribution-dialog::backdrop { background:#1415198c; }
.lookup { align-items:end; margin:15px 0; }
.lookup label,.candidate label { display:grid; gap:5px; min-width:0; font-size:13px; }
.lookup input,.lookup select,.candidate select { color:var(--ink); border:1px solid var(--border); border-radius:8px;
  background:#fff; font:inherit; padding:8px 9px; min-width:0; }
.candidate p { overflow-wrap:anywhere; }
.dialog-actions { justify-content:flex-end; margin-top:13px; }
</style>
