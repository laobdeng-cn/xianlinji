<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { platformSession } from '../api/qualification'
import { productTraceApi, type BatchContent, type BatchRecord, type BatchStatus } from '../api/productTrace'

const props = defineProps<{ platform?: boolean }>()
const route = useRoute()
const productId = computed(() => String(route.params.id || ''))
const productName = ref('')
const rows = ref<BatchRecord[]>([])
const status = ref<Exclude<BatchStatus, 'draft'>>('pending')
const offset = ref(0)
const total = ref(0)
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const notice = ref('')
const editingId = ref<string>()
const form = ref<BatchContent>({ code:'', origin:'', growing:'', harvested_on:null })
const reviewing = ref<BatchRecord>()
const note = ref('')
const labels: Record<BatchStatus,string> = { draft:'草稿', pending:'待审核', published:'已发布', rejected:'已驳回', withdrawn:'已撤回' }
const filterStates = ['pending','published','rejected','withdrawn'] as const
let generation = 0

function failure(reason: unknown) { return reason instanceof Error ? reason.message : '操作失败，请重试。' }
async function load() {
  const request = ++generation
  if (props.platform && !platformSession.token) return
  loading.value = true
  error.value = ''
  try {
    if (props.platform) {
      const result = await productTraceApi.queue(status.value, offset.value)
      if (generation === request) { rows.value = result.items; total.value = result.total }
    } else {
      const result = await productTraceApi.mine(productId.value)
      if (generation === request) { productName.value = result.product_name; rows.value = result.items }
    }
  } catch (reason) { if (generation === request) error.value = failure(reason) }
  finally { if (generation === request) loading.value = false }
}

function openEdit(row?: BatchRecord) {
  editingId.value = row?.id || ''
  form.value = { code:row?.code || '', origin:row?.origin || '', growing:row?.growing || '', harvested_on:row?.harvested_on || null }
  error.value = ''
}
async function save() {
  if (busy.value || editingId.value === undefined) return
  busy.value = true
  error.value = ''
  try {
    const data = { ...form.value, harvested_on:form.value.harvested_on || null }
    await productTraceApi.save(productId.value, data, editingId.value)
    editingId.value = undefined
    await load()
    notice.value = '批次资料已保存'
  } catch (reason) { error.value = failure(reason) }
  finally { busy.value = false }
}
async function change(row: BatchRecord, action: 'submit' | 'withdraw') {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await productTraceApi.transition(productId.value, row.id, action)
    await load()
    notice.value = action === 'submit' ? '已提交审核' : '批次已撤回'
  } catch (reason) { error.value = failure(reason) }
  finally { busy.value = false }
}
async function review(decision: 'published' | 'rejected' | 'withdrawn') {
  if (busy.value || !reviewing.value || note.value.trim().length < 3) return
  busy.value = true
  error.value = ''
  try {
    await productTraceApi.review(reviewing.value.id, decision, note.value.trim())
    reviewing.value = undefined
    await load()
    notice.value = '审核结果已保存'
  } catch (reason) { error.value = failure(reason) }
  finally { busy.value = false }
}
watch(status, () => { offset.value = 0; reviewing.value = undefined; void load() })
watch(productId, () => { rows.value = []; editingId.value = undefined; void load() })
onMounted(load)
</script>

<template>
  <main class="batch-page">
    <section v-if="platform && !platformSession.token" class="panel batch-panel">
      <h1>产地批次审核</h1><p>请先使用平台审核账号登录。</p><RouterLink to="/platform-review">前往平台登录</RouterLink>
    </section>
    <template v-else>
      <header class="batch-head">
        <div><RouterLink v-if="!platform" to="/products">返回商品管理</RouterLink><h1>{{ platform ? '产地批次审核' : productName || '商品产地与批次' }}</h1></div>
        <button v-if="!platform" type="button" class="primary-button" :disabled="busy" @click="openEdit()">新增批次</button>
        <label v-else>审核状态 <select v-model="status"><option v-for="key in filterStates" :key="key" :value="key">{{ labels[key] }}</option></select></label>
      </header>
      <p v-if="error" class="alert-error" role="alert">{{ error }} <button v-if="editingId === undefined && !reviewing" type="button" @click="load">重试</button></p>
      <p v-if="notice" role="status">{{ notice }}</p>
      <form v-if="editingId !== undefined" class="panel batch-panel fields" @submit.prevent="save">
        <h2>{{ editingId ? '编辑批次' : '新增批次' }}</h2>
        <label>批次编号 <input v-model.trim="form.code" required maxlength="48" /></label>
        <label>产地 <input v-model.trim="form.origin" required minlength="2" maxlength="160" /></label>
        <label>采摘日期 <input v-model="form.harvested_on" type="date" /></label>
        <label>种植与采摘资料 <textarea v-model.trim="form.growing" required maxlength="1800" rows="4" /></label>
        <div class="actions"><button type="button" :disabled="busy" @click="editingId = undefined">取消</button><button class="primary-button" :disabled="busy">保存批次</button></div>
      </form>
      <section v-if="reviewing" class="panel batch-panel fields">
        <h2>审核批次 {{ reviewing.code }}</h2>
        <label>审核意见 <textarea v-model.trim="note" maxlength="300" rows="3" /></label>
        <div class="actions">
          <button :disabled="busy" @click="reviewing = undefined">取消</button>
          <template v-if="reviewing.status === 'pending'"><button :disabled="busy || note.length < 3" @click="review('rejected')">驳回</button><button class="primary-button" :disabled="busy || note.length < 3" @click="review('published')">批准发布</button></template>
          <button v-else :disabled="busy || note.length < 3" @click="review('withdrawn')">撤回发布</button>
        </div>
      </section>
      <p v-if="loading" role="status">正在加载批次…</p>
      <p v-else-if="!rows.length" class="panel batch-panel">当前没有批次。</p>
      <article v-for="row in rows" :key="row.id" class="panel batch-panel">
        <div class="batch-head"><div><h2>{{ row.code }}</h2><span>{{ row.product_name }} · {{ labels[row.status] }}</span></div>
          <div class="actions" v-if="!platform">
            <button v-if="row.status === 'pending' || row.status === 'published'" type="button" :disabled="busy" @click="change(row, 'withdraw')">撤回</button>
            <template v-else><button type="button" :disabled="busy" @click="openEdit(row)">编辑</button><button type="button" class="primary-button" :disabled="busy" @click="change(row, 'submit')">提交审核</button></template>
          </div>
          <button v-else-if="row.status === 'pending' || row.status === 'published'" type="button" :disabled="busy" @click="reviewing = row; note = ''">{{ row.status === 'pending' ? '审核' : '撤回' }}</button>
        </div>
        <dl><dt>产地</dt><dd>{{ row.origin }}</dd><dt>种植与采摘</dt><dd>{{ row.growing }}</dd><template v-if="row.harvested_on"><dt>采摘日期</dt><dd>{{ row.harvested_on }}</dd></template><template v-if="row.review_note"><dt>审核意见</dt><dd>{{ row.review_note }}</dd></template></dl>
      </article>
      <div v-if="platform && total > 30" class="actions" aria-label="批次翻页">
        <button :disabled="loading || offset === 0" @click="offset -= 30; load()">上一页</button><button :disabled="loading || offset + 30 >= total" @click="offset += 30; load()">下一页</button>
      </div>
    </template>
  </main>
</template>

<style scoped>
.batch-page { max-width:930px; margin:auto; display:grid; gap:14px; }
.batch-head,.actions { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:8px; }
.batch-panel { padding:18px; }
.batch-panel h2,.batch-head h1 { margin:0 0 6px; }
.fields { display:grid; gap:12px; }
.fields label { display:grid; gap:4px; }
.fields input,.fields textarea,select { min-height:36px; border:1px solid #ececf1; border-radius:8px; padding:6px 9px; }
button:not(.primary-button) { min-height:36px; border:1px solid #ececf1; padding:6px 10px; border-radius:8px; background:white; cursor:pointer; }
button:disabled { opacity:.6; }
dl { display:grid; grid-template-columns:auto 1fr; gap:6px 14px; margin:14px 0 0; }
dd { margin:0; white-space:pre-wrap; overflow-wrap:anywhere; }
</style>
