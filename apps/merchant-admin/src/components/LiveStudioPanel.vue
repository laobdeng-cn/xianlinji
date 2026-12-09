<script setup lang="ts">
import Hls from 'hls.js'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { money } from '../api/catalog'
import {
  liveStreamModeLabels,
  type LiveCommentItem,
  type LiveCouponOption,
  type LiveDetail,
  type MerchantRoomState,
} from '../api/live'
import { merchantApi } from '../api/merchant'

const props = defineProps<{ detail: LiveDetail }>()
const emit = defineEmits<{ featuredChanged: [productId: string | null] }>()

const state = ref<MerchantRoomState | null>(null)
const loading = ref(false)
const actionBusy = ref(false)
const error = ref('')
const feedback = ref('')
const wsConnected = ref(false)
const commentText = ref('')
const pinComment = ref(false)
const selectedCouponId = ref('')

// Video preview & browser WHIP camera publishing
const previewEl = ref<HTMLVideoElement | null>(null)
const localCamEl = ref<HTMLVideoElement | null>(null)
const broadcasting = ref(false)
const broadcastError = ref('')
const copiedKey = ref('')

let ws: WebSocket | null = null
let wsHeartbeat: number | undefined
let hls: Hls | null = null
let peerConn: RTCPeerConnection | null = null
let localStream: MediaStream | null = null

const hlsUrl = computed(() => state.value?.playback.hls_url || state.value?.stream_config.hls_url || null)
const streamOnline = computed(() => Boolean(state.value?.stream_online || broadcasting.value))
const mutedSet = computed(() => new Set(state.value?.muted_user_ids ?? []))

function couponLabel(c: LiveCouponOption): string {
  const min = (c.minimum_cents / 100).toFixed(0)
  if (c.discount_bps) {
    const fold = ((10000 - c.discount_bps) / 1000).toFixed(1).replace(/\.0$/, '')
    return `${c.title}（满¥${min}享${fold}折）`
  }
  const off = (c.discount_cents / 100).toFixed(0)
  return `${c.title}（满¥${min}减¥${off}）`
}

async function copyText(text: string, label: string) {
  try {
    await navigator.clipboard.writeText(text)
    copiedKey.value = label
    setTimeout(() => { if (copiedKey.value === label) copiedKey.value = '' }, 1800)
  } catch {
    feedback.value = '请手动复制：' + text
  }
}

function attachPreview() {
  destroyHls()
  const video = previewEl.value
  const src = hlsUrl.value
  if (!video || !src || !state.value?.stream_online || broadcasting.value) return
  if (Hls.isSupported()) {
    hls = new Hls({ lowLatencyMode: true, liveSyncDurationCount: 2 })
    hls.loadSource(src)
    hls.attachMedia(video)
    hls.on(Hls.Events.MANIFEST_PARSED, () => { void video.play().catch(() => {}) })
  } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
    video.src = src
    void video.play().catch(() => {})
  }
}

function destroyHls() {
  if (hls) {
    hls.destroy()
    hls = null
  }
}

function closeWs() {
  if (wsHeartbeat) clearInterval(wsHeartbeat)
  wsHeartbeat = undefined
  if (ws) {
    ws.onclose = null
    ws.close()
    ws = null
  }
  wsConnected.value = false
}

function connectWs() {
  closeWs()
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  const url = `${proto}//${window.location.host}/api/v1/live/sessions/${encodeURIComponent(props.detail.id)}/ws`
  try {
    ws = new WebSocket(url)
    ws.onopen = () => {
      wsConnected.value = true
      wsHeartbeat = window.setInterval(() => {
        if (ws?.readyState === WebSocket.OPEN) ws.send('ping')
      }, 20000)
    }
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data)
        if (!state.value) return
        if (msg.type === 'viewer_count') {
          state.value.viewer_count = msg.viewer_count
        } else if (msg.type === 'like') {
          state.value.like_count = msg.like_count
        } else if (msg.type === 'comment' && msg.comment) {
          const exists = state.value.comments.some(c => c.id === msg.comment.id)
          if (!exists) state.value.comments.push(msg.comment)
          if (msg.comment.is_pinned) state.value.pinned_comment = msg.comment
        } else if (msg.type === 'comment_deleted') {
          state.value.comments = state.value.comments.filter(c => c.id !== msg.comment_id)
          if (state.value.pinned_comment?.id === msg.comment_id) state.value.pinned_comment = null
        } else if (msg.type === 'featured_product') {
          state.value.featured_product_id = msg.featured_product_id
          emit('featuredChanged', msg.featured_product_id)
        } else if (msg.type === 'coupon_pushed') {
          state.value.active_coupon = msg.coupon
          selectedCouponId.value = msg.coupon?.id ?? ''
        } else if (msg.type === 'stream_state' && msg.playback) {
          state.value.stream_online = Boolean(msg.playback.stream_online)
          state.value.playback = msg.playback
          void nextTick(attachPreview)
        }
      } catch {
        // Ignore malformed frames
      }
    }
    ws.onclose = () => {
      wsConnected.value = false
    }
  } catch {
    wsConnected.value = false
  }
}

async function loadRoom() {
  loading.value = true
  error.value = ''
  try {
    const data = await merchantApi.liveRoomState(props.detail.id)
    state.value = data
    selectedCouponId.value = data.active_coupon?.id ?? ''
    connectWs()
    await nextTick()
    attachPreview()
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '无法加载直播中控台'
  } finally {
    loading.value = false
  }
}

async function startBrowserBroadcast() {
  const whipUrl = state.value?.stream_config.whip_url
  if (!whipUrl) return
  broadcastError.value = ''
  try {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error('当前浏览器不支持摄像头采集，请使用 localhost / HTTPS 或 OBS 推流。')
    }
    localStream = await navigator.mediaDevices.getUserMedia({ video: { width: 720, height: 1280 }, audio: true })
    broadcasting.value = true
    destroyHls()
    await nextTick()
    if (localCamEl.value) {
      localCamEl.value.srcObject = localStream
      void localCamEl.value.play().catch(() => {})
    }
    const pc = new RTCPeerConnection()
    peerConn = pc
    for (const track of localStream.getTracks()) pc.addTrack(track, localStream)
    const offer = await pc.createOffer()
    await pc.setLocalDescription(offer)
    await new Promise<void>(resolve => {
      if (pc.iceGatheringState === 'complete') return resolve()
      const done = () => {
        if (pc.iceGatheringState === 'complete') {
          pc.removeEventListener('icegatheringstatechange', done)
          resolve()
        }
      }
      pc.addEventListener('icegatheringstatechange', done)
      setTimeout(resolve, 1500)
    })
    const res = await fetch(whipUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/sdp' },
      body: pc.localDescription?.sdp || offer.sdp || '',
    })
    if (!res.ok) throw new Error(`推流服务返回 ${res.status}，请确认 MediaMTX 已启动`)
    const answerSdp = await res.text()
    await pc.setRemoteDescription({ type: 'answer', sdp: answerSdp })
    feedback.value = '浏览器摄像头已开始推流（WebRTC WHIP）。'
  } catch (reason) {
    stopBrowserBroadcast()
    broadcastError.value = reason instanceof Error ? reason.message : '摄像头推流启动失败'
  }
}

function stopBrowserBroadcast() {
  if (peerConn) {
    peerConn.close()
    peerConn = null
  }
  if (localStream) {
    for (const track of localStream.getTracks()) track.stop()
    localStream = null
  }
  broadcasting.value = false
}

async function rotateKey() {
  if (!window.confirm('重置推流密钥将断开当前推流，确认重置？')) return
  actionBusy.value = true
  error.value = ''
  try {
    const cfg = await merchantApi.rotateLiveStreamKey(props.detail.id)
    if (state.value) state.value.stream_config = cfg
    feedback.value = '推流密钥已更新。'
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '重置失败'
  } finally {
    actionBusy.value = false
  }
}

async function pinProduct(productId: string | null) {
  actionBusy.value = true
  error.value = ''
  try {
    await merchantApi.setLiveFeaturedProduct(props.detail.id, productId)
    if (state.value) state.value.featured_product_id = productId
    emit('featuredChanged', productId)
    feedback.value = productId ? '已实时切换观众端「正在讲解」商品卡。' : '已取消讲解商品卡。'
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '切换讲解商品失败'
  } finally {
    actionBusy.value = false
  }
}

async function pushCoupon(clear = false) {
  actionBusy.value = true
  error.value = ''
  try {
    const targetId = clear ? null : (selectedCouponId.value || null)
    const res = await merchantApi.pushLiveCoupon(props.detail.id, targetId)
    if (state.value) state.value.active_coupon = res.active_coupon
    if (clear) selectedCouponId.value = ''
    feedback.value = res.active_coupon ? `已向直播间推送优惠券：${res.active_coupon.title}` : '已撤回直播间优惠券弹窗。'
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '推送优惠券失败'
  } finally {
    actionBusy.value = false
  }
}

async function sendHostComment() {
  const text = commentText.value.trim()
  if (!text) return
  actionBusy.value = true
  error.value = ''
  try {
    await merchantApi.postLiveHostComment(props.detail.id, text, pinComment.value)
    commentText.value = ''
    pinComment.value = false
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '发送弹幕失败'
  } finally {
    actionBusy.value = false
  }
}

async function removeComment(comment: LiveCommentItem) {
  actionBusy.value = true
  try {
    await merchantApi.deleteLiveComment(props.detail.id, comment.id)
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '删除失败'
  } finally {
    actionBusy.value = false
  }
}

async function toggleMute(userId: string) {
  if (!state.value) return
  actionBusy.value = true
  try {
    if (mutedSet.value.has(userId)) {
      await merchantApi.unmuteLiveViewer(props.detail.id, userId)
      state.value.muted_user_ids = state.value.muted_user_ids.filter(id => id !== userId)
      feedback.value = '已解除该观众禁言。'
    } else {
      await merchantApi.muteLiveViewer(props.detail.id, userId)
      state.value.muted_user_ids = [...state.value.muted_user_ids, userId]
      feedback.value = '已在本场禁言该观众。'
    }
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '禁言操作失败'
  } finally {
    actionBusy.value = false
  }
}

watch(() => props.detail.id, () => {
  stopBrowserBroadcast()
  destroyHls()
  void loadRoom()
})

onMounted(() => { void loadRoom() })
onBeforeUnmount(() => {
  stopBrowserBroadcast()
  destroyHls()
  closeWs()
})
</script>

<template>
  <section class="studio-wrap" aria-label="直播中控台">
    <header class="studio-head">
      <div class="studio-title-row">
        <span class="stream-dot" :class="{ online: streamOnline }" />
        <strong>直播中控台</strong>
        <span class="mode-tag">{{ liveStreamModeLabels[state?.stream_mode || detail.stream_mode || 'self_hosted'] }}</span>
        <span class="ws-pill" :class="{ ok: wsConnected }">{{ wsConnected ? '实时通道已连' : '实时通道重连中' }}</span>
      </div>
      <div class="studio-stats">
        <span>在线 <strong>{{ state?.viewer_count ?? 0 }}</strong></span>
        <span>点赞 <strong>{{ state?.like_count ?? 0 }}</strong></span>
        <button type="button" class="outline-button" :disabled="loading" @click="loadRoom">刷新</button>
      </div>
    </header>

    <p v-if="error" class="studio-error" role="alert">{{ error }}</p>
    <p v-if="feedback" class="studio-feedback" role="status">{{ feedback }}</p>

    <div v-if="state" class="studio-grid">
      <!-- 1. 视频画面与推流控制 -->
      <div class="studio-card">
        <h4>画面与推流</h4>
        <div class="studio-monitor">
          <video v-if="broadcasting" ref="localCamEl" class="monitor-video" autoplay muted playsinline />
          <video v-else-if="state.stream_online && hlsUrl" ref="previewEl" class="monitor-video" autoplay muted playsinline controls />
          <div v-else class="monitor-idle">
            <span class="idle-badge">{{ state.stream_mode === 'wechat_channels' ? '视频号外部推流' : '等待推流接入' }}</span>
            <p v-if="state.stream_mode === 'self_hosted'">
              点击下方「浏览器开播」，或用 OBS / FFmpeg 推流到 RTMP 地址即可实时出画。
            </p>
            <p v-else-if="state.stream_mode === 'cloud_cdn'">
              当前为云直播 CDN 模式，观众端直接拉取所配置的 HLS / FLV 播放流。
            </p>
            <p v-else>
              当前为微信视频号模式，请在视频号助手开播；下方控品、发券与弹幕仍可同步使用。
            </p>
          </div>
        </div>

        <div v-if="state.stream_mode === 'self_hosted'" class="push-controls">
          <div class="push-actions">
            <button v-if="!broadcasting" type="button" class="primary-button" @click="startBrowserBroadcast">
              浏览器摄像头开播
            </button>
            <button v-else type="button" class="outline-button danger-btn" @click="stopBrowserBroadcast">
              停止摄像头推流
            </button>
            <button type="button" class="outline-button" :disabled="actionBusy" @click="rotateKey">重置推流密钥</button>
          </div>
          <p v-if="broadcastError" class="studio-error">{{ broadcastError }}</p>
          <div class="copy-box">
            <div class="copy-row">
              <span>RTMP 服务器</span>
              <code>{{ state.stream_config.rtmp_server }}</code>
              <button type="button" class="mini-copy" @click="copyText(state.stream_config.rtmp_server, 'rtmp')">
                {{ copiedKey === 'rtmp' ? '已复制' : '复制' }}
              </button>
            </div>
            <div class="copy-row">
              <span>OBS 串流密钥</span>
              <code>{{ state.stream_config.rtmp_stream_key }}</code>
              <button type="button" class="mini-copy" @click="copyText(state.stream_config.rtmp_stream_key, 'key')">
                {{ copiedKey === 'key' ? '已复制' : '复制' }}
              </button>
            </div>
            <div class="copy-row">
              <span>本地测试推流</span>
              <code>./infra/scripts/push-demo-live-stream.sh '{{ state.stream_config.rtmp_url }}'</code>
              <button
                type="button"
                class="mini-copy"
                @click="copyText(`./infra/scripts/push-demo-live-stream.sh '${state.stream_config.rtmp_url}'`, 'cmd')"
              >
                {{ copiedKey === 'cmd' ? '已复制' : '复制命令' }}
              </button>
            </div>
          </div>
        </div>
      </div>

      <!-- 2. 实时推品与发券 -->
      <div class="studio-card">
        <h4>实时控品与发券</h4>
        <div class="studio-goods">
          <div v-for="item in detail.products" :key="item.id" class="studio-good-row" :class="{ active: state.featured_product_id === item.id }">
            <div class="good-info">
              <strong>{{ item.name }}</strong>
              <small>{{ money(item.price) }} · 库存 {{ item.stock_quantity }}</small>
            </div>
            <button
              v-if="state.featured_product_id === item.id"
              type="button"
              class="pin-btn pin-btn--active"
              :disabled="actionBusy"
              @click="pinProduct(null)"
            >
              讲解中 ×
            </button>
            <button
              v-else
              type="button"
              class="pin-btn"
              :disabled="actionBusy"
              @click="pinProduct(item.id)"
            >
              设为讲解
            </button>
          </div>
          <p v-if="!detail.products.length" class="muted-note">请先在下方场次配置中添加商品并保存。</p>
        </div>

        <div class="coupon-push-box">
          <label>直播间领券弹窗</label>
          <div class="coupon-push-row">
            <select v-model="selectedCouponId" :disabled="actionBusy">
              <option value="">请选择要推送的优惠券</option>
              <option v-for="c in state.available_coupons" :key="c.id" :value="c.id">{{ couponLabel(c) }}</option>
            </select>
            <button type="button" class="primary-button" :disabled="actionBusy || !selectedCouponId" @click="pushCoupon(false)">
              推送
            </button>
            <button v-if="state.active_coupon" type="button" class="outline-button" :disabled="actionBusy" @click="pushCoupon(true)">
              撤回
            </button>
          </div>
          <p v-if="state.active_coupon" class="active-coupon-note">
            当前展示中：<strong>{{ state.active_coupon.title }}</strong>
          </p>
        </div>
      </div>

      <!-- 3. 实时弹幕管理 -->
      <div class="studio-card studio-card--chat">
        <h4>实时弹幕互动（{{ state.comments.length }}）</h4>
        <div v-if="state.pinned_comment" class="pinned-banner">
          <span>置顶公告：{{ state.pinned_comment.content }}</span>
        </div>
        <div class="chat-feed">
          <div v-for="c in state.comments" :key="c.id" class="chat-item" :class="{ host: c.sender_role === 'merchant' }">
            <div class="chat-body">
              <span class="chat-role" v-if="c.sender_role === 'merchant'">主播</span>
              <strong class="chat-name">{{ c.sender_name }}：</strong>
              <span>{{ c.content }}</span>
            </div>
            <div class="chat-ops">
              <button type="button" class="link-op" :disabled="actionBusy" @click="removeComment(c)">删</button>
              <button
                v-if="c.sender_role === 'consumer' && c.user_id"
                type="button"
                class="link-op"
                :disabled="actionBusy"
                @click="toggleMute(c.user_id)"
              >
                {{ mutedSet.has(c.user_id) ? '解禁' : '禁言' }}
              </button>
            </div>
          </div>
          <p v-if="!state.comments.length" class="muted-note">暂无弹幕，发一条置顶欢迎语活跃直播间吧。</p>
        </div>
        <form class="chat-compose" @submit.prevent="sendHostComment">
          <input v-model.trim="commentText" maxlength="300" placeholder="以主播身份回复弹幕或发公告…" />
          <label class="pin-check"><input v-model="pinComment" type="checkbox" /> 置顶</label>
          <button type="submit" class="primary-button" :disabled="actionBusy || !commentText">发送</button>
        </form>
      </div>
    </div>
  </section>
</template>

<style scoped>
.studio-wrap {
  margin: 0 0 18px;
  padding: 16px;
  border-radius: 14px;
  border: 1px solid #ececf1;
  background: #fafafa;
}
.studio-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 12px;
}
.studio-title-row, .studio-stats { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 13px; }
.stream-dot { width: 9px; height: 9px; border-radius: 50%; background: #9ca3af; }
.stream-dot.online { background: #16a34a; box-shadow: 0 0 0 3px rgba(22, 163, 74, 0.2); }
.mode-tag { padding: 2px 8px; border-radius: 999px; background: #fff1f2; color: #dc2430; font-size: 12px; font-weight: 600; }
.ws-pill { padding: 2px 8px; border-radius: 999px; background: #f3f4f6; color: #6b7280; font-size: 12px; }
.ws-pill.ok { background: #ecfdf5; color: #15803d; }
.studio-error { color: #dc2430; font-size: 13px; margin: 6px 0; }
.studio-feedback { color: #15803d; font-size: 13px; margin: 6px 0; }
.studio-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }
.studio-card {
  background: #fff;
  border: 1px solid #ececf1;
  border-radius: 12px;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}
.studio-card h4 { margin: 0; font-size: 14px; color: #18181b; }
.studio-monitor {
  position: relative;
  border-radius: 10px;
  overflow: hidden;
  background: #141519;
  aspect-ratio: 16 / 10;
  display: flex;
  align-items: center;
  justify-content: center;
}
.monitor-video { width: 100%; height: 100%; object-fit: contain; background: #000; }
.monitor-idle { padding: 16px; text-align: center; color: #d4d4d8; font-size: 12px; line-height: 1.5; }
.idle-badge { display: inline-block; padding: 3px 10px; border-radius: 999px; background: rgba(255, 255, 255, 0.12); color: #fff; font-weight: 600; margin-bottom: 6px; }
.push-controls { display: flex; flex-direction: column; gap: 8px; }
.push-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.danger-btn { color: #dc2430; border-color: #fecdd3; }
.copy-box { display: flex; flex-direction: column; gap: 6px; background: #f8f8fa; padding: 8px 10px; border-radius: 8px; }
.copy-row { display: flex; align-items: center; gap: 6px; font-size: 12px; min-width: 0; }
.copy-row span { flex: none; color: #6b7280; width: 76px; }
.copy-row code { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #18181b; background: #fff; padding: 3px 6px; border-radius: 5px; border: 1px solid #ececf1; }
.mini-copy { flex: none; padding: 3px 8px; font-size: 11px; border: 1px solid #d4d4d8; border-radius: 6px; background: #fff; cursor: pointer; }
.studio-goods { display: flex; flex-direction: column; gap: 6px; max-height: 190px; overflow-y: auto; }
.studio-good-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 7px 9px; border-radius: 8px; border: 1px solid #ececf1; }
.studio-good-row.active { border-color: #dc2430; background: #fff5f5; }
.good-info { min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.good-info strong { font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.good-info small { font-size: 11px; color: #6b7280; }
.pin-btn { flex: none; padding: 4px 10px; border-radius: 999px; border: 1px solid #dc2430; background: #fff; color: #dc2430; font-size: 12px; font-weight: 600; cursor: pointer; }
.pin-btn--active { background: #dc2430; color: #fff; }
.coupon-push-box { border-top: 1px solid #ececf1; padding-top: 10px; display: flex; flex-direction: column; gap: 6px; }
.coupon-push-box label { font-size: 12px; font-weight: 600; color: #3f3f46; }
.coupon-push-row { display: flex; gap: 6px; align-items: center; }
.coupon-push-row select { flex: 1; min-width: 0; padding: 6px 8px; border: 1px solid #d4d4d8; border-radius: 8px; font-size: 12px; background: #fff; }
.active-coupon-note { margin: 0; font-size: 12px; color: #dc2430; }
.pinned-banner { padding: 6px 9px; border-radius: 8px; background: #fff7ed; color: #c2410c; font-size: 12px; font-weight: 600; }
.chat-feed { flex: 1; min-height: 140px; max-height: 220px; overflow-y: auto; display: flex; flex-direction: column; gap: 6px; padding-right: 4px; }
.chat-item { display: flex; justify-content: space-between; align-items: flex-start; gap: 6px; padding: 6px 8px; border-radius: 8px; background: #f8f8fa; font-size: 12px; line-height: 1.45; }
.chat-item.host { background: #fff1f2; }
.chat-body { min-width: 0; word-break: break-word; }
.chat-role { display: inline-block; margin-right: 4px; padding: 1px 5px; border-radius: 4px; background: #dc2430; color: #fff; font-size: 10px; font-weight: 700; }
.chat-name { color: #3f3f46; }
.chat-ops { display: flex; gap: 4px; flex: none; }
.link-op { border: 0; background: transparent; color: #71717a; font-size: 11px; cursor: pointer; padding: 0 3px; }
.link-op:hover { color: #dc2430; }
.chat-compose { display: flex; gap: 6px; align-items: center; }
.chat-compose input[type="text"], .chat-compose input:not([type]) { flex: 1; min-width: 0; padding: 7px 10px; border: 1px solid #d4d4d8; border-radius: 8px; font-size: 12px; }
.pin-check { display: inline-flex !important; align-items: center; gap: 4px; font-size: 12px; color: #52525b; white-space: nowrap; }
.muted-note { margin: 0; font-size: 12px; color: #71717a; }
</style>
