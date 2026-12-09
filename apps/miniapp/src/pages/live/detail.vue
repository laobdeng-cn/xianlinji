<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { onHide, onLoad, onShareAppMessage, onShareTimeline, onShow, onUnload } from '@dcloudio/uni-app'
import MarketPageHeader from '@/components/MarketPageHeader.vue'
import StoreMedia from '@/components/StoreMedia.vue'
import ProductCover from '@/components/ProductCover.vue'
import { CatalogApiError, fetchStore, yuan, type Product } from '@/services/api'
import { addToCart } from '@/services/cart'
import { fetchMe, isLoggedIn } from '@/services/consumer'
import { useLibraryToggle } from '@/services/consumer-library'
import {
  captureLiveVisit,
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
  type WechatShopEntry,
} from '@/services/live'
import { returnToInbox } from '@/services/notifications'
import { claimCampaign } from '@/services/platform-coupons'
import { marketHero, storefrontCover, storefrontPhotos } from '@/services/storefront-media'
import { getWechatLiveRuntime } from '@/services/wechat-live'

type FloatingHeart = { id: number; offset: number; hue: number }

const id = ref('')
const preview = ref(false)
const signedIn = ref(false)
const detail = ref<LiveDetail | null>(null)
const { saved: followingLive, changing: changingFollow, toggle: toggleFollow, refresh: refreshFollow } = useLibraryToggle('live_follow', () => detail.value?.store_id)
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

// Immersive room UI state
const muted = ref(true)
const showBagDrawer = ref(false)
const showCommentBox = ref(false)
const commentDraft = ref('')
const sendingComment = ref(false)
const floatingHearts = ref<FloatingHeart[]>([])
const h5VideoEl = ref<HTMLVideoElement | null>(null)
const playerReady = ref(false)
const chatScrollTop = ref(0)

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

function formatCouponSummary(c: LiveCouponBanner): string {
  const min = (c.minimum_cents / 100).toFixed(0)
  if (c.discount_bps) {
    const fold = ((10000 - c.discount_bps) / 1000).toFixed(1).replace(/\.0$/, '')
    return `满¥${min}享${fold}折`
  }
  return `满¥${min}减¥${(c.discount_cents / 100).toFixed(0)}`
}

function destroyHls() {
  if (hlsInstance) {
    try { hlsInstance.destroy() } catch {}
    hlsInstance = null
  }
  playerReady.value = false
}

async function attachH5Video() {
  // #ifdef H5
  destroyHls()
  await nextTick()
  const video = h5VideoEl.value
  const src = resolvedHls.value
  if (!video || !src || !streamOnline.value || !useImmersiveStudio.value) return
  try {
    const mod = await import('hls.js')
    const Hls = mod.default
    if (Hls.isSupported()) {
      const hls = new Hls({ lowLatencyMode: true, liveSyncDurationCount: 2, backBufferLength: 10 })
      hlsInstance = hls
      hls.loadSource(src)
      hls.attachMedia(video)
      hls.on(Hls.Events.MANIFEST_PARSED, () => {
        playerReady.value = true
        void video.play().catch(() => {})
      })
      hls.on(Hls.Events.ERROR, (_ev, data) => {
        if (data.fatal && data.type === Hls.ErrorTypes.NETWORK_ERROR) {
          setTimeout(() => { if (pageActive && streamOnline.value) hls.startLoad() }, 2000)
        }
      })
    } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
      video.src = src
      playerReady.value = true
      void video.play().catch(() => {})
    }
  } catch {
    video.src = src
    void video.play().catch(() => {})
  }
  // #endif
}

function toggleMute() {
  muted.value = !muted.value
  // #ifdef H5
  if (h5VideoEl.value) {
    h5VideoEl.value.muted = muted.value
    void h5VideoEl.value.play().catch(() => {})
  }
  // #endif
}

function scrollChatBottom() {
  chatScrollTop.value = comments.value.length * 120 + Date.now() % 10
}

function applyWsMessage(raw: string) {
  try {
    const msg = JSON.parse(raw)
    if (msg.type === 'init' && msg.state) {
      const s = msg.state
      streamOnline.value = Boolean(s.stream_online)
      playbackHlsUrl.value = s.playback?.hls_url || ''
      viewerCount.value = Number(s.viewer_count || 0)
      likeCount.value = Number(s.like_count || 0)
      featuredProductId.value = s.featured_product_id || null
      featuredProductOverride.value = s.featured_product || null
      activeCoupon.value = s.active_coupon || null
      pinnedComment.value = s.pinned_comment || null
      comments.value = Array.isArray(s.comments) ? s.comments : []
      scrollChatBottom()
      void attachH5Video()
    } else if (msg.type === 'viewer_count') {
      viewerCount.value = Number(msg.viewer_count || 0)
    } else if (msg.type === 'like') {
      likeCount.value = Number(msg.like_count || 0)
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
      if (detail.value) detail.value.featured_product_id = msg.featured_product_id || null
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
      if (detail.value) detail.value.status = 'ended'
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
  if (!id.value || !pageActive) return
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
    sock.onclose = () => {
      if (pageActive) wsReconnectTimer = setTimeout(connectRoomWs, 3000)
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
  task.onClose(() => {
    if (pageActive) wsReconnectTimer = setTimeout(connectRoomWs, 3000)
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
    playbackHlsUrl.value = loaded.playback?.hls_url || ''
    likeCount.value = Number(loaded.like_count ?? likeCount.value)
    viewerCount.value = Number(loaded.viewer_count ?? viewerCount.value)
    if (loaded.active_coupon !== undefined) activeCoupon.value = loaded.active_coupon
    const storeId = loaded.store_id
    if (coverStore !== storeId) {
      coverStore = storeId
      void fetchStore(storeId).then(store => { if (coverStore === storeId) cover.value = storefrontCover(store) }).catch(() => {})
    }
    if (!refresh) {
      if (!preview.value) {
        void refreshFollow()
        void fetchLiveRoomState(id.value).then(state => {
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
        }).catch(() => {})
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

async function quickAddCart(product: Product) {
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

watch(useImmersiveStudio, active => {
  if (active && streamOnline.value) void attachH5Video()
  else destroyHls()
})

onLoad(params => {
  id.value = typeof params?.id === 'string' ? params.id : ''
  preview.value = params?.pilot === '1'
  fromInbox.value = params?.from === 'inbox'
  focusProducts = params?.focus === 'products'
  signedIn.value = isLoggedIn()
  if (!id.value) {
    inactiveLink.value = true
    error.value = '缺少场次编号'
  }
})

onShow(() => {
  pageActive = true
  void load().then(ok => {
    if (ok && !preview.value && detail.value?.status !== 'ended') connectRoomWs()
  })
  stopRefresh()
  refreshTimer = setInterval(() => { if (detail.value) void load(true) }, 15000)
})

onHide(() => {
  pageActive = false
  stopRefresh()
  closeRoomWs()
  destroyHls()
})

onUnload(() => {
  pageActive = false
  stopRefresh()
  closeRoomWs()
  destroyHls()
})

onShareAppMessage(() => ({
  title: detail.value ? `${detail.value.store_name} · ${detail.value.title}` : '鲜邻集产地直供直播',
  path: `/pages/live/detail?id=${encodeURIComponent(id.value)}`,
}))

onShareTimeline(() => ({
  title: detail.value ? `${detail.value.store_name} · ${detail.value.title}` : '鲜邻集产地直供直播',
  query: `id=${encodeURIComponent(id.value)}`,
}))
</script>

<template>
  <!-- 模式 1：本地自建流媒体 / 云直播 CDN 沉浸式 9:16 直播间 -->
  <view v-if="useImmersiveStudio && detail" class="studio-page">
    <!-- 全屏背景视频层 -->
    <view class="studio-video-layer">
      <!-- #ifdef H5 -->
      <video
        v-if="streamOnline && resolvedHls"
        ref="h5VideoEl"
        class="studio-video"
        playsinline
        webkit-playsinline
        autoplay
        :muted="muted"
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
      <view class="studio-scrim-top" aria-hidden="true" />
      <view class="studio-scrim-bottom" aria-hidden="true" />

      <view v-if="!streamOnline" class="studio-standby">
        <view class="standby-pulse" />
        <text class="standby-title">{{ detail.status === 'scheduled' ? '直播即将开始' : '主播准备中 · 等待画面接入' }}</text>
        <text class="standby-sub">直播间弹幕、领券与小黄车已实时开启</text>
      </view>
    </view>

    <!-- 顶部悬浮主播与状态栏 -->
    <view class="studio-top">
      <view class="host-capsule">
        <image class="host-avatar" :src="cover || marketHero" mode="aspectFill" />
        <view class="host-meta">
          <text class="host-store">{{ detail.store_name }}</text>
          <text class="host-stats">{{ Math.max(viewerCount, 1) }}人观看 · {{ likeCount }}赞</text>
        </view>
        <button class="studio-follow" :class="{ done: followingLive }" :disabled="changingFollow" @tap="toggleFollow">
          {{ followingLive ? '已关注' : '+关注' }}
        </button>
      </view>
      <view class="top-right-tools">
        <view class="live-status-chip" :class="{ online: streamOnline }">
          <view class="status-dot" />
          <text>{{ streamOnline ? '直播中' : (detail.status === 'scheduled' ? '预告中' : '连线中') }}</text>
        </view>
        <button v-if="streamOnline" class="circle-tool" aria-label="声音开关" @tap="toggleMute">
          <text>{{ muted ? '🔇' : '🔊' }}</text>
        </button>
        <button class="circle-tool" aria-label="退出直播间" @tap="goBack"><text>✕</text></button>
      </view>
    </view>

    <!-- 置顶公告 & 推送优惠券浮条 -->
    <view class="studio-notices">
      <view v-if="pinnedComment" class="notice-pill">
        <text class="notice-tag">公告</text>
        <text class="notice-text">{{ pinnedComment.content }}</text>
      </view>
      <view v-if="activeCoupon" class="coupon-float" @tap="claimLiveCoupon">
        <view class="coupon-float-left">
          <text class="coupon-float-badge">直播专享券</text>
          <text class="coupon-float-title">{{ activeCoupon.title }} · {{ formatCouponSummary(activeCoupon) }}</text>
        </view>
        <button class="coupon-float-btn" :disabled="claimingCoupon">
          {{ claimedCoupons.has(activeCoupon.id) ? '已领取' : (claimingCoupon ? '领取中' : '立即领') }}
        </button>
      </view>
    </view>

    <!-- 静音提示胶囊（点一下开声音） -->
    <button v-if="streamOnline && muted" class="unmute-pill" @tap="toggleMute">
      点击开启直播声音 🔊
    </button>

    <!-- 左下实时弹幕 + 正在讲解浮卡 -->
    <view class="studio-bottom-stage">
      <scroll-view class="chat-stream" scroll-y :scroll-top="chatScrollTop" scroll-with-animation>
        <view class="chat-welcome">
          <text class="chat-sys-tag">鲜邻集</text>
          <text class="chat-welcome-text">欢迎来到「{{ detail.title }}」，产地直供新鲜速达！</text>
        </view>
        <view v-for="item in comments" :key="item.id" class="chat-bubble" :class="{ host: item.sender_role === 'merchant' }">
          <text v-if="item.sender_role === 'merchant'" class="chat-host-tag">主播</text>
          <text class="chat-author">{{ item.sender_name }}：</text>
          <text class="chat-content">{{ item.content }}</text>
        </view>
      </scroll-view>

      <!-- 实时「正在讲解」商品浮窗 -->
      <view v-if="featuredProduct" class="explaining-card" @tap="openProduct(featuredProduct.id)">
        <view class="explaining-thumb">
          <ProductCover :src="storefrontPhotos(featuredProduct)[0]" :name="featuredProduct.name" :emoji-size="38" />
          <text class="explaining-badge">讲解中</text>
        </view>
        <view class="explaining-info">
          <text class="explaining-name">{{ featuredProduct.name }}</text>
          <view class="explaining-price-row">
            <text class="explaining-price">¥{{ yuan(featuredProduct.price) }}</text>
            <text class="explaining-unit">/ {{ featuredProduct.unit }}</text>
          </view>
        </view>
        <view class="explaining-actions">
          <button class="explaining-cart" @tap.stop="quickAddCart(featuredProduct)">+加购</button>
          <button class="explaining-buy" @tap.stop="openProduct(featuredProduct.id)">去抢购</button>
        </view>
      </view>

      <!-- 飘心动画层 -->
      <view class="hearts-layer" aria-hidden="true">
        <text
          v-for="heart in floatingHearts"
          :key="heart.id"
          class="floating-heart"
          :style="{ right: (26 + heart.offset) + 'px' }"
        >❤</text>
      </view>

      <!-- 底部互动操作栏 -->
      <view v-if="!showCommentBox" class="studio-dock">
        <button class="bag-dock-btn" aria-label="直播商品" @tap="showBagDrawer = true">
          <text class="bag-dock-icon">🛍</text>
          <text class="bag-dock-count">{{ detail.products.length }}</text>
        </button>
        <button class="comment-trigger" @tap="openCommentInput">和主播说点什么…</button>
        <!-- #ifdef MP-WEIXIN -->
        <button class="dock-circle" open-type="share" aria-label="分享直播">↗</button>
        <!-- #endif -->
        <!-- #ifndef MP-WEIXIN -->
        <button class="dock-circle" aria-label="复制分享链接" @tap="copyShare">↗</button>
        <!-- #endif -->
        <button class="dock-heart" aria-label="点赞" @tap="tapLike">
          <text class="dock-heart-icon">❤</text>
          <text class="dock-heart-num">{{ likeCount > 999 ? '999+' : likeCount }}</text>
        </button>
      </view>

      <!-- 弹幕输入条 -->
      <view v-else class="comment-input-bar">
        <input
          v-model="commentDraft"
          class="comment-input"
          focus
          maxlength="300"
          confirm-type="send"
          placeholder="发送实时弹幕…"
          @confirm="submitComment"
        />
        <button class="comment-send" :disabled="sendingComment || !commentDraft.trim()" @tap="submitComment">发送</button>
        <button class="comment-cancel" @tap="showCommentBox = false">收起</button>
      </view>
    </view>

    <!-- 小黄车商品抽屉 -->
    <view v-if="showBagDrawer" class="bag-mask" @tap="showBagDrawer = false">
      <view class="bag-sheet" @tap.stop>
        <view class="bag-sheet-head">
          <text class="bag-sheet-title">本场直播商品（{{ detail.products.length }}）</text>
          <button class="bag-sheet-close" @tap="showBagDrawer = false">✕</button>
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
                  <button class="bag-add-btn" :disabled="!item.stock_quantity" @tap.stop="quickAddCart(item)">加购</button>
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
      <view id="live-local-products" class="section-header"><text class="section-name">{{ shopProducts.length ? '鲜邻集站内商品' : '场次商品' }}</text><text class="refresh" @tap="load()">刷新</text></view>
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
  width: 100vw;
  height: 100vh;
  overflow: hidden;
  background: #101216;
  color: #fff;
}
.studio-video-layer { position: absolute; inset: 0; background: #101216; }
.studio-video, .studio-backdrop { width: 100%; height: 100%; object-fit: cover; display: block; }
.studio-backdrop { filter: brightness(0.68) saturate(1.1); }
.studio-scrim-top { position: absolute; top: 0; left: 0; right: 0; height: 140px; background: linear-gradient(180deg, rgba(0, 0, 0, 0.65), transparent); pointer-events: none; }
.studio-scrim-bottom { position: absolute; bottom: 0; left: 0; right: 0; height: 340px; background: linear-gradient(0deg, rgba(0, 0, 0, 0.82), transparent); pointer-events: none; }
.studio-standby {
  position: absolute;
  top: 40%;
  left: 50%;
  transform: translate(-50%, -50%);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 18px 24px;
  border-radius: 16px;
  background: rgba(16, 18, 22, 0.68);
  backdrop-filter: blur(8px);
  text-align: center;
  width: 78%;
}
.standby-pulse { width: 14px; height: 14px; border-radius: 50%; background: #dc2430; box-shadow: 0 0 0 8px rgba(220, 36, 48, 0.25); }
.standby-title { font-size: 16px; font-weight: 700; color: #fff; }
.standby-sub { font-size: 12px; color: rgba(255, 255, 255, 0.78); }

.studio-top {
  position: absolute;
  top: calc(env(safe-area-inset-top, 12px) + 10px);
  left: 12px;
  right: 12px;
  z-index: 20;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}
.host-capsule {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 6px 4px 4px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.48);
  backdrop-filter: blur(8px);
  max-width: 64%;
}
.host-avatar { width: 34px; height: 34px; border-radius: 50%; flex: none; background: #262930; }
.host-meta { min-width: 0; display: flex; flex-direction: column; }
.host-store { font-size: 13px; font-weight: 700; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.host-stats { font-size: 10px; color: rgba(255, 255, 255, 0.8); white-space: nowrap; }
.studio-follow {
  margin: 0;
  padding: 4px 10px;
  border-radius: 999px;
  background: #dc2430;
  color: #fff;
  font-size: 11px;
  font-weight: 700;
  line-height: 1.4;
  flex: none;
}
.studio-follow.done { background: rgba(255, 255, 255, 0.2); }
.top-right-tools { display: flex; align-items: center; gap: 6px; }
.live-status-chip {
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 5px 10px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.48);
  font-size: 11px;
  font-weight: 600;
}
.live-status-chip.online { background: rgba(220, 36, 48, 0.88); }
.status-dot { width: 6px; height: 6px; border-radius: 50%; background: #fff; }
.circle-tool {
  margin: 0;
  width: 32px;
  height: 32px;
  border-radius: 50%;
  background: rgba(0, 0, 0, 0.48);
  color: #fff;
  font-size: 14px;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
}

.studio-notices {
  position: absolute;
  top: calc(env(safe-area-inset-top, 12px) + 58px);
  left: 12px;
  right: 12px;
  z-index: 18;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.notice-pill {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 10px;
  border-radius: 10px;
  background: rgba(245, 158, 11, 0.28);
  border: 1px solid rgba(251, 191, 36, 0.45);
  backdrop-filter: blur(8px);
  font-size: 12px;
}
.notice-tag { padding: 1px 6px; border-radius: 4px; background: #f59e0b; color: #18181b; font-size: 10px; font-weight: 800; flex: none; }
.notice-text { flex: 1; color: #fef3c7; }

.coupon-float {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 9px 12px;
  border-radius: 12px;
  background: linear-gradient(90deg, rgba(220, 36, 48, 0.92), rgba(239, 68, 68, 0.88));
  box-shadow: 0 6px 18px rgba(220, 36, 48, 0.35);
}
.coupon-float-left { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.coupon-float-badge { font-size: 10px; opacity: 0.9; font-weight: 600; }
.coupon-float-title { font-size: 13px; font-weight: 700; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.coupon-float-btn {
  margin: 0;
  padding: 5px 12px;
  border-radius: 999px;
  background: #fff;
  color: #dc2430;
  font-size: 12px;
  font-weight: 700;
  line-height: 1.4;
  flex: none;
}

.unmute-pill {
  position: absolute;
  top: 52%;
  left: 50%;
  transform: translate(-50%, -50%);
  z-index: 16;
  margin: 0;
  padding: 8px 18px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.62);
  border: 1px solid rgba(255, 255, 255, 0.25);
  color: #fff;
  font-size: 13px;
  font-weight: 600;
}

.studio-bottom-stage {
  position: absolute;
  left: 12px;
  right: 12px;
  bottom: calc(env(safe-area-inset-bottom, 10px) + 12px);
  z-index: 20;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.chat-stream {
  max-height: 175px;
  width: 78%;
}
.chat-welcome, .chat-bubble {
  display: inline-block;
  max-width: 100%;
  margin-bottom: 6px;
  padding: 5px 10px;
  border-radius: 12px;
  background: rgba(0, 0, 0, 0.42);
  font-size: 12px;
  line-height: 1.45;
  word-break: break-word;
}
.chat-bubble.host { background: rgba(220, 36, 48, 0.52); }
.chat-sys-tag, .chat-host-tag {
  display: inline-block;
  margin-right: 5px;
  padding: 1px 5px;
  border-radius: 4px;
  background: #dc2430;
  color: #fff;
  font-size: 10px;
  font-weight: 700;
}
.chat-author { color: #fde68a; font-weight: 600; }
.chat-welcome-text, .chat-content { color: #fff; }

.explaining-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.96);
  color: #18181b;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.28);
}
.explaining-thumb { position: relative; width: 54px; height: 54px; border-radius: 10px; overflow: hidden; flex: none; }
.explaining-badge {
  position: absolute;
  left: 0;
  bottom: 0;
  right: 0;
  text-align: center;
  font-size: 9px;
  font-weight: 700;
  background: rgba(220, 36, 48, 0.92);
  color: #fff;
  padding: 1px 0;
}
.explaining-info { flex: 1; min-width: 0; }
.explaining-name { display: block; font-size: 13px; font-weight: 700; color: #18181b; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.explaining-price-row { display: flex; align-items: baseline; gap: 4px; margin-top: 4px; }
.explaining-price { font-size: 16px; font-weight: 800; color: #dc2430; }
.explaining-unit { font-size: 11px; color: #71717a; }
.explaining-actions { display: flex; gap: 6px; flex: none; }
.explaining-cart, .explaining-buy {
  margin: 0;
  padding: 6px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 700;
  line-height: 1.3;
}
.explaining-cart { background: #fff1f2; color: #dc2430; }
.explaining-buy { background: #dc2430; color: #fff; }

.hearts-layer { position: absolute; right: 0; bottom: 56px; width: 90px; height: 180px; pointer-events: none; overflow: visible; }
.floating-heart {
  position: absolute;
  bottom: 0;
  font-size: 22px;
  color: #ff4d6d;
  animation: floatUp 1.05s ease-out forwards;
}
@keyframes floatUp {
  0% { transform: translateY(0) scale(0.7); opacity: 1; }
  100% { transform: translateY(-150px) scale(1.25); opacity: 0; }
}

.studio-dock { display: flex; align-items: center; gap: 8px; }
.bag-dock-btn {
  position: relative;
  margin: 0;
  width: 44px;
  height: 44px;
  border-radius: 12px;
  background: linear-gradient(135deg, #f97316, #dc2430);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  flex: none;
}
.bag-dock-icon { font-size: 20px; }
.bag-dock-count {
  position: absolute;
  top: -4px;
  right: -4px;
  min-width: 18px;
  height: 18px;
  padding: 0 4px;
  border-radius: 999px;
  background: #fff;
  color: #dc2430;
  font-size: 10px;
  font-weight: 800;
  line-height: 18px;
  text-align: center;
}
.comment-trigger {
  flex: 1;
  margin: 0;
  height: 40px;
  line-height: 40px;
  padding: 0 14px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.45);
  color: rgba(255, 255, 255, 0.8);
  font-size: 13px;
  text-align: left;
}
.dock-circle, .dock-heart {
  margin: 0;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  background: rgba(0, 0, 0, 0.45);
  color: #fff;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 0;
  flex: none;
  font-size: 16px;
}
.dock-heart { background: rgba(220, 36, 48, 0.88); }
.dock-heart-icon { font-size: 15px; line-height: 1; }
.dock-heart-num { font-size: 9px; line-height: 1.1; font-weight: 700; }

.comment-input-bar { display: flex; align-items: center; gap: 8px; background: rgba(24, 24, 27, 0.94); padding: 8px; border-radius: 14px; }
.comment-input { flex: 1; height: 36px; padding: 0 12px; border-radius: 999px; background: #27272a; color: #fff; font-size: 13px; }
.comment-send { margin: 0; padding: 0 14px; height: 34px; line-height: 34px; border-radius: 999px; background: #dc2430; color: #fff; font-size: 13px; font-weight: 700; }
.comment-cancel { margin: 0; padding: 0 10px; height: 34px; line-height: 34px; border-radius: 999px; background: transparent; color: #a1a1aa; font-size: 12px; }

.bag-mask { position: fixed; inset: 0; z-index: 40; background: rgba(0, 0, 0, 0.55); display: flex; align-items: flex-end; }
.bag-sheet { width: 100%; max-height: 70vh; background: #fff; color: #18181b; border-radius: 20px 20px 0 0; display: flex; flex-direction: column; overflow: hidden; }
.bag-sheet-head { display: flex; justify-content: space-between; align-items: center; padding: 14px 16px; border-bottom: 1px solid #f1f1f4; }
.bag-sheet-title { font-size: 15px; font-weight: 800; }
.bag-sheet-close { margin: 0; padding: 4px 10px; background: #f4f4f5; color: #52525b; border-radius: 999px; font-size: 13px; line-height: 1.2; }
.bag-sheet-list { padding: 12px 16px calc(env(safe-area-inset-bottom, 12px) + 12px); max-height: 56vh; }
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

/* === 模式 2：视频号 / 结束场次原有样式 === */
.live-detail-page { padding-top:0; background:#faf6ed; }
.room { overflow:hidden; background:#fff9ec; color:#213d29; border-radius:22rpx; }
.room-media { position:relative; }
.room-cover { height:100%; width:100%; background:#dce8cb; }
.room-badge { position:absolute; bottom:17rpx; left:17rpx; padding:7rpx 16rpx; background:#b74316; border-radius:24rpx; color:#fff; font-size:24rpx; font-weight:750; }
.room-head { margin-top:11rpx; color:#4d6556; }
.room-head,.product-row,.product-name { display:flex; gap:12rpx; align-items:center; }
.room-head { justify-content:space-between; font-size:23rpx; }
.room-title,.room-copy,.price { display:block; }.room-title { color:#1c3827; font-weight:800; overflow-wrap:anywhere; }
.room-copy { margin-top:12rpx; font-size:23rpx; white-space:pre-line; }
.channels-entry { margin-top:22rpx; }
.watch-button { margin:0; background:#c64e0f; color:#fff; border-radius:36rpx; font-weight:700; line-height:1.4; padding:16rpx; }
.channels-message,.profile-fallback { display:block; margin-top:12rpx; font-size:23rpx; }
.profile-fallback { text-decoration:underline; }
.shop-product { margin-bottom:13rpx; }
.shop-hint { display:block; color:#55695e; font-size:23rpx; line-height:1.5; margin-bottom:14rpx; }
.refresh,.product-action { color:#176747; font-size:23rpx; padding:12rpx 0; flex:none; }
.retry { display:block; margin-top:12rpx; }
.inbox-live-actions { display:flex; flex-wrap:wrap; justify-content:center; gap:8px; margin-top:12px; }
.inbox-live-actions button { margin:0; }
.product-action.sold { color:#765c48; }.thumb { flex:none; overflow:hidden; border-radius:14rpx; }
.product-meta { flex:1; min-width:0; }.product-name { flex-wrap:wrap; font-weight:750; color:#244736; font-size:26rpx; overflow-wrap:anywhere; }
.featured { color:#815129; background:#f9edda; padding:4rpx 9rpx; border-radius:8rpx; font-size:19rpx; white-space:nowrap; }
.price { margin-top:10rpx; color:#a8462b; font-size:25rpx; font-weight:750; }.price text { font-weight:400; color:#65766b; font-size:21rpx; }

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
</style>
