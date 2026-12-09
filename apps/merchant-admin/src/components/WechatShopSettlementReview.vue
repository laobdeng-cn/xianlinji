<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { liveDate } from '../api/live'
import { platformApi } from '../api/qualification'
import {
  settlementLabels, settlementReviewLabels, type SettlementDetail, type SettlementReviewAction, type SettlementReviewEvent,
} from '../api/wechatShopSettlement'

const props = defineProps<{ detail: SettlementDetail; busy: boolean }>()
const emit = defineEmits<{ updated: [detail: SettlementDetail]; submitting: [active: boolean] }>()
const note = ref('')
const error = ref('')
const saving = ref(false)
const older = ref<SettlementReviewEvent[]>([])
const loadingHistory = ref(false)
const exhausted = ref(false)
const review = computed(() => props.detail.review)
const events = computed(() => [...(review.value?.history ?? []), ...older.value])
const actions = computed(() => review.value?.actions ?? [])
const labels = { claim: '领取复核', note: '记录核查', close: '关闭差异', reopen: '重新待核' }

watch(() => review.value?.revision, () => { older.value = []; exhausted.value = false })

async function submit(action: SettlementReviewAction) {
  const data = review.value
  if (!data || saving.value) return
  saving.value = true
  emit('submitting', true)
  error.value = ''
  try {
    emit('updated', await platformApi.reviewShopSettlement(props.detail.id, {
      action, note: note.value.trim(), revision: data.revision, evidence_hash: data.evidence_hash,
    }))
    note.value = ''
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '暂时无法保存复核结果'
  } finally {
    saving.value = false
    emit('submitting', false)
  }
}

async function more() {
  if (loadingHistory.value) return
  loadingHistory.value = true
  error.value = ''
  const revision = review.value?.revision
  try {
    const { items } = await platformApi.shopSettlementReviewHistory(props.detail.id, events.value.length)
    if (revision === review.value?.revision) {
      older.value = [...older.value, ...items]
      exhausted.value = items.length < 10
    }
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '暂时无法读取复核记录'
  } finally {
    loadingHistory.value = false
  }
}
</script>

<template>
  <section v-if="review && detail.review_status !== 'none'" class="review-panel" aria-labelledby="shop-review-title">
    <header>
      <h3 id="shop-review-title">平台差异复核</h3>
      <span>{{ settlementReviewLabels[detail.review_status] }}<template v-if="review.owner"> · {{ review.owner }}</template></span>
    </header>
    <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
    <p v-if="detail.stale" class="muted">订单或售后已有更新，重新对账后可继续复核。</p>
    <button v-if="actions.includes('claim')" type="button" class="outline-button" :disabled="busy || saving" @click="submit('claim')">领取复核</button>
    <div v-if="actions.includes('note')" class="review-entry">
      <label for="shop-review-note">核查记录或关闭原因</label>
      <textarea id="shop-review-note" v-model="note" rows="2" maxlength="500" :disabled="busy || saving"></textarea>
      <div class="review-buttons">
        <button class="outline-button" type="button" :disabled="busy || saving || !note.trim()" @click="submit('note')">保存记录</button>
        <button v-if="actions.includes('close')" class="primary-button" type="button" :disabled="busy || saving || !note.trim()" @click="submit('close')">关闭差异</button>
      </div>
    </div>
    <details v-if="events.length">
      <summary>查看复核记录（{{ review.revision }} 条）</summary>
      <ol class="review-events">
        <li v-for="event in events" :key="event.revision">
          <strong>{{ labels[event.action] }}</strong>
          <span>{{ liveDate(event.created_at) }} · {{ event.actor_name || '系统' }} · {{ settlementLabels[event.outcome] }}</span>
          <p v-if="event.note">{{ event.note }}</p>
        </li>
      </ol>
      <button v-if="!exhausted && events.length < review.revision" type="button" class="outline-button"
        :disabled="loadingHistory" @click="more">更早记录</button>
    </details>
  </section>
</template>

<style scoped>
.review-panel { margin: 12px 0; padding: 12px; border: 1px solid var(--border); border-radius: 9px; background: #f6f9f5; }
.review-panel header { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; flex-wrap: wrap; margin-bottom: 8px; }
.review-panel h3 { font-size: 15px; margin: 0; }
.review-panel header span, .review-events span { color: var(--muted); font-size: 13px; }
.review-entry { display: grid; gap: 6px; font-size: 13px; }
.review-entry textarea { width: 100%; padding: 7px; border-radius: 6px; border: 1px solid var(--border); background: #fff; color: var(--ink); font: inherit; resize: vertical; }
.review-buttons { display: flex; flex-wrap: wrap; gap: 8px; }
.review-panel details { margin-top: 9px; }
.review-panel summary { cursor: pointer; font-size: 13px; }
.review-events { margin: 8px 0; padding: 0; list-style: none; }
.review-events li { display: grid; gap: 3px; border-top: 1px solid var(--border); padding: 7px 0; font-size: 13px; }
.review-events p { margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
