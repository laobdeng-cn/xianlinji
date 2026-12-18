<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import LiveSessionTable from '../components/LiveSessionTable.vue'
import LiveChannelDetails from '../components/LiveChannelDetails.vue'
import LiveShopAttribution from '../components/LiveShopAttribution.vue'
import LiveReplayMetricsPanel from '../components/LiveReplayMetricsPanel.vue'
import { livePageSize, liveStatusLabels, type LiveDetail, type LivePage, type LiveStatus, type LiveSummary } from '../api/live'
import { platformApi, platformSession } from '../api/qualification'

const status = ref<LiveStatus | ''>('')
const page = ref(1)
const result = ref<LivePage<LiveSummary> | null>(null)
const total = computed(() => result.value?.total ?? 0)
const pages = computed(() => Math.max(1, Math.ceil(total.value / livePageSize)))
const busy = ref(false)
const error = ref('')
const activeSession = ref<LiveDetail | null>(null)
const detailDialog = ref<HTMLDialogElement | null>(null)
const route = useRoute()

async function load(next = page.value) {
  if (!platformSession.token || busy.value) return
  busy.value = true
  error.value = ''
  try {
    result.value = await platformApi.liveSessions(next, status.value)
    page.value = next
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '读取直播报表失败'
  } finally {
    busy.value = false
  }
}

onMounted(async () => {
  await load()
  if (platformSession.token && typeof route.query.session === 'string') await open(route.query.session)
})

async function open(id: string) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    activeSession.value = await platformApi.liveSessionDetail(id)
    await nextTick()
    detailDialog.value?.showModal()
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '读取场次配置失败'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="page-flow platform-live">
    <header class="page-heading">
      <div><RouterLink to="/platform-review" class="text-link">‹ 平台审核中心</RouterLink><h1>直播场次报表</h1>
      <p>查看每场直播的自戎贡耕站内成交及已归因的微信小店成交。</p></div>
      <div v-if="platformSession.token" class="compare-actions">
        <RouterLink class="text-link" to="/platform-live/shop-comparison">跨场次对比</RouterLink>
        <button type="button" class="outline-button" :disabled="busy" @click="load()">刷新</button>
      </div>
    </header>
    <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
    <div v-if="!platformSession.token" class="panel state-placeholder">请先到 <RouterLink to="/platform-review" class="text-link">平台审核中心登录</RouterLink></div>
    <section v-else class="panel">
      <div class="live-tools report-tabs" aria-label="场次状态">
        <button type="button" :aria-pressed="status === ''" :disabled="busy" @click="status = ''; load(1)">全部场次</button>
        <button v-for="(label, value) in liveStatusLabels" :key="value" type="button" :aria-pressed="status === value"
          :disabled="busy" @click="status = value; load(1)">{{ label }}</button>
        <small v-if="result">共 {{ total }} 场</small>
      </div>
      <LiveSessionTable :items="result?.items || []" :busy="busy" @select="open" />
      <footer v-if="total > livePageSize" class="live-tools page-tools">
        <span>共 {{ total }} 场</span><div>
          <button type="button" class="outline-button" :disabled="busy || page <= 1" @click="load(page - 1)">上一页</button>
          <span> {{ page }} / {{ pages }} </span>
          <button type="button" class="outline-button" :disabled="busy || page >= pages" @click="load(page + 1)">下一页</button>
        </div>
      </footer>
    </section>
    <dialog ref="detailDialog" class="live-detail" aria-labelledby="session-detail-title" @close="activeSession = null">
      <template v-if="activeSession">
        <div class="detail-heading">
          <div><h2 id="session-detail-title">{{ activeSession.title }}</h2><p>{{ activeSession.store_name }} · {{ liveStatusLabels[activeSession.status] }}</p></div>
          <button type="button" class="outline-button" @click="detailDialog?.close()">关闭</button>
        </div>
        <LiveChannelDetails :detail="activeSession" />
        <LiveReplayMetricsPanel v-if="activeSession.status === 'ended'" :key="activeSession.id"
          :session-id="activeSession.id" platform />
        <LiveShopAttribution :detail="activeSession" />
      </template>
    </dialog>
  </div>
</template>

<style scoped>

.report-tabs { background:#fafafa; border-bottom:1px solid var(--border); }
.report-tabs button { padding:7px 11px; border:1px solid #ececf1; border-radius:8px; color:#dc2430; background:#fff; }
.report-tabs [aria-pressed=true] { color:#fff; background:#dc2430; border-color:#dc2430; }
.report-tabs small { margin-left:auto; color:var(--muted); }

.compare-actions { display:flex; align-items:center; flex-wrap:wrap; gap:12px; }
.platform-live { max-width:1380px; margin:auto; padding:28px clamp(14px,4vw,48px); }
.live-tools { padding:14px 18px; display:flex; gap:12px; align-items:center; justify-content:space-between; flex-wrap:wrap; }
.live-tools select { margin-left:7px; padding:7px 9px; border:1px solid var(--border); border-radius:8px; background:#fff; color:var(--ink); }
.page-tools { border-top:1px solid var(--border); color:var(--muted); }
.live-detail { width:min(830px,calc(100% - 30px)); max-height:calc(100% - 30px); overflow:auto; border:1px solid var(--border);
  border-radius:14px; padding:20px; color:var(--ink); }
.live-detail::backdrop { background:#1415198c; }
.detail-heading { display:flex; justify-content:space-between; align-items:start; gap:10px; }
.detail-heading h2 { font-size:18px; margin:0; }
.detail-heading p { margin:6px 0 0; color:var(--muted); font-size:13px; }
</style>
