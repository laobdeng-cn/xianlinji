<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { platformSession, request } from '../api/qualification'

type Status = 'pending' | 'published' | 'hidden'
type Entry = {
  target: { id: string; name: string; storeName: string }; status: Status; author: string; score: number
  comment: string; images: string[]; reply: string | null; version: number; moderation_note: string | null
}
const props = defineProps<{ platform?: boolean }>()
const root = '/consumer-reviews'
const role = props.platform ? 'platform' : 'merchant'
const status = ref<Status>('pending')
const records = ref<Entry[]>([]), more = ref(false), busy = ref(false), error = ref('')
const selected = ref(''), note = ref(''), photos = ref<string[]>([])
let photoRevision = 0

function clearPhotos() {
  photoRevision++
  photos.value.forEach(url => URL.revokeObjectURL(url))
  photos.value = []
}
async function open(entry: Entry) {
  clearPhotos()
  selected.value = entry.target.id
  note.value = props.platform ? entry.moderation_note || '' : entry.reply || ''
  if (!props.platform) return
  const revision = photoRevision
  const loaded = await Promise.allSettled(entry.images.map(async (photo) => {
    const path = photo.replace(/^\/api\/v1\/consumer\/reviews\//, '/api/v1/platform/consumer-reviews/')
    const result = await fetch(path, { headers:{ Authorization:`Bearer ${platformSession.token}` } })
    if (!result.ok) throw new Error('图片不可查看')
    return result.blob()
  }))
  if (revision === photoRevision) photos.value = loaded.flatMap(result => result.status === 'fulfilled' ? [URL.createObjectURL(result.value)] : [])
}

async function load(append = false) {
  if (!append) { selected.value = ''; clearPhotos() }
  try {
    const path = root + '?offset=' + (append ? records.value.length : 0) + (props.platform ? '&status=' + status.value : '')
    const page = await request<{ items: Entry[]; has_more: boolean }>(path,role)
    records.value = append ? [...records.value, ...page.items] : page.items
    more.value = page.has_more
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '评价读取失败' }
}

async function submit(entry: Entry, decision?: 'published'|'hidden') {
  if (busy.value) return
  const text = note.value.trim()
  if (text.length < (props.platform ? 3 : 2)) { error.value = '请填写处理说明。'; return }
  busy.value = true
  error.value = ''
  try {
    const path = root + '/' + entry.target.id + (props.platform ? '' : '/reply')
    const body = props.platform ? { decision, version:entry.version, note:text } : { text }
    await request(path, role, { method:'PUT', body:JSON.stringify(body) })
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '保存失败' }
  finally { busy.value = false }
}
onMounted(() => { void load() })
onUnmounted(clearPhotos)
</script>

<template>
  <main class="panel consumer-reviews">
    <h1>{{ platform ? '消费者评价审核' : '消费者评价' }}</h1>
    <label v-if="platform">审核状态 <select v-model="status" @change="load()">
      <option value="pending">待审核</option><option value="published">已发布</option><option value="hidden">已隐藏</option>
    </select></label>
    <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
    <p v-if="!records.length">暂无评价</p>
    <article v-for="row in records" :key="row.target.id">
      <h2>{{ row.target.name }}</h2>
      <p>{{ row.target.storeName }} · {{ row.author }} · {{ row.score }} 星</p>
      <p>{{ row.comment || '用户仅提交评分' }}</p>
      <p v-if="row.reply">商家回复 · {{ row.reply }}</p>
      <button v-if="selected !== row.target.id" class="outline-button" @click="open(row)">{{ platform ? '查看与审核' : '回复评价' }}</button>
      <template v-else>
        <div v-if="row.images.length" class="review-images">
          <img v-for="(src,index) in (platform ? photos : row.images)" :key="src" :src="src" :alt="'评价图片 ' + (index + 1)" />
        </div>
        <label>{{ platform ? '审核意见' : '商家回复' }} <textarea v-model="note" :maxlength="platform ? 300 : 500" rows="3" /></label>
        <div class="review-actions">
          <button v-if="platform && row.status !== 'hidden'" class="outline-button" :disabled="busy" @click="submit(row,'hidden')">隐藏</button>
          <button v-if="platform && row.status !== 'published'" class="primary-button" :disabled="busy" @click="submit(row,'published')">批准发布</button>
          <button v-if="!platform" class="primary-button" :disabled="busy" @click="submit(row)">保存回复</button>
        </div>
      </template>
    </article>
    <button v-if="more" class="outline-button" @click="load(true)">加载更多</button>
  </main>
</template>

<style scoped>
.consumer-reviews { padding:20px; }
article { padding:16px 0; border-bottom:1px solid #ececf1; }
article p { white-space:pre-wrap; overflow-wrap:anywhere; }
article h2 { font-size:18px; }
textarea { display:block; width:min(100%,560px); margin:6px 0; padding:8px; border:1px solid #ececf1; border-radius:7px; }
.review-actions,.review-images { display:flex; flex-wrap:wrap; gap:8px; }
.review-images img { width:84px; height:84px; object-fit:cover; border-radius:8px; }
</style>
