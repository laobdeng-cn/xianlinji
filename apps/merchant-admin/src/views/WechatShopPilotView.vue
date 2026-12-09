<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import ActionConfirmDialog from '../components/ActionConfirmDialog.vue'
import { liveDate, liveStatusLabels, wechatConnectionLabels } from '../api/live'
import { platformApi, platformSession } from '../api/qualification'
import { tradeHealthLabels } from '../api/wechatShopOperations'
import type { PilotAction, PilotWorkbench } from '../api/wechatShopPilot'
import type { ReadinessCheck, ReadinessResult, TrialStore } from '../api/wechatShopReadiness'

const operations = '/platform-wechat-shop-operations'
const signedIn = computed(() => !!platformSession.token)
const data = ref<PilotWorkbench>()
const stores = ref<TrialStore[]>([])
const selection = ref<ReadinessResult>()
const storeId = ref('')
const sceneId = ref('')
const day = ref('')
const action = ref<PilotAction>('preview')
const note = ref('')
const feedback = ref('')
const error = ref('')
const refreshError = ref('')
const busy = ref(false)
const readingSelection = ref(false)
const saving = ref(false)
const confirm = ref<InstanceType<typeof ActionConfirmDialog>>()
const current = computed(() => data.value?.current)
const watchData = computed(() => data.value?.watch)
const stateLabels = { preview: '仅验收账号可访问', open: '灰度公开', paused: '已暂停' }
const status = computed(() => {
  if (!current.value) return '尚未开放'
  if (current.value.state !== 'paused' && !watchData.value?.eligible) return '入口关闭 · 待复核'
  return stateLabels[current.value.state]
})
const sameScene = computed(() => current.value?.session_id === sceneId.value && current.value?.store_id === storeId.value)
const canOpen = computed(() => current.value?.state === 'preview' && sameScene.value && watchData.value?.eligible)
const canPause = computed(() => !!current.value && current.value.state !== 'paused')
const publicVisible = computed(() => current.value?.state === 'open' && !!watchData.value?.eligible)
const accepted = computed(() => watchData.value?.manual.filter(item => item.status === 'passed').length ?? 0)
const previewPath = computed(() => canPause.value && current.value?.session_id
  ? '/pages/live/detail?id=' + current.value.session_id + '&pilot=1' : '')
const scope = computed(() => ({
  store: current.value?.store_id ?? undefined,
  session: current.value?.session_id ?? undefined,
  day: current.value?.day,
}))
const confirms = {
  preview: { title: '启用验收预览', description: '仅配置的验收账号可通过体验版路径打开本场。', action: '启用预览' },
  open: { title: '向消费者公开灰度场次', description: '通过当前上线检查后，消费者可以访问本场和已核验商品。', action: '公开场次' },
  pause: { title: '暂停灰度入口', description: '关闭此场的公开入口和验收预览。订单、售后与结算同步继续运行。', action: '暂停入口', destructive: true },
}
let timer: ReturnType<typeof setInterval> | undefined
let requestVersion = 0

async function refresh() {
  if (!signedIn.value || busy.value || saving.value) return
  busy.value = true
  try {
    data.value = await platformApi.shopPilot()
    refreshError.value = ''
  } catch (problem) {
    refreshError.value = problem instanceof Error ? problem.message : '无法读取灰度状态'
  } finally {
    busy.value = false
  }
}

async function loadSelection(useCurrent = false) {
  const version = ++requestVersion
  selection.value = undefined
  const checked = current.value
  const params = new URLSearchParams()
  if (useCurrent && checked?.session_id && storeId.value === checked.store_id) {
    params.set('session_id', checked.session_id)
    params.set('day', checked.day)
  }
  sceneId.value = day.value = ''
  if (!storeId.value) return
  readingSelection.value = true
  try {
    const report = await platformApi.shopReadiness(storeId.value, params)
    if (version !== requestVersion) return
    selection.value = report
    sceneId.value = report.session_id ?? ''
    day.value = report.day
  } catch (problem) {
    if (version === requestVersion) error.value = problem instanceof Error ? problem.message : '无法读取本店场次'
  } finally {
    if (version === requestVersion) readingSelection.value = false
  }
}

async function initialize() {
  if (!signedIn.value) return
  await refresh()
  if (current.value?.state === 'preview') action.value = 'open'
  if (current.value?.state === 'open') action.value = 'pause'
  try {
    stores.value = await platformApi.shopReadinessStores()
    storeId.value = stores.value.find(row => row.id === current.value?.store_id)?.id ?? stores.value[0]?.id ?? ''
    await loadSelection(true)
  } catch (problem) {
    error.value = problem instanceof Error ? problem.message : '无法读取试点店铺'
  }
}

async function submit() {
  if (saving.value || !data.value || !note.value.trim()) return
  const chosen = action.value
  const payload = {
    action: chosen, revision: data.value.revision, note: note.value.trim(),
    ...(chosen !== 'pause' ? { store_id: storeId.value, session_id: sceneId.value, day: day.value } : {}),
  }
  if (!(await confirm.value?.ask(confirms[chosen]))) return
  saving.value = true
  feedback.value = error.value = ''
  try {
    await platformApi.decideShopPilot(payload)
    note.value = ''
    action.value = chosen === 'preview' ? 'open' : chosen === 'open' ? 'pause' : 'preview'
    feedback.value = confirms[chosen].action + '已记录。'
  } catch (problem) {
    error.value = problem instanceof Error ? problem.message : '无法更新灰度状态'
    return
  } finally {
    saving.value = false
  }
  await refresh()
}

function displayHealth(row: ReadinessCheck) {
  if (row.id === 'connection') return wechatConnectionLabels[row.detail as keyof typeof wechatConnectionLabels] ?? row.detail
  if (row.id === 'orders' || row.id === 'refunds') return tradeHealthLabels[row.detail as keyof typeof tradeHealthLabels] ?? row.detail
  return row.detail
}

const yuan = (cents: number) => '¥' + (cents / 100).toFixed(2)

async function copyPreview() {
  try {
    await navigator.clipboard.writeText(previewPath.value)
    feedback.value = '验收预览路径已复制。'
  } catch {
    feedback.value = '可选中并手动复制验收预览路径。'
  }
}

onMounted(() => {
  void initialize()
  timer = setInterval(() => { if (!document.hidden) void refresh() }, 20000)
})
onUnmounted(() => { if (timer !== undefined) clearInterval(timer) })
</script>

<template>
  <div class="page-flow pilot">
    <header class="page-heading">
      <div><RouterLink class="text-link" :to="operations">‹ 返回试运营工作台</RouterLink>
        <h1>首店灰度与值守</h1>
        <p>选择首播场次，管理消费者入口并跟踪订单、售后和结算。</p></div>
      <button v-if="signedIn" class="outline-button" :disabled="busy || saving" @click="refresh">刷新值守状态</button>
    </header>
    <p v-if="!signedIn" class="panel pilot-panel">请先到 <RouterLink class="text-link" to="/platform-review">平台审核中心登录</RouterLink></p>
    <template v-else>
      <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
      <p v-if="refreshError" class="alert-error" role="alert">{{ refreshError }}</p>
      <p v-if="feedback" class="panel pilot-panel" role="status">{{ feedback }}</p>
      <div class="pilot-grid">
        <section class="panel pilot-panel pilot-overview" aria-labelledby="pilot-current">
          <h2 id="pilot-current">当前灰度</h2>
          <strong class="pilot-status" :class="{ accessible: publicVisible }">{{ data ? status : '正在读取' }}</strong>
          <template v-if="current">
            <p><strong>{{ current.store_name }}</strong> · {{ current.session_title }}</p>
            <p class="muted">{{ current.day }} 账期 · {{ current.products.length }} 个核验 SKU · {{ liveDate(current.at) }}</p>
            <p v-if="current.state !== 'paused' && !watchData?.eligible" class="alert-error">当前场次或商品配置发生变化，入口已关闭。更新配置后重新验收。</p>
            <div v-if="previewPath" class="pilot-copy">
              <label for="pilot-preview-path">体验版场次路径 · {{ data?.tester_count }} 个验收账号</label>
              <input id="pilot-preview-path" :value="previewPath" readonly />
              <button class="outline-button" @click="copyPreview">复制路径</button>
            </div>
          </template>
          <p v-else class="muted">配置试点场次后可获取体验版验收路径。</p>
        </section>

        <section class="panel pilot-panel" aria-labelledby="pilot-actions">
          <h2 id="pilot-actions">发布操作</h2>
          <form class="pilot-form" @submit.prevent="submit">
            <label>操作<select v-model="action" :disabled="saving">
              <option value="preview" :disabled="current?.state === 'open'">准备验收预览</option>
              <option value="open" :disabled="!canOpen">公开当前场次</option>
              <option value="pause" :disabled="!canPause">暂停入口</option>
            </select></label>
            <template v-if="action !== 'pause'">
              <label>试点店铺<select v-model="storeId" :disabled="saving" @change="loadSelection()">
                <option v-if="!stores.length" value="">暂无试点店铺</option>
                <option v-for="store in stores" :key="store.id" :value="store.id">{{ store.name }}</option>
              </select></label>
              <label>试点场次<select v-model="sceneId" :disabled="saving || readingSelection" required>
                <option value="" disabled>请选择场次</option>
                <option v-for="scene in selection?.scenes ?? []" :key="scene.id" :value="scene.id" :disabled="scene.status === 'draft'">
                  {{ scene.title }} · {{ liveStatusLabels[scene.status] }}
                </option>
              </select></label>
              <label>验收记账日<input v-model="day" type="date" :max="selection?.latest_day" :disabled="saving || readingSelection" required /></label>
            </template>
            <label class="pilot-note">操作说明<textarea v-model="note" rows="2" maxlength="500" :disabled="saving" required /></label>
            <p v-if="action === 'open'" class="muted pilot-note">公开前复核所选记账日及四项真机与真实单据验收。</p>
            <button class="primary-button" type="submit" :disabled="saving || !data || !note.trim()
              || (action === 'open' && !canOpen) || (action === 'preview' && current?.state === 'open')
              || (action === 'pause' ? !canPause : readingSelection || !storeId || !sceneId || !day)">
              {{ saving ? '保存中…' : confirms[action].action }}
            </button>
          </form>
        </section>
      </div>

      <section v-if="watchData && current" class="panel pilot-panel pilot-monitor" aria-labelledby="pilot-watch">
        <header class="pilot-section-heading"><h2 id="pilot-watch">场次值守</h2>
          <span class="muted">{{ liveStatusLabels[watchData.status] }} · 真机与真实单据 {{ accepted }}/{{ watchData.manual.length }} · {{ liveDate(data?.as_of ?? null) }} 更新</span></header>
        <dl class="pilot-metrics">
          <div><dt>小店实付订单</dt><dd>{{ watchData.metrics.paid_orders }} 笔</dd></div>
          <div><dt>归因成交金额</dt><dd>{{ yuan(watchData.metrics.gross_cents) }}</dd></div>
          <div><dt>归因退款金额</dt><dd>{{ yuan(watchData.metrics.refund_cents) }}</dd></div>
        </dl>
        <ul class="pilot-checks">
          <li v-for="item in watchData.health" :key="item.id">
            <strong>{{ item.title }}</strong><span :class="{ 'check-blocked': item.status === 'blocked' }">{{ item.status === 'passed' ? '通过' : '有阻塞' }}</span>
            <small class="muted">{{ displayHealth(item) }}<template v-if="item.checkpoint"> · {{ liveDate(item.checkpoint) }}</template></small>
          </li>
        </ul>
        <nav class="pilot-links" aria-label="值守明细">
          <RouterLink class="text-link" :to="{ path: operations + '/readiness', query: scope }">上线检查与真机记录</RouterLink>
          <RouterLink class="text-link" :to="{ path: operations + '/alerts', query: { store: scope.store } }">异常告警</RouterLink>
          <RouterLink class="text-link" :to="{ path: '/platform-wechat-shop-orders', query: { store: scope.store, live: scope.session, shop: watchData.appid ?? undefined } }">订单与售后</RouterLink>
          <RouterLink class="text-link" :to="{ path: '/platform-wechat-shop-fund-periods', query: { store: scope.store, period: watchData.period_id ?? undefined, day: scope.day } }">资金账期</RouterLink>
          <RouterLink class="text-link" :to="{ path: '/platform-live/' + scope.session + '/shop-report' }">场次复盘</RouterLink>
        </nav>
      </section>

      <section v-if="data?.history.length" class="panel pilot-panel" aria-labelledby="pilot-history">
        <h2 id="pilot-history">最近操作</h2>
        <ul class="pilot-history">
          <li v-for="event in data.history" :key="event.revision">
            <div><strong>{{ stateLabels[event.state] }}</strong> · {{ event.store_name }} · {{ event.session_title }}</div>
            <small class="muted">{{ liveDate(event.at) }} · {{ event.actor || '平台操作' }}</small>
            <p>{{ event.note }}</p>
          </li>
        </ul>
      </section>
    </template>
    <ActionConfirmDialog ref="confirm" />
  </div>
</template>

<style scoped>
.pilot .pilot-overview { background:linear-gradient(125deg,#f8f8fa,#fcfdf9); border-color:#ececf1; }
.pilot-overview .pilot-status { display:inline-flex; min-height:35px; padding:5px 12px; border-radius:8px; background:#ececf1; color:#dc2430; }
.pilot-overview .pilot-status.accessible { background:#dc2430; color:#fff; }
.pilot-monitor .pilot-section-heading { margin:-13px -16px 14px; padding:11px 16px; border-radius:10px 10px 0 0; background:#f8f8fa; }

.pilot-grid { display:grid; grid-template-columns:1fr 1.25fr; gap:16px; align-items:start; }
.pilot-panel { padding:18px; min-width:0; }
.pilot-panel h2 { margin:0 0 12px; font-size:18px; }
.pilot-panel p { margin:8px 0; }
.pilot-status { display:inline-block; background:#f2f3ef; border-radius:7px; padding:6px 10px; }
.pilot-status.accessible { background:#f8f8fa; color:#dc2430; }
.pilot-copy, .pilot-form { display:grid; gap:10px; grid-template-columns:1fr 1fr; align-items:end; }
.pilot-copy { grid-template-columns:minmax(0,1fr) auto; margin-top:16px; }
.pilot-form label { display:grid; gap:4px; }
.pilot-copy label, .pilot-note { grid-column:1/-1; }
.pilot-copy label, .pilot-form label { font-size:13px; color:var(--muted); min-width:0; }
.pilot input, .pilot select, .pilot textarea { width:100%; min-width:0; padding:7px 9px; border:1px solid var(--border); border-radius:8px; background:white; color:var(--ink); font:inherit; }
.pilot-form button { justify-self:start; }
.pilot-section-heading, .pilot-links { display:flex; flex-wrap:wrap; align-items:baseline; justify-content:space-between; gap:10px; }
.pilot-links { justify-content:flex-start; margin-top:14px; gap:12px 20px; }
.pilot-metrics, .pilot-checks { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:8px; }
.pilot-metrics > div, .pilot-checks li { padding:10px; background:#f5f8f5; border-radius:8px; }
.pilot-metrics dt, .pilot-checks small { color:var(--muted); font-size:13px; }
.pilot-metrics dd { font-size:20px; font-weight:650; margin:5px 0 0; }
.pilot-checks, .pilot-history { list-style:none; padding:0; margin:0; }
.pilot-checks li { display:grid; grid-template-columns:1fr auto; gap:4px 8px; }
.pilot-checks small { grid-column:1/-1; }
.pilot-checks li > span { color:#dc2430; }
.pilot-checks li > .check-blocked { color:#9a3c30; }
.pilot-history li { padding:10px 0; border-bottom:1px solid var(--border); overflow-wrap:anywhere; }
.pilot-history li:last-child { border-bottom:0; }
@media(max-width:900px) { .pilot-grid { grid-template-columns:1fr; } .pilot-checks { grid-template-columns:repeat(2,minmax(0,1fr)); } }
@media(max-width:480px) { .pilot-form, .pilot-metrics, .pilot-checks { grid-template-columns:1fr; } }
</style>
