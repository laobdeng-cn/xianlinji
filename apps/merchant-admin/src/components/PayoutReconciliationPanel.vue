<script setup lang="ts">
import { ref } from 'vue'
import { platformApi } from '../api/qualification'
import { evidenceOutcomeLabels, type PayoutReconciliation, type PayoutStatementRow } from '../api/withdrawal'

const props = defineProps<{ wechat?: boolean }>()
const title = props.wechat ? '微信商家转账对账' : '模拟出款对账'
const day = ref(new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date()))
const file = ref<File | null>(null)
const result = ref<PayoutReconciliation>()
const error = ref('')
const busy = ref(false)

function selectFile(event: Event) {
  file.value = (event.target as HTMLInputElement).files?.[0] ?? null
  result.value = undefined
  error.value = ''
}

async function check() {
  if (!file.value || !day.value || busy.value) return
  busy.value = true
  error.value = ''
  result.value = undefined
  try {
    if (file.value.size > 512 * 1024) throw new Error('账单文件不能超过 512 KB')
    const rows: unknown = JSON.parse(await file.value.text())
    if (!Array.isArray(rows)) throw new Error('请选择包含账单明细数组的 JSON 文件')
    result.value = await platformApi.reconcilePayout(day.value, rows as PayoutStatementRow[], !!props.wechat)
  } catch (reason) {
    error.value = reason instanceof SyntaxError ? '账单 JSON 格式无效'
      : reason instanceof Error ? reason.message : '账单暂时无法核对'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="panel statement-panel" :aria-label="title">
    <h2>{{ title }}</h2>
    <form class="statement-controls" @submit.prevent="check">
      <label>账单日期（北京时间）<input v-model="day" type="date" required :disabled="busy" @change="result = undefined" /></label>
      <label>渠道账单 JSON<input type="file" accept=".json,application/json" required :disabled="busy" @change="selectFile" /></label>
      <button class="primary-button" type="submit" :disabled="busy || !file || !day">{{ busy ? '核对中…' : '核对账单' }}</button>
    </form>
    <p class="statement-hint">上传规范化的渠道明细，核对出款单、渠道凭证、金额和收款人。核对结果供查看。</p>
    <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
    <template v-if="result">
      <p role="status">{{ result.day }} · 一致 {{ result.matched }} 笔 · 待核查 {{ result.attention }} 笔</p>
      <div v-if="result.items.length" class="table-scroller">
        <table class="data-table">
          <thead><tr><th>出款单</th><th>渠道凭证</th><th>平台金额</th><th>渠道金额</th><th>核对结果</th></tr></thead>
          <tbody>
            <tr v-for="(item, index) in result.items" :key="item.attempt_id + ':' + index">
              <td>{{ item.attempt_id }}</td><td>{{ item.channel_reference ?? '—' }}</td>
              <td>{{ item.platform_amount ?? '—' }}</td><td>{{ item.channel_amount ?? '—' }}</td>
              <td>{{ evidenceOutcomeLabels[item.outcome] || item.outcome }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </section>
</template>

<style scoped>
.statement-panel { padding: 16px 18px; }
.statement-panel h2 { margin: 0 0 12px; font-size: 18px; }
.statement-controls { display: flex; flex-wrap: wrap; align-items: end; gap: 12px; }
.statement-controls label { display: grid; gap: 6px; min-width: 0; }
.statement-controls input { max-width: 100%; min-width: 0; padding: 7px; border: 1px solid var(--border); border-radius: 8px; }
.statement-hint { color: var(--muted); font-size: 13px; }
</style>
