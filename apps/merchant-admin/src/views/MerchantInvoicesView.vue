<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { request } from '../api/qualification'

interface Invoice {
  id: string; order: { number: string; name: string; amount: string }; type: 'ordinary'|'special'
  title: { kind: 'person'|'company'; name: string; taxId: string }; content: 'items'|'category'
  status: 'pending'|'issued'|'failed'; submittedAt: string; invoiceNumber?: string; failure?: string
}
const path = '/invoices'
const rows = ref<Invoice[]>([]), hasMore = ref(false), busy = ref(false), error = ref('')
const active = ref(''), number = ref(''), reason = ref(''), pdf = ref<File>()
const states = { pending:'待处理', issued:'已交付', failed:'已退回' }
async function load(append = false) {
  try {
    const page = await request<{ items: Invoice[]; has_more: boolean }>(path + '?offset=' + (append ? rows.value.length : 0),'merchant')
    rows.value = append ? [...rows.value,...page.items] : page.items
    hasMore.value = page.has_more
  } catch (e) { error.value = e instanceof Error ? e.message : '无法读取开票申请' }
}
function choose(row: Invoice) { active.value = row.id; number.value = ''; reason.value = ''; pdf.value = undefined; error.value = '' }
function fileInput(event: Event) { pdf.value = (event.target as HTMLInputElement).files?.[0] }
async function settle(row: Invoice, decision: 'issue'|'fail') {
  if (busy.value) return
  let options: RequestInit
  if (decision === 'issue') {
    if (!pdf.value || !number.value.trim()) { error.value = '请输入正式发票号码并上传开票系统提供的 PDF。'; return }
    const form = new FormData()
    form.set('invoice_number',number.value.trim())
    form.set('amount_cents',String(Math.round(Number(row.order.amount) * 100)))
    form.set('file',pdf.value)
    options = { method:'POST',body:form }
  } else {
    if (reason.value.trim().length < 5) { error.value = '请填写至少 5 个字的退回原因。'; return }
    options = { method:'PUT',body:JSON.stringify({ reason:reason.value.trim() }) }
  }
  busy.value = true
  error.value = ''
  try {
    await request(path + '/' + row.id + '/' + decision, 'merchant', options)
    active.value = ''
    await load()
  } catch (e) { error.value = e instanceof Error ? e.message : '开票处理失败' }
  finally { busy.value = false }
}
onMounted(() => { void load() })
</script>

<template>
  <main class="panel invoice-workbench">
    <h1>订单开票</h1>
    <p>请用本店授权开票系统处理申请。核对发票号码与金额后上传正式 PDF，消费者可在小程序下载。</p>
    <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
    <p v-if="!rows.length">暂无开票申请</p>
    <article v-for="row in rows" :key="row.id">
      <h2>{{ row.title.name }} · ¥{{ row.order.amount }} <small>{{ states[row.status] }}</small></h2>
      <p>订单 {{ row.order.number }}</p>
      <p>{{ row.type === 'ordinary' ? '电子普通发票' : '电子专用发票' }} · {{ row.content === 'items' ? '商品明细' : '商品类别' }}<template v-if="row.title.taxId"> · 税号 {{ row.title.taxId }}</template></p>
      <p v-if="row.invoiceNumber">发票号码 {{ row.invoiceNumber }}</p>
      <p v-if="row.failure">退回原因 {{ row.failure }}</p>
      <button v-if="row.status === 'pending' && row.id !== active" class="outline-button" @click="choose(row)">处理申请</button>
      <div v-if="row.status === 'pending' && row.id === active" class="invoice-processing">
        <label>正式发票号码 <input v-model="number" maxlength="60" :disabled="busy" /></label>
        <label>电子发票文件 <input type="file" accept="application/pdf" :disabled="busy" @change="fileInput" /></label>
        <button type="button" class="primary-button" :disabled="busy" @click="settle(row,'issue')">交付发票</button>
        <label>退回原因 <textarea v-model="reason" maxlength="300" rows="2" :disabled="busy" /></label>
        <button type="button" class="outline-button" :disabled="busy" @click="settle(row,'fail')">退回申请</button>
      </div>
    </article>
    <button v-if="hasMore" class="outline-button" @click="load(true)">加载更多</button>
  </main>
</template>

<style scoped>
.invoice-workbench { padding:20px; }
article { padding:16px 0; border-bottom:1px solid #ececf1; }
article h2 { font-size:17px; }
article p { margin:5px 0; overflow-wrap:anywhere; }
.invoice-processing { display:grid; justify-items:start; gap:9px; margin-top:12px; }
.invoice-processing label { display:grid; gap:4px; }
input, textarea { padding:7px 9px; border:1px solid #ececf1; border-radius:6px; }
</style>
