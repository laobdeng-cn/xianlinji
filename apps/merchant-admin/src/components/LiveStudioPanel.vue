<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import ActionConfirmDialog from './ActionConfirmDialog.vue'
import { money } from '../api/catalog'
import {
  liveStreamModeLabels,
  type LiveCommentItem,
  type LiveCouponOption,
  type LiveDetail,
  type LiveOrderTickerEvent,
  type LivePlaybackDescriptor,
  type MerchantRoomState,
} from '../api/live'
import { merchantApi } from '../api/merchant'
import { pushToast } from '../utils/toast'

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
const confirmDialog = ref<InstanceType<typeof ActionConfirmDialog> | null>(null)
const latestTicker = ref<LiveOrderTickerEvent | null>(null)
const tickerFaded = ref(false)

const WS_HEARTBEAT_MS = 20000
const WS_RECONNECT_BASE_MS = 1000
const WS_RECONNECT_MAX_MS = 15000
const ORDER_TICKER_FADE_MS = 6000

interface LivePublicRoomSnapshot {
  session_id?: string
  status?: MerchantRoomState['status']
  stream_mode?: MerchantRoomState['stream_mode']
  stream_online?: boolean
  playback?: LivePlaybackDescriptor | null
  viewer_count?: number
  peak_viewer_count?: number
  total_view_count?: number
  like_count?: number
  featured_product_id?: string | null
  active_coupon?: LiveCouponOption | null
  pinned_comment?: LiveCommentItem | null
  comments?: LiveCommentItem[]
}

let ws: WebSocket | null = null
let wsHeartbeat: number | undefined
let wsReconnectTimer: number | undefined
let tickerFadeTimer: number | undefined
let wsReconnectAttempts = 0
let wsSeq = 0
let wsManuallyClosed = false
let roomLoadSeq = 0
let actionSeq = 0
let unmounted = false
let hls: { destroy: () => void } | null = null
let hlsSeq = 0
let peerConn: RTCPeerConnection | null = null
let localStream: MediaStream | null = null

const hlsUrl = computed(() => state.value?.playback.hls_url || state.value?.stream_config.hls_url || null)
const streamOnline = computed(() => Boolean(state.value?.stream_online || broadcasting.value))
const mutedSet = computed(() => new Set(state.value?.muted_user_ids ?? []))
const currentViewers = computed(() => state.value?.viewer_count ?? 0)
const peakViewers = computed(() => Math.max(state.value?.peak_viewer_count ?? 0, currentViewers.value))
const totalViews = computed(() => state.value?.total_view_count ?? 0)
const liveMetrics = computed(() => state.value?.metrics ?? props.detail.metrics)
const wsStatusLabel = computed(() => {
  if (props.detail.status === 'draft') return '预告发布后连接'
  if (props.detail.status === 'ended') return '实时通道已关闭'
  return wsConnected.value ? '实时通道已连' : '实时通道重连中'
})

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

function safePlay(video: HTMLVideoElement) {
  try {
    const result = video.play?.()
    if (result && typeof result.catch === 'function') {
      void result.catch(() => {})
    }
  } catch {
    // Ignore autoplay restrictions
  }
}

async function attachPreview() {
  if (broadcasting.value) return
  destroyHls()
  const video = previewEl.value
  const src = hlsUrl.value
  const sessionId = props.detail.id
  if (!video || !src || !state.value?.stream_online) return
  const seq = ++hlsSeq
  try {
    const { default: Hls } = await import('hls.js/light')
    if (unmounted || seq !== hlsSeq || props.detail.id !== sessionId || broadcasting.value) return
    if (Hls.isSupported()) {
      const instance = new Hls({ lowLatencyMode: true, liveSyncDurationCount: 2 })
      hls = instance
      instance.loadSource(src)
      instance.attachMedia(video)
      instance.on(Hls.Events.MANIFEST_PARSED, () => { safePlay(video) })
    } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
      video.src = src
      safePlay(video)
    }
  } catch {
    if (unmounted || seq !== hlsSeq || props.detail.id !== sessionId || broadcasting.value) return
    if (video.canPlayType('application/vnd.apple.mpegurl')) {
      video.src = src
      safePlay(video)
    }
  }
}

function destroyHls() {
  hlsSeq += 1
  if (hls) {
    hls.destroy()
    hls = null
  }
}

function clearWsHeartbeat() {
  if (wsHeartbeat !== undefined) {
    window.clearInterval(wsHeartbeat)
    wsHeartbeat = undefined
  }
}

function clearWsReconnectTimer() {
  if (wsReconnectTimer !== undefined) {
    window.clearTimeout(wsReconnectTimer)
    wsReconnectTimer = undefined
  }
}

function clearTickerFadeTimer() {
  if (tickerFadeTimer !== undefined) {
    window.clearTimeout(tickerFadeTimer)
    tickerFadeTimer = undefined
  }
}

function showOrderTicker(event: LiveOrderTickerEvent) {
  latestTicker.value = {
    buyer_name: event.buyer_name,
    product_name: event.product_name,
    quantity: Number(event.quantity),
    session_id: event.session_id,
  }
  tickerFaded.value = false
  clearTickerFadeTimer()
  tickerFadeTimer = window.setTimeout(() => {
    tickerFadeTimer = undefined
    tickerFaded.value = true
  }, ORDER_TICKER_FADE_MS)
}

function isWsAllowedStatus(status?: string): boolean {
  return status !== 'draft' && status !== 'ended'
}

function shouldReconnectOnClose(ev?: CloseEvent): boolean {
  if (!ev) return true
  if (ev.wasClean === false) return true
  return ev.code === 0
    || ev.code === 1001
    || ev.code === 1005
    || ev.code === 1006
    || ev.code === 1011
    || ev.code === 1012
    || ev.code === 1013
}

function closeWs(manual = true) {
  wsSeq += 1
  if (manual) {
    wsManuallyClosed = true
    wsReconnectAttempts = 0
  }
  clearWsReconnectTimer()
  clearWsHeartbeat()
  if (ws) {
    const oldWs = ws
    ws = null
    oldWs.onopen = null
    oldWs.onmessage = null
    oldWs.onerror = null
    oldWs.onclose = null
    oldWs.close()
  }
  wsConnected.value = false
}

function scheduleWsReconnect(sessionId: string, seq: number) {
  if (unmounted || wsManuallyClosed || seq !== wsSeq || props.detail.id !== sessionId || !isWsAllowedStatus(props.detail.status)) return
  clearWsReconnectTimer()
  const delay = Math.min(WS_RECONNECT_BASE_MS * 2 ** wsReconnectAttempts, WS_RECONNECT_MAX_MS)
  wsReconnectAttempts += 1
  wsReconnectTimer = window.setTimeout(() => {
    wsReconnectTimer = undefined
    if (unmounted || wsManuallyClosed || seq !== wsSeq || props.detail.id !== sessionId || !isWsAllowedStatus(props.detail.status)) return
    connectWs(sessionId, { resetBackoff: false })
  }, delay)
}

function applyPublicSnapshot(snapshot: LivePublicRoomSnapshot) {
  if (!state.value) return
  if (snapshot.session_id && snapshot.session_id !== props.detail.id) return

  const prevOnline = state.value.stream_online
  const prevHlsUrl = hlsUrl.value

  if (snapshot.status) {
    state.value.status = snapshot.status
  }
  if (snapshot.stream_mode) {
    state.value.stream_mode = snapshot.stream_mode
  }
  if (typeof snapshot.viewer_count === 'number') {
    state.value.viewer_count = snapshot.viewer_count
    state.value.peak_viewer_count = Math.max(state.value.peak_viewer_count ?? 0, snapshot.viewer_count)
  }
  if (typeof snapshot.peak_viewer_count === 'number') {
    state.value.peak_viewer_count = Math.max(state.value.peak_viewer_count ?? 0, snapshot.peak_viewer_count)
  }
  if (typeof snapshot.total_view_count === 'number') {
    state.value.total_view_count = Math.max(state.value.total_view_count ?? 0, snapshot.total_view_count)
  }
  if (typeof snapshot.like_count === 'number') {
    state.value.like_count = snapshot.like_count
  }
  if (Array.isArray(snapshot.comments)) {
    state.value.comments = [...snapshot.comments]
  }
  if ('pinned_comment' in snapshot) {
    state.value.pinned_comment = snapshot.pinned_comment ?? null
  }
  if ('featured_product_id' in snapshot) {
    const nextFeatured = snapshot.featured_product_id ?? null
    const changed = state.value.featured_product_id !== nextFeatured
    state.value.featured_product_id = nextFeatured
    if (changed) emit('featuredChanged', nextFeatured)
  }
  if ('active_coupon' in snapshot) {
    const prevCouponId = state.value.active_coupon?.id ?? null
    const nextCoupon = snapshot.active_coupon ?? null
    state.value.active_coupon = nextCoupon
    if (nextCoupon) {
      selectedCouponId.value = nextCoupon.id
    } else if (prevCouponId !== null) {
      selectedCouponId.value = ''
    }
  }
  if (snapshot.playback) {
    state.value.playback = snapshot.playback
    state.value.stream_online = typeof snapshot.stream_online === 'boolean'
      ? snapshot.stream_online
      : Boolean(snapshot.playback.stream_online)
  } else if (typeof snapshot.stream_online === 'boolean') {
    state.value.stream_online = snapshot.stream_online
    state.value.playback = {
      ...state.value.playback,
      stream_online: snapshot.stream_online,
    }
  }

  const nextOnline = state.value.stream_online
  const nextHlsUrl = hlsUrl.value
  if (!broadcasting.value && (prevOnline !== nextOnline || prevHlsUrl !== nextHlsUrl)) {
    if (nextOnline) {
      void nextTick(attachPreview)
    } else {
      destroyHls()
    }
  }
}

function connectWs(sessionId = props.detail.id, options: { resetBackoff?: boolean } = {}) {
  if (unmounted || props.detail.id !== sessionId) return
  if (!isWsAllowedStatus(props.detail.status)) {
    closeWs()
    return
  }
  closeWs(false)
  wsManuallyClosed = false
  if (options.resetBackoff) {
    wsReconnectAttempts = 0
  }
  const seq = wsSeq
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  let hostToken = ''
  try {
    hostToken = window.sessionStorage?.getItem('xianlinji.merchant.access') || ''
  } catch {
    hostToken = ''
  }
  const qs = hostToken ? `?token=${encodeURIComponent(hostToken)}` : ''
  const url = `${proto}//${window.location.host}/api/v1/live/sessions/${encodeURIComponent(sessionId)}/ws${qs}`
  try {
    const socket = new WebSocket(url)
    ws = socket
    socket.onopen = () => {
      if (unmounted || socket !== ws || seq !== wsSeq || props.detail.id !== sessionId) return
      wsConnected.value = true
      wsReconnectAttempts = 0
      clearWsHeartbeat()
      wsHeartbeat = window.setInterval(() => {
        const openState = typeof WebSocket !== 'undefined' && typeof WebSocket.OPEN === 'number' ? WebSocket.OPEN : 1
        if (socket === ws && socket.readyState === openState) socket.send('ping')
      }, WS_HEARTBEAT_MS)
    }
    socket.onmessage = (ev) => {
      if (unmounted || socket !== ws || seq !== wsSeq || props.detail.id !== sessionId) return
      try {
        const msg = JSON.parse(ev.data)
        if (!state.value) return
        if (msg.type === 'init' && msg.state && typeof msg.state === 'object') {
          applyPublicSnapshot(msg.state as LivePublicRoomSnapshot)
        } else if (msg.type === 'viewer_count') {
          state.value.viewer_count = msg.viewer_count
          if (typeof msg.viewer_count === 'number') {
            state.value.peak_viewer_count = Math.max(state.value.peak_viewer_count ?? 0, msg.viewer_count)
          }
        } else if (msg.type === 'like') {
          state.value.like_count = msg.like_count
        } else if (msg.type === 'comment' && msg.comment) {
          const exists = state.value.comments.some(c => c.id === msg.comment.id)
          if (!exists) state.value.comments.push(msg.comment)
          if (msg.comment.is_pinned) state.value.pinned_comment = msg.comment
        } else if (msg.type === 'comment_deleted') {
          state.value.comments = state.value.comments.filter(c => c.id !== msg.comment_id)
          if (state.value.pinned_comment?.id === msg.comment_id) state.value.pinned_comment = null
        } else if (msg.type === 'user_muted' && typeof msg.user_id === 'string') {
          if (msg.muted) {
            if (!state.value.muted_user_ids.includes(msg.user_id)) {
              state.value.muted_user_ids = [...state.value.muted_user_ids, msg.user_id]
            }
          } else {
            state.value.muted_user_ids = state.value.muted_user_ids.filter(id => id !== msg.user_id)
          }
        } else if (msg.type === 'order_ticker' && typeof msg.buyer_name === 'string' && typeof msg.product_name === 'string') {
          showOrderTicker({
            buyer_name: msg.buyer_name,
            product_name: msg.product_name,
            quantity: Number(msg.quantity ?? 1),
            session_id: typeof msg.session_id === 'string' ? msg.session_id : undefined,
          })
        } else if (msg.type === 'featured_product') {
          state.value.featured_product_id = msg.featured_product_id
          emit('featuredChanged', msg.featured_product_id)
        } else if (msg.type === 'coupon_pushed') {
          state.value.active_coupon = msg.coupon
          selectedCouponId.value = msg.coupon?.id ?? ''
        } else if (msg.type === 'stream_state' && msg.playback) {
          state.value.stream_online = Boolean(msg.playback.stream_online)
          state.value.playback = msg.playback
          if (!broadcasting.value) {
            if (state.value.stream_online) {
              void nextTick(attachPreview)
            } else {
              destroyHls()
            }
          }
        }
      } catch {
        // Ignore malformed frames
      }
    }
    socket.onerror = () => {
      if (unmounted || socket !== ws || seq !== wsSeq) return
      wsConnected.value = false
    }
    socket.onclose = (ev) => {
      if (socket !== ws || seq !== wsSeq) return
      ws = null
      clearWsHeartbeat()
      wsConnected.value = false
      if (unmounted || wsManuallyClosed || props.detail.id !== sessionId) return
      if (shouldReconnectOnClose(ev)) {
        scheduleWsReconnect(sessionId, seq)
      }
    }
  } catch {
    ws = null
    clearWsHeartbeat()
    wsConnected.value = false
    if (!unmounted && !wsManuallyClosed && seq === wsSeq && props.detail.id === sessionId) {
      scheduleWsReconnect(sessionId, seq)
    }
  }
}

async function loadRoom() {
  const sessionId = props.detail.id
  const seq = ++roomLoadSeq
  loading.value = true
  error.value = ''
  try {
    const data = await merchantApi.liveRoomState(sessionId)
    if (unmounted || seq !== roomLoadSeq || props.detail.id !== sessionId) return
    state.value = data
    selectedCouponId.value = data.active_coupon?.id ?? ''
    connectWs(sessionId, { resetBackoff: true })
    await nextTick()
    if (unmounted || seq !== roomLoadSeq || props.detail.id !== sessionId) return
    void attachPreview()
  } catch (reason) {
    if (unmounted || seq !== roomLoadSeq || props.detail.id !== sessionId) return
    error.value = reason instanceof Error ? reason.message : '无法加载直播中控台'
  } finally {
    if (!unmounted && seq === roomLoadSeq) {
      loading.value = false
    }
  }
}

async function startBrowserBroadcast() {
  const sessionId = props.detail.id
  const whipUrl = state.value?.stream_config.whip_url
  if (!whipUrl) return
  broadcastError.value = ''
  try {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error('当前浏览器不支持摄像头采集，请使用 localhost / HTTPS 或 OBS 推流。')
    }
    const stream = await navigator.mediaDevices.getUserMedia({ video: { width: 720, height: 1280 }, audio: true })
    if (unmounted || props.detail.id !== sessionId) {
      for (const track of stream.getTracks()) track.stop()
      return
    }
    localStream = stream
    broadcasting.value = true
    destroyHls()
    await nextTick()
    if (unmounted || props.detail.id !== sessionId || localStream !== stream) {
      stopBrowserBroadcast()
      return
    }
    if (localCamEl.value) {
      localCamEl.value.srcObject = localStream
      safePlay(localCamEl.value)
    }
    const pc = new RTCPeerConnection()
    peerConn = pc
    for (const track of localStream.getTracks()) pc.addTrack(track, localStream)
    const offer = await pc.createOffer()
    if (unmounted || props.detail.id !== sessionId || peerConn !== pc) {
      pc.close()
      return
    }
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
    if (unmounted || props.detail.id !== sessionId || peerConn !== pc) {
      pc.close()
      return
    }
    const res = await fetch(whipUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/sdp' },
      body: pc.localDescription?.sdp || offer.sdp || '',
    })
    if (unmounted || props.detail.id !== sessionId || peerConn !== pc) {
      pc.close()
      return
    }
    if (!res.ok) throw new Error(`推流服务返回 ${res.status}，请确认 MediaMTX 已启动`)
    const answerSdp = await res.text()
    if (unmounted || props.detail.id !== sessionId || peerConn !== pc) {
      pc.close()
      return
    }
    await pc.setRemoteDescription({ type: 'answer', sdp: answerSdp })
    if (unmounted || props.detail.id !== sessionId || peerConn !== pc) return
    feedback.value = '浏览器摄像头已开始推流（WebRTC WHIP）。'
  } catch (reason) {
    if (unmounted || props.detail.id !== sessionId) return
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
  if (localCamEl.value) {
    localCamEl.value.srcObject = null
  }
  broadcasting.value = false
}

async function rotateKey() {
  const sessionId = props.detail.id
  const ok = await confirmDialog.value?.ask({
    title: '重置直播推流密钥',
    description: '重置后当前正在进行的 OBS / FFmpeg / 浏览器推流将被立即断开，需要重新填写新密钥。确认重置？',
    action: '确认重置',
    destructive: true,
  })
  if (!ok || unmounted || props.detail.id !== sessionId) return
  const seq = ++actionSeq
  actionBusy.value = true
  error.value = ''
  try {
    const cfg = await merchantApi.rotateLiveStreamKey(sessionId)
    if (unmounted || props.detail.id !== sessionId || seq !== actionSeq) return
    if (state.value) state.value.stream_config = cfg
    feedback.value = '推流密钥已更新。'
    pushToast(feedback.value, 'success')
  } catch (reason) {
    if (unmounted || props.detail.id !== sessionId || seq !== actionSeq) return
    error.value = reason instanceof Error ? reason.message : '重置失败'
  } finally {
    if (!unmounted && seq === actionSeq) actionBusy.value = false
  }
}

async function pinProduct(productId: string | null) {
  const sessionId = props.detail.id
  const seq = ++actionSeq
  actionBusy.value = true
  error.value = ''
  try {
    await merchantApi.setLiveFeaturedProduct(sessionId, productId)
    if (unmounted || props.detail.id !== sessionId || seq !== actionSeq) return
    if (state.value) state.value.featured_product_id = productId
    emit('featuredChanged', productId)
    feedback.value = productId ? '已实时切换观众端「正在讲解」商品卡。' : '已取消讲解商品卡。'
    pushToast(feedback.value, 'success')
  } catch (reason) {
    if (unmounted || props.detail.id !== sessionId || seq !== actionSeq) return
    error.value = reason instanceof Error ? reason.message : '切换讲解商品失败'
  } finally {
    if (!unmounted && seq === actionSeq) actionBusy.value = false
  }
}

async function pushCoupon(clear = false) {
  const sessionId = props.detail.id
  const seq = ++actionSeq
  actionBusy.value = true
  error.value = ''
  try {
    const targetId = clear ? null : (selectedCouponId.value || null)
    const res = await merchantApi.pushLiveCoupon(sessionId, targetId)
    if (unmounted || props.detail.id !== sessionId || seq !== actionSeq) return
    if (state.value) state.value.active_coupon = res.active_coupon
    if (clear) selectedCouponId.value = ''
    feedback.value = res.active_coupon ? `已向直播间推送优惠券：${res.active_coupon.title}` : '已撤回直播间优惠券弹窗。'
    pushToast(feedback.value, 'success')
  } catch (reason) {
    if (unmounted || props.detail.id !== sessionId || seq !== actionSeq) return
    error.value = reason instanceof Error ? reason.message : '推送优惠券失败'
  } finally {
    if (!unmounted && seq === actionSeq) actionBusy.value = false
  }
}

async function sendHostComment() {
  const text = commentText.value.trim()
  if (!text) return
  const sessionId = props.detail.id
  const seq = ++actionSeq
  actionBusy.value = true
  error.value = ''
  try {
    await merchantApi.postLiveHostComment(sessionId, text, pinComment.value)
    if (unmounted || props.detail.id !== sessionId || seq !== actionSeq) return
    commentText.value = ''
    pinComment.value = false
  } catch (reason) {
    if (unmounted || props.detail.id !== sessionId || seq !== actionSeq) return
    error.value = reason instanceof Error ? reason.message : '发送弹幕失败'
  } finally {
    if (!unmounted && seq === actionSeq) actionBusy.value = false
  }
}

async function removeComment(comment: LiveCommentItem) {
  const sessionId = props.detail.id
  const seq = ++actionSeq
  actionBusy.value = true
  try {
    await merchantApi.deleteLiveComment(sessionId, comment.id)
    if (unmounted || props.detail.id !== sessionId || seq !== actionSeq) return
  } catch (reason) {
    if (unmounted || props.detail.id !== sessionId || seq !== actionSeq) return
    error.value = reason instanceof Error ? reason.message : '删除失败'
  } finally {
    if (!unmounted && seq === actionSeq) actionBusy.value = false
  }
}

async function toggleMute(userId: string) {
  if (!state.value) return
  const sessionId = props.detail.id
  const seq = ++actionSeq
  const wasMuted = mutedSet.value.has(userId)
  actionBusy.value = true
  try {
    if (wasMuted) {
      await merchantApi.unmuteLiveViewer(sessionId, userId)
      if (unmounted || props.detail.id !== sessionId || seq !== actionSeq || !state.value) return
      state.value.muted_user_ids = state.value.muted_user_ids.filter(id => id !== userId)
      feedback.value = '已解除该观众禁言。'
    } else {
      await merchantApi.muteLiveViewer(sessionId, userId)
      if (unmounted || props.detail.id !== sessionId || seq !== actionSeq || !state.value) return
      if (!state.value.muted_user_ids.includes(userId)) {
        state.value.muted_user_ids = [...state.value.muted_user_ids, userId]
      }
      feedback.value = '已在本场禁言该观众。'
    }
  } catch (reason) {
    if (unmounted || props.detail.id !== sessionId || seq !== actionSeq) return
    error.value = reason instanceof Error ? reason.message : '禁言操作失败'
  } finally {
    if (!unmounted && seq === actionSeq) actionBusy.value = false
  }
}

watch(() => props.detail.id, () => {
  roomLoadSeq += 1
  actionSeq += 1
  actionBusy.value = false
  clearTickerFadeTimer()
  latestTicker.value = null
  tickerFaded.value = false
  stopBrowserBroadcast()
  destroyHls()
  closeWs()
  state.value = null
  error.value = ''
  feedback.value = ''
  broadcastError.value = ''
  selectedCouponId.value = ''
  commentText.value = ''
  pinComment.value = false
  void loadRoom()
})

watch(
  () => [props.detail.id, props.detail.status] as const,
  ([id, status], [prevId, prevStatus]) => {
    if (id !== prevId || status === prevStatus) return
    if (!isWsAllowedStatus(status)) {
      closeWs()
      return
    }
    if (!isWsAllowedStatus(prevStatus) && state.value && !unmounted) {
      connectWs(id, { resetBackoff: true })
    }
  },
)

onMounted(() => { void loadRoom() })
onBeforeUnmount(() => {
  unmounted = true
  roomLoadSeq += 1
  actionSeq += 1
  clearTickerFadeTimer()
  stopBrowserBroadcast()
  destroyHls()
  closeWs()
})
</script>

<template>
  <section class="studio-wrap" aria-label="直播中控台">
    <ActionConfirmDialog ref="confirmDialog" />
    <header class="studio-head">
      <div class="studio-title-row">
        <span class="stream-dot" :class="{ online: streamOnline }" />
        <strong>直播中控台</strong>
        <span class="mode-tag">{{ liveStreamModeLabels[state?.stream_mode || detail.stream_mode || 'self_hosted'] }}</span>
        <span class="ws-pill" :class="{ ok: wsConnected }">{{ wsStatusLabel }}</span>
      </div>
      <div class="studio-stats">
        <span>在线 <strong>{{ state?.viewer_count ?? 0 }}</strong></span>
        <span>点赞 <strong>{{ state?.like_count ?? 0 }}</strong></span>
        <button type="button" class="outline-button" :disabled="loading" @click="loadRoom">刷新</button>
      </div>
    </header>

    <p v-if="error" class="studio-error" role="alert">{{ error }}</p>
    <p v-if="feedback" class="studio-feedback" role="status">{{ feedback }}</p>

    <div v-if="state" class="studio-report-bar" aria-label="本场实时战报">
      <div class="report-title">本场实时战报</div>
      <div class="report-metrics">
        <div class="report-metric">
          <span class="report-label">当前在线</span>
          <strong class="report-value">{{ currentViewers }}</strong>
        </div>
        <div class="report-metric">
          <span class="report-label">峰值在线</span>
          <strong class="report-value">{{ peakViewers }}</strong>
        </div>
        <div class="report-metric">
          <span class="report-label">累计观看</span>
          <strong class="report-value">{{ totalViews }}</strong>
        </div>
        <div class="report-metric">
          <span class="report-label">直播成单</span>
          <strong class="report-value">{{ liveMetrics.orders }}</strong>
        </div>
        <div class="report-metric">
          <span class="report-label">直播成交额</span>
          <strong class="report-value report-value--accent">¥{{ liveMetrics.gross_amount }}</strong>
        </div>
      </div>
    </div>

    <div v-if="latestTicker" class="order-ticker-banner" :class="{ faded: tickerFaded }" role="status" aria-live="polite">
      <span class="ticker-badge">实时成单播报</span>
      <span class="ticker-text">
        <strong>{{ latestTicker.buyer_name }}</strong> 刚刚拍下了 {{ latestTicker.product_name }} × {{ latestTicker.quantity }}
      </span>
    </div>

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
.studio-report-bar {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 8px;
  padding: 10px 12px;
  margin-bottom: 10px;
  border-radius: 10px;
  border: 1px solid #ececf1;
  background: #fff;
  min-width: 0;
  box-sizing: border-box;
}
.report-title {
  flex: none;
  font-size: 12px;
  font-weight: 700;
  color: #3f3f46;
  white-space: nowrap;
}
.report-metrics {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(96px, 1fr));
  gap: 8px 10px;
  min-width: 0;
}
.report-metric {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 6px 8px;
  border-radius: 8px;
  background: #fafafa;
  border: 1px solid #f1f1f4;
  min-width: 0;
}
.report-label {
  font-size: 11px;
  color: #6b7280;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.report-value {
  font-size: 15px;
  font-weight: 700;
  color: #18181b;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.report-value--accent { color: #dc2430; }
.order-ticker-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 11px;
  margin-bottom: 10px;
  border-radius: 8px;
  border: 1px solid #fecdd3;
  background: #fff5f5;
  color: #9f1239;
  font-size: 12px;
  transition: opacity 0.35s ease, background-color 0.35s ease, border-color 0.35s ease;
  min-width: 0;
}
.order-ticker-banner.faded {
  opacity: 0.65;
  background: #f8f8fa;
  border-color: #e4e4e7;
  color: #52525b;
}
.ticker-badge {
  flex: none;
  padding: 1px 6px;
  border-radius: 999px;
  background: #dc2430;
  color: #fff;
  font-size: 10px;
  font-weight: 700;
}
.order-ticker-banner.faded .ticker-badge { background: #71717a; }
.ticker-text {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
@media (max-width: 820px) {
  .studio-report-bar { flex-direction: column; align-items: stretch; gap: 8px; }
  .report-title { border-right: 0; border-bottom: 1px solid #ececf1; padding-right: 0; padding-bottom: 6px; }
  .report-metrics { grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); }
}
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
