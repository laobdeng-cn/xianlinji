<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { onHide, onLoad, onShareAppMessage, onShareTimeline, onShow, onUnload } from '@dcloudio/uni-app'
import MarketPageHeader from '@/components/MarketPageHeader.vue'
import InviteGateCard from '@/components/InviteGateCard.vue'
import StoreMedia from '@/components/StoreMedia.vue'
import ProductCover from '@/components/ProductCover.vue'
import { CatalogApiError, fetchStore, yuan, type Product, type ProductSpec } from '@/services/api'
import { addToCart } from '@/services/cart'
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

// Multi-SKU picker sheet inside live room
const skuSheetProduct = ref<Product | null>(null)
const skuSelectedId = ref<string | null>(null)
const skuQty = ref(1)
const skuBusy = ref(false)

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

const featuredProductIndex = computed(() => {
  if (!featuredProduct.value || !detail.value?.products.length) return 1
  const idx = detail.value.products.findIndex(p => p.id === featuredProduct.value?.id)
  return idx >= 0 ? idx + 1 : 1
})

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
  video.addEventListener('playing', () => { playerReady.value = true })
  video.addEventListener('loadeddata', () => { playerReady.value = true })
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
        void video.play().catch(() => {})
      })
      hls.on(Hls.Events.ERROR, (_ev, data) => {
        if (!data.fatal || seq !== attachSeq) return
        if (data.type === Hls.ErrorTypes.NETWORK_ERROR) {
          setTimeout(() => { if (pageActive && streamOnline.value && seq === attachSeq) hls.startLoad() }, 1500)
        } else if (data.type === Hls.ErrorTypes.MEDIA_ERROR) {
          hls.recoverMediaError()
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

const selectedSheetSpec = computed<ProductSpec | null>(() => {
  const list = activeSpecsForSheet.value
  if (!list.length) return null
  return list.find(s => s.id === skuSelectedId.value) ?? list[0]
})

function openSkuProductDetail() {
  const pid = skuSheetProduct.value?.id
  skuSheetProduct.value = null
  if (pid) openProduct(pid)
}

function openLocalPickupFromLive() {
  showBagDrawer.value = false
  uni.navigateTo({ url: '/pages/club/local?tab=pickup' })
}

async function quickAddCart(product: Product) {
  const activeSpecs = (product.specs || []).filter(s => s.is_active)
  if (activeSpecs.length > 0) {
    skuSheetProduct.value = product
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
    await addToCart(product, 1)
    uni.showToast({ title: '已加入购物车', icon: 'success' })
  } catch (reason) {
    uni.showToast({ title: reason instanceof Error ? reason.message : '加购失败', icon: 'none' })
  }
}

async function confirmSkuAddCart() {
  const prod = skuSheetProduct.value
  const spec = selectedSheetSpec.value
  if (!prod || !spec || skuBusy.value) return
  if (spec.stock_quantity < 1) {
    uni.showToast({ title: '该规格暂时售罄', icon: 'none' })
    return
  }
  skuBusy.value = true
  if (detail.value?.status === 'live') void captureLiveVisit(id.value, prod.id)
  try {
    await addToCart(prod, Math.max(1, skuQty.value), spec.id)
    skuSheetProduct.value = null
    uni.showToast({ title: `已加购 ${spec.label} × ${skuQty.value}`, icon: 'success' })
  } catch (reason) {
    uni.showToast({ title: reason instanceof Error ? reason.message : '加购失败', icon: 'none' })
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
  <!-- 模式 1：本地自建流媒体 / 云直播 CDN 沉浸式 9:16 直播间 -->
  <view v-if="useImmersiveStudio && detail" class="studio-page">
    <!-- 全屏背景视频层（单击切换清屏 / 双击点赞飘心，复刻抖音交互） -->
    <view class="studio-video-layer" @tap="onVideoStageTap">
      <!-- #ifdef H5 -->
      <view
        v-if="streamOnline && resolvedHls"
        ref="h5VideoHost"
        class="studio-video studio-video-host"
      />
      <!-- #endif -->
      <!-- #ifdef MP-WEIXIN -->
      <video
        v-if="streamOnline && resolvedHls"
        class="studio-video"
        :src="resolvedHls"
        autoplay
        :muted="muted"
        :controls="false"
        :show-center-play-btn="false"
        :enable-progress-gesture="false"
        object-fit="cover"
      />
      <!-- #endif -->
      <image
        v-if="!streamOnline || !resolvedHls"
        class="studio-backdrop"
        :src="cover || marketHero"
        mode="aspectFill"
        aria-hidden="true"
      />
      <view class="studio-scrim-top" :class="{ 'is-clean': cleanMode }" aria-hidden="true" />
      <view class="studio-scrim-bottom" :class="{ 'is-clean': cleanMode }" aria-hidden="true" />

      <view v-if="!streamOnline && !memberLocked" class="studio-standby" @tap.stop>
        <view class="standby-pulse" />
        <text class="standby-title">{{ detail.status === 'scheduled' ? '直播即将开始' : '主播准备中 · 等待画面接入' }}</text>
        <text class="standby-sub">直播间弹幕、领券与小黄车已实时开启</text>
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
          <text class="standby-remind-note">每次授权可接收一次提醒，适用于你关注的所有直播。</text>
        </view>
        <!-- #endif -->
      </view>
    </view>

    <!-- 私域会员专享门禁遮罩（未登录或非会员拦截直播观看） -->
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

    <!-- 顶部极简主播栏（仿抖音电商直播顶栏，微信小程序自动避让胶囊） -->
    <view class="studio-top" :style="studioTopStyle">
      <view v-if="!cleanMode" class="host-capsule">
        <view class="host-avatar-ring" :class="{ online: streamOnline }">
          <image class="host-avatar" :src="cover || marketHero" mode="aspectFill" />
        </view>
        <view class="host-meta">
          <text class="host-store">{{ detail.store_name }}</text>
          <text class="host-stats">{{ likeCount > 0 ? likeCount + '本场点赞' : '产地直供直播' }}</text>
        </view>
        <button class="studio-follow" :class="{ done: followingLive }" :disabled="changingFollow" @tap="toggleFollow">
          {{ followingLive ? '已关注' : '关注' }}
        </button>
      </view>
      <view v-else class="host-spacer" />
      <view class="top-right-tools">
        <view v-if="!cleanMode" class="viewer-count-pill">
          <text>{{ streamOnline ? Math.max(viewerCount, 1) + '人' : (detail.status === 'scheduled' ? '预告' : '准备中') }}</text>
        </view>
        <button v-if="streamOnline && !cleanMode" class="circle-tool" aria-label="声音开关" @tap="toggleMute">
          <image
            class="tool-svg"
            :src="muted ? '/static/storefront/icons/live-sound-off.png' : '/static/storefront/icons/live-sound-on.png'"
            mode="aspectFit"
            aria-hidden="true"
          />
          <view v-if="muted" class="mute-alert-dot" />
        </button>
        <button class="circle-tool" aria-label="退出直播间" @tap="goBack">
          <image class="tool-svg" src="/static/storefront/icons/live-close-white.png" mode="aspectFit" aria-hidden="true" />
        </button>
      </view>
    </view>

    <!-- 次级轻挂件行：左侧抖音风微公告 + 右上角精致领券小挂件 -->
    <view v-if="!cleanMode && (visiblePinnedNotice || activeCoupon)" class="studio-subbar" :style="{ top: (studioNoticesTopPx + 2) + 'px' }">
      <view class="subbar-left">
        <view v-if="visiblePinnedNotice" class="notice-mini" :class="{ expanded: noticeExpanded }" @tap="noticeExpanded = !noticeExpanded">
          <text class="notice-mini-tag">公告</text>
          <text class="notice-mini-text">{{ visiblePinnedNotice.content }}</text>
          <text class="notice-mini-close" aria-label="关闭公告" @tap.stop="noticeDismissed = true">×</text>
        </view>
      </view>
      <view class="subbar-right">
        <view v-if="activeCoupon" class="coupon-pendant" :class="{ claimed: claimedCoupons.has(activeCoupon.id) }" @tap="claimLiveCoupon">
          <text class="coupon-pendant-tag">直播券</text>
          <text class="coupon-pendant-val">{{ formatCouponSummary(activeCoupon) }}</text>
          <text class="coupon-pendant-cta">
            {{ claimedCoupons.has(activeCoupon.id) ? '已领' : (claimingCoupon ? '领取中' : '领券') }}
          </text>
        </view>
      </view>
    </view>

    <!-- 清屏模式恢复按钮 -->
    <button v-if="cleanMode" class="clean-restore-btn" @tap="cleanMode = false">退出清屏</button>

    <!-- 底部黄金交互区：左列（弹幕 + 说点什么）+ 右列（竖版讲解卡 + 小黄车/分享/点赞） -->
    <view v-if="!cleanMode" class="studio-bottom-stage" :style="keyboardHeight > 0 ? { bottom: (keyboardHeight + 10) + 'px' } : undefined">
      <!-- 非侵入式静音微提示（靠左贴底，绝不遮挡画面中心） -->
      <view v-if="streamOnline && muted && showUnmuteHint" class="unmute-micro-row">
        <button class="unmute-micro-pill" @tap="toggleMute">
          <image class="unmute-micro-svg" src="/static/storefront/icons/live-sound-on.png" mode="aspectFit" aria-hidden="true" />
          <text>点击开启声音</text>
        </button>
      </view>

      <!-- 实时成单播报飘条 -->
      <view v-if="orderTicker" class="order-ticker-row">
        <view class="order-ticker-pill">
          <text class="order-ticker-dot">刚拍</text>
          <text class="order-ticker-txt">{{ orderTicker.buyer_name }} 拍下了 {{ orderTicker.product_name }} × {{ orderTicker.quantity }}</text>
        </view>
      </view>

      <!-- 弹幕与竖版讲解卡左右并排 -->
      <view class="studio-mid-row">
        <scroll-view class="chat-stream" scroll-y :scroll-top="chatScrollTop" scroll-with-animation>
          <view class="chat-welcome">
            <text class="chat-sys-tag">平台</text>
            <text class="chat-welcome-text">欢迎来到「{{ detail.title }}」，产地直供新鲜速达</text>
          </view>
          <view v-for="item in visibleComments" :key="item.id" class="chat-bubble">
            <text v-if="item.sender_role === 'merchant'" class="chat-host-tag">主播</text>
            <text class="chat-author">{{ item.sender_name }}：</text>
            <text class="chat-content">{{ item.content }}</text>
          </view>
        </scroll-view>

        <!-- 仿抖音右下角竖版讲解商品小卡（动态音浪条 + 分字号价格 + 一键收起） -->
        <view v-if="showFeaturedCard && featuredProduct" class="explaining-vcard" @tap="openProduct(featuredProduct.id)">
          <view class="vcard-media">
            <ProductCover :src="storefrontPhotos(featuredProduct)[0]" :name="featuredProduct.name" :emoji-size="84" />
            <view class="vcard-live-tag">
              <text class="vcard-idx">{{ featuredProductIndex }}</text>
              <view class="eq-bars" aria-hidden="true">
                <view class="eq-bar eq-b1" />
                <view class="eq-bar eq-b2" />
                <view class="eq-bar eq-b3" />
              </view>
              <text class="vcard-live-txt">讲解中</text>
            </view>
            <text class="vcard-close" aria-label="收起讲解商品卡" @tap.stop="dismissFeatured">×</text>
          </view>
          <view class="vcard-body">
            <text class="vcard-name">{{ featuredProduct.name }}</text>
            <view class="vcard-foot">
              <view class="vcard-price-wrap">
                <text class="vcard-yen">¥</text>
                <text class="vcard-price-int">{{ splitPriceParts(featuredProduct.price).int }}</text>
                <text v-if="splitPriceParts(featuredProduct.price).dec" class="vcard-price-dec">{{ splitPriceParts(featuredProduct.price).dec }}</text>
              </view>
              <text class="vcard-buy">去抢</text>
            </view>
          </view>
        </view>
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

      <!-- 抖音经典底栏：左「说点什么」+ 右「小黄车 / 分享 / 点赞」 -->
      <view v-if="!showCommentBox" class="studio-dock">
        <button class="comment-trigger" :class="{ 'is-muted': isMuted }" @tap="openCommentInput">
          {{ isMuted ? '您已在本场直播中被禁言' : '说点什么…' }}
        </button>
        <button class="bag-dock-btn" aria-label="直播商品" @tap="showBagDrawer = true">
          <image class="bag-dock-svg" src="/static/storefront/icons/live-bag-white.png" mode="aspectFit" aria-hidden="true" />
          <text class="bag-dock-count">{{ detail.products.length }}</text>
          <view v-if="featuredProduct && !showFeaturedCard" class="bag-dock-dot" />
        </button>
        <!-- #ifdef MP-WEIXIN -->
        <button class="dock-circle" open-type="share" aria-label="分享直播">
          <image class="tool-svg" src="/static/storefront/icons/live-share-white.png" mode="aspectFit" aria-hidden="true" />
        </button>
        <!-- #endif -->
        <!-- #ifndef MP-WEIXIN -->
        <button class="dock-circle" aria-label="复制分享链接" @tap="copyShare">
          <image class="tool-svg" src="/static/storefront/icons/live-share-white.png" mode="aspectFit" aria-hidden="true" />
        </button>
        <!-- #endif -->
        <button class="dock-heart" aria-label="点赞" @tap="tapLike">
          <image class="dock-heart-svg" src="/static/storefront/icons/live-heart-filled.png" mode="aspectFit" aria-hidden="true" />
          <text v-if="likeCount > 0" class="dock-heart-badge">{{ likeCount > 999 ? '999+' : likeCount }}</text>
        </button>
      </view>

      <!-- 弹幕输入条 -->
      <view v-else class="comment-input-bar">
        <input
          v-model="commentDraft"
          class="comment-input"
          focus
          :adjust-position="false"
          maxlength="300"
          confirm-type="send"
          placeholder="发送实时弹幕…"
          @keyboardheightchange="onCommentKeyboardChange"
          @blur="keyboardHeight = 0"
          @confirm="submitComment"
        />
        <button class="comment-send" :disabled="sendingComment || !commentDraft.trim()" @tap="submitComment">发送</button>
        <button class="comment-cancel" @tap="showCommentBox = false; keyboardHeight = 0">收起</button>
      </view>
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
                    {{ item.specs?.some(s => s.is_active) ? '选规格' : '加购' }}
                  </button>
                  <button class="bag-buy-btn" :disabled="!item.stock_quantity" @tap.stop="openProduct(item.id)">
                    {{ item.stock_quantity ? '去抢购' : '售罄' }}
                  </button>
                </view>
              </view>
            </view>
          </view>
        </scroll-view>
      </view>
    </view>

    <!-- 直播间内多规格 SKU 选择弹窗（不退出直播画面） -->
    <view v-if="skuSheetProduct && selectedSheetSpec" class="bag-mask sku-mask" @tap="skuSheetProduct = null">
      <view class="sku-sheet" @tap.stop>
        <view class="sku-head">
          <view class="sku-thumb">
            <ProductCover :src="storefrontPhotos(skuSheetProduct)[0]" :name="skuSheetProduct.name" :emoji-size="44" />
          </view>
          <view class="sku-head-meta">
            <text class="sku-price">¥{{ yuan(selectedSheetSpec.price) }}</text>
            <text class="sku-stock">库存 {{ selectedSheetSpec.stock_quantity }} · {{ selectedSheetSpec.unit }}</text>
            <text class="sku-picked">已选：{{ selectedSheetSpec.label }}</text>
          </view>
          <button class="bag-sheet-close" @tap="skuSheetProduct = null">关闭</button>
        </view>
        <view class="sku-group">
          <text class="sku-group-label">选择规格</text>
          <view class="sku-pills">
            <button
              v-for="spec in activeSpecsForSheet"
              :key="spec.id"
              class="sku-pill"
              :class="{ active: spec.id === selectedSheetSpec.id, soldout: spec.stock_quantity < 1 }"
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
            <button class="sku-step-btn" :disabled="skuQty <= 1" @tap="skuQty = Math.max(1, skuQty - 1)">-</button>
            <text class="sku-step-val">{{ skuQty }}</text>
            <button class="sku-step-btn" :disabled="skuQty >= selectedSheetSpec.stock_quantity" @tap="skuQty = Math.min(selectedSheetSpec.stock_quantity, skuQty + 1)">+</button>
          </view>
        </view>
        <view class="sku-actions">
          <button class="sku-detail-btn" @tap="openSkuProductDetail">查看详情</button>
          <button class="sku-confirm-btn" :disabled="skuBusy || selectedSheetSpec.stock_quantity < 1" @tap="confirmSkuAddCart">
            {{ skuBusy ? '加购中…' : '加入购物车' }}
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
/* === 沉浸式 9:16 直播间样式 === */
.studio-page {
  position: relative;
  width: 100%;
  max-width: var(--ui-max-width, 760px);
  margin: 0 auto;
  height: 100vh;
  height: 100dvh;
  overflow: hidden;
  background: #101216;
  color: #fff;
}
.studio-video-layer { position: absolute; inset: 0; background: #101216; }
.studio-video, .studio-backdrop { width: 100%; height: 100%; object-fit: cover; display: block; }
.studio-backdrop { filter: brightness(0.68) saturate(1.1); }
.studio-scrim-top { position: absolute; top: 0; left: 0; right: 0; height: 112px; background: linear-gradient(180deg, rgba(0, 0, 0, 0.56), transparent); pointer-events: none; transition: opacity 0.2s ease; }
.studio-scrim-bottom { position: absolute; bottom: 0; left: 0; right: 0; height: 240px; background: linear-gradient(0deg, rgba(0, 0, 0, 0.72), transparent); pointer-events: none; transition: opacity 0.2s ease; }
.studio-scrim-top.is-clean, .studio-scrim-bottom.is-clean { opacity: 0.25; }
.studio-standby {
  position: absolute;
  top: 40%;
  left: 50%;
  transform: translate(-50%, -50%);
  z-index: 15;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 18px 24px;
  border-radius: 16px;
  background: rgba(16, 18, 22, 0.78);
  border: 1px solid rgba(255, 255, 255, 0.12);
  text-align: center;
  width: 78%;
}
.standby-pulse { width: 14px; height: 14px; border-radius: 50%; background: #dc2430; box-shadow: 0 0 0 8px rgba(220, 36, 48, 0.25); }
.standby-title { font-size: 16px; font-weight: 700; color: #fff; }
.standby-sub { font-size: 12px; color: rgba(255, 255, 255, 0.8); }
.standby-remind { margin-top: 6px; width: 100%; display: flex; flex-direction: column; align-items: center; gap: 6px; }
.standby-remind-btn {
  margin: 0;
  padding: 7px 18px;
  border-radius: 999px;
  background: #dc2430;
  color: #fff;
  font-size: 13px;
  font-weight: 700;
  line-height: 1.4;
}
.standby-remind-btn.done { background: rgba(255, 255, 255, 0.22); border: 1px solid rgba(255, 255, 255, 0.35); }
.standby-remind-btn[disabled] { opacity: 0.65; }
.standby-remind-status { font-size: 11px; color: #bbf7d0; line-height: 1.4; }
.standby-remind-status.warn { color: #fde68a; }
.standby-remind-note { font-size: 11px; color: rgba(255, 255, 255, 0.72); line-height: 1.45; }

.studio-top {
  position: absolute;
  top: calc(env(safe-area-inset-top, 12px) + 8px);
  left: 12px;
  right: 12px;
  z-index: 20;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}
.host-spacer { flex: 1; }
.host-capsule {
  display: flex;
  align-items: center;
  gap: 6px;
  height: 36px;
  padding: 2px 5px 2px 3px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.28);
  min-width: 0;
  flex: 0 1 auto;
  max-width: 66%;
}
.host-avatar-ring {
  width: 30px;
  height: 30px;
  padding: 1.5px;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.28);
  flex: none;
  box-sizing: border-box;
}
.host-avatar-ring.online {
  background: linear-gradient(135deg, #ff2c55 0%, #ff7a90 100%);
}
.host-avatar { width: 100%; height: 100%; border-radius: 50%; display: block; background: #262930; }
.host-meta { min-width: 0; display: flex; flex-direction: column; padding-right: 2px; }
.host-store { font-size: 12.5px; font-weight: 600; line-height: 1.2; color: #fff; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.host-stats { font-size: 9.5px; line-height: 1.25; color: rgba(255, 255, 255, 0.72); white-space: nowrap; }
.studio-follow {
  margin: 0;
  height: 24px;
  line-height: 24px;
  padding: 0 10px;
  border-radius: 999px;
  background: linear-gradient(90deg, #ff385c 0%, #fe2c55 100%);
  color: #fff;
  font-size: 11px;
  font-weight: 700;
  flex: none;
}
.studio-follow.done { background: rgba(255, 255, 255, 0.18); color: rgba(255, 255, 255, 0.9); }
.top-right-tools { display: flex; align-items: center; gap: 6px; flex: none; }
.viewer-count-pill {
  height: 28px;
  line-height: 28px;
  padding: 0 10px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.28);
  color: rgba(255, 255, 255, 0.92);
  font-size: 11px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.circle-tool {
  position: relative;
  margin: 0;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: rgba(0, 0, 0, 0.28);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  flex: none;
}
.mute-alert-dot {
  position: absolute;
  top: 2px;
  right: 2px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #ff385c;
}
.tool-svg { width: 15px; height: 15px; display: block; }

/* 次级轻挂件行：仿抖音左微公告 + 右上角精致领券挂件 */
.studio-subbar {
  position: absolute;
  top: calc(env(safe-area-inset-top, 12px) + 52px);
  left: 12px;
  right: 12px;
  z-index: 18;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  pointer-events: none;
}
.subbar-left { flex: 1; min-width: 0; max-width: 64%; display: flex; flex-direction: column; align-items: flex-start; pointer-events: none; }
.subbar-right { flex: none; display: flex; flex-direction: column; align-items: flex-end; pointer-events: none; }

.notice-mini {
  pointer-events: auto;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  max-width: 100%;
  padding: 3px 8px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.26);
  font-size: 11px;
  line-height: 1.4;
}
.notice-mini.expanded {
  border-radius: 11px;
  align-items: flex-start;
  padding: 6px 9px;
  background: rgba(0, 0, 0, 0.56);
}
.notice-mini-tag {
  color: #ffd666;
  font-size: 10.5px;
  font-weight: 700;
  flex: none;
}
.notice-mini-text {
  color: rgba(255, 255, 255, 0.9);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  min-width: 0;
  flex: 1;
}
.notice-mini.expanded .notice-mini-text { white-space: normal; overflow: visible; }
.notice-mini-close { color: rgba(255, 255, 255, 0.55); font-size: 13px; line-height: 1; padding: 0 2px; flex: none; }

.coupon-pendant {
  pointer-events: auto;
  width: 82px;
  padding: 6px 6px 7px;
  border-radius: 11px;
  background: linear-gradient(160deg, rgba(255, 56, 92, 0.94) 0%, rgba(212, 26, 46, 0.94) 100%);
  border: 1px solid rgba(255, 224, 230, 0.34);
  box-shadow: 0 6px 16px rgba(0, 0, 0, 0.24);
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 2px;
}
.coupon-pendant.claimed { background: rgba(0, 0, 0, 0.36); border-color: rgba(255, 255, 255, 0.14); box-shadow: none; }
.coupon-pendant-tag { font-size: 9.5px; color: #ffe4b5; font-weight: 700; letter-spacing: 0.4px; }
.coupon-pendant-val { font-size: 11.5px; font-weight: 800; color: #fff; line-height: 1.25; white-space: nowrap; }
.coupon-pendant-cta {
  margin-top: 2px;
  padding: 1.5px 10px;
  border-radius: 999px;
  background: #fff;
  color: #fe2c55;
  font-size: 10px;
  font-weight: 800;
  line-height: 1.35;
}
.coupon-pendant.claimed .coupon-pendant-cta { background: rgba(255, 255, 255, 0.16); color: rgba(255, 255, 255, 0.8); }

.clean-restore-btn {
  position: absolute;
  right: 14px;
  bottom: calc(env(safe-area-inset-bottom, 10px) + 16px);
  z-index: 25;
  margin: 0;
  padding: 6px 13px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.42);
  border: 1px solid rgba(255, 255, 255, 0.2);
  color: #fff;
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.3;
}

.studio-bottom-stage {
  position: absolute;
  left: 12px;
  right: 12px;
  bottom: calc(env(safe-area-inset-bottom, 10px) + 10px);
  z-index: 20;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.unmute-micro-row { display: flex; justify-content: flex-start; pointer-events: none; }
.unmute-micro-pill {
  pointer-events: auto;
  margin: 0;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.42);
  border: 1px solid rgba(255, 255, 255, 0.18);
  color: #fff;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.35;
}
.unmute-micro-svg { width: 12px; height: 12px; display: block; }

/* 底部抖音经典并排行：左弹幕（冰青昵称 + 顶部羽化）+ 右竖版商品小卡 */
.studio-mid-row {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 10px;
}
.chat-stream {
  flex: 1;
  min-width: 0;
  max-height: 156px;
  -webkit-mask-image: linear-gradient(to bottom, transparent 0%, #000 24%, #000 100%);
  mask-image: linear-gradient(to bottom, transparent 0%, #000 24%, #000 100%);
}
.chat-welcome, .chat-bubble {
  display: inline-block;
  max-width: 100%;
  margin-bottom: 5px;
  padding: 4px 9px;
  border-radius: 12px;
  background: rgba(0, 0, 0, 0.25);
  font-size: 12px;
  line-height: 1.42;
  word-break: break-word;
  text-shadow: 0 1px 2px rgba(0, 0, 0, 0.45);
}
.chat-sys-tag, .chat-host-tag {
  display: inline-block;
  margin-right: 4px;
  padding: 0 5px;
  border-radius: 4px;
  font-size: 9.5px;
  font-weight: 700;
  line-height: 1.5;
  vertical-align: 1px;
}
.chat-sys-tag { background: rgba(255, 214, 102, 0.22); color: #ffe082; }
.chat-host-tag { background: linear-gradient(90deg, #ff385c, #fe2c55); color: #fff; }
.chat-author { color: #8ce8ff; font-weight: 600; }
.chat-welcome-text { color: rgba(255, 232, 173, 0.96); }
.chat-content { color: rgba(255, 255, 255, 0.96); }

/* 仿抖音右下角竖版讲解商品小卡 */
.explaining-vcard {
  width: 112px;
  flex: none;
  border-radius: 11px;
  overflow: hidden;
  background: #ffffff;
  color: #161823;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.28);
}
.vcard-media {
  position: relative;
  width: 112px;
  height: 102px;
  background: linear-gradient(180deg, #f3f6f4 0%, #e7ece9 100%);
  overflow: hidden;
}
.vcard-live-tag {
  position: absolute;
  top: 5px;
  left: 5px;
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 6px 2px 4px;
  border-radius: 999px;
  background: rgba(22, 24, 35, 0.68);
}
.vcard-idx {
  min-width: 13px;
  height: 13px;
  line-height: 13px;
  border-radius: 999px;
  background: #fe2c55;
  color: #fff;
  font-size: 9px;
  font-weight: 800;
  text-align: center;
}
.eq-bars { display: inline-flex; align-items: flex-end; gap: 1.5px; height: 8px; }
.eq-bar { width: 1.5px; border-radius: 1px; background: #fff; }
.eq-b1 { height: 5px; animation: eqPulse 0.7s ease-in-out infinite; }
.eq-b2 { height: 8px; animation: eqPulse 0.7s ease-in-out 0.18s infinite; }
.eq-b3 { height: 4px; animation: eqPulse 0.7s ease-in-out 0.34s infinite; }
@keyframes eqPulse {
  0%, 100% { transform: scaleY(0.45); }
  50% { transform: scaleY(1); }
}
.vcard-live-txt { color: #fff; font-size: 9px; font-weight: 700; line-height: 1.2; }
.vcard-close {
  position: absolute;
  top: 5px;
  right: 5px;
  width: 17px;
  height: 17px;
  border-radius: 50%;
  background: rgba(0, 0, 0, 0.42);
  color: #fff;
  font-size: 11px;
  line-height: 17px;
  text-align: center;
}
.vcard-body { padding: 6px 7px 7px; display: flex; flex-direction: column; gap: 4px; }
.vcard-name {
  display: block;
  font-size: 11.5px;
  font-weight: 700;
  color: #161823;
  line-height: 1.25;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.vcard-foot { display: flex; align-items: flex-end; justify-content: space-between; gap: 4px; }
.vcard-price-wrap { display: inline-flex; align-items: baseline; color: #fe2c55; font-variant-numeric: tabular-nums; white-space: nowrap; }
.vcard-yen { font-size: 10px; font-weight: 800; }
.vcard-price-int { font-size: 15px; font-weight: 800; line-height: 1; }
.vcard-price-dec { font-size: 10.5px; font-weight: 700; }
.vcard-buy {
  padding: 2px 8px;
  border-radius: 999px;
  background: linear-gradient(90deg, #ff385c 0%, #fe2c55 100%);
  color: #fff;
  font-size: 10px;
  font-weight: 800;
  line-height: 1.4;
  flex: none;
}
@media (max-width: 360px) {
  .explaining-vcard { width: 100px; }
  .vcard-media { width: 100px; height: 90px; }
}

.hearts-layer { position: absolute; right: 0; bottom: 48px; width: 78px; height: 170px; pointer-events: none; overflow: visible; }
.floating-heart {
  position: absolute;
  bottom: 0;
  width: 22px;
  height: 22px;
  animation: floatUp 1.05s ease-out forwards;
}
@keyframes floatUp {
  0% { transform: translateY(0) scale(0.7); opacity: 1; }
  100% { transform: translateY(-150px) scale(1.25); opacity: 0; }
}

/* 仿抖音底栏：左说点什么 + 右小黄车/分享/轻透点赞 */
.studio-dock { display: flex; align-items: center; gap: 8px; }
.comment-trigger {
  flex: 1;
  min-width: 0;
  margin: 0;
  height: 36px;
  line-height: 36px;
  padding: 0 13px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.28);
  color: rgba(255, 255, 255, 0.78);
  font-size: 12.5px;
  text-align: left;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.bag-dock-btn {
  position: relative;
  margin: 0;
  width: 36px;
  height: 36px;
  border-radius: 10px;
  background: linear-gradient(155deg, #ffb020 0%, #ff6a00 55%, #fe2c55 100%);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  flex: none;
  box-shadow: 0 4px 12px rgba(254, 44, 85, 0.32);
}
.bag-dock-svg { width: 19px; height: 19px; display: block; }
.bag-dock-count {
  position: absolute;
  top: -4px;
  right: -4px;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  border-radius: 999px;
  background: #fff;
  color: #fe2c55;
  font-size: 9.5px;
  font-weight: 800;
  line-height: 16px;
  text-align: center;
}
.bag-dock-dot {
  position: absolute;
  left: -2px;
  top: -2px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #fde047;
  border: 1.5px solid #101216;
}
.dock-circle, .dock-heart {
  position: relative;
  overflow: visible;
  margin: 0;
  width: 36px;
  height: 36px;
  border-radius: 50%;
  background: rgba(0, 0, 0, 0.28);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  flex: none;
}
.dock-heart-svg { width: 18px; height: 18px; display: block; }
.dock-heart-badge {
  position: absolute;
  top: -3px;
  right: -3px;
  min-width: 17px;
  height: 14px;
  padding: 0 4px;
  border-radius: 999px;
  background: linear-gradient(90deg, #ff385c, #fe2c55);
  color: #fff;
  font-size: 9px;
  font-weight: 800;
  line-height: 14px;
  text-align: center;
}

.comment-input-bar { display: flex; align-items: center; gap: 8px; background: rgba(24, 24, 27, 0.94); padding: 8px; border-radius: 14px; }
.comment-input { flex: 1; height: 38px; padding: 0 12px; border-radius: 999px; background: #27272a; color: #fff; font-size: 13px; }
.comment-send { margin: 0; padding: 0 14px; height: 36px; line-height: 36px; border-radius: 999px; background: #dc2430; color: #fff; font-size: 13px; font-weight: 700; }
.comment-cancel { margin: 0; padding: 0 10px; height: 36px; line-height: 36px; border-radius: 999px; background: transparent; color: #a1a1aa; font-size: 12px; }

.bag-mask { position: fixed; inset: 0; z-index: 40; background: rgba(0, 0, 0, 0.55); display: flex; align-items: flex-end; justify-content: center; }
.bag-sheet { width: min(100%, var(--ui-max-width, 760px)); max-height: 70vh; background: #fff; color: #18181b; border-radius: 20px 20px 0 0; display: flex; flex-direction: column; overflow: hidden; }
.bag-sheet-head { display: flex; justify-content: space-between; align-items: center; padding: 14px 16px; border-bottom: 1px solid #f1f1f4; }
.bag-sheet-title { font-size: 15px; font-weight: 800; }
.bag-sheet-close { margin: 0; padding: 6px 12px; background: #f4f4f5; color: #52525b; border-radius: 999px; font-size: 12px; font-weight: 600; line-height: 1.2; }
.bag-sheet-list { width: 100%; box-sizing: border-box; padding: 12px 16px calc(env(safe-area-inset-bottom, 12px) + 12px); max-height: 56vh; }
.bag-empty { text-align: center; color: #71717a; padding: 30px 0; font-size: 13px; }
.bag-item { display: flex; gap: 12px; padding: 10px 0; border-bottom: 1px solid #f4f4f5; }
.bag-item-thumb { position: relative; width: 72px; height: 72px; border-radius: 10px; overflow: hidden; flex: none; }
.bag-item-index { position: absolute; top: 4px; left: 4px; padding: 1px 6px; border-radius: 6px; background: rgba(0, 0, 0, 0.65); color: #fff; font-size: 10px; font-weight: 700; }
.bag-item-meta { flex: 1; min-width: 0; display: flex; flex-direction: column; justify-content: space-between; }
.bag-item-title-row { display: flex; align-items: center; gap: 5px; }
.bag-item-live { padding: 1px 6px; border-radius: 4px; background: #dc2430; color: #fff; font-size: 10px; font-weight: 700; flex: none; }
.bag-item-name { font-size: 14px; font-weight: 700; color: #18181b; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.bag-item-stock { font-size: 11px; color: #71717a; }
.bag-item-foot { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.bag-item-price { font-size: 16px; font-weight: 800; color: #dc2430; }
.bag-item-btns { display: flex; gap: 6px; }
.bag-add-btn, .bag-buy-btn { margin: 0; padding: 5px 12px; border-radius: 999px; font-size: 12px; font-weight: 700; line-height: 1.3; }
.bag-add-btn { background: #fff1f2; color: #dc2430; }
.bag-buy-btn { background: #dc2430; color: #fff; }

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
.sku-confirm-btn::after { border: 0; }
</style>
