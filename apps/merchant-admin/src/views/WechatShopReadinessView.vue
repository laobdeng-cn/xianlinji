<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { liveDate, liveStatusLabels, wechatConnectionLabels } from '../api/live'
import { merchantApi } from '../api/merchant'
import { platformApi, platformSession } from '../api/qualification'
import { tradeHealthLabels } from '../api/wechatShopOperations'
import type { ManualAcceptance, ReadinessCheck, ReadinessResult, ReadinessStatus, TrialStore } from '../api/wechatShopReadiness'

const props = defineProps<{ platform?: boolean }>()
const api = computed(() => props.platform ? platformApi : merchantApi)
const signedIn = computed(() => !props.platform || !!platformSession.token)
const root = computed(() => props.platform ? '/platform-wechat-shop' : '/wechat-shop')
const operations = computed(() => root.value + '-operations')
const route = useRoute()
const scopeStore = computed(() => typeof route.query.store === 'string' ? route.query.store : '')
const scopeScene = computed(() => typeof route.query.session === 'string' ? route.query.session : '')
const scopeDay = computed(() => typeof route.query.day === 'string' ? route.query.day : '')
const stores = ref<TrialStore[]>([])
const storeId = ref('')
const sceneId = ref('')
const day = ref('')
const report = ref<ReadinessResult | null>(null)
const busy = ref(false)
const saving = ref(false)
const error = ref('')
const saved = ref('')
const dialog = ref<HTMLDialogElement | null>(null)
const editing = ref<ManualAcceptance | null>(null)
const outcome = ref<ReadinessStatus | ''>('')
const evidence = ref('')
const editError = ref('')
const labels: Record<ReadinessStatus, string> = { passed: '通过', blocked: '有阻塞', manual: '待人工验收' }
const dirty = computed(() => !!report.value && (sceneId.value !== (report.value.session_id ?? '') || day.value !== report.value.day))
let generation = 0

function filters(scene: string | null = sceneId.value, selectedDay = day.value) {
  const params = new URLSearchParams()
  if (scene) params.set('session_id', scene)
  if (selectedDay) params.set('day', selectedDay)
  return params
}

async function check() {
  if (!storeId.value) return
  const turn = ++generation
  busy.value = true
  error.value = ''
  try {
    const result = await api.value.shopReadiness(storeId.value, filters())
    if (turn !== generation) return
    report.value = result
    sceneId.value = result.session_id ?? ''
    day.value = result.day
  } catch (problem) {
    if (turn === generation) error.value = problem instanceof Error ? problem.message : '无法读取上线检查'
  } finally {
    if (turn === generation) busy.value = false
  }
}

function changeStore() {
  sceneId.value = day.value = saved.value = ''
  report.value = null
  void check()
}

async function initialize() {
  if (!signedIn.value) return
  const turn = ++generation
  busy.value = true
  report.value = null
  stores.value = []
  error.value = ''
  try {
    const available = await api.value.shopReadinessStores()
    if (turn !== generation) return
    stores.value = available
    storeId.value = available.some(store => store.id === scopeStore.value) ? scopeStore.value : available[0]?.id ?? ''
    sceneId.value = storeId.value === scopeStore.value ? scopeScene.value : ''
    day.value = storeId.value === scopeStore.value ? scopeDay.value : ''
    saved.value = ''
    await check()
  } catch (problem) {
    if (turn === generation) error.value = problem instanceof Error ? problem.message : '无法读取试点店铺'
  } finally {
    if (turn === generation) busy.value = false
  }
}

function description(row: ReadinessCheck) {
  if (row.id === 'connection') return wechatConnectionLabels[row.detail as keyof typeof wechatConnectionLabels] ?? row.detail
  if (row.id === 'orders' || row.id === 'refunds') return tradeHealthLabels[row.detail as keyof typeof tradeHealthLabels] ?? row.detail
  return row.detail
}

function destination(row: ReadinessCheck, result: ReadinessResult) {
  const store = result.store.id
  if (row.action === 'store') return { path: props.platform ? '/platform-review' : '/store', query: { store } }
  if (row.action === 'live') return { path: props.platform ? '/platform-live' : '/live',
    query: { session: result.session_id ?? undefined } }
  if (row.action === 'orders' || row.action === 'refunds') return { path: root.value + '-orders',
    query: { store, shop: result.store.appid ?? undefined, kind: row.action } }
  if (row.action === 'period') return { path: root.value + '-fund-periods',
    query: { store, period: result.period_id ?? undefined, day: result.day } }
  return { path: operations.value + (row.action === 'alerts' ? '/alerts' : ''), query: { store } }
}

async function edit(item: ManualAcceptance) {
  editing.value = item
  outcome.value = evidence.value = editError.value = ''
  await nextTick()
  dialog.value?.showModal()
}

async function save() {
  const item = editing.value
  const checked = report.value
  if (!item?.scope || !checked || !outcome.value || !evidence.value.trim() || saving.value) return
  saving.value = true
  editError.value = ''
  try {
    await api.value.recordShopAcceptance(checked.store.id, filters(checked.session_id, checked.day), {
      kind: item.id, status: outcome.value, scope: item.scope, expected_id: item.result?.id ?? null, note: evidence.value.trim(),
    })
    dialog.value?.close()
    await check()
    saved.value = item.title + '已记录。'
  } catch (problem) {
    editError.value = problem instanceof Error ? problem.message : '无法记录人工验收结果'
  } finally {
    saving.value = false
  }
}

onMounted(() => { void initialize() })
watch([scopeStore, scopeScene, scopeDay, () => props.platform], () => { void initialize() })
</script>

<template>
  <div class="page-flow readiness">
    <header class="page-heading">
      <div>
        <RouterLink class="text-link" :to="{ path: operations, query: { store: storeId || undefined } }">‹ 返回试运营工作台</RouterLink>
        <h1>微信小店试运营上线检查</h1>
        <p>选择试点店、验收场次和记账日，核对开播前的准备情况与真机验收结果。</p>
      </div>
    </header>
    <section v-if="!signedIn" class="panel empty">
      请先到 <RouterLink class="text-link" to="/platform-review">平台审核中心登录</RouterLink>
    </section>
    <template v-else>
      <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
      <p v-if="saved" class="saved" role="status">{{ saved }}</p>
      <form class="panel readiness-filters" @submit.prevent="check">
        <label>试点店铺<select v-model="storeId" :disabled="busy" @change="changeStore">
          <option v-if="!stores.length" value="">暂无可选店铺</option>
          <option v-for="store in stores" :key="store.id" :value="store.id">{{ store.name }}</option>
        </select></label>
        <label>验收场次<select v-model="sceneId" :disabled="busy || !report?.scenes.length">
          <option v-if="!report?.scenes.length" value="">暂无场次</option>
          <option v-for="scene in report?.scenes ?? []" :key="scene.id" :value="scene.id">{{ scene.title }} · {{ liveStatusLabels[scene.status] }}</option>
        </select></label>
        <label>记账日<input v-model="day" type="date" :max="report?.latest_day" :disabled="busy || !report" required /></label>
        <button type="submit" class="primary-button" :disabled="busy || !storeId">{{ busy ? '检查中…' : '运行检查' }}</button>
      </form>

      <template v-if="report">
        <section class="panel readiness-summary" aria-label="上线准备情况" :aria-busy="busy">
          <div><span class="muted">本次检查结论</span><h2><span class="status-chip" :class="report.status">{{ labels[report.status] }}</span></h2></div>
          <div v-for="(label, key) in labels" :key="key" class="readiness-count" :class="key"><span class="muted">{{ label }}</span><strong>{{ report.summary[key] }} 项</strong></div>
          <small class="muted">{{ dirty ? '筛选已修改，运行检查后更新结果。' : '检查于 ' + liveDate(report.as_of) }}</small>
        </section>

        <div class="readiness-columns" :aria-busy="busy">
          <section class="panel check-panel" aria-labelledby="automatic-title">
            <header><h2 id="automatic-title">系统自动检查</h2></header>
            <ul class="check-list">
              <li v-for="row in report.automatic" :key="row.id">
                <div class="check-title"><strong>{{ row.title }}</strong><span class="status-chip" :class="row.status">{{ labels[row.status] }}</span></div>
                <p>{{ description(row) }}<template v-if="row.checkpoint"> · 增量截至 {{ liveDate(row.checkpoint) }}</template></p>
                <RouterLink v-if="row.status === 'blocked'" class="text-link" :to="destination(row, report)">前往核对</RouterLink>
              </li>
            </ul>
          </section>

          <section class="panel check-panel" aria-labelledby="manual-title">
            <header><h2 id="manual-title">微信真机与真实单据</h2></header>
            <ul class="check-list">
              <li v-for="item in report.manual" :key="item.id">
                <div class="check-title"><strong>{{ item.title }}</strong><span class="status-chip" :class="item.status">{{ labels[item.status] }}</span></div>
                <p>{{ item.instructions }}</p>
                <div v-if="item.result" class="recorded">
                  <p>{{ item.result.note }}</p><small>{{ item.result.actor || '已记录' }} · {{ liveDate(item.result.at) }}</small>
                </div>
                <button v-if="item.scope" type="button" class="outline-button" :disabled="busy || dirty" @click="edit(item)">
                  {{ item.result ? '更新结果' : '记录结果' }}
                </button>
                <small v-else class="muted">请选择已配置微信小店的验收场次。</small>
              </li>
            </ul>
          </section>
        </div>
      </template>
      <p v-else class="panel empty muted" role="status">
        {{ busy ? '正在读取上线检查…' : error ? '当前无法读取检查结果。' : '暂无可检查的店铺。' }}
      </p>
    </template>

    <dialog ref="dialog" class="manual-dialog" aria-labelledby="manual-dialog-title" @cancel="saving && $event.preventDefault()">
      <div v-if="editing" class="dialog-body">
        <header><h2 id="manual-dialog-title">{{ editing.title }}</h2>
          <button class="outline-button" type="button" :disabled="saving" @click="dialog?.close()">关闭</button>
        </header>
        <p class="muted">{{ editing.instructions }}</p>
        <p v-if="editError" class="alert-error" role="alert">{{ editError }}</p>
        <form class="manual-form" @submit.prevent="save">
          <label>实测结果<select v-model="outcome" required :disabled="saving">
            <option value="" disabled>请选择实测结果</option>
            <option value="passed">通过</option><option value="blocked">有阻塞</option>
            <option v-if="editing.result" value="manual">重新验收</option>
          </select></label>
          <label>验收依据<textarea v-model="evidence" required maxlength="500" rows="3" :disabled="saving"
            placeholder="记录体验版版本、样例单号或发现的问题" /></label>
          <button class="primary-button" type="submit" :disabled="saving || !outcome || !evidence.trim()">保存结果</button>
        </form>
      </div>
    </dialog>
  </div>
</template>

<style scoped>
.readiness .readiness-summary { background:linear-gradient(107deg,#fafafa,#fff); }
.readiness-count { display:grid; gap:5px; padding:9px 11px; border:1px solid #ececf1; border-radius:8px; background:#fafafa; }
.readiness-count.blocked { background:#fff5e7; border-color:#f0e4ce; }
.readiness-count.manual { background:#f8f8fa; }
.check-panel > header { background:#f8f8fa; }
.readiness .check-list li { padding-inline:11px; border-radius:7px; }
.readiness .check-list li:nth-child(odd) { background:#f9fbf7; }

.readiness-filters, .readiness-summary, .check-title, .dialog-body header {
  display: flex; flex-wrap: wrap; align-items: center; gap: 10px 18px;
}
.readiness-filters, .readiness-summary { padding: 14px 17px; }
.readiness-filters { align-items: end; }
.readiness-filters label, .manual-form label { display: grid; gap: 4px; font-size: 13px; color: var(--muted); }
.readiness-filters select, .readiness-filters input, .manual-form select, .manual-form textarea {
  padding: 7px 9px; min-height: 35px; max-width: 100%; color: var(--ink); border: 1px solid var(--border);
  background: #fff; border-radius: 8px; font: inherit;
}
.readiness-summary > div { display: grid; gap: 4px; }
.readiness-summary span, .readiness-summary small { font-size: 12px; }
.readiness-summary strong { font-size: 17px; }
.readiness-summary small { margin-left: auto; }
.readiness-summary h2, .check-panel h2, .dialog-body h2 { margin: 0; font-size: 16px; }
.readiness-columns { display: grid; grid-template-columns: 1fr 1fr; gap: 13px; align-items: start; }
.check-panel header { padding: 14px 16px; }
.check-list { list-style: none; padding: 0; margin: 0; }
.check-list li { padding: 10px 16px; border-top: 1px solid var(--border); }
.check-title, .dialog-body header { justify-content: space-between; }
.check-title strong { font-size: 14px; }
.check-list p, .check-list small { color: var(--muted); font-size: 12px; margin: 4px 0; }
.check-list .outline-button { margin-top: 5px; }
.status-chip { display: inline-block; width: fit-content; padding: 2px 6px; border-radius: 5px; font-size: 11px; white-space: nowrap; }
.status-chip.passed { background: var(--green-soft); color: var(--green); }
.status-chip.manual { background: #ebf1f6; color: #305876; }
.status-chip.blocked { background: #fbedd6; color: #805616; }
.recorded { padding: 4px 8px; background: var(--background); border-radius: 6px; overflow-wrap: anywhere; }
.recorded p { white-space: pre-wrap; }
.empty { margin: 0; padding: 16px; }
.saved { margin: 0; color: var(--green); }
.manual-dialog { width: min(525px, calc(100% - 24px)); border: 1px solid var(--border); border-radius: 14px; padding: 17px; color: var(--ink); }
.manual-dialog::backdrop { background: #1415198c; }
.manual-form { display: grid; gap: 10px; }
.manual-form button { justify-self: start; }
@media(max-width: 750px) { .readiness-columns { grid-template-columns: 1fr; } }
</style>
