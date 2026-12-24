<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { onHide, onLoad, onShareAppMessage, onShareTimeline, onShow, onUnload } from '@dcloudio/uni-app'
import MarketPageHeader from '@/components/MarketPageHeader.vue'
import InviteGateCard from '@/components/InviteGateCard.vue'
import StoreMedia from '@/components/StoreMedia.vue'
import ProductCover from '@/components/ProductCover.vue'
import { CatalogApiError, fetchStore, yuan, type Product, type ProductSpec } from '@/services/api'
import { addToCartDetailed, syncCart } from '@/services/cart'
import { resolveLiveCartAddResult, resolveSheetSpecSelection } from '@/services/product-detail-helpers'
import { fetchMe, isLoggedIn } from '@/services/consumer'
import { useLibraryToggle } from '@/services/consumer-library'
import {
  captureLiveVisit,
  deriveWhepUrl,
  fetchLiveDetail,
  fetchLiveRoomState,
  liveLabels,
  liveRoomWsUrl,
  liveTime,
  postLiveComment,
  resolvePlaybackUrl,
  sendLiveLike,
  type LiveComment,
  type LiveCouponBanner,
  type LiveDetail,
  type LiveOrderTickerEvent,
  type WechatShopEntry,
} from '@/services/live'
import { canRequestWechatSubscribe, requestWechatSubscribe, returnToInbox } from '@/services/notifications'
import { capturePendingInvite, membershipRequiredError, readPendingInvite } from '@/services/membership'
import { claimCampaign } from '@/services/platform-coupons'
import { marketHero, storefrontCover, storefrontPhotos } from '@/services/storefront-media'
import { getWechatLiveRuntime } from '@/services/wechat-live'

type FloatingHeart = { id: number; offset: number; hue: number }

const id = ref('')
const preview = ref(false)
const signedIn = ref(false)
const memberLocked = ref(false)
const memberSuspended = ref(false)
const incomingInvite = ref('')
const inviteGateRef = ref<InstanceType<typeof InviteGateCard> | null>(null)
const detail = ref<LiveDetail | null>(null)
const { saved: followingLive, changing: changingFollow, toggle: toggleFollow, refresh: refreshFollow } = useLibraryToggle('live_follow', () => detail.value?.store_id)
const requestingRemind = ref(false)
const remindGrantedCount = ref(0)
const remindFeedback = ref('')
const remindError = ref(false)
const busy = ref(false)
const error = ref('')
const fromInbox = ref(false)
const inactiveLink = ref(false)
const cover = ref('')
let coverStore = ''
const channelsError = ref('')
const failedShopCards = ref<Record<string, boolean>>({})
const wechat = getWechatLiveRuntime()
let refreshTimer: ReturnType<typeof setInterval> | undefined
let focusProducts = false

// Real-time studio state (dual-mode: self_hosted / cloud_cdn + shared interaction layer)
const streamOnline = ref(false)
const playbackHlsUrl = ref('')
const viewerCount = ref(0)
const likeCount = ref(0)
const comments = ref<LiveComment[]>([])
const pinnedComment = ref<LiveComment | null>(null)
const activeCoupon = ref<LiveCouponBanner | null>(null)
const claimedCoupons = ref<Set<string>>(new Set())
const claimingCoupon = ref(false)
const featuredProductId = ref<string | null>(null)
const featuredProductOverride = ref<Product | null>(null)
const currentUserId = ref<string | null>(null)
const isMuted = ref(false)
const orderTicker = ref<LiveOrderTickerEvent | null>(null)
let orderTickerTimer: ReturnType<typeof setTimeout> | undefined

// Multi-SKU picker sheet inside live room (bound by product ID so refresh updates stock live)
const skuSheetProductId = ref<string | null>(null)
const skuSheetProduct = computed<Product | null>(() => {
  if (!skuSheetProductId.value) return null
  return detail.value?.products.find(p => p.id === skuSheetProductId.value) ?? null
})
const skuSelectedId = ref<string | null>(null)
const skuQty = ref(1)
const skuBusy = ref(false)
const playbackError = ref('')

// Immersive room UI state
const muted = ref(true)
const showBagDrawer = ref(false)
const showCommentBox = ref(false)
const commentDraft = ref('')
const sendingComment = ref(false)
const floatingHearts = ref<FloatingHeart[]>([])
const cleanMode = ref(false)
const noticeExpanded = ref(false)
const noticeDismissed = ref(false)
const featuredDismissedId = ref('')
const showUnmuteHint = ref(true)
let unmuteHintTimer: ReturnType<typeof setTimeout> | undefined
let lastStageTapAt = 0
let singleTapTimer: ReturnType<typeof setTimeout> | undefined
const h5VideoHost = ref<HTMLElement | { $el?: HTMLElement } | null>(null)
const playerReady = ref(false)
let nativeVideoEl: HTMLVideoElement | null = null
let rtcPeer: RTCPeerConnection | null = null
let whepSessionUrl = ''
let whepHasAudio = false
let whepFallbackTimer: ReturnType<typeof setTimeout> | undefined
let attachedHlsUrl = ''
let attachSeq = 0
const chatScrollTop = ref(0)
const studioTopPx = ref(0)
const studioRightPx = ref(12)
const studioTopStyle = computed(() =>
  studioTopPx.value > 0
    ? { top: studioTopPx.value + 'px', right: studioRightPx.value + 'px' }
    : { right: studioRightPx.value + 'px' },
)
const studioNoticesTopPx = ref(58)
const keyboardHeight = ref(0)
const memberGateStyle = computed(() =>
  keyboardHeight.value > 0
    ? { paddingBottom: `${keyboardHeight.value + 12}px` }
    : undefined,
)

// #ifdef MP-WEIXIN
function measureStudioCapsule() {
  const info = typeof uni.getWindowInfo === 'function' ? uni.getWindowInfo() : uni.getSystemInfoSync()
  const capsule = uni.getMenuButtonBoundingClientRect()
  const statusBar = info.statusBarHeight || 20
  if (capsule && capsule.width > 0 && capsule.top >= statusBar) {
    studioTopPx.value = capsule.top
    studioRightPx.value = Math.max(12, info.windowWidth - capsule.left + 8)
    studioNoticesTopPx.value = capsule.bottom + 10
  } else {
    studioTopPx.value = statusBar + 8
    studioRightPx.value = 100
    studioNoticesTopPx.value = statusBar + 56
  }
}
measureStudioCapsule()
// #endif

function onCommentKeyboardChange(event: { detail?: { height?: number } }) {
  keyboardHeight.value = Math.max(0, Number(event?.detail?.height || 0))
}

let heartSeq = 0
let pendingLikes = 0
let likeFlushTimer: ReturnType<typeof setTimeout> | undefined
let wsTask: UniNamespace.SocketTask | null = null
let webSocket: WebSocket | null = null
let wsPingTimer: ReturnType<typeof setInterval> | undefined
let wsReconnectTimer: ReturnType<typeof setTimeout> | undefined
let hlsInstance: { destroy: () => void } | null = null
let pageActive = false

const isWechatChannelsMode = computed(() => {
  if (!detail.value) return false
  return detail.value.stream_mode === 'wechat_channels' || (!detail.value.stream_mode && !!detail.value.wechat_channels)
})

const useImmersiveStudio = computed(() => {
  if (!detail.value || preview.value) return false
  if (detail.value.status === 'ended') return false
  // In self_hosted or cloud_cdn mode (or when H5 has no WeChat Channels runtime), render the immersive room
  return !isWechatChannelsMode.value
})

const resolvedHls = computed(() => resolvePlaybackUrl(playbackHlsUrl.value || detail.value?.playback?.hls_url))

const featuredProduct = computed<Product | null>(() => {
  if (featuredProductOverride.value && featuredProductOverride.value.id === featuredProductId.value) {
    return featuredProductOverride.value
  }
  const targetId = featuredProductId.value || detail.value?.featured_product_id
  if (!targetId) return detail.value?.products[0] ?? null
  return detail.value?.products.find(p => p.id === targetId) ?? detail.value?.products[0] ?? null
})

const showFeaturedCard = computed(() =>
  Boolean(featuredProduct.value && featuredProduct.value.id !== featuredDismissedId.value)
)

const visiblePinnedNotice = computed(() =>
  pinnedComment.value && !noticeDismissed.value ? pinnedComment.value : null
)

const visibleComments = computed(() => {
  const pinned = visiblePinnedNotice.value
  if (!pinned) return comments.value
  const pinnedText = pinned.content.trim()
  return comments.value.filter(c => c.id !== pinned.id && !(c.sender_role === 'merchant' && c.content.trim() === pinnedText))
})

function dismissFeatured() {
  if (featuredProduct.value) featuredDismissedId.value = featuredProduct.value.id
}

function toggleCleanMode() {
  if (showCommentBox.value || showBagDrawer.value) return
  cleanMode.value = !cleanMode.value
}

function onVideoStageTap() {
  if (showCommentBox.value || showBagDrawer.value) return
  const now = Date.now()
  if (now - lastStageTapAt < 260) {
    // Classic Douyin double-tap anywhere on screen to like!
    if (singleTapTimer) { clearTimeout(singleTapTimer); singleTapTimer = undefined }
    lastStageTapAt = 0
    tapLike()
    return
  }
  lastStageTapAt = now
  if (singleTapTimer) clearTimeout(singleTapTimer)
  singleTapTimer = setTimeout(() => {
    singleTapTimer = undefined
    toggleCleanMode()
  }, 260)
}

function splitPriceParts(price: number | string): { int: string; dec: string } {
  const full = yuan(price)
  const dot = full.indexOf('.')
  if (dot < 0) return { int: full, dec: '.00' }
  return { int: full.slice(0, dot), dec: full.slice(dot) }
}

const recentTwoComments = computed(() => visibleComments.value.slice(-2))

const hasExplicitFeaturedProduct = computed(() => {
  const targetId = featuredProductId.value || detail.value?.featured_product_id
  return Boolean(targetId && featuredProduct.value && featuredProduct.value.id === targetId)
})

const featuredHasMultiSpecs = computed(() =>
  Boolean(featuredProduct.value?.specs?.some(s => s.is_active))
)

const showStreamFallback = computed(() =>
  !memberLocked.value && (!streamOnline.value || !resolvedHls.value || Boolean(playbackError.value))
)

const streamFallbackTitle = computed(() => {
  if (playbackError.value) return '直播画面加载异常'
  if (streamOnline.value && !resolvedHls.value) return '暂未获取到播放地址'
  return detail.value?.status === 'scheduled' ? '直播即将开始' : '等待主播画面接入'
})

const streamFallbackSub = computed(() => {
  if (playbackError.value) return playbackError.value
  if (streamOnline.value && !resolvedHls.value) return '主播端可能正在切流，请点下方重新连接'
  return '本场商品和互动已开启，画面断流可点下方重试'
})

function onMpVideoError() {
  if (streamOnline.value) playbackError.value = '直播画面播放中断，请点击下方重新连接'
}

async function retryStream() {
  if (!id.value) return
  playbackError.value = ''
  destroyHls()
  await load(false)
  void attachH5Video()
}

function scheduleUnmuteHintAutoHide() {
  if (unmuteHintTimer) clearTimeout(unmuteHintTimer)
  showUnmuteHint.value = true
  unmuteHintTimer = setTimeout(() => {
    showUnmuteHint.value = false
  }, 6000)
}

const liveActions = { watch: '进入视频号直播', notice: '查看视频号直播预告', profile: '查看视频号主页' }
const liveAction = computed<keyof typeof liveActions | null>(() => {
  if (!detail.value?.wechat_channels || !wechat) return null
  if (detail.value.status === 'live' && wechat.openChannelsLive) return 'watch'
  if (detail.value.status === 'scheduled' && wechat.openChannelsLiveNoticeInfo) return 'notice'
  return wechat.openChannelsUserProfile ? 'profile' : null
})

const shopProducts = computed(() => {
  const entries = new Map<string, WechatShopEntry>()
  for (const product of detail.value?.products ?? []) {
    const entry = product.wechat_shop
    if (entry) entries.set(entry.shop_appid + ':' + entry.shop_product_id, entry)
  }
  return [...entries].map(([key, entry]) => ({ key, ...entry }))
})

const showLiveRemindEntry = computed(() =>
  canRequestWechatSubscribe(['live_started'])
  && signedIn.value
  && followingLive.value
  && !preview.value
  && detail.value?.status === 'scheduled'
)

const liveRemindButtonLabel = computed(() => {
  if (requestingRemind.value) return '授权中…'
  if (remindGrantedCount.value > 0) return '已授权开播提醒'
  return '开播提醒'
})

function resetLiveRemindState() {
  remindGrantedCount.value = 0
  remindFeedback.value = ''
  remindError.value = false
}

async function requestLiveRemind() {
  if (!showLiveRemindEntry.value || requestingRemind.value || remindGrantedCount.value > 0) return
  if (!isLoggedIn()) {
    signedIn.value = false
    return
  }
  requestingRemind.value = true
  remindFeedback.value = ''
  remindError.value = false
  try {
    const granted = await requestWechatSubscribe(['live_started'])
    if (granted > 0) {
      remindGrantedCount.value += granted
      remindFeedback.value = '已保存本次开播提醒授权'
      uni.showToast({ title: '已授权开播提醒', icon: 'success' })
    } else {
      remindError.value = true
      remindFeedback.value = '未完成授权，未保存提醒资格'
      uni.showToast({ title: '未完成开播提醒授权', icon: 'none' })
    }
  } finally {
    requestingRemind.value = false
  }
}

function formatCouponSummary(c: LiveCouponBanner): string {
  const min = (c.minimum_cents / 100).toFixed(0)
  if (c.discount_bps) {
    const fold = (c.discount_bps / 1000).toFixed(1).replace(/\.0$/, '')
    return `满${min}享${fold}折`
  }
  return `满${min}减${(c.discount_cents / 100).toFixed(0)}`
}

function formatShortPrice(price: number | string): string {
  const text = yuan(price)
  return text.endsWith('.00') ? text.slice(0, -3) : text.replace(/(\.\d)0$/, '$1')
}

function sdpHasActiveAudio(sdp: string): boolean {
  const sections = sdp.split(/\r?\nm=/)
  for (const section of sections.slice(1)) {
    if (!section.startsWith('audio ')) continue
    const port = section.split(/\s+/)[1]
    if (port === '0') return false
    if (/^a=inactive\b/m.test(section) || /^a=recvonly\b/m.test(section)) return false
    // MediaMTX emits a dummy PCMU/8000 sendonly track with 0 packets when skipping RTMP AAC;
    // only treat WebRTC audio as active when Opus (real WebRTC/WHIP audio) is negotiated.
    return /^a=rtpmap:\d+\s+opus\//mi.test(section)
  }
  return false
}

function closeWhepPeer() {
  whepHasAudio = false
  if (whepFallbackTimer) {
    clearTimeout(whepFallbackTimer)
    whepFallbackTimer = undefined
  }
  if (rtcPeer) {
    try {
      rtcPeer.ontrack = null
      rtcPeer.oniceconnectionstatechange = null
      rtcPeer.onconnectionstatechange = null
      rtcPeer.close()
    } catch {}
    rtcPeer = null
  }
  if (whepSessionUrl) {
    const teardownUrl = whepSessionUrl
    whepSessionUrl = ''
    try { void fetch(teardownUrl, { method: 'DELETE' }).catch(() => {}) } catch {}
  }
}

function destroyHls() {
  attachSeq += 1
  closeWhepPeer()
  if (hlsInstance) {
    try { hlsInstance.destroy() } catch {}
    hlsInstance = null
  }
  // #ifdef H5
  if (nativeVideoEl) {
    try {
      nativeVideoEl.pause()
      nativeVideoEl.srcObject = null
      nativeVideoEl.removeAttribute('src')
      nativeVideoEl.load()
      nativeVideoEl.remove()
    } catch {}
    nativeVideoEl = null
  }
  attachedHlsUrl = ''
  // #endif
  playerReady.value = false
}

function createFreshNativeVideo(hostEl: HTMLElement): HTMLVideoElement {
  const video = document.createElement('video')
  video.className = 'studio-video'
  video.playsInline = true
  video.defaultMuted = muted.value
  video.setAttribute('playsinline', '')
  video.setAttribute('webkit-playsinline', '')
  video.setAttribute('x5-video-player-type', 'h5')
  video.setAttribute('autoplay', '')
  if (muted.value) video.setAttribute('muted', '')
  video.autoplay = true
  video.muted = muted.value
  video.volume = 1
  video.controls = false
  video.style.cssText = 'width:100%;height:100%;object-fit:cover;display:block;background:#000;'
  video.addEventListener('playing', () => { playerReady.value = true; playbackError.value = '' })
  video.addEventListener('loadeddata', () => { playerReady.value = true; playbackError.value = '' })
  video.addEventListener('error', () => {
    if (pageActive && streamOnline.value && nativeVideoEl === video) {
      playbackError.value = '直播画面加载失败，请点击下方重新连接'
    }
  })
  video.addEventListener('canplay', () => {
    if (pageActive && streamOnline.value && video.paused) void video.play().catch(() => {})
  })
  hostEl.innerHTML = ''
  hostEl.appendChild(video)
  nativeVideoEl = video
  return video
}

async function startHlsPlayback(hostEl: HTMLElement, src: string, seq: number) {
  // #ifdef H5
  if (seq !== attachSeq) return
  closeWhepPeer()
  // Always mount a brand-new <video> element when switching from WebRTC srcObject to HLS src (avoids iOS Safari WebKit pipeline lockup).
  const video = createFreshNativeVideo(hostEl)

  const tryNativeHls = () => {
    if (seq !== attachSeq || nativeVideoEl !== video) return
    video.src = src
    video.load()
    playerReady.value = true
    void video.play().catch(() => {})
  }

  // Prefer Apple native AVPlayer HLS on iOS/macOS Safari (avoids iOS 17/18 ManagedMediaSource stalls).
  if (video.canPlayType('application/vnd.apple.mpegurl')) {
    tryNativeHls()
    return
  }

  try {
    const mod = await import('hls.js')
    if (seq !== attachSeq || nativeVideoEl !== video) return
    const Hls = mod.default
    if (Hls.isSupported()) {
      const ptMatch = src.match(/[?&]pt=([^&]+)/)
      const playTokenParam = ptMatch ? ptMatch[1] : ''
      const hls = new Hls({
        lowLatencyMode: false,
        liveSyncDurationCount: 3,
        liveMaxLatencyDurationCount: 7,
        maxBufferLength: 15,
        backBufferLength: 10,
        maxBufferHole: 1.0,
        nudgeMaxRetry: 10,
        enableWorker: true,
        xhrSetup: playTokenParam
          ? (xhr: XMLHttpRequest, url: string) => {
              if (!/[?&]pt=/.test(url)) {
                const sep = url.includes('?') ? '&' : '?'
                xhr.open('GET', `${url}${sep}pt=${playTokenParam}`, true)
              }
            }
          : undefined,
      })
      hlsInstance = hls
      hls.loadSource(src)
      hls.attachMedia(video)
      hls.on(Hls.Events.MANIFEST_PARSED, () => {
        if (seq !== attachSeq) return
        playerReady.value = true
        playbackError.value = ''
        void video.play().catch(() => {})
      })
      let hlsNetworkRetries = 0
      hls.on(Hls.Events.ERROR, (_ev, data) => {
        if (!data.fatal || seq !== attachSeq) return
        if (data.type === Hls.ErrorTypes.NETWORK_ERROR && hlsNetworkRetries < 2) {
          hlsNetworkRetries += 1
          setTimeout(() => { if (pageActive && streamOnline.value && seq === attachSeq) hls.startLoad() }, 1500)
        } else if (data.type === Hls.ErrorTypes.MEDIA_ERROR) {
          hls.recoverMediaError()
        } else {
          playbackError.value = '直播流连接中断，请点击下方重新连接'
        }
      })
    } else {
      tryNativeHls()
    }
  } catch {
    tryNativeHls()
  }
  // #endif
}

async function attachH5Video() {
  // #ifdef H5
  const src = resolvedHls.value
  if (!src || !streamOnline.value || !useImmersiveStudio.value) {
    destroyHls()
    return
  }
  if (attachedHlsUrl === src && nativeVideoEl && nativeVideoEl.isConnected) {
    nativeVideoEl.muted = muted.value
    void nativeVideoEl.play().catch(() => {})
    return
  }
  destroyHls()
  await nextTick()
  const host = h5VideoHost.value
  const hostEl = host && typeof host === 'object' && '$el' in host && host.$el
    ? host.$el
    : (host instanceof HTMLElement ? host : null)
  if (!hostEl) return

  const video = createFreshNativeVideo(hostEl)
  attachedHlsUrl = src

  const seq = ++attachSeq
  const whepUrl = deriveWhepUrl(src)

  // Try sub-second WebRTC WHEP first on self_hosted streams; auto-fallback to 3-segment MPEG-TS HLS if UDP/ICE is unavailable OR stream has no WebRTC audio (RTMP AAC).
  if (whepUrl && typeof RTCPeerConnection !== 'undefined') {
    let fellBack = false
    let whepPlaying = false
    const fallbackToHls = () => {
      if (fellBack || seq !== attachSeq) return
      fellBack = true
      void startHlsPlayback(hostEl, src, seq)
    }

    try {
      const pc = new RTCPeerConnection({ iceServers: [] })
      rtcPeer = pc
      const remoteStream = new MediaStream()
      pc.addTransceiver('video', { direction: 'recvonly' })
      pc.addTransceiver('audio', { direction: 'recvonly' })

      pc.ontrack = (ev) => {
        if (seq !== attachSeq || fellBack) return
        remoteStream.addTrack(ev.track)
        if (video.srcObject !== remoteStream) {
          video.srcObject = remoteStream
        }
        void video.play().catch(() => {})
      }

      const markWhepReady = () => {
        if (seq !== attachSeq || fellBack || !video.srcObject) return
        whepPlaying = true
        playerReady.value = true
        if (whepFallbackTimer) {
          clearTimeout(whepFallbackTimer)
          whepFallbackTimer = undefined
        }
      }
      video.addEventListener('playing', markWhepReady, { once: true })
      video.addEventListener('loadeddata', markWhepReady, { once: true })

      pc.oniceconnectionstatechange = () => {
        if (seq !== attachSeq || fellBack) return
        const st = pc.iceConnectionState
        if (st === 'failed' || (st === 'disconnected' && !whepPlaying)) {
          fallbackToHls()
        }
      }
      pc.onconnectionstatechange = () => {
        if (seq !== attachSeq || fellBack) return
        if (pc.connectionState === 'failed') fallbackToHls()
      }

      const offer = await pc.createOffer()
      if (seq !== attachSeq || fellBack) return
      await pc.setLocalDescription(offer)

      await new Promise<void>(resolve => {
        if (pc.iceGatheringState === 'complete') { resolve(); return }
        const timer = setTimeout(resolve, 450)
        pc.addEventListener('icegatheringstatechange', () => {
          if (pc.iceGatheringState === 'complete') { clearTimeout(timer); resolve() }
        })
      })
      if (seq !== attachSeq || fellBack || !pc.localDescription?.sdp) return

      const res = await fetch(whepUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/sdp' },
        body: pc.localDescription.sdp,
      })
      if (seq !== attachSeq || fellBack) return
      if (!res.ok) {
        fallbackToHls()
        return
      }
      const loc = res.headers.get('Location')
      if (loc) whepSessionUrl = loc
      const answerSdp = await res.text()
      if (seq !== attachSeq || fellBack) return
      whepHasAudio = sdpHasActiveAudio(answerSdp)
      // RTMP AAC streams have no WebRTC audio track (m=audio 0); switch to a fresh MPEG-TS HLS <video> so live shopping audio always works cleanly.
      if (!whepHasAudio) {
        fallbackToHls()
        return
      }
      await pc.setRemoteDescription({ type: 'answer', sdp: answerSdp })

      whepFallbackTimer = setTimeout(() => {
        if (seq === attachSeq && !whepPlaying) fallbackToHls()
      }, 2500)
      return
    } catch {
      fallbackToHls()
      return
    }
  }

  await startHlsPlayback(hostEl, src, seq)
  // #endif
}

function toggleMute() {
  muted.value = !muted.value
  if (!muted.value) showUnmuteHint.value = false
  // #ifdef H5
  if (nativeVideoEl) {
    nativeVideoEl.muted = muted.value
    nativeVideoEl.volume = 1
    if (muted.value) nativeVideoEl.setAttribute('muted', '')
    else nativeVideoEl.removeAttribute('muted')
    void nativeVideoEl.play().catch(() => {})
  }
  // #endif
}

function scrollChatBottom() {
  chatScrollTop.value = comments.value.length * 120 + Date.now() % 10
}

function applyWsMessage(raw: string) {
  try {
    const msg = JSON.parse(raw)
    const currentSessionId = id.value
    if (!currentSessionId || !msg || typeof msg !== 'object') return
    if (msg.session_id !== undefined && msg.session_id !== null && String(msg.session_id) !== currentSessionId) return
    if (msg.type === 'init' && msg.state) {
      const s = msg.state
      if (s.session_id !== undefined && s.session_id !== null && String(s.session_id) !== currentSessionId) return
      const nextFeaturedId = typeof s.featured_product_id === 'string' && s.featured_product_id ? s.featured_product_id : null
      const nextStatus = s.status === 'scheduled' || s.status === 'live' || s.status === 'ended' ? s.status : null
      if (detail.value && detail.value.id === currentSessionId) {
        if (nextStatus) detail.value.status = nextStatus
        detail.value.featured_product_id = nextFeaturedId
      }
      streamOnline.value = Boolean(s.stream_online)
      playbackHlsUrl.value = s.playback?.hls_url || ''
      viewerCount.value = Number(s.viewer_count || 0)
      likeCount.value = Number(s.like_count || 0)
      featuredProductId.value = nextFeaturedId
      featuredProductOverride.value = s.featured_product || null
      activeCoupon.value = s.active_coupon || null
      pinnedComment.value = s.pinned_comment || null
      comments.value = Array.isArray(s.comments) ? s.comments : []
      isMuted.value = Boolean(s.muted)
      scrollChatBottom()
      void attachH5Video()
    } else if (msg.type === 'access_revoked') {
      closeRoomWs()
      destroyHls()
      memberLocked.value = true
      streamOnline.value = false
      uni.showToast({ title: String(msg.reason || '观看权限已变更，请重新验证会员资格'), icon: 'none', duration: 2800 })
    } else if (msg.type === 'viewer_count') {
      viewerCount.value = Number(msg.viewer_count || 0)
    } else if (msg.type === 'like') {
      likeCount.value = Number(msg.like_count || 0)
    } else if (msg.type === 'user_muted') {
      if (currentUserId.value && String(msg.user_id) === currentUserId.value) {
        isMuted.value = Boolean(msg.muted)
        if (isMuted.value) {
          showCommentBox.value = false
          uni.showToast({ title: '您已在本场直播中被禁言', icon: 'none' })
        } else {
          uni.showToast({ title: '主播已解除您的禁言', icon: 'none' })
        }
      }
    } else if (msg.type === 'order_ticker' && msg.product_name) {
      orderTicker.value = {
        buyer_name: String(msg.buyer_name || '邻里成员'),
        product_name: String(msg.product_name),
        quantity: Number(msg.quantity || 1),
      }
      if (orderTickerTimer) clearTimeout(orderTickerTimer)
      orderTickerTimer = setTimeout(() => {
        orderTicker.value = null
      }, 4500)
    } else if (msg.type === 'comment' && msg.comment) {
      if (!comments.value.some(c => c.id === msg.comment.id)) {
        comments.value = [...comments.value.slice(-79), msg.comment]
        scrollChatBottom()
      }
      if (msg.comment.is_pinned) pinnedComment.value = msg.comment
    } else if (msg.type === 'comment_deleted') {
      comments.value = comments.value.filter(c => c.id !== msg.comment_id)
      if (pinnedComment.value?.id === msg.comment_id) pinnedComment.value = null
    } else if (msg.type === 'featured_product') {
      featuredProductId.value = msg.featured_product_id || null
      featuredProductOverride.value = msg.product || null
      if (detail.value && detail.value.id === currentSessionId) detail.value.featured_product_id = msg.featured_product_id || null
    } else if (msg.type === 'coupon_pushed') {
      activeCoupon.value = msg.coupon || null
    } else if (msg.type === 'stream_state' && msg.playback) {
      const wasOnline = streamOnline.value
      streamOnline.value = Boolean(msg.playback.stream_online)
      playbackHlsUrl.value = msg.playback.hls_url || playbackHlsUrl.value
      if (streamOnline.value && !wasOnline) void attachH5Video()
      if (!streamOnline.value) destroyHls()
    } else if (msg.type === 'session_ended') {
      streamOnline.value = false
      destroyHls()
      if (detail.value && detail.value.id === currentSessionId) detail.value.status = 'ended'
    }
  } catch {
    // Ignore malformed WS payloads
  }
}

function closeRoomWs() {
  if (wsPingTimer) clearInterval(wsPingTimer)
  wsPingTimer = undefined
  if (wsReconnectTimer) clearTimeout(wsReconnectTimer)
  wsReconnectTimer = undefined
  if (webSocket) {
    webSocket.onclose = null
    webSocket.close()
    webSocket = null
  }
  if (wsTask) {
    try { wsTask.close({}) } catch {}
    wsTask = null
  }
}

function connectRoomWs() {
  closeRoomWs()
  if (!id.value || !pageActive || memberLocked.value) return
  const url = liveRoomWsUrl(id.value)
  // #ifdef H5
  if (typeof WebSocket !== 'undefined') {
    const sock = new WebSocket(url)
    webSocket = sock
    sock.onopen = () => {
      wsPingTimer = setInterval(() => {
        if (sock.readyState === WebSocket.OPEN) sock.send('ping')
      }, 20000)
    }
    sock.onmessage = ev => { if (typeof ev.data === 'string') applyWsMessage(ev.data) }
    sock.onclose = ev => {
      if (ev?.code === 4403) {
        closeRoomWs()
        destroyHls()
        memberLocked.value = true
        streamOnline.value = false
        uni.showToast({ title: '观看权限已变更，请重新验证会员资格', icon: 'none', duration: 2800 })
        return
      }
      if (pageActive && !memberLocked.value && detail.value?.status !== 'ended') {
        wsReconnectTimer = setTimeout(connectRoomWs, 3000)
      }
    }
    return
  }
  // #endif
  const task = uni.connectSocket({ url, complete: () => {} })
  wsTask = task
  task.onOpen(() => {
    wsPingTimer = setInterval(() => {
      try { task.send({ data: 'ping' }) } catch {}
    }, 20000)
  })
  task.onMessage(res => { if (typeof res.data === 'string') applyWsMessage(res.data) })
  task.onClose(res => {
    if (res?.code === 4403) {
      closeRoomWs()
      destroyHls()
      memberLocked.value = true
      streamOnline.value = false
      uni.showToast({ title: '观看权限已变更，请重新验证会员资格', icon: 'none', duration: 2800 })
      return
    }
    if (pageActive && !memberLocked.value && detail.value?.status !== 'ended') {
      wsReconnectTimer = setTimeout(connectRoomWs, 3000)
    }
  })
}

async function load(refresh = false) {
  if (busy.value || !id.value) return false
  busy.value = true
  error.value = ''
  inactiveLink.value = false
  try {
    const loaded = await fetchLiveDetail(id.value, preview.value)
    detail.value = loaded
    featuredProductId.value = loaded.featured_product_id
    streamOnline.value = Boolean(loaded.stream_online)
    const nextHls = loaded.playback?.hls_url || ''
    const nextBase = nextHls.split('?')[0]
    const prevBase = playbackHlsUrl.value.split('?')[0]
    if (!refresh || !playbackHlsUrl.value || nextBase !== prevBase) {
      playbackHlsUrl.value = nextHls
    }
    const serverLikes = Number(loaded.like_count ?? 0)
    likeCount.value = refresh ? Math.max(likeCount.value, serverLikes) : serverLikes
    if (!refresh || (!webSocket && !wsTask)) {
      viewerCount.value = Number(loaded.viewer_count ?? viewerCount.value)
    }
    if (loaded.status === 'ended') {
      closeRoomWs()
    }
    if (loaded.active_coupon !== undefined) activeCoupon.value = loaded.active_coupon
    const lockedByServer = Boolean(loaded.member_locked) && !preview.value
    memberLocked.value = lockedByServer
    if (lockedByServer) {
      closeRoomWs()
      destroyHls()
    }
    const storeId = loaded.store_id
    if (coverStore !== storeId) {
      coverStore = storeId
      void fetchStore(storeId).then(store => { if (coverStore === storeId) cover.value = storefrontCover(store) }).catch(() => {})
    }
    if (!refresh) {
      if (!preview.value && !lockedByServer) {
        void refreshFollow()
        if (isLoggedIn()) {
          void fetchMe().then(me => { currentUserId.value = me?.id || null }).catch(() => {})
        }
        void fetchLiveRoomState(id.value).then(state => {
          memberLocked.value = false
          memberSuspended.value = false
          isMuted.value = Boolean(state.muted)
          streamOnline.value = Boolean(state.stream_online)
          playbackHlsUrl.value = state.playback?.hls_url || playbackHlsUrl.value
          viewerCount.value = Math.max(viewerCount.value, Number(state.viewer_count || 0))
          likeCount.value = Math.max(likeCount.value, Number(state.like_count || 0))
          featuredProductId.value = state.featured_product_id
          featuredProductOverride.value = state.featured_product
          activeCoupon.value = state.active_coupon
          pinnedComment.value = state.pinned_comment
          comments.value = state.comments
          scrollChatBottom()
          void attachH5Video()
        }).catch(reason => {
          const gate = membershipRequiredError(reason)
          if (gate.blocked) {
            memberLocked.value = true
            memberSuspended.value = gate.suspended
            closeRoomWs()
            destroyHls()
          }
        })
      }
      channelsError.value = ''
      failedShopCards.value = {}
      if (focusProducts) {
        focusProducts = false
        if (useImmersiveStudio.value) {
          showBagDrawer.value = true
        } else {
          await nextTick()
          uni.pageScrollTo({ selector: shopProducts.value.length ? '#live-shop-products' : '#live-local-products', duration: 220 })
        }
      }
    }
    return true
  } catch (reason) {
    detail.value = null
    inactiveLink.value = reason instanceof CatalogApiError && [404, 422].includes(reason.status)
    error.value = inactiveLink.value ? '该场次暂不可查看，可返回消息或浏览其他直播。'
      : reason instanceof Error ? reason.message : '读取场次失败'
    return false
  } finally {
    signedIn.value = isLoggedIn()
    busy.value = false
  }
}

function goBack() {
  const pages = getCurrentPages()
  if (pages.length > 1) uni.navigateBack()
  else uni.reLaunch({ url: '/pages/live/index' })
}

function previewLogin() {
  uni.navigateTo({ url: '/pages/auth/login' })
}

async function copyTesterId() {
  try {
    const profile = await fetchMe()
    uni.setClipboardData({ data: profile.id })
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '无法读取账号编号'
  }
}

async function openChannels(profileOnly = false) {
  if (!(await load(true))) return
  const action = profileOnly ? 'profile' : liveAction.value
  const entry = detail.value?.wechat_channels
  if (!action || !entry || !wechat) return
  channelsError.value = ''
  const options = {
    finderUserName: entry.finder_id,
    fail: (failure: { errMsg?: string }) => {
      if (failure.errMsg?.toLowerCase().includes('cancel')) return
      channelsError.value = action === 'watch'
        ? '暂时无法进入直播。请确认视频号已开播后重试。'
        : '暂时无法打开视频号入口。'
    },
  }
  if (action === 'watch') {
    wechat.openChannelsLive?.({
      ...options, ...(entry.feed_id && entry.nonce_id ? { feedId: entry.feed_id, nonceId: entry.nonce_id } : {}),
    })
  } else if (action === 'notice') {
    wechat.openChannelsLiveNoticeInfo?.(options)
  } else {
    wechat.openChannelsUserProfile?.(options)
  }
}

function openProduct(productId: string) {
  const source = detail.value?.status === 'live' ? '&live=' + encodeURIComponent(id.value) : ''
  if (detail.value?.status === 'live') void captureLiveVisit(id.value, productId)
  uni.navigateTo({ url: '/pages/product/detail?id=' + encodeURIComponent(productId) + source })
}

const activeSpecsForSheet = computed<ProductSpec[]>(() =>
  (skuSheetProduct.value?.specs || []).filter(s => s.is_active)
)

const sheetSpecState = computed(() =>
  resolveSheetSpecSelection(skuSheetProduct.value?.specs || [], skuSelectedId.value)
)

const selectedSheetSpec = computed<ProductSpec | null>(() => sheetSpecState.value.selected)

const skuConfirmLabel = computed(() => {
  if (skuBusy.value) return '加入中…'
  if (sheetSpecState.value.invalidReason === 'unavailable') return '请重选规格'
  if (sheetSpecState.value.invalidReason === 'soldout') return '该规格已售罄'
  if (!selectedSheetSpec.value) return '请先选择规格'
  return '加入菜篮'
})

function openSkuProductDetail() {
  const pid = skuSheetProduct.value?.id
  skuSheetProductId.value = null
  if (pid) openProduct(pid)
}

function openLocalPickupFromLive() {
  showBagDrawer.value = false
  uni.navigateTo({ url: '/pages/club/local?tab=pickup' })
}

async function quickAddCart(product: Product) {
  const activeSpecs = (product.specs || []).filter(s => s.is_active)
  if (activeSpecs.length > 0) {
    skuSheetProductId.value = product.id
    const firstInStock = activeSpecs.find(s => s.stock_quantity > 0) ?? activeSpecs[0]
    skuSelectedId.value = firstInStock?.id ?? null
    skuQty.value = 1
    return
  }
  if (!product.stock_quantity) {
    uni.showToast({ title: '该商品暂时售罄', icon: 'none' })
    return
  }
  if (detail.value?.status === 'live') void captureLiveVisit(id.value, product.id)
  try {
    if (isLoggedIn()) await syncCart()
    const result = await addToCartDetailed(product, 1)
    const outcome = resolveLiveCartAddResult({
      requested: result.requested,
      added: result.added,
      unitLabel: product.unit || '件',
    })
    if (outcome.shouldRefresh) await load(true)
    uni.showToast({ title: outcome.toastTitle, icon: outcome.ok ? 'success' : 'none', duration: outcome.ok ? 1500 : 2200 })
  } catch (reason) {
    uni.showToast({ title: reason instanceof Error ? reason.message : '加入菜篮子失败', icon: 'none' })
  }
}

async function confirmSkuAddCart() {
  const prod = skuSheetProduct.value
  const spec = selectedSheetSpec.value
  if (!prod || skuBusy.value) return
  if (!spec || sheetSpecState.value.invalidReason === 'unavailable') {
    uni.showToast({ title: '原选规格已失效，请重新选择规格', icon: 'none' })
    return
  }
  if (spec.stock_quantity < 1) {
    uni.showToast({ title: '该规格暂时售罄，请切换其他规格', icon: 'none' })
    return
  }
  skuBusy.value = true
  if (detail.value?.status === 'live') void captureLiveVisit(id.value, prod.id)
  try {
    if (isLoggedIn()) await syncCart()
    const qty = Math.max(1, skuQty.value)
    const result = await addToCartDetailed(prod, qty, spec.id)
    const outcome = resolveLiveCartAddResult({
      requested: result.requested,
      added: result.added,
      specLabel: spec.label,
      unitLabel: spec.unit || prod.unit || '件',
    })
    if (outcome.closeSheet) skuSheetProductId.value = null
    if (outcome.shouldRefresh) {
      await load(true)
      const latestSpec = selectedSheetSpec.value
      if (latestSpec && latestSpec.stock_quantity > 0 && skuQty.value > latestSpec.stock_quantity) {
        skuQty.value = latestSpec.stock_quantity
      }
    }
    uni.showToast({ title: outcome.toastTitle, icon: outcome.ok ? 'success' : 'none', duration: outcome.ok ? 1500 : 2200 })
  } catch (reason) {
    uni.showToast({ title: reason instanceof Error ? reason.message : '加入菜篮子失败', icon: 'none' })
  } finally {
    skuBusy.value = false
  }
}

async function claimLiveCoupon() {
  const c = activeCoupon.value
  if (!c || claimingCoupon.value || claimedCoupons.value.has(c.id)) return
  if (!isLoggedIn()) {
    uni.navigateTo({ url: '/pages/auth/login' })
    return
  }
  claimingCoupon.value = true
  try {
    await claimCampaign(c.id)
    claimedCoupons.value = new Set([...claimedCoupons.value, c.id])
    uni.showToast({ title: '领券成功，下单自动抵扣', icon: 'success' })
  } catch (reason) {
    const msg = reason instanceof Error ? reason.message : '领券失败'
    if (msg.includes('已领')) {
      claimedCoupons.value = new Set([...claimedCoupons.value, c.id])
    }
    uni.showToast({ title: msg, icon: 'none' })
  } finally {
    claimingCoupon.value = false
  }
}

function openCommentInput() {
  if (isMuted.value) {
    uni.showToast({ title: '您已在本场直播中被禁言', icon: 'none' })
    return
  }
  if (!isLoggedIn()) {
    uni.showModal({
      title: '登录后发弹幕',
      content: '登录后即可与主播实时互动并领取直播间专享券。',
      confirmText: '去登录',
      success: res => { if (res.confirm) uni.navigateTo({ url: '/pages/auth/login' }) },
    })
    return
  }
  showCommentBox.value = true
}

async function submitComment() {
  const text = commentDraft.value.trim()
  if (!text || sendingComment.value || !id.value) return
  sendingComment.value = true
  try {
    const created = await postLiveComment(id.value, text)
    if (!comments.value.some(c => c.id === created.id)) {
      comments.value = [...comments.value.slice(-79), created]
      scrollChatBottom()
    }
    commentDraft.value = ''
    showCommentBox.value = false
  } catch (reason) {
    uni.showToast({ title: reason instanceof Error ? reason.message : '弹幕发送失败', icon: 'none' })
  } finally {
    sendingComment.value = false
  }
}

function tapLike() {
  likeCount.value += 1
  pendingLikes += 1
  const heartId = ++heartSeq
  floatingHearts.value = [
    ...floatingHearts.value.slice(-10),
    { id: heartId, offset: Math.round((Math.random() - 0.5) * 44), hue: Math.round((Math.random() - 0.5) * 20) },
  ]
  setTimeout(() => {
    floatingHearts.value = floatingHearts.value.filter(h => h.id !== heartId)
  }, 1100)
  if (!likeFlushTimer) {
    likeFlushTimer = setTimeout(() => {
      const batch = pendingLikes
      pendingLikes = 0
      likeFlushTimer = undefined
      if (batch > 0 && id.value) {
        void sendLiveLike(id.value, batch).then(r => {
          if (r.like_count > likeCount.value) likeCount.value = r.like_count
        }).catch(() => {})
      }
    }, 500)
  }
}

function copyShare() {
  // #ifdef H5
  if (typeof window !== 'undefined' && window.location) {
    uni.setClipboardData({
      data: window.location.href,
      success: () => uni.showToast({ title: '直播链接已复制', icon: 'none' }),
    })
  }
  // #endif
}

function browseLive() { uni.redirectTo({ url: '/pages/live/index' }) }

function stopRefresh() {
  if (refreshTimer !== undefined) clearInterval(refreshTimer)
  refreshTimer = undefined
}

watch([useImmersiveStudio, streamOnline, resolvedHls, memberLocked], ([active, online, src, locked]) => {
  if (active && online && src && !locked) void attachH5Video()
  else destroyHls()
})

function onInviteActivated() {
  memberLocked.value = false
  memberSuspended.value = false
  void load().then(ok => {
    if (ok && !preview.value && !memberLocked.value && detail.value?.status !== 'ended') connectRoomWs()
  })
}

watch(() => pinnedComment.value?.id, (nextId, prevId) => {
  if (nextId && nextId !== prevId) {
    noticeDismissed.value = false
    noticeExpanded.value = false
  }
})

watch(featuredProductId, (nextId, prevId) => {
  if (nextId && nextId !== prevId) {
    featuredDismissedId.value = ''
  }
})

watch(streamOnline, online => {
  if (online && muted.value) scheduleUnmuteHintAutoHide()
})

watch(followingLive, followed => {
  signedIn.value = isLoggedIn()
  if (!followed) resetLiveRemindState()
})

watch(() => detail.value?.status, status => {
  if (status !== 'scheduled') resetLiveRemindState()
})

onLoad(params => {
  id.value = typeof params?.id === 'string' ? params.id : ''
  preview.value = params?.pilot === '1'
  fromInbox.value = params?.from === 'inbox'
  focusProducts = params?.focus === 'products'
  if (typeof params?.invite === 'string' && params.invite.trim()) {
    incomingInvite.value = capturePendingInvite(params.invite)
  } else {
    incomingInvite.value = readPendingInvite()
  }
  signedIn.value = isLoggedIn()
  resetLiveRemindState()
  if (!id.value) {
    inactiveLink.value = true
    error.value = '缺少场次编号'
  }
})

onShow(() => {
  pageActive = true
  signedIn.value = isLoggedIn()
  incomingInvite.value = readPendingInvite()
  inviteGateRef.value?.syncAuth()
  void load().then(ok => {
    if (ok && !preview.value && !memberLocked.value && detail.value?.status !== 'ended') connectRoomWs()
  })
  stopRefresh()
  refreshTimer = setInterval(() => { if (detail.value && !memberLocked.value) void load(true) }, 15000)
})

onHide(() => {
  pageActive = false
  if (unmuteHintTimer) { clearTimeout(unmuteHintTimer); unmuteHintTimer = undefined }
  if (singleTapTimer) { clearTimeout(singleTapTimer); singleTapTimer = undefined }
  stopRefresh()
  closeRoomWs()
  destroyHls()
})

onUnload(() => {
  pageActive = false
  if (unmuteHintTimer) { clearTimeout(unmuteHintTimer); unmuteHintTimer = undefined }
  if (singleTapTimer) { clearTimeout(singleTapTimer); singleTapTimer = undefined }
  if (orderTickerTimer) { clearTimeout(orderTickerTimer); orderTickerTimer = undefined }
  stopRefresh()
  closeRoomWs()
  destroyHls()
})

onShareAppMessage(() => ({
  title: detail.value ? `${detail.value.store_name} · ${detail.value.title}` : '自戎贡耕产地直供直播',
  path: `/pages/live/detail?id=${encodeURIComponent(id.value)}`,
}))

onShareTimeline(() => ({
  title: detail.value ? `${detail.value.store_name} · ${detail.value.title}` : '自戎贡耕产地直供直播',
  query: `id=${encodeURIComponent(id.value)}`,
}))
</script>

<template>
  <!-- 模式 1：Astra 清净版农垦直播间（深松绿 #10291F 分区布局，画面无遮挡、评论限两条、超大讲解卡） -->
  <view v-if="useImmersiveStudio && detail" class="studio-page">
    <!-- 顶部深松绿常驻控制栏（返回 + 农场名 + 开声音 + 清屏，微信小程序自动避让胶囊） -->
    <view class="studio-topbar" :style="{ paddingTop: (studioTopPx > 0 ? studioTopPx : 10) + 'px', paddingRight: studioRightPx + 'px' }">
      <view class="topbar-left">
        <button class="topbar-back" aria-label="返回" @tap="goBack">
          <view class="topbar-chevron" aria-hidden="true" />
        </button>
        <text class="topbar-store">{{ detail.store_name }}</text>
      </view>
      <view class="topbar-controls">
        <button class="topbar-text-btn" @tap="toggleMute">
          {{ muted ? '开声音' : '关声音' }}
        </button>
        <button class="topbar-text-btn" @tap="cleanMode = !cleanMode">
          {{ cleanMode ? '退出清屏' : '清屏' }}
        </button>
      </view>
    </view>

    <!-- 视频主舞台区（等比展示不压文字，双击点赞，单击切换清屏） -->
    <view class="studio-stage" @tap="onVideoStageTap">
      <!-- #ifdef H5 -->
      <view
        v-if="streamOnline && resolvedHls"
        ref="h5VideoHost"
        class="studio-video studio-video-host"
      />
      <!-- #endif -->
      <!-- #ifdef MP-WEIXIN -->
      <video
        v-if="streamOnline && resolvedHls && !playbackError"
        class="studio-video"
        :src="resolvedHls"
        autoplay
        :muted="muted"
        :controls="false"
        :show-center-play-btn="false"
        :enable-progress-gesture="false"
        object-fit="cover"
        @error="onMpVideoError"
      />
      <!-- #endif -->
      <image
        v-if="!streamOnline || !resolvedHls || playbackError"
        class="studio-backdrop"
        :src="cover || marketHero"
        mode="aspectFill"
        aria-hidden="true"
      />

      <!-- 次级轻挂件（仅在不清屏且有置顶公告/直播券时出现，靠顶边不挡画面中心） -->
      <view v-if="!cleanMode && (visiblePinnedNotice || activeCoupon)" class="studio-subbar" @tap.stop>
        <view class="subbar-left">
          <view v-if="visiblePinnedNotice" class="notice-mini" :class="{ expanded: noticeExpanded }" @tap="noticeExpanded = !noticeExpanded">
            <text class="notice-mini-tag">公告</text>
            <text class="notice-mini-text">{{ visiblePinnedNotice.content }}</text>
            <text class="notice-mini-close" aria-label="关闭公告" @tap.stop="noticeDismissed = true">×</text>
          </view>
        </view>
        <view class="subbar-right">
          <button v-if="activeCoupon" class="coupon-pendant" :class="{ claimed: claimedCoupons.has(activeCoupon.id) }" @tap="claimLiveCoupon">
            <text class="coupon-pendant-val">{{ formatCouponSummary(activeCoupon) }}</text>
            <text class="coupon-pendant-cta">{{ claimedCoupons.has(activeCoupon.id) ? '已领' : (claimingCoupon ? '领取中' : '领券') }}</text>
          </button>
        </view>
      </view>

      <!-- 待播/缺流/断流提示与重试（P1-05：杜绝黑屏无重试入口） -->
      <view v-if="showStreamFallback" class="studio-standby" @tap.stop>
        <view class="standby-pulse" />
        <text class="standby-title">{{ streamFallbackTitle }}</text>
        <text class="standby-sub">{{ streamFallbackSub }}</text>
        <view class="standby-actions">
          <button class="standby-retry-btn" @tap="retryStream">重新连接画面</button>
          <button class="standby-follow-btn" :class="{ done: followingLive }" :disabled="changingFollow" @tap="toggleFollow">
            {{ followingLive ? '已关注农场' : '关注农场' }}
          </button>
        </view>
        <!-- #ifdef MP-WEIXIN -->
        <view v-if="showLiveRemindEntry" class="standby-remind">
          <button
            class="standby-remind-btn"
            :class="{ done: remindGrantedCount > 0 }"
            :disabled="requestingRemind || remindGrantedCount > 0"
            @tap="requestLiveRemind"
          >
            {{ liveRemindButtonLabel }}
          </button>
          <text v-if="remindFeedback" class="standby-remind-status" :class="{ warn: remindError }">{{ remindFeedback }}</text>
        </view>
        <!-- #endif -->
      </view>

      <!-- 飘心动画层 -->
      <view class="hearts-layer" aria-hidden="true">
        <image
          v-for="heart in floatingHearts"
          :key="heart.id"
          class="floating-heart"
          src="/static/storefront/icons/live-heart-filled.png"
          mode="aspectFit"
          :style="{ right: (16 + heart.offset) + 'px' }"
        />
      </view>

      <!-- 清屏模式恢复按钮 -->
      <button v-if="cleanMode" class="clean-restore-btn" @tap.stop="cleanMode = false">退出清屏</button>
    </view>

    <!-- 视频下方状态横条：正在直播 | 标题（对应 03-直播间.png） -->
    <view v-if="!cleanMode" class="studio-status-bar">
      <view class="status-bar-left">
        <view class="status-bar-dot" aria-hidden="true" />
        <text class="status-bar-state">{{ streamOnline ? '正在直播' : (detail.status === 'scheduled' ? '直播预告' : '准备中') }}</text>
        <text class="status-bar-sep" aria-hidden="true">|</text>
        <text class="status-bar-title">{{ detail.title }}</text>
      </view>
      <button class="status-follow-mini" :class="{ done: followingLive }" :disabled="changingFollow" @tap="toggleFollow">
        {{ followingLive ? '已关注' : '+关注' }}
      </button>
    </view>

    <!-- 底部深松绿互动与带货面板（绝不遮挡视频画面） -->
    <view
      v-if="!cleanMode"
      class="studio-panel"
      :style="keyboardHeight > 0 ? { paddingBottom: (keyboardHeight + 12) + 'px' } : undefined"
    >
      <!-- 键盘未弹起时显示最多 2 条清晰评论 + 超大白底讲解卡 -->
      <template v-if="!showCommentBox">
        <view v-if="orderTicker" class="order-ticker-row">
          <view class="order-ticker-pill">
            <text class="order-ticker-dot">刚拍</text>
            <text class="order-ticker-txt">{{ orderTicker.buyer_name }} 拍下了 {{ orderTicker.product_name }} × {{ orderTicker.quantity }}</text>
          </view>
        </view>

        <view class="chat-two-lines" aria-label="最新互动评论">
          <view v-if="!recentTwoComments.length" class="chat-line">
            <text class="chat-author">{{ detail.store_name }}</text>
            <text class="chat-content">欢迎进直播间，有问题可以直接发消息问我。</text>
          </view>
          <view v-for="item in recentTwoComments" :key="item.id" class="chat-line">
            <text class="chat-author" :class="{ 'chat-author--host': item.sender_role === 'merchant' }">
              {{ item.sender_name }}
            </text>
            <text class="chat-content">{{ item.content }}</text>
          </view>
        </view>

        <!-- 大号白底讲解中商品卡（96×54px 大红「去选购」按钮，对应 03-直播间.png） -->
        <view v-if="showFeaturedCard && featuredProduct" class="explaining-hcard" @tap="openProduct(featuredProduct.id)">
          <view class="hcard-thumb">
            <ProductCover :src="storefrontPhotos(featuredProduct)[0]" :name="featuredProduct.name" :emoji-size="64" />
          </view>
          <view class="hcard-mid">
            <text class="hcard-tag">{{ hasExplicitFeaturedProduct ? '讲解中' : '本场商品' }}</text>
            <text class="hcard-name">{{ featuredProduct.name }}</text>
            <view class="hcard-price-row">
              <text class="hcard-price">¥{{ yuan(featuredProduct.price) }}</text>
              <text v-if="featuredHasMultiSpecs" class="hcard-price-from">起</text>
            </view>
          </view>
          <button class="hcard-buy-btn" @tap.stop="openProduct(featuredProduct.id)">去选购</button>
        </view>

        <!-- 底部清晰 3 控件：说句话… / 麦穗金「本场商品」/ 发给好友（H5 复制链接） -->
        <view class="studio-dock">
          <button class="comment-trigger" :class="{ 'is-muted': isMuted }" @tap="openCommentInput">
            {{ isMuted ? '您已在本场直播中被禁言' : '说句话…' }}
          </button>
          <button class="bag-pill-btn" aria-label="查看本场商品" @tap="showBagDrawer = true">
            <text>本场商品</text>
            <text v-if="detail.products.length" class="bag-pill-count">({{ detail.products.length }})</text>
          </button>
          <!-- #ifdef MP-WEIXIN -->
          <button class="dock-share-text" open-type="share" aria-label="发给好友">发给好友</button>
          <!-- #endif -->
          <!-- #ifndef MP-WEIXIN -->
          <button class="dock-share-text" aria-label="复制链接" @tap="copyShare">复制链接</button>
          <!-- #endif -->
        </view>
      </template>

      <!-- 键盘弹起时仅保留输入与发送（Astra 第 4 页要求） -->
      <view v-else class="comment-input-bar">
        <input
          v-model="commentDraft"
          class="comment-input"
          focus
          :adjust-position="false"
          maxlength="300"
          confirm-type="send"
          placeholder="输入想问主播的话…"
          @keyboardheightchange="onCommentKeyboardChange"
          @blur="keyboardHeight = 0"
          @confirm="submitComment"
        />
        <button class="comment-send" :disabled="sendingComment || !commentDraft.trim()" @tap="submitComment">发送</button>
        <button class="comment-cancel" @tap="showCommentBox = false; keyboardHeight = 0">收起</button>
      </view>
    </view>

    <!-- 私域会员专享门禁遮罩（未通过门禁时不暴露受限画面） -->
    <view v-if="memberLocked" class="studio-member-gate" :style="memberGateStyle" @tap.stop>
      <InviteGateCard
        ref="inviteGateRef"
        mode="live"
        :suspended="memberSuspended"
        :initial-code="incomingInvite"
        show-back
        @activated="onInviteActivated"
        @back="goBack"
      />
    </view>

    <!-- 小黄车商品抽屉 -->
    <view v-if="showBagDrawer" class="bag-mask" @tap="showBagDrawer = false">
      <view class="bag-sheet" @tap.stop>
        <view class="bag-sheet-head">
          <text class="bag-sheet-title">本场直播商品（{{ detail.products.length }}）</text>
          <view class="bag-head-right">
            <button class="bag-pickup-link" @tap="openLocalPickupFromLive">本地免运费自提 ›</button>
            <button class="bag-sheet-close" aria-label="关闭商品抽屉" @tap="showBagDrawer = false">关闭</button>
          </view>
        </view>
        <scroll-view class="bag-sheet-list" scroll-y>
          <view v-if="!detail.products.length" class="bag-empty">本场暂未挂载商品</view>
          <view v-for="(item, idx) in detail.products" :key="item.id" class="bag-item" @tap="openProduct(item.id)">
            <view class="bag-item-thumb">
              <ProductCover :src="storefrontPhotos(item)[0]" :name="item.name" :emoji-size="44" />
              <text class="bag-item-index">{{ idx + 1 }}</text>
            </view>
            <view class="bag-item-meta">
              <view class="bag-item-title-row">
                <text v-if="item.id === featuredProductId" class="bag-item-live">讲解中</text>
                <text class="bag-item-name">{{ item.name }}</text>
              </view>
              <text class="bag-item-stock">库存 {{ item.stock_quantity }} · {{ item.unit }}</text>
              <view class="bag-item-foot">
                <text class="bag-item-price">¥{{ yuan(item.price) }}</text>
                <view class="bag-item-btns">
                  <button class="bag-add-btn" :disabled="!item.stock_quantity" @tap.stop="quickAddCart(item)">
                    {{ item.specs?.some(s => s.is_active) ? '选规格' : '加菜篮' }}
                  </button>
                  <button class="bag-buy-btn" :disabled="!item.stock_quantity" @tap.stop="openProduct(item.id)">
                    {{ item.stock_quantity ? '去选购' : '已售罄' }}
                  </button>
                </view>
              </view>
            </view>
          </view>
        </scroll-view>
      </view>
    </view>

    <!-- 直播间内多规格 SKU 选择弹窗（响应绑定 detail.products，原规格失效时不静默切换） -->
    <view v-if="skuSheetProduct" class="bag-mask sku-mask" @tap="skuSheetProductId = null">
      <view class="sku-sheet" @tap.stop>
        <view class="sku-head">
          <view class="sku-thumb">
            <ProductCover :src="storefrontPhotos(skuSheetProduct)[0]" :name="skuSheetProduct.name" :emoji-size="44" />
          </view>
          <view class="sku-head-meta">
            <text class="sku-price">¥{{ yuan(selectedSheetSpec ? selectedSheetSpec.price : skuSheetProduct.price) }}</text>
            <text class="sku-stock">
              {{ selectedSheetSpec ? `库存 ${selectedSheetSpec.stock_quantity} · ${selectedSheetSpec.unit}` : `当前可选规格 ${activeSpecsForSheet.length} 种` }}
            </text>
            <text v-if="sheetSpecState.invalidReason === 'unavailable'" class="sku-picked sku-picked--warn">
              原选规格已失效或下架，请重新选择规格
            </text>
            <text v-else-if="sheetSpecState.invalidReason === 'soldout'" class="sku-picked sku-picked--warn">
              已选「{{ selectedSheetSpec?.label }}」已售罄，请切换其他规格
            </text>
            <text v-else-if="selectedSheetSpec" class="sku-picked">已选：{{ selectedSheetSpec.label }}</text>
            <text v-else class="sku-picked sku-picked--warn">请选择规格</text>
          </view>
          <button class="bag-sheet-close" @tap="skuSheetProductId = null">关闭</button>
        </view>
        <view class="sku-group">
          <text class="sku-group-label">选择规格</text>
          <view class="sku-pills">
            <button
              v-for="spec in activeSpecsForSheet"
              :key="spec.id"
              class="sku-pill"
              :class="{ active: spec.id === selectedSheetSpec?.id, soldout: spec.stock_quantity < 1 }"
              :disabled="spec.stock_quantity < 1"
              @tap="skuSelectedId = spec.id; skuQty = 1"
            >
              {{ spec.label }} · ¥{{ yuan(spec.price) }}
            </button>
          </view>
        </view>
        <view class="sku-qty-row">
          <text class="sku-group-label">购买数量</text>
          <view class="sku-stepper">
            <button class="sku-step-btn" :disabled="!selectedSheetSpec || skuQty <= 1" @tap="skuQty = Math.max(1, skuQty - 1)">-</button>
            <text class="sku-step-val">{{ skuQty }}</text>
            <button class="sku-step-btn" :disabled="!selectedSheetSpec || skuQty >= selectedSheetSpec.stock_quantity" @tap="selectedSheetSpec && (skuQty = Math.min(selectedSheetSpec.stock_quantity, skuQty + 1))">+</button>
          </view>
        </view>
        <view class="sku-actions">
          <button class="sku-detail-btn" @tap="openSkuProductDetail">查看详情</button>
          <button class="sku-confirm-btn" :disabled="skuBusy || !selectedSheetSpec || selectedSheetSpec.stock_quantity < 1" @tap="confirmSkuAddCart">
            {{ skuConfirmLabel }}
          </button>
        </view>
      </view>
    </view>
  </view>

  <!-- 模式 2：微信视频号原生入口 / 结束场次 / 错误回退页 -->
  <view v-else class="page-root live-detail-page ui-page">
    <MarketPageHeader title="直播场次" />
    <view v-if="error && !detail" class="empty-panel" role="status">
      <text class="empty-title">{{ fromInbox && inactiveLink ? '直播链接已失效' : '暂时无法打开场次' }}</text><text class="empty-note">{{ error }}</text>
      <text v-if="preview && !signedIn" class="refresh retry" @tap="previewLogin">登录验收账号</text>
      <text v-if="preview && signedIn" class="refresh retry" @tap="copyTesterId">复制验收账号编号</text>
      <view v-if="fromInbox" class="inbox-live-actions">
        <button class="ghost-button" @tap="returnToInbox">返回消息</button>
        <button v-if="id && !inactiveLink" class="primary-button" @tap="load()">重新加载</button>
        <button v-else class="primary-button" @tap="browseLive">查看其他直播</button>
      </view>
      <text v-else-if="id" class="refresh retry" @tap="load()">重试</text>
    </view>
    <view v-else-if="!detail" class="empty-panel"><text class="empty-title">正在读取直播场次…</text></view>
    <template v-else>
      <view class="room">
        <view class="room-media">
          <StoreMedia class="room-cover" :src="cover || marketHero" :label="detail.store_name + '场次封面'" />
          <text class="room-badge">{{ liveLabels[detail.status] }}</text>
        </view>
        <view class="room-content">
          <text class="room-title">{{ detail.title }}</text>
          <text v-if="detail.description" class="room-copy">{{ detail.description }}</text>
          <view class="room-head"><text>{{ detail.store_name }}</text><text v-if="detail.started_at || detail.scheduled_at">{{ liveTime(detail.started_at || detail.scheduled_at) }} 北京时间</text></view>
          <button v-if="!preview" class="ghost-button" :aria-pressed="followingLive" :disabled="changingFollow" @tap="toggleFollow">{{ followingLive ? '已关注直播' : '关注直播' }}</button>
          <!-- #ifdef MP-WEIXIN -->
          <view v-if="showLiveRemindEntry" class="live-remind-card">
            <view class="live-remind-row">
              <button
                class="live-remind-btn"
                :class="{ done: remindGrantedCount > 0 }"
                :disabled="requestingRemind || remindGrantedCount > 0"
                @tap="requestLiveRemind"
              >
                {{ liveRemindButtonLabel }}
              </button>
              <text v-if="remindFeedback" class="live-remind-status" :class="{ warn: remindError }">{{ remindFeedback }}</text>
            </view>
            <text class="live-remind-note">每次授权可接收一次提醒，适用于你关注的所有直播。</text>
          </view>
          <!-- #endif -->
          <view v-if="detail.wechat_channels" class="channels-entry">
            <button v-if="liveAction" class="watch-button" :disabled="busy" @tap="openChannels()">{{ liveActions[liveAction] }}</button>
            <text v-else class="room-copy">请在支持视频号的微信小程序内观看。</text>
            <text v-if="channelsError" class="channels-message">{{ channelsError }}</text>
            <text v-if="channelsError && wechat?.openChannelsUserProfile && liveAction !== 'profile'"
              class="profile-fallback" @tap="openChannels(true)">查看视频号主页 ›</text>
          </view>
        </view>
      </view>
      <view v-if="shopProducts.length" id="live-shop-products" class="shop-section">
        <view class="section-header"><text class="section-name">微信小店商品</text></view>
        <!-- #ifdef MP-WEIXIN -->
        <view v-for="item in shopProducts" :key="item.key" class="shop-product">
          <store-product :appid="item.shop_appid" :product-id="item.shop_product_id" @entererror="failedShopCards[item.key] = true" />
          <text v-if="failedShopCards[item.key]" class="shop-hint">暂时无法打开这款微信小店商品。</text>
        </view>
        <!-- #endif -->
        <!-- #ifndef MP-WEIXIN -->
        <text class="shop-hint">本场已关联 {{ shopProducts.length }} 款微信小店商品，请在微信小程序内打开商品卡。</text>
        <!-- #endif -->
      </view>
      <view id="live-local-products" class="section-header"><text class="section-name">{{ shopProducts.length ? '自戎贡耕站内商品' : '场次商品' }}</text><text class="refresh" @tap="load()">刷新</text></view>
      <view v-if="!detail.products.length" class="empty-panel"><text class="empty-title">当前没有公开的场次商品</text></view>
      <view v-for="product in detail.products" :key="product.id" class="surface product-row" @tap="openProduct(product.id)">
        <view class="thumb"><ProductCover :src="storefrontPhotos(product)[0]" :name="product.name" /></view>
        <view class="product-meta">
          <view class="product-name"><text>{{ product.name }}</text><text v-if="product.id === detail.featured_product_id" class="featured">主推</text></view>
          <text class="price">¥{{ yuan(product.price) }} <text>/ {{ product.unit }}</text></text>
        </view>
        <text class="product-action" :class="{ sold: !product.stock_quantity }">{{ product.stock_quantity ? '看商品 ›' : '暂时售罄' }}</text>
      </view>
    </template>
  </view>
</template>

<style scoped>
/* === Astra 清净版农垦直播间（深松绿 #10291F 分区布局） === */
.studio-page {
  position: relative;
  width: 100%;
  max-width: var(--ui-max-width, 760px);
  margin: 0 auto;
  height: 100vh;
  height: 100dvh;
  overflow: hidden;
  background: var(--ui-video, #10291F);
  color: #FFFFFF;
  display: flex;
  flex-direction: column;
}
.studio-page button::after { border: 0; }

/* 顶部深松绿常驻控制栏 */
.studio-topbar {
  flex: none;
  z-index: 22;
  background: var(--ui-video, #10291F);
  padding: 10px 14px 10px 10px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  box-sizing: border-box;
}
.topbar-left {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
  flex: 1;
}
.topbar-back {
  width: 44px;
  height: 44px;
  margin: 0;
  padding: 0;
  background: transparent;
  display: flex;
  align-items: center;
  justify-content: center;
  flex: none;
}
.topbar-chevron {
  width: 10px;
  height: 10px;
  border-left: 2.5px solid #FFFFFF;
  border-bottom: 2.5px solid #FFFFFF;
  transform: rotate(45deg);
  margin-left: 4px;
}
.topbar-store {
  color: #FFFFFF;
  font-size: 18px;
  font-weight: 700;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.topbar-controls {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: none;
}
.topbar-text-btn {
  margin: 0;
  min-height: 44px;
  padding: 0 10px;
  background: transparent;
  color: #FFFFFF;
  font-size: 16px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  white-space: nowrap;
}

/* 视频主舞台区（画面干净不遮挡） */
.studio-stage {
  position: relative;
  flex: 1;
  min-height: 180px;
  background: #0B1D16;
  overflow: hidden;
}
.studio-video, .studio-backdrop {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.studio-backdrop { filter: brightness(0.84); }

.studio-standby {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  z-index: 15;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 20px 20px;
  border-radius: 18px;
  background: rgba(16, 41, 31, 0.9);
  border: 1px solid rgba(255, 241, 214, 0.28);
  text-align: center;
  width: 84%;
  box-sizing: border-box;
}
.standby-pulse { width: 12px; height: 12px; border-radius: 50%; background: #F4C46A; box-shadow: 0 0 0 8px rgba(244, 196, 106, 0.22); }
.standby-title { font-size: 18px; font-weight: 700; color: #FFFFFF; }
.standby-sub { font-size: 14px; color: rgba(255, 255, 255, 0.86); line-height: 1.45; }
.standby-actions { display: flex; flex-wrap: wrap; justify-content: center; gap: 10px; margin-top: 4px; }
.standby-retry-btn, .standby-follow-btn {
  margin: 0;
  min-height: 44px;
  padding: 0 18px;
  border-radius: 12px;
  font-size: 15px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.standby-retry-btn { background: var(--ui-gold-soft, #FFF1D6); color: var(--ui-text, #202B23); }
.standby-follow-btn { background: transparent; border: 1.5px solid rgba(255, 255, 255, 0.45); color: #FFFFFF; }
.standby-follow-btn.done { background: rgba(255, 255, 255, 0.16); }
.standby-remind { margin-top: 6px; width: 100%; display: flex; flex-direction: column; align-items: center; gap: 6px; }
.standby-remind-btn {
  margin: 0;
  min-height: 44px;
  padding: 0 20px;
  border-radius: 999px;
  background: var(--ui-brand, #B92329);
  color: #FFFFFF;
  font-size: 15px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
}
.standby-remind-btn.done { background: rgba(255, 255, 255, 0.22); border: 1px solid rgba(255, 255, 255, 0.35); }
.standby-remind-btn[disabled] { opacity: 0.65; }
.standby-remind-status { font-size: 13px; color: #C5F2D0; line-height: 1.4; }
.standby-remind-status.warn { color: #FFF1D6; }

/* 次级轻挂件（靠视频顶部，不遮挡主播与商品） */
.studio-subbar {
  position: absolute;
  top: 10px;
  left: 12px;
  right: 12px;
  z-index: 18;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  pointer-events: none;
}
.subbar-left { flex: 1; min-width: 0; max-width: 68%; pointer-events: none; }
.subbar-right { flex: none; pointer-events: none; }

.notice-mini {
  pointer-events: auto;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 100%;
  padding: 6px 12px;
  border-radius: 12px;
  background: rgba(16, 41, 31, 0.84);
  font-size: 14px;
  line-height: 1.4;
}
.notice-mini.expanded { align-items: flex-start; }
.notice-mini-tag { color: #FFF1D6; font-weight: 700; flex: none; }
.notice-mini-text { color: #FFFFFF; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; flex: 1; min-width: 0; }
.notice-mini.expanded .notice-mini-text { white-space: normal; overflow: visible; }
.notice-mini-close { color: rgba(255, 255, 255, 0.8); font-size: 18px; line-height: 1; padding: 0 4px; flex: none; }

.coupon-pendant {
  pointer-events: auto;
  margin: 0;
  min-height: 44px;
  padding: 6px 12px;
  border-radius: 12px;
  background: var(--ui-brand, #B92329);
  border: 1px solid rgba(255, 241, 214, 0.45);
  color: #FFFFFF;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
}
.coupon-pendant.claimed { background: rgba(16, 41, 31, 0.82); }
.coupon-pendant-val { font-size: 13px; font-weight: 700; color: #FFFFFF; white-space: nowrap; }
.coupon-pendant-cta { font-size: 12px; font-weight: 700; color: #FFF1D6; }

.clean-restore-btn {
  position: absolute;
  right: 16px;
  bottom: calc(env(safe-area-inset-bottom, 10px) + 18px);
  z-index: 25;
  margin: 0;
  min-height: 44px;
  padding: 0 18px;
  border-radius: 999px;
  background: rgba(16, 41, 31, 0.88);
  border: 1.5px solid rgba(255, 241, 214, 0.55);
  color: #FFFFFF;
  font-size: 15px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
}

/* 视频下沿状态横条 */
.studio-status-bar {
  flex: none;
  background: #1B3B2B;
  padding: 10px 14px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.status-bar-left {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex: 1;
}
.status-bar-dot { width: 8px; height: 8px; border-radius: 50%; background: #F4C46A; flex: none; }
.status-bar-state { color: #FFF1D6; font-size: 15px; font-weight: 700; white-space: nowrap; flex: none; }
.status-bar-sep { color: rgba(255, 255, 255, 0.45); font-size: 14px; flex: none; }
.status-bar-title { color: #FFFFFF; font-size: 15px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
.status-follow-mini {
  margin: 0;
  flex: none;
  min-height: 34px;
  padding: 0 12px;
  border-radius: 999px;
  border: 1px solid rgba(255, 241, 214, 0.5);
  background: transparent;
  color: #FFF1D6;
  font-size: 13px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
}
.status-follow-mini.done { opacity: 0.72; }

/* 底部深松绿交互与讲解区（固定不压画面） */
.studio-panel {
  flex: none;
  background: var(--ui-video, #10291F);
  padding: 12px 14px calc(12px + env(safe-area-inset-bottom, 0px));
  display: flex;
  flex-direction: column;
  gap: 12px;
  box-sizing: border-box;
}

.chat-two-lines {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-height: 54px;
}
.chat-line {
  display: flex;
  align-items: baseline;
  gap: 8px;
  font-size: 16px;
  line-height: 1.45;
  word-break: break-word;
}
.chat-author {
  color: #F4C46A;
  font-weight: 700;
  flex: none;
  white-space: nowrap;
}
.chat-author--host {
  color: #B8F0CA;
}
.chat-content {
  color: #FFFFFF;
  flex: 1;
  min-width: 0;
}

/* 大号白底讲解中商品横卡（96×54px 大红去选购按钮） */
.explaining-hcard {
  background: #FFFFFF;
  border-radius: 16px;
  padding: 10px 12px;
  display: flex;
  align-items: center;
  gap: 12px;
  box-shadow: 0 6px 18px rgba(0, 0, 0, 0.22);
}
.hcard-thumb {
  width: 74px;
  height: 74px;
  border-radius: 12px;
  overflow: hidden;
  background: #F6F3EC;
  flex: none;
}
.hcard-mid {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.hcard-tag {
  align-self: flex-start;
  padding: 2px 8px;
  border-radius: 6px;
  background: var(--ui-green-soft, #E8F2E8);
  color: var(--ui-green, #234B36);
  font-size: 13px;
  font-weight: 700;
}
.hcard-name {
  color: var(--ui-text, #202B23);
  font-size: 18px;
  font-weight: 800;
  line-height: 1.25;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.hcard-price-row {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
}
.hcard-price {
  color: var(--ui-brand, #B92329);
  font-size: 20px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}
.hcard-price-from {
  color: var(--ui-muted, #505D54);
  font-size: 14px;
  font-weight: 600;
}
.hcard-buy-btn {
  flex: none;
  margin: 0;
  min-width: 96px;
  min-height: 54px;
  padding: 0 18px;
  border-radius: 14px;
  background: var(--ui-brand, #B92329);
  color: #FFFFFF;
  font-size: 18px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.hcard-buy-btn:active { background: var(--ui-pressed, #941B22); }

.hearts-layer { position: absolute; right: 0; bottom: 16px; width: 78px; height: 170px; pointer-events: none; overflow: visible; z-index: 16; }
.floating-heart {
  position: absolute;
  bottom: 0;
  width: 24px;
  height: 24px;
  animation: floatUp 1.05s ease-out forwards;
}
@keyframes floatUp {
  0% { transform: translateY(0) scale(0.7); opacity: 1; }
  100% { transform: translateY(-150px) scale(1.25); opacity: 0; }
}

/* 底栏 3 大控件：说句话 / 麦穗金本场商品 / 发给好友 */
.studio-dock { display: flex; align-items: center; gap: 10px; }
.comment-trigger {
  flex: 1;
  min-width: 0;
  margin: 0;
  min-height: 46px;
  padding: 0 16px;
  border-radius: 999px;
  border: 1.5px solid rgba(255, 255, 255, 0.35);
  background: rgba(255, 255, 255, 0.08);
  color: rgba(255, 255, 255, 0.92);
  font-size: 16px;
  text-align: left;
  display: flex;
  align-items: center;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.bag-pill-btn {
  flex: none;
  margin: 0;
  min-height: 46px;
  padding: 0 16px;
  border-radius: 14px;
  background: var(--ui-gold-soft, #FFF1D6);
  color: var(--ui-text, #202B23);
  font-size: 16px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  white-space: nowrap;
}
.bag-pill-count { font-size: 14px; font-weight: 700; color: var(--ui-green, #234B36); }
.dock-share-text {
  flex: none;
  margin: 0;
  min-height: 46px;
  padding: 0 8px;
  background: transparent;
  color: #FFFFFF;
  font-size: 16px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  white-space: nowrap;
}

.comment-input-bar { display: flex; align-items: center; gap: 8px; background: #1B3B2B; padding: 8px; border-radius: 14px; }
.comment-input { flex: 1; height: 44px; padding: 0 14px; border-radius: 999px; background: #10291F; border: 1px solid rgba(255, 255, 255, 0.25); color: #FFFFFF; font-size: 16px; }
.comment-send { margin: 0; padding: 0 18px; min-height: 44px; border-radius: 999px; background: var(--ui-brand, #B92329); color: #FFFFFF; font-size: 16px; font-weight: 700; display: inline-flex; align-items: center; }
.comment-cancel { margin: 0; padding: 0 12px; min-height: 44px; border-radius: 999px; background: transparent; color: #FFF1D6; font-size: 15px; font-weight: 600; display: inline-flex; align-items: center; }

.bag-mask { position: fixed; inset: 0; z-index: 40; background: rgba(16, 41, 31, 0.62); display: flex; align-items: flex-end; justify-content: center; }
.bag-sheet { width: min(100%, var(--ui-max-width, 760px)); max-height: 74vh; background: var(--ui-surface, #FFFFFF); color: var(--ui-text, #202B23); border-radius: 20px 20px 0 0; display: flex; flex-direction: column; overflow: hidden; }
.bag-sheet-head { display: flex; justify-content: space-between; align-items: center; padding: 14px 16px; border-bottom: 1px solid var(--ui-line, #DFE4DC); }
.bag-sheet-title { font-size: 18px; font-weight: 800; color: var(--ui-text, #202B23); }
.bag-sheet-close { margin: 0; min-height: 44px; padding: 0 14px; background: var(--ui-bg, #F6F3EC); color: var(--ui-text, #202B23); border-radius: 999px; font-size: 15px; font-weight: 700; display: inline-flex; align-items: center; }
.bag-sheet-list { width: 100%; box-sizing: border-box; padding: 12px 16px calc(env(safe-area-inset-bottom, 12px) + 12px); max-height: 58vh; }
.bag-empty { text-align: center; color: var(--ui-muted, #505D54); padding: 30px 0; font-size: 16px; }
.bag-item { display: flex; gap: 12px; padding: 12px 0; border-bottom: 1px solid var(--ui-line, #DFE4DC); }
.bag-item-thumb { position: relative; width: 84px; height: 84px; border-radius: 12px; overflow: hidden; flex: none; background: var(--ui-bg, #F6F3EC); }
.bag-item-index { position: absolute; top: 4px; left: 4px; padding: 2px 7px; border-radius: 6px; background: rgba(16, 41, 31, 0.8); color: #FFFFFF; font-size: 12px; font-weight: 700; }
.bag-item-meta { flex: 1; min-width: 0; display: flex; flex-direction: column; justify-content: space-between; gap: 6px; }
.bag-item-title-row { display: flex; align-items: center; gap: 6px; }
.bag-item-live { padding: 2px 7px; border-radius: 6px; background: var(--ui-green-soft, #E8F2E8); color: var(--ui-green, #234B36); font-size: 12px; font-weight: 700; flex: none; }
.bag-item-name { font-size: 17px; font-weight: 700; color: var(--ui-text, #202B23); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.bag-item-stock { font-size: 14px; color: var(--ui-muted, #505D54); }
.bag-item-foot { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.bag-item-price { font-size: 20px; font-weight: 800; color: var(--ui-brand, #B92329); font-variant-numeric: tabular-nums; }
.bag-item-btns { display: flex; gap: 8px; }
.bag-add-btn, .bag-buy-btn { margin: 0; min-height: 44px; padding: 0 14px; border-radius: 12px; font-size: 15px; font-weight: 700; display: inline-flex; align-items: center; }
.bag-add-btn { border: 1.5px solid var(--ui-green, #234B36); background: #FFFFFF; color: var(--ui-green, #234B36); }
.bag-buy-btn { background: var(--ui-brand, #B92329); color: #FFFFFF; }

/* === 模式 2：视频号 / 结束场次统一样式 === */
.live-detail-page { padding-top:0; background:#f5f5f7; }
.room { overflow:hidden; background:#ffffff; color:#18181b; border:1px solid #ececf0; border-radius:16px; margin-top:10px; }
.room-media { position:relative; }
.room-cover { height:100%; width:100%; background:#f5f5f7; }
.room-badge { position:absolute; bottom:12px; left:12px; padding:4px 12px; background:#dc2430; border-radius:999px; color:#fff; font-size:12px; font-weight:700; }
.room-head { margin-top:8px; color:#6b7280; }
.room-head,.product-row,.product-name { display:flex; gap:10px; align-items:center; }
.room-head { justify-content:space-between; font-size:13px; }
.room-title,.room-copy,.price { display:block; }.room-title { color:#18181b; font-weight:800; overflow-wrap:anywhere; }
.room-copy { margin-top:8px; font-size:13px; color:#52525b; white-space:pre-line; }
.channels-entry { margin-top:14px; }
.live-remind-card { margin-top:10px; padding:10px 12px; border-radius:12px; background:#fafafa; border:1px solid #ececf0; }
.live-remind-row { display:flex; align-items:center; flex-wrap:wrap; gap:8px; }
.live-remind-btn { margin:0; padding:6px 14px; border-radius:999px; background:#dc2430; color:#fff; font-size:13px; font-weight:700; line-height:1.4; }
.live-remind-btn.done { background:#fff1f2; color:#dc2430; }
.live-remind-btn[disabled] { opacity:0.65; }
.live-remind-status { font-size:12px; font-weight:600; color:#15803d; }
.live-remind-status.warn { color:#b45309; }
.live-remind-note { display:block; margin-top:6px; font-size:12px; color:#6b7280; line-height:1.5; }
.watch-button { margin:0; background:#dc2430; color:#fff; border-radius:999px; font-weight:700; line-height:1.4; padding:11px 16px; }
.channels-message,.profile-fallback { display:block; margin-top:8px; font-size:13px; color:#dc2430; }
.profile-fallback { text-decoration:underline; }
.shop-product { margin-bottom:10px; }
.shop-hint { display:block; color:#6b7280; font-size:13px; line-height:1.5; margin-bottom:10px; }
.refresh,.product-action { color:#dc2430; font-size:13px; font-weight:600; padding:8px 0; flex:none; }
.retry { display:block; margin-top:10px; }
.inbox-live-actions { display:flex; flex-wrap:wrap; justify-content:center; gap:8px; margin-top:12px; }
.inbox-live-actions button { margin:0; }
.product-action.sold { color:#9ca3af; }.thumb { flex:none; overflow:hidden; border-radius:10px; }
.product-meta { flex:1; min-width:0; }.product-name { flex-wrap:wrap; font-weight:700; color:#18181b; font-size:15px; overflow-wrap:anywhere; }
.featured { color:#dc2430; background:#fff1f2; padding:2px 7px; border-radius:6px; font-size:11px; font-weight:700; white-space:nowrap; }
.price { margin-top:6px; color:#dc2430; font-size:15px; font-weight:800; }.price text { font-weight:400; color:#6b7280; font-size:12px; }

.live-detail-page { --ui-header-gutter: 0px; padding-bottom: calc(var(--ui-section-gap) + var(--ui-safe-bottom)); }
.room-media { height: clamp(182px, 54vw, 365px); }
.room-content { padding: var(--ui-card-pad); }
.room-head { flex-wrap: wrap; }
.room-title { font-size: clamp(19px, 4.8vw, 28px); }
.room-copy, .channels-message, .profile-fallback, .shop-hint, .room-head { font-size: 14px; line-height: 1.6; }
.watch-button { min-height: var(--ui-tap); font-size: 14px; }
.product-row { gap: 9px; padding: var(--ui-card-pad); margin-bottom: 11px; }
.thumb { width: clamp(48px, 13vw, 76px); height: clamp(48px, 13vw, 76px); }
.product-name, .price { font-size: 15px; }
.price text, .product-action { font-size: 12px; }
.studio-member-gate {
  position: fixed;
  inset: 0;
  z-index: 60;
  height: 100vh;
  height: 100dvh;
  box-sizing: border-box;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: max(12px, env(safe-area-inset-top)) 16px calc(16px + env(safe-area-inset-bottom));
  background: rgba(10, 9, 8, 0.78);
  backdrop-filter: blur(12px);
}
.order-ticker-row { margin-bottom: 6px; display: flex; }
.order-ticker-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 78%;
  padding: 4px 10px;
  border-radius: 999px;
  background: linear-gradient(90deg, rgba(220, 36, 48, 0.92), rgba(245, 130, 32, 0.9));
  color: #fff;
  font-size: 11.5px;
  font-weight: 600;
  box-shadow: 0 4px 12px rgba(220, 36, 48, 0.28);
}
.order-ticker-dot {
  padding: 1px 5px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.22);
  font-size: 10px;
  flex: none;
}
.order-ticker-txt { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.comment-trigger.is-muted { opacity: 0.65; color: rgba(255, 255, 255, 0.7); }
.bag-head-right { display: flex; align-items: center; gap: 8px; }
.bag-pickup-link {
  margin: 0;
  padding: 0 10px;
  height: 26px;
  line-height: 26px;
  border-radius: 999px;
  border: 1px solid #bbf7d0;
  background: #f0fdf4;
  color: #166534;
  font-size: 11.5px;
  font-weight: 600;
}
.bag-pickup-link::after { border: 0; }
.sku-mask { z-index: 55; }
.sku-sheet {
  width: 100%;
  background: #fff;
  border-radius: 18px 18px 0 0;
  padding: 16px 16px calc(18px + env(safe-area-inset-bottom));
  box-sizing: border-box;
}
.sku-head { display: flex; align-items: flex-start; gap: 12px; margin-bottom: 14px; }
.sku-thumb { width: 64px; height: 64px; border-radius: 10px; overflow: hidden; flex: none; background: #f3f4f6; }
.sku-head-meta { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.sku-price { font-size: 18px; font-weight: 800; color: #dc2430; }
.sku-stock { font-size: 12px; color: #6b7280; }
.sku-picked { font-size: 12px; color: #111827; font-weight: 600; }
.sku-picked--warn { color: #b92329; }
.sku-group { margin-bottom: 14px; }
.sku-group-label { display: block; font-size: 13px; font-weight: 700; color: #1f2937; margin-bottom: 8px; }
.sku-pills { display: flex; flex-wrap: wrap; gap: 8px; }
.sku-pill {
  margin: 0;
  padding: 0 12px;
  height: 32px;
  line-height: 30px;
  border-radius: 999px;
  border: 1px solid #d1d5db;
  background: #fff;
  color: #374151;
  font-size: 12px;
}
.sku-pill::after { border: 0; }
.sku-pill.active { border-color: #dc2430; background: #fff1f2; color: #dc2430; font-weight: 700; }
.sku-pill.soldout { opacity: 0.45; }
.sku-qty-row { display: flex; align-items: center; justify-content: space-between; margin-bottom: 16px; }
.sku-stepper { display: inline-flex; align-items: center; gap: 10px; }
.sku-step-btn {
  width: 28px; height: 28px; line-height: 26px; margin: 0; padding: 0;
  border-radius: 8px; border: 1px solid #d1d5db; background: #fff; color: #111827; font-size: 15px;
}
.sku-step-btn::after { border: 0; }
.sku-step-val { font-size: 14px; font-weight: 700; min-width: 24px; text-align: center; color: #111827; }
.sku-actions { display: grid; grid-template-columns: 1fr 1.6fr; gap: 10px; }
.sku-detail-btn {
  height: 40px; line-height: 38px; margin: 0; border-radius: 999px;
  border: 1px solid #d1d5db; background: #fff; color: #374151; font-size: 13.5px; font-weight: 600;
}
.sku-detail-btn::after { border: 0; }
.sku-confirm-btn {
  height: 40px; line-height: 40px; margin: 0; border-radius: 999px; border: 0;
  background: #dc2430; color: #fff; font-size: 14px; font-weight: 700;
}
.sku-confirm-btn[disabled] { background: #e5e9e5; color: #505d54; }
.sku-confirm-btn::after { border: 0; }
</style>
