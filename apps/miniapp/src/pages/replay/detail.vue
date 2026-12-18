<template>
  <view class="replay-page ui-page" :class="{ 'ui-dock-page': entry }">
    <AccountPageHeader title="直播回放" custom-back @back="backToList" />
    <view v-if="entry" class="replay-content detail-content">
      <view class="player-frame">
        <video v-if="playbackSource" :key="playerVersion" id="replay-player" :data-version="playerVersion"
          class="replay-video" :src="playbackSource" :initial-time="initialTime" :controls="true" :show-fullscreen-btn="true"
          @play="onPlay" @pause="onPause" @timeupdate="trackTime" @ended="onEnd" @error="onVideoError" />
        <view v-else-if="videoError" class="player-error">
          <MarketIcon name="settings-info" :size="59" />
          <text>回放暂时无法播放</text>
          <button class="replay-outline" @tap="startPlayback">重新加载</button>
        </view>
        <view v-else class="replay-poster">
          <image class="poster-photo" :src="imageUrl(entry.cover_url)" mode="aspectFill" aria-hidden="true" />
          <view class="poster-wash" />
          <text class="poster-duration">{{ replayDuration(entry.duration_seconds) }}</text>
          <button class="poster-play" :disabled="preparing || watchLoading" aria-label="播放回放" @tap="startPlayback">
            <text v-if="preparing || watchLoading">加载中</text><view v-else class="poster-triangle" aria-hidden="true" />
          </button>
        </view>
      </view>

      <view v-if="watchNotice" class="watch-notice">
        <text class="replay-muted">{{ watchNotice === 'conflict' ? '进度已在其他设备更新，可同步后继续。' : '账号观看进度暂未同步。' }}</text>
        <button class="replay-outline" :disabled="watchLoading" @tap="retryWatch">同步进度</button>
      </view>

      <view class="detail-panel">
        <text class="replay-title">{{ entry.title }}</text>
        <text class="replay-muted detail-meta">{{ replayDate(entry) }} · {{ replayDuration(entry.duration_seconds) }}</text>
        <view class="host-bar">
          <view class="host-icon"><MarketIcon name="leaf" :size="29" /></view>
          <view class="host-description"><text class="host-name">{{ entry.store_name }}</text></view>
          <button class="replay-outline rate-button" aria-label="切换播放速度" @tap="cycleRate">倍速 {{ currentRate }}×</button>
        </view>
      </view>

      <view class="detail-panel tab-panel">
        <view class="detail-tabs" aria-label="回放详情">
          <button v-for="item in tabs" :key="item.key" class="detail-tab" :class="{ chosen: panel === item.key }"
            :aria-pressed="panel === item.key" @tap="panel = item.key">{{ item.label }}</button>
        </view>
        <view v-if="panel === 'products'" class="panel-body">
          <MarketProduct v-for="product in entry.products" :key="product.id" :product="product" row green-cart />
          <text v-if="entry.unavailable_product_count" class="replay-muted">
            {{ entry.unavailable_product_count }} 件关联商品已下架或暂不可购买。
          </text>
          <text v-else-if="!entry.products.length" class="replay-muted">本场回放暂无关联商品。</text>
        </view>
        <view v-else class="panel-body intro-panel">
          <text class="replay-muted">{{ entry.description || '本场回放暂无介绍。' }}</text>
        </view>
      </view>

      <view class="replay-dock ui-fixed">
        <button class="replay-outline dock-store" @tap="openStore"><MarketIcon name="store" :size="30" />进入店铺</button>
        <button class="replay-primary dock-play" :disabled="preparing || watchLoading" @tap="togglePlayback">{{ playbackLabel }}</button>
      </view>
    </view>

    <view v-else class="replay-content">
      <view v-if="state === 'loading'" class="replay-empty" role="status">
        <text class="replay-muted">正在加载直播回放…</text>
      </view>
      <view v-else-if="state === 'failed'" class="replay-empty">
        <text class="replay-title">暂时无法加载回放</text>
        <text class="replay-muted">请检查网络后重试。</text>
        <button class="replay-primary" @tap="loadDetail(true)">重新加载</button>
        <button class="replay-outline" @tap="backToList">返回直播回放列表</button>
      </view>
      <view v-else class="replay-empty replay-unavailable">
        <view class="state-art unavailable" aria-hidden="true"><MarketIcon name="mine-video" :size="107" /><text class="warning-dot">!</text></view>
        <text class="replay-title">该回放已失效</text>
        <text class="replay-muted">回放可能已到期或下架，可返回列表查看其他场次。</text>
        <button class="replay-primary" @tap="backToList">返回直播回放列表</button>
      </view>
      <view v-if="state === 'unavailable' && suggestions.length" class="recommendations">
        <text class="section-title">精彩回放</text>
        <view class="replay-list">
          <ReplayCard v-for="item in suggestions" :key="item.id" :entry="item" replace />
        </view>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { onHide, onLoad, onShow, onUnload } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import MarketIcon from '@/components/MarketIcon.vue'
import MarketProduct from '@/components/MarketProduct.vue'
import { imageUrl } from '@/services/api'
import { token } from '@/services/consumer'
import {
  fetchReplay, fetchReplays, issueReplayPlayback, replayDate,
  replayDuration, replayIsUnavailable, replayListUrl, type ReplayDetail, type ReplayEntry,
} from '@/services/live-replay'
import { createAccountWatch, guestProgress, readGuestWatches, saveGuestWatch } from '@/services/replay-watch'
import { createReplayViewing } from '@/services/replay-viewing'
import ReplayCard from './ReplayCard.vue'

const tabs = [{ key: 'products', label: '直播商品' }, { key: 'intro', label: '直播介绍' }] as const
const rates = [1, 1.25, 1.5, 2]
const entry = ref<ReplayDetail>()
const suggestions = ref<ReplayEntry[]>([])
const state = ref<'loading' | 'failed' | 'unavailable'>('loading')
const panel = ref<typeof tabs[number]['key']>('products')
const playbackSource = ref('')
const videoError = ref(false)
const preparing = ref(false)
const watchLoading = ref(false)
const watchNotice = ref<'' | 'failed' | 'conflict'>('')
const playerVersion = ref(0)
const initialTime = ref(0)
const offset = ref(0)
const playing = ref(false)
const finished = ref(false)
const currentRate = ref(1)
const playbackLabel = computed(() => watchLoading.value ? '正在同步进度…' : preparing.value ? '正在加载回放…' : videoError.value ? '重新加载回放' : playing.value ? '暂停播放'
  : finished.value ? '重新观看' : offset.value > 0 ? '继续观看回放' : '开始观看回放')

let id = ''
let visible = false
let loadVersion = 0
let grantVersion = 0
let watchVersion = 0
let watchAccess = ''
let accountWatch: ReturnType<typeof createAccountWatch> | undefined
let viewing: ReturnType<typeof createReplayViewing> | undefined
let grantProof = ''
let grantExpiry = 0
let finalGrant = false
let renewalTimer: ReturnType<typeof setTimeout> | undefined
let deadlineTimer: ReturnType<typeof setTimeout> | undefined
let player: UniNamespace.VideoContext | undefined
let began = false
let lastSave = 0
let seekOnPlay: number | undefined
let recentSeek: { seconds: number; until: number } | undefined

function videoPlayer() { return player ??= uni.createVideoContext('replay-player') }

function clearRenewal() {
  if (renewalTimer !== undefined) clearTimeout(renewalTimer)
  renewalTimer = undefined
}
function resetPlayer() {
  clearRenewal()
  playerVersion.value += 1
  playbackSource.value = ''
  grantExpiry = 0
  grantProof = ''
  finalGrant = false
  playing.value = false
  seekOnPlay = undefined
  recentSeek = undefined
  player = undefined
}
function saveProgress() {
  if (!began || !entry.value || watchAccess !== token()) return
  const sample = { seconds: Math.max(0, Math.floor(Math.min(offset.value, entry.value.duration_seconds))), finished: finished.value }
  if (watchAccess) accountWatch?.save(sample)
  else saveGuestWatch(entry.value, sample)
  lastSave = Date.now()
}
async function restoreProgress(row: ReplayDetail) {
  const version = ++watchVersion
  const access = token()
  watchAccess = access
  began = false
  offset.value = 0
  finished.value = false
  watchNotice.value = ''
  watchLoading.value = !!access
  if (!access) {
    accountWatch = undefined
    const saved = guestProgress(row, readGuestWatches()[row.id])
    offset.value = Math.min(saved?.seconds ?? 0, row.duration_seconds)
    finished.value = saved?.finished ?? false
    return
  }
  if (accountWatch?.access !== access || accountWatch.recording !== row.recording_id) {
    const sync = createAccountWatch(row, access, result => {
      if (visible && accountWatch === sync && token() === access) watchNotice.value = result
    })
    accountWatch = sync
  }
  try {
    const saved = await accountWatch.restore()
    if (visible && version === watchVersion && access === token()) {
      offset.value = Math.min(saved?.seconds ?? 0, row.duration_seconds)
      finished.value = saved?.finished ?? false
    }
  } catch {
    if (visible && version === watchVersion) watchNotice.value = 'failed'
  } finally {
    if (version === watchVersion) watchLoading.value = false
  }
}
function retryWatch() {
  clearPlayback()
  void loadDetail(true)
}
function clearPlayback() {
  grantVersion += 1
  preparing.value = false
  player?.pause()
  viewing?.pause()
  saveProgress()
  resetPlayer()
}
function showUnavailable() {
  const version = ++loadVersion
  watchVersion += 1
  watchLoading.value = false
  clearPlayback()
  clearDeadline()
  entry.value = undefined
  state.value = 'unavailable'
  void fetchReplays({ limit: 3 }).then(page => {
    if (visible && loadVersion === version && state.value === 'unavailable') {
      suggestions.value = page.items.filter(item => item.id !== id).slice(0, 2)
    }
  }).catch(() => {})
}
async function loadDetail(restore = false) {
  const version = ++loadVersion
  state.value = 'loading'
  try {
    const result = await fetchReplay(id)
    if (!visible || version !== loadVersion) return
    const changed = entry.value && entry.value.recording_id !== result.recording_id
    if (changed) clearPlayback()
    entry.value = result
    videoError.value = false
    scheduleDeadline(localExpiry(result))
    if (restore || changed) await restoreProgress(result)
  } catch (reason) {
    if (!visible || version !== loadVersion) return
    if (replayIsUnavailable(reason)) showUnavailable()
    else {
      watchVersion += 1
      watchLoading.value = false
      clearPlayback()
      clearDeadline()
      entry.value = undefined
      state.value = 'failed'
    }
  }
}

function localExpiry(response: { expires_at: string; server_time: string }) {
  return Date.now() + Date.parse(response.expires_at) - Date.parse(response.server_time)
}
function clearDeadline() {
  if (deadlineTimer !== undefined) clearTimeout(deadlineTimer)
  deadlineTimer = undefined
}
function scheduleDeadline(deadline: number) {
  clearDeadline()
  if (!visible || !Number.isFinite(deadline)) return
  const delay = Math.min(2147483647, Math.max(250, deadline - Date.now() + 60))
  deadlineTimer = setTimeout(() => {
    if (Date.now() < deadline) scheduleDeadline(deadline)
    else void loadDetail()
  }, delay)
}
function scheduleRenewal() {
  clearRenewal()
  if (!visible || !playing.value || !grantExpiry || finalGrant) return
  const remaining = grantExpiry - Date.now()
  const delay = remaining - Math.min(30000, Math.max(200, remaining / 4))
  renewalTimer = setTimeout(() => { void loadPlayer(false) }, Math.max(0, delay))
}
function isActiveEvent(event: unknown) {
  const version = (event as { currentTarget?: { dataset?: { version?: number | string } } }).currentTarget?.dataset?.version
  return visible && !!playbackSource.value && (version === undefined || Number(version) === playerVersion.value)
}
function onPlay(event: unknown) {
  if (!isActiveEvent(event)) return
  if (Date.now() >= grantExpiry) {
    void loadPlayer(true)
    return
  }
  began = true
  playing.value = true
  if (finished.value) { offset.value = 0; finished.value = false }
  if (seekOnPlay !== undefined) {
    const seconds = seekOnPlay
    seekOnPlay = undefined
    recentSeek = { seconds, until: Date.now() + 1200 }
    videoPlayer().seek(seconds)
  }
  saveProgress()
  if (currentRate.value !== 1) videoPlayer().playbackRate(currentRate.value)
  const row = entry.value
  const access = token()
  if (row && grantProof) {
    if (!viewing || viewing.ended || viewing.recording !== row.recording_id || viewing.access !== access) {
      viewing = createReplayViewing(row, access)
    }
    viewing.resume(grantProof, offset.value)
  }
  scheduleRenewal()
}
function onPause(event: unknown) {
  if (!isActiveEvent(event)) return
  playing.value = false
  viewing?.pause()
  clearRenewal()
  saveProgress()
}
function onEnd(event: unknown) {
  if (!entry.value || !isActiveEvent(event)) return
  playing.value = false
  finished.value = true
  viewing?.finish(entry.value.duration_seconds, currentRate.value)
  offset.value = entry.value.duration_seconds
  clearRenewal()
  saveProgress()
}
function trackTime(event: unknown) {
  if (!isActiveEvent(event)) return
  const value = (event as { detail?: { currentTime?: number } }).detail?.currentTime
  if (typeof value !== 'number' || !Number.isFinite(value) || finished.value) return
  if (recentSeek && Math.abs(value - recentSeek.seconds) > 2 && Date.now() < recentSeek.until) return
  recentSeek = undefined
  if (playing.value) viewing?.tick(value, currentRate.value)
  offset.value = value
  if (began && Date.now() - lastSave >= (watchAccess ? 10000 : 1600)) saveProgress()
}
async function onVideoError(event: unknown) {
  if (!isActiveEvent(event) || preparing.value) return
  saveProgress()
  viewing?.pause()
  resetPlayer()
  videoError.value = true
  const version = ++grantVersion
  try {
    await fetchReplay(id)
  } catch (reason) {
    if (visible && version === grantVersion && replayIsUnavailable(reason)) showUnavailable()
  }
}

async function loadPlayer(start: boolean) {
  const row = entry.value
  if (!row || preparing.value || !visible) return
  const version = ++grantVersion
  preparing.value = true
  videoError.value = false
  try {
    const grant = await issueReplayPlayback(row.id)
    if (!visible || version !== grantVersion) return
    if (grant.recording_id && grant.recording_id !== row.recording_id) {
      clearPlayback()
      await loadDetail(true)
      return
    }
    const expiry = localExpiry(grant)
    if (!grant.playback_url || !Number.isFinite(expiry)) throw new Error('无法取得有效的播放地址')
    const shouldPlay = start || playing.value
    viewing?.pause()
    resetPlayer()
    grantExpiry = expiry
    grantProof = grant.grant || ''
    finalGrant = Date.parse(grant.expires_at) >= Date.parse(row.expires_at)
    initialTime.value = Math.min(Math.floor(offset.value), Math.max(0, row.duration_seconds - 1))
    seekOnPlay = initialTime.value > 0 ? initialTime.value : undefined
    playbackSource.value = imageUrl(grant.playback_url)
    await nextTick()
    if (shouldPlay && visible && version === grantVersion) videoPlayer().play()
  } catch (reason) {
    if (!visible || version !== grantVersion) return
    if (replayIsUnavailable(reason)) showUnavailable()
    else {
      saveProgress()
      resetPlayer()
      videoError.value = true
    }
  } finally {
    if (version === grantVersion) preparing.value = false
  }
}
function startPlayback() {
  if (watchLoading.value) return
  if (finished.value) {
    finished.value = false
    offset.value = 0
    if (playbackSource.value) videoPlayer().seek(0)
  }
  if (playbackSource.value && Date.now() < grantExpiry) videoPlayer().play()
  else void loadPlayer(true)
  uni.pageScrollTo({ scrollTop: 0, duration: 180 })
}
function togglePlayback() {
  if (playing.value) videoPlayer().pause()
  else startPlayback()
}
function cycleRate() {
  const next = rates[(rates.indexOf(currentRate.value) + 1) % rates.length] ?? 1
  currentRate.value = next
  if (playbackSource.value) videoPlayer().playbackRate(next)
}
function openStore() {
  if (entry.value) uni.navigateTo({ url: '/pages/store/detail?id=' + encodeURIComponent(entry.value.store_id) })
}
function backToList() {
  const list = () => uni.redirectTo({ url: replayListUrl })
  const pages = getCurrentPages()
  if (pages[pages.length - 2]?.route === 'pages/replay/index') uni.navigateBack({ fail: list })
  else list()
}
function deactivate() {
  if (!visible) return
  visible = false
  loadVersion += 1
  watchVersion += 1
  watchLoading.value = false
  clearPlayback()
  clearDeadline()
}

onLoad(options => {
  id = typeof options?.id === 'string' ? options.id : ''
})
onShow(() => {
  visible = true
  watchLoading.value = !!entry.value
  void loadDetail(true)
})
onHide(deactivate)
onUnload(deactivate)
</script>

<style scoped src="./replay.css"></style>
<style scoped>
.detail-content { display: grid; gap: 10px; }
.player-frame { position: relative; aspect-ratio: 16 / 9; overflow: hidden; border-radius: 14px; background: #1d3424; }
.replay-video, .replay-poster, .player-error { position: absolute; inset: 0; display: block; width: 100%; height: 100%; }
.replay-poster { display: grid; place-items: center; }
.poster-photo, .poster-wash { position: absolute; inset: 0; width: 100%; height: 100%; }
.poster-wash { background: linear-gradient(0deg,#1528195e,transparent 55%); }
.poster-duration { position: absolute; right: 7px; bottom: 6px; padding: 2px 6px; border-radius: 12px; background: #17281fc9; color: #fff; font-size: 12px; }
.poster-play { position: relative; display: grid; place-items: center; width: clamp(52px,15vw,67px); aspect-ratio: 1; margin: 0; padding: 0; border: 1px solid #ffffffb8; border-radius: 50%; background: #1d3825a8; color: #fff; font-size: 12px; }
.poster-play::after { border: 0; }
.poster-triangle { width: 0; height: 0; margin-left: 5px; border-top: 9px solid transparent; border-bottom: 9px solid transparent; border-left: 15px solid #fff; }
.player-error { display: grid; align-content: center; justify-items: center; gap: 6px; background: #e6eee5; color: #2f4a36; font-weight: 770; }
.player-error .replay-outline { margin-top: 4px; }
.detail-panel { padding: var(--ui-card-pad); border-radius: 14px; background: #fff; box-shadow: 0 3px 13px #253c2a0b; }
.detail-meta, .detail-intro { display: block; margin-top: 5px; }
.host-bar { display: flex; align-items: center; gap: 7px; margin: 10px 0 5px; padding-top: 8px; border-top: 1px solid #edf1ed; }
.host-icon { display: grid; place-items: center; flex: none; width: 37px; height: 37px; border-radius: 50%; background: #e5f2df; }
.host-description { display: grid; flex: 1; min-width: 0; gap: 1px; }
.host-name { color: #20362a; font-size: 15px; font-weight: 820; }
.rate-button { flex: none; padding-inline: 10px; font-size: 13px; }
.tab-panel { padding-top: 0; }
.detail-tabs { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); border-bottom: 1px solid #eaf0e9; }
.detail-tab { position: relative; min-height: 46px; margin: 0; padding: 4px 1px; border: 0; border-radius: 0; color: #4e6053; background: transparent; font-size: clamp(12px,3.65vw,16px); font-weight: 740; }
.detail-tab::after { border: 0; }
.detail-tab.chosen { color: var(--replay-green); font-weight: 850; }
.detail-tab.chosen::before { position: absolute; inset: auto 19% 0; height: 3px; border-radius: 3px; background: #2c8724; content: ''; }
.panel-body { padding-top: 10px; }
.panel-message, .intro-panel { display: grid; gap: 7px; }
.watch-notice { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 7px 10px; border-radius: 10px; background: #eaf2e6; }
.watch-notice .replay-outline { flex: none; min-height: 34px; font-size: 12px; }
.replay-dock { position: fixed; z-index: 21; inset: auto 0 0; max-width: var(--ui-max-width, 760px); margin-inline: auto; display: flex; gap: 7px; padding: 7px var(--ui-gutter) calc(7px + var(--ui-safe-bottom)); border-top: 1px solid #ececf0; background: #fff; }
.dock-store { flex: none; padding-inline: 9px; font-size: 13px; }
.dock-play { flex: 1; }
.replay-unavailable { padding-bottom: 24px; }
.warning-dot { position: absolute; z-index: 1; right: 11%; bottom: 11%; display: grid; place-items: center; width: 30px; height: 30px; border: 2px solid #fff; border-radius: 50%; background: #6b7280; color: #fff; font-size: 18px; font-weight: 800; }
.recommendations { padding-top: 10px; border-top: 1px solid #ececf0; }
.section-title { display: block; margin-bottom: 8px; color: #18181b; font-size: clamp(16px,4.5vw,20px); font-weight: 800; }
</style>
