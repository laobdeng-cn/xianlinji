<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { request } from '../api/qualification'

type Announcement = { id: string; category: 'system' | 'offers'; title: string; body: string; created_at: string }
const path = '/inbox/announcements'
const draft = ref({ category:'system' as Announcement['category'], title:'', body:'' })
const items = ref<Announcement[]>([])
const busy = ref(false), error = ref(''), hasMore = ref(false)
let previousDraft = '', requestId = ''

async function load(append = false) {
  try {
    const page = await request<{ items: Announcement[]; has_more: boolean }>(path + '?offset=' + (append ? items.value.length : 0), 'platform')
    items.value = append ? [...items.value, ...page.items] : page.items
    hasMore.value = page.has_more
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '公告加载失败' }
}

async function publish() {
  if (busy.value) return
  const payload = { ...draft.value, title:draft.value.title.trim(), body:draft.value.body.trim() }
  if (payload.title.length < 2 || payload.body.length < 5) { error.value = '请填写标题和至少 5 个字的正文。'; return }
  const serialized = JSON.stringify(payload)
  if (serialized !== previousDraft || !requestId) { requestId = crypto.randomUUID(); previousDraft = serialized }
  busy.value = true
  error.value = ''
  try {
    await request<Announcement>(path, 'platform', { method:'POST', body:JSON.stringify({ ...payload, request_id:requestId }) })
    draft.value.title = ''
    draft.value.body = ''
    requestId = ''
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '公告发布失败' }
  finally { busy.value = false }
}

onMounted(() => { void load() })
</script>

<template>
  <main class="announcement-page">
    <section class="panel announcement-panel">
      <h1>站内公告</h1>
      <form class="announcement-form" @submit.prevent="publish">
        <label>消息分类 <select v-model="draft.category"><option value="system">系统通知</option><option value="offers">活动与优惠</option></select></label>
        <label>标题 <input v-model="draft.title" maxlength="90" required /></label>
        <label>正文 <textarea v-model="draft.body" rows="4" maxlength="800" required /></label>
        <div><button type="submit" class="primary-button" :disabled="busy">{{ busy ? '正在发布…' : '发布公告' }}</button></div>
      </form>
      <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
    </section>
    <section class="panel announcement-panel">
      <h2>已发布</h2>
      <p v-if="!items.length">暂无公告</p>
      <article v-for="notice in items" :key="notice.id">
        <h3>{{ notice.title }}</h3>
        <small>{{ notice.category === 'system' ? '系统通知' : '活动与优惠' }} · {{ new Date(notice.created_at).toLocaleString('zh-CN') }}</small>
        <p>{{ notice.body }}</p>
      </article>
      <button v-if="hasMore" type="button" class="outline-button" @click="load(true)">加载更多</button>
    </section>
  </main>
</template>

<style scoped>
.announcement-page { display:grid; gap:18px; }
.announcement-panel { padding:20px; }
.announcement-form, label { display:grid; gap:8px; }
.announcement-form { max-width:640px; gap:14px; }
input, select, textarea { width:100%; padding:9px 12px; border:1px solid #ececf1; border-radius:8px; background:#fff; }
article { padding:14px 0; border-bottom:1px solid #ececf1; }
article p { white-space:pre-wrap; overflow-wrap:anywhere; }
</style>
