<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { liveDate, replayTopics, type MerchantReplay, type MerchantReplayResult, type ReplayTopic } from '../api/live'
import { merchantApi } from '../api/merchant'

const props = defineProps<{ sessionId: string }>()
const replay = ref<MerchantReplay | null>(null)
const duration = ref<number | ''>('')
const expires = ref('')
const topic = ref<ReplayTopic>(replayTopics[0])
const baseline = ref('')
const loaded = ref(false)
const busy = ref(false)
const error = ref('')
const notice = ref('')
const signature = computed(() => JSON.stringify([duration.value, expires.value, topic.value]))
const dirty = computed(() => signature.value !== baseline.value)
const published = computed(() => replay.value?.status === 'published')
const status = computed(() => {
  if (!replay.value) return '未登记'
  if (replay.value.status === 'withdrawn') return '已下架'
  if (replay.value.status === 'draft') return '草稿'
  return replay.value.expired ? '已到期' : '已发布'
})

function update(result: MerchantReplayResult) {
  replay.value = result.replay
  duration.value = result.replay?.duration_seconds ?? ''
  topic.value = result.replay?.topic ?? replayTopics[0]
  // The input is explicitly Beijing time, independent of the browser's timezone.
  expires.value = result.replay
    ? new Date(Date.parse(result.replay.expires_at) + 8 * 60 * 60 * 1000).toISOString().slice(0, 16)
    : ''
  baseline.value = signature.value
}

async function run(task: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    await task()
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '回放操作失败，请稍后重试'
  } finally {
    busy.value = false
  }
}

function load() {
  return run(async () => {
    update(await merchantApi.liveReplay(props.sessionId))
    loaded.value = true
  })
}

function save() {
  const seconds = Number(duration.value)
  if (!Number.isInteger(seconds) || seconds < 1 || seconds > 43200 || !expires.value) return
  return run(async () => {
    update(await merchantApi.saveReplay(props.sessionId, {
      duration_seconds: seconds, expires_at: new Date(expires.value + ':00+08:00').toISOString(), topic: topic.value,
    }))
    notice.value = '回放资料已保存'
  })
}

function upload(kind: 'video' | 'cover', event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  return run(async () => {
    if (file.size > (kind === 'video' ? 48 : 8) * 1024 * 1024) {
      throw new Error(kind === 'video' ? '回放视频不能超过 48 MB' : '封面不能超过 8 MB')
    }
    replay.value = (await merchantApi.uploadReplayMedia(props.sessionId, kind, file)).replay
    notice.value = kind === 'video' ? '回放视频已上传' : '回放封面已上传'
  })
}

function changeState(action: 'publish' | 'withdraw') {
  return run(async () => {
    update(await merchantApi.replayAction(props.sessionId, action))
    notice.value = action === 'publish' ? '回放已发布' : '回放已下架'
  })
}

onMounted(load)
</script>

<template>
  <section class="replay-settings" aria-label="回放管理">
    <header>
      <h3>回放管理</h3>
      <span v-if="loaded" class="replay-status" :class="{ 'replay-status--published': published && !replay?.expired }">{{ status }}</span>
    </header>
    <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
    <p v-if="notice" class="replay-notice" role="status">{{ notice }}</p>
    <template v-if="loaded">
      <form @submit.prevent="save">
        <fieldset :disabled="busy || published" class="replay-fields">
          <label>回放分类
            <select v-model="topic">
              <option v-for="item in replayTopics" :key="item" :value="item">{{ item }}</option>
            </select>
          </label>
          <label>视频时长（秒）
            <input v-model.number="duration" type="number" min="1" max="43200" required />
          </label>
          <label>可观看截止时间（北京时间）
            <input v-model="expires" type="datetime-local" required />
          </label>
        </fieldset>
        <button v-if="!published" class="outline-button" type="submit" :disabled="busy || !dirty">保存回放资料</button>
      </form>
      <fieldset v-if="replay" :disabled="busy || published" class="replay-fields replay-uploads">
        <label>回放视频 <small>{{ replay.has_video ? '已上传' : 'MP4，最大 48 MB' }}</small>
          <input v-if="!published" type="file" accept=".mp4,video/mp4" aria-label="上传回放视频" @change="upload('video', $event)" />
        </label>
        <label>回放封面 <small>{{ replay.has_cover ? '已上传' : 'JPG、PNG 或 WebP，最大 8 MB' }}</small>
          <input v-if="!published" type="file" accept="image/jpeg,image/png,image/webp" aria-label="上传回放封面" @change="upload('cover', $event)" />
        </label>
      </fieldset>
      <p v-else class="replay-hint">保存资料后上传片源和封面。</p>
      <div v-if="replay" class="replay-actions">
        <small v-if="replay.published_at">最近发布 {{ liveDate(replay.published_at) }}</small>
        <button v-if="published" class="outline-button" type="button" :disabled="busy" @click="changeState('withdraw')">下架回放</button>
        <button v-else class="primary-button" type="button"
          :disabled="busy || dirty || replay.expired || !replay.has_video || !replay.has_cover" @click="changeState('publish')">发布回放</button>
      </div>
    </template>
    <p v-else-if="busy" class="replay-hint" role="status">正在读取回放资料…</p>
    <button v-else class="outline-button" type="button" @click="load">重新加载</button>
  </section>
</template>

<style scoped>
.replay-settings { margin-top: 18px; padding: 14px; border: 1px solid #ececf1; border-radius: 10px; }
.replay-settings header, .replay-actions { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between; }
.replay-settings h3 { margin: 0; }
.replay-status { background: #eef1ed; color: #4a4a55; border-radius: 20px; padding: 3px 9px; font-size: 13px; }
.replay-status--published { background: #f8f8fa; color: #dc2430; }
.replay-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin: 10px 0; padding: 0; border: 0; }
.replay-fields label { display: grid; gap: 4px; font-size: 13px; min-width: 0; }
.replay-fields input, .replay-fields select { width: 100%; min-width: 0; box-sizing: border-box; border: 1px solid #ececf1; border-radius: 6px; padding: 8px; background: #fff; }
.replay-uploads, .replay-actions { padding-top: 10px; border-top: 1px solid #ececf1; }
.replay-hint, .replay-fields small, .replay-actions small { color: #666666; }
.replay-notice { color: #dc2430; }
@media (max-width: 540px) { .replay-fields { grid-template-columns: minmax(0, 1fr); } }
</style>
