<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { ReplayMetrics, ReplayMetricsWindow } from '../api/live'
import { merchantApi } from '../api/merchant'
import { platformApi } from '../api/qualification'

const props = defineProps<{ sessionId: string; platform?: boolean }>()
const windows = [
  { id: '7d', label: '近 7 天' },
  { id: '30d', label: '近 30 天' },
  { id: 'all', label: '全部' },
] as const
const selected = ref<ReplayMetricsWindow>('7d')
const result = ref<ReplayMetrics>()
const loading = ref(false)
const error = ref('')
const number = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 })
const completion = computed(() => result.value?.completion_bps == null
  ? '—' : number.format(result.value.completion_bps / 100) + '%')

async function load(window = selected.value) {
  if (loading.value) return
  loading.value = true
  error.value = ''
  result.value = undefined
  selected.value = window
  try {
    const api = props.platform ? platformApi : merchantApi
    result.value = await api.liveReplayMetrics(props.sessionId, window)
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '回放观看统计暂不可用'
  } finally {
    loading.value = false
  }
}

onMounted(() => { void load() })
</script>

<template>
  <section class="replay-metrics" aria-label="回放观看统计">
    <header>
      <h3>回放观看统计</h3>
      <div class="metrics-controls" aria-label="统计时间">
        <button v-for="period in windows" :key="period.id" type="button" class="outline-button"
          :aria-pressed="selected === period.id" :disabled="loading" @click="load(period.id)">{{ period.label }}</button>
        <button type="button" class="outline-button" :disabled="loading" @click="load()">刷新统计</button>
      </div>
    </header>
    <p v-if="loading" class="metrics-note" role="status">正在读取观看统计…</p>
    <p v-else-if="error" class="alert-error" role="alert">{{ error }}</p>
    <template v-else-if="result">
      <p class="metrics-note">{{ result.first_day ? result.first_day + ' 至 ' : '截至 ' }}{{ result.last_day }}（北京时间）</p>
      <dl class="metric-grid">
        <div><dt>观看人数</dt><dd>{{ number.format(result.viewers) }}</dd></div>
        <div><dt>有效播放</dt><dd>{{ number.format(result.effective_plays) }}</dd></div>
        <div><dt>完播率</dt><dd>{{ completion }}</dd><small>{{ number.format(result.completed_plays) }} 次完播</small></div>
      </dl>
      <details class="metrics-note">
        <summary>统计口径</summary>
        <p>实际播放至少 0.25 秒计入观看人数。同一账号跨设备去重，游客按设备去重。实际播放累计满 10 秒或达到完播条件，计为一次有效播放。自然播到结尾且实际播放累计达到片长 90% 计为完播。完播率按完播次数除以有效播放次数计算，按播放开始日期归属。</p>
      </details>
    </template>
  </section>
</template>

<style scoped>
.replay-metrics { margin-top: 18px; padding: 14px; border: 1px solid #ececf1; border-radius: 10px; }
.replay-metrics header, .metrics-controls { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; }
.replay-metrics header { justify-content: space-between; }
.replay-metrics h3 { margin: 0; }
.metrics-controls button { padding: 5px 8px; min-height: 30px; font-size: 12px; }
.metrics-controls button[aria-pressed=true] { color: #dc2430; border-color: #f7c6ca; background: #f8f8fa; font-weight: 700; }
.metric-grid { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap: 6px; margin: 10px 0; }
.metric-grid div { min-width: 0; padding: 9px; border-radius: 8px; background: #f8f8fa; overflow-wrap: anywhere; }
.metric-grid dt, .metrics-note, .metric-grid small { font-size: 12px; color: #666666; }
.metric-grid dd { margin: 4px 0 0; color: #dc2430; font-size: clamp(16px, 3vw, 25px); font-weight: 800; font-variant-numeric: tabular-nums; }
.metrics-note { margin-block: 8px; }
.metrics-note summary { cursor: pointer; }
.metrics-note details p, .metrics-note p { margin: 5px 0 0; line-height: 1.55; }
</style>
