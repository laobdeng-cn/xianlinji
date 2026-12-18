<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { platformApi, type ConsumerFeedbackTicket, type FeedbackStatus } from '../api/qualification'

const categoryLabels: Record<string, string> = {
  order: '订单问题',
  delivery: '配送物流',
  after_sale: '售后退款',
  invoice: '发票相关',
  account: '账号安全',
  suggestion: '产品建议',
  other: '其他问题',
}

const statusLabels: Record<FeedbackStatus, string> = {
  open: '待处理',
  replied: '已回复',
  closed: '已完结',
}

const filter = ref<FeedbackStatus | ''>('open')
const items = ref<ConsumerFeedbackTicket[]>([])
const more = ref(false)
const loading = ref(false)
const busyId = ref('')
const dispatching = ref(false)
const error = ref('')
const notice = ref('')
const drafts = ref<Record<string, string>>({})
const nextStatuses = ref<Record<string, 'replied' | 'closed'>>({})

const beijing = (date: string) => new Date(date).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })

async function load(append = false) {
  loading.value = true
  error.value = ''
  try {
    const page = await platformApi.feedbackList(filter.value, append ? items.value.length : 0)
    items.value = append ? [...items.value, ...page.items] : page.items
    more.value = page.has_more
    for (const row of page.items) {
      if (drafts.value[row.id] === undefined) drafts.value[row.id] = row.platform_reply || ''
      if (nextStatuses.value[row.id] === undefined) nextStatuses.value[row.id] = 'replied'
    }
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '工单读取失败'
  } finally {
    loading.value = false
  }
}

async function submitReply(ticket: ConsumerFeedbackTicket) {
  const reply = (drafts.value[ticket.id] || '').trim()
  if (reply.length < 2) {
    error.value = '回复内容至少 2 个字。'
    return
  }
  busyId.value = ticket.id
  error.value = ''
  notice.value = ''
  try {
    const updated = await platformApi.replyFeedback(ticket.id, reply, nextStatuses.value[ticket.id] || 'replied')
    items.value = items.value.map(row => row.id === updated.id ? updated : row)
    notice.value = '已回复工单并发送站内信通知消费者。'
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '回复提交失败'
  } finally {
    busyId.value = ''
  }
}

async function dispatchSubscribeQueue() {
  if (dispatching.value) return
  dispatching.value = true
  error.value = ''
  notice.value = ''
  try {
    const res = await platformApi.dispatchSubscribe(50)
    const unconfirmed = res.unconfirmed ?? 0
    const warning = unconfirmed > 0 ? '存在待核查记录，请核查后再处理，不要重复发送。' : ''
    notice.value = `订阅消息队列派发完成：处理 ${res.processed} 条，成功 ${res.sent}，待重试 ${res.retried ?? 0}，失败 ${res.failed}，未配置跳过 ${res.skipped_unconfigured}，待核查 ${unconfirmed}。${warning}`
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '派发订阅消息失败'
  } finally {
    dispatching.value = false
  }
}

onMounted(() => { void load() })
</script>

<template>
  <main class="feedback-page">
    <section class="panel feedback-panel">
      <div class="head-bar">
        <div>
          <h1>消费者反馈工单</h1>
          <p class="hint">处理消费者在小程序帮助中心提交的问题与建议，回复后自动推送站内信。</p>
        </div>
        <button type="button" class="outline-button" :disabled="dispatching" @click="dispatchSubscribeQueue">
          {{ dispatching ? '正在派发…' : '立即派发微信订阅队列' }}
        </button>
      </div>

      <div class="filters">
        <button type="button" :class="['chip', { active: filter === 'open' }]" @click="filter = 'open'; load()">待处理</button>
        <button type="button" :class="['chip', { active: filter === 'replied' }]" @click="filter = 'replied'; load()">已回复</button>
        <button type="button" :class="['chip', { active: filter === 'closed' }]" @click="filter = 'closed'; load()">已完结</button>
        <button type="button" :class="['chip', { active: filter === '' }]" @click="filter = ''; load()">全部</button>
      </div>

      <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
      <p v-if="notice" class="success-notice" role="status">{{ notice }}</p>
      <p v-if="loading && !items.length" class="hint">正在加载反馈工单…</p>
      <p v-else-if="!items.length" class="hint">当前筛选条件下暂无工单。</p>

      <article v-for="ticket in items" :key="ticket.id" class="ticket-card">
        <div class="ticket-top">
          <span class="tag">{{ categoryLabels[ticket.category] || ticket.category }}</span>
          <span :class="['workflow-status', ticket.status]">{{ statusLabels[ticket.status] || ticket.status }}</span>
          <small class="ticket-time">提交于 {{ beijing(ticket.created_at) }}</small>
        </div>
        <p class="ticket-content">{{ ticket.content }}</p>
        <div class="ticket-meta">
          <span v-if="ticket.contact">联系方式：{{ ticket.contact }}</span>
          <span v-if="ticket.order_id">关联订单：{{ ticket.order_id }}</span>
          <span>工单号：{{ ticket.id.slice(0, 8) }}</span>
        </div>
        <div v-if="ticket.platform_reply" class="existing-reply">
          <strong>当前回复</strong>（{{ ticket.replied_at ? beijing(ticket.replied_at) : '' }}）：{{ ticket.platform_reply }}
        </div>
        <div class="reply-form">
          <textarea v-model="drafts[ticket.id]" rows="2" maxlength="1000" placeholder="填写平台回复（至少 2 字）" :disabled="busyId === ticket.id" />
          <div class="reply-actions">
            <select v-model="nextStatuses[ticket.id]" :disabled="busyId === ticket.id">
              <option value="replied">标记为已回复</option>
              <option value="closed">标记为已完结</option>
            </select>
            <button type="button" class="primary-button" :disabled="busyId === ticket.id" @click="submitReply(ticket)">
              {{ busyId === ticket.id ? '提交中…' : '保存回复并通知' }}
            </button>
          </div>
        </div>
      </article>

      <button v-if="more" class="outline-button" type="button" @click="load(true)">加载更多</button>
    </section>
  </main>
</template>

<style scoped>
.feedback-page { display:grid; gap:18px; }
.feedback-panel { padding:20px; }
.head-bar { display:flex; align-items:flex-start; justify-content:space-between; flex-wrap:wrap; gap:12px; }
.head-bar h1 { margin:0; }
.hint { margin:6px 0 12px; color:var(--muted,#666666); font-size:13px; }
.filters { display:flex; flex-wrap:wrap; gap:8px; margin-bottom:14px; }
.chip { padding:6px 12px; border:1px solid #ececf1; border-radius:999px; background:#fff; color:#4a4a55; font-size:12px; cursor:pointer; }
.chip.active { background:#dc2430; border-color:#dc2430; color:#fff; }
.ticket-card { padding:16px 0; border-top:1px solid #ececf1; display:grid; gap:10px; }
.ticket-top { display:flex; align-items:center; flex-wrap:wrap; gap:8px; }
.tag { padding:2px 8px; border-radius:999px; background:#f8f8fa; color:#dc2430; font-size:11px; font-weight:600; }
.ticket-time { margin-left:auto; color:var(--muted,#666666); font-size:12px; }
.ticket-content { margin:0; font-size:14px; line-height:1.55; white-space:pre-wrap; }
.ticket-meta { display:flex; flex-wrap:wrap; gap:14px; color:var(--muted,#666666); font-size:12px; }
.existing-reply { padding:10px 12px; border-radius:8px; background:#f4f8f4; font-size:13px; line-height:1.5; }
.reply-form { display:grid; gap:8px; max-width:720px; }
.reply-form textarea { width:100%; padding:9px 12px; border:1px solid #ececf1; border-radius:8px; background:#fff; }
.reply-actions { display:flex; align-items:center; flex-wrap:wrap; gap:10px; }
.reply-actions select { padding:8px 10px; border:1px solid #ececf1; border-radius:8px; background:#fff; }
</style>
