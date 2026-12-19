<template>
  <view class="m-live-page ui-page">
    <AccountPageHeader title="移动直播中控台" />

    <view class="m-body">
      <!-- 顶部黑金直播状态主卡 -->
      <view class="live-hero">
        <image class="hero-bg" src="/static/storefront/merchant/workbench-hero.jpg" mode="aspectFill" aria-hidden="true" />
        <view class="hero-scrim" aria-hidden="true" />
        <view class="live-hero-content">
          <view class="live-hero-top">
            <view class="live-status-row">
              <view class="live-pill" :class="activeSession?.status || 'idle'">
                <view v-if="activeSession?.status === 'live'" class="live-dot" aria-hidden="true" />
                <text>{{ sessionStatusLabel(activeSession?.status) }}</text>
              </view>
              <text v-if="roomState?.stream_config" class="signal-pill" :class="{ on: roomState.stream_config.stream_online }">
                {{ roomState.stream_config.stream_online ? '推流画面在线' : '等待推流接入' }}
              </text>
            </view>
            <view class="hero-top-actions">
              <button v-if="sessions.length > 1" class="gold-outline-btn" @tap="openSessionPicker">切换场次</button>
              <button class="gold-outline-btn" @tap="openCreateSheet">+ 新建场次</button>
            </view>
          </view>

          <view v-if="activeSession" class="session-head-copy">
            <text class="session-title">{{ activeSession.title }}</text>
            <text class="session-sub">
              {{ activeSession.store_name }} · {{ streamModeLabel(activeSession.stream_mode) }}
            </text>
          </view>
          <view v-else class="session-head-copy">
            <text class="session-title">暂未创建直播场次</text>
            <text class="session-sub">手机一键开播，边摘边播实时讲解与发券</text>
          </view>

          <!-- 直播实时战报条 -->
          <view v-if="activeSession" class="stats-strip">
            <view class="stat-cell">
              <text class="stat-val">{{ roomState?.online_count ?? 0 }}</text>
              <text class="stat-label">实时在线</text>
            </view>
            <view class="stat-divider" />
            <view class="stat-cell">
              <text class="stat-val">{{ roomState?.like_count ?? 0 }}</text>
              <text class="stat-label">获赞数</text>
            </view>
            <view class="stat-divider" />
            <view class="stat-cell">
              <text class="stat-val">{{ roomState?.metrics?.paid_orders ?? activeSession.metrics?.paid_orders ?? 0 }}</text>
              <text class="stat-label">本场成单</text>
            </view>
            <view class="stat-divider" />
            <view class="stat-cell">
              <text class="stat-val">¥{{ roomState?.metrics?.gross_amount ?? activeSession.metrics?.gross_amount ?? '0.00' }}</text>
              <text class="stat-label">本场成交额</text>
            </view>
          </view>

          <!-- 一键开播 / 停播主操作栏 -->
          <view v-if="activeSession" class="broadcast-bar">
            <button
              v-if="activeSession.status === 'draft' || activeSession.status === 'scheduled'"
              class="crimson-btn flex-1"
              :disabled="transitioning"
              @tap="startLive"
            >
              {{ transitioning ? '开播中…' : '立即开播上线' }}
            </button>
            <button
              v-else-if="activeSession.status === 'live'"
              class="end-live-btn flex-1"
              :disabled="transitioning"
              @tap="confirmEndLive"
            >
              {{ transitioning ? '结束中…' : '结束本场直播' }}
            </button>
            <button
              v-else
              class="crimson-btn flex-1"
              @tap="openCreateSheet"
            >
              新建下一场直播
            </button>
            <button
              v-if="activeSession.status !== 'ended'"
              class="stream-toggle-btn"
              @tap="streamPanelOpen = !streamPanelOpen"
            >
              {{ streamPanelOpen ? '收起推流' : '推流参数' }}
            </button>
          </view>
          <view v-else class="broadcast-bar">
            <button class="crimson-btn flex-1" @tap="openCreateSheet">立即创建首场直播</button>
          </view>
        </view>
      </view>

      <!-- 双模式推流参数 + 小程序直推面板 -->
      <view v-if="activeSession && streamPanelOpen && roomState?.stream_config" class="surface-card stream-card">
        <view class="card-head">
          <text class="card-title">推流接入参数（OBS / 手机推流器）</text>
          <button class="text-red-btn" :disabled="rotatingKey" @tap="rotateKey">
            {{ rotatingKey ? '重置中…' : '重置密钥' }}
          </button>
        </view>

        <view class="copy-row">
          <view class="copy-copy">
            <text class="copy-label">RTMP 服务器</text>
            <text class="copy-val">{{ roomState.stream_config.rtmp_server }}</text>
          </view>
          <button class="pill-outline" @tap="copyText(roomState.stream_config.rtmp_server, 'RTMP 服务器')">复制</button>
        </view>

        <view class="copy-row">
          <view class="copy-copy">
            <text class="copy-label">串流密钥（含鉴权签名）</text>
            <text class="copy-val">{{ roomState.stream_config.rtmp_stream_key }}</text>
          </view>
          <button class="pill-outline" @tap="copyText(roomState.stream_config.rtmp_stream_key, '串流密钥')">复制</button>
        </view>

        <view class="copy-row">
          <view class="copy-copy">
            <text class="copy-label">完整推流地址（RTMP Full）</text>
            <text class="copy-val">{{ roomState.stream_config.rtmp_url }}</text>
          </view>
          <button class="pill-outline" @tap="copyText(roomState.stream_config.rtmp_url, '完整推流地址')">复制</button>
        </view>

        <!-- #ifdef MP-WEIXIN -->
        <view class="pusher-section">
          <view class="card-head">
            <text class="pusher-title">微信小程序摄像头直推（live-pusher）</text>
            <button class="pill-solid sm" @tap="pusherEnabled = !pusherEnabled">
              {{ pusherEnabled ? '关闭推流画面' : '开启手机直推' }}
            </button>
          </view>
          <text class="pusher-note">需在微信公众平台为正式小程序开通「实时音视频录制 live-pusher」类目后生效；未开通前请复制上方 RTMP 参数配合 OBS / Larix 推流。</text>
          <view v-if="pusherEnabled" class="pusher-box">
            <live-pusher
              id="merchantLivePusher"
              class="live-pusher-view"
              :url="roomState.stream_config.rtmp_url"
              mode="SD"
              aspect="9:16"
              :autopush="true"
              :muted="pusherMuted"
              :beauty="3"
              @statechange="onPusherState"
              @error="onPusherError"
            />
            <view class="pusher-controls">
              <button class="pill-outline" @tap="switchCamera">翻转镜头</button>
              <button class="pill-outline" @tap="pusherMuted = !pusherMuted">
                {{ pusherMuted ? '取消静音' : '麦克风静音' }}
              </button>
            </view>
          </view>
        </view>
        <!-- #endif -->
      </view>

      <!-- 单手场控 3 页签（讲解挂品 / 直播发券 / 弹幕场控） -->
      <view v-if="activeSession" class="studio-tabs">
        <button
          v-for="tab in studioTabs"
          :key="tab.key"
          class="studio-tab"
          :class="{ active: activeTab === tab.key }"
          @tap="activeTab = tab.key"
        >
          {{ tab.label }}
        </button>
      </view>

      <!-- Tab 1：讲解挂品 -->
      <view v-if="activeSession && activeTab === 'products'" class="surface-card">
        <view class="card-head">
          <text class="card-title">本场挂品（{{ sessionProducts.length }} 件）</text>
          <button
            v-if="activeSession.status !== 'ended'"
            class="text-red-btn"
            @tap="openMountSheet"
          >
            + 增减挂品
          </button>
        </view>

        <view v-if="!sessionProducts.length" class="empty-inner">
          <image class="empty-art" src="/static/storefront/merchant/empty-basket.jpg" mode="aspectFit" aria-hidden="true" />
          <text class="empty-title">本场暂未挂载商品</text>
          <text class="empty-sub">点击右上角「增减挂品」挂载本店在售商品</text>
        </view>

        <view v-for="(item, idx) in sessionProducts" :key="item.id" class="mount-row">
          <view class="mount-index">{{ idx + 1 }}</view>
          <view class="mount-thumb">
            <ProductCover :src="productThumb(item)" :name="item.name" :emoji-size="34" style="display:block;width:100%;height:100%" />
          </view>
          <view class="mount-info">
            <view class="mount-name-row">
              <text class="mount-name">{{ item.name }}</text>
              <text v-if="roomState?.featured_product_id === item.id" class="explaining-tag">讲解中</text>
            </view>
            <text class="mount-meta">¥{{ yuan(item.price) }} · 库存 {{ item.stock_quantity }}</text>
          </view>
          <button
            v-if="activeSession.status !== 'ended'"
            class="mount-btn"
            :class="{ active: roomState?.featured_product_id === item.id }"
            :disabled="busyAction === 'feat-' + item.id"
            @tap="toggleFeatured(item.id)"
          >
            {{ roomState?.featured_product_id === item.id ? '撤下讲解' : '设为讲解' }}
          </button>
        </view>
      </view>

      <!-- Tab 2：直播发券 -->
      <view v-if="activeSession && activeTab === 'coupons'" class="surface-card">
        <view class="card-head">
          <text class="card-title">直播专享券推送</text>
          <button
            v-if="roomState?.active_coupon && activeSession.status !== 'ended'"
            class="text-red-btn"
            :disabled="busyAction === 'coupon-clear'"
            @tap="pushCoupon(null)"
          >
            撤回当前券
          </button>
        </view>

        <view v-if="roomState?.active_coupon" class="active-coupon-banner">
          <text class="active-coupon-tag">正在直播间展示</text>
          <text class="active-coupon-title">{{ roomState.active_coupon.title }}</text>
          <text class="active-coupon-meta">{{ couponSummary(roomState.active_coupon) }}</text>
        </view>

        <view v-if="!(roomState?.available_coupons?.length)" class="empty-inner">
          <image class="empty-art" src="/static/storefront/merchant/empty-basket.jpg" mode="aspectFit" aria-hidden="true" />
          <text class="empty-title">暂无可推送的生效优惠券</text>
          <text class="empty-sub">在电脑端商家中心创建店铺优惠券后，即可在此一键弹窗推送</text>
        </view>

        <view v-for="c in roomState?.available_coupons || []" :key="c.id" class="coupon-row">
          <view class="coupon-copy">
            <text class="coupon-name">{{ c.title }}</text>
            <text class="coupon-meta">{{ couponSummary(c) }}</text>
          </view>
          <button
            v-if="activeSession.status !== 'ended'"
            class="mount-btn"
            :class="{ active: roomState?.active_coupon?.id === c.id }"
            :disabled="busyAction === 'coupon-' + c.id"
            @tap="pushCoupon(roomState?.active_coupon?.id === c.id ? null : c.id)"
          >
            {{ roomState?.active_coupon?.id === c.id ? '撤回展示' : '推送弹窗' }}
          </button>
        </view>
      </view>

      <!-- Tab 3：弹幕与置顶公告场控 -->
      <view v-if="activeSession && activeTab === 'comments'" class="surface-card">
        <view class="card-head">
          <text class="card-title">实时弹幕与主播公告</text>
          <button class="text-red-btn" @tap="refreshRoomState">刷新弹幕</button>
        </view>

        <view v-if="roomState?.pinned_comment" class="pinned-box">
          <text class="pinned-tag">置顶公告</text>
          <text class="pinned-text">{{ roomState.pinned_comment.content }}</text>
        </view>

        <view v-if="activeSession.status !== 'ended'" class="composer-box">
          <view class="composer-row">
            <input
              v-model="commentDraft"
              class="composer-input"
              placeholder="输入主播回复或直播间公告…"
              confirm-type="send"
              :disabled="sendingComment"
              @confirm="sendHostComment"
            />
            <button class="pill-solid" :disabled="sendingComment || !commentDraft.trim()" @tap="sendHostComment">
              发送
            </button>
          </view>
          <view class="pin-toggle" @tap="pinNextComment = !pinNextComment">
            <view class="pin-check" :class="{ checked: pinNextComment }">{{ pinNextComment ? '✓' : '' }}</view>
            <text class="pin-label">同步置顶为直播间顶部公告</text>
          </view>
        </view>

        <view v-if="!(roomState?.comments?.length)" class="empty-inner">
          <image class="empty-art" src="/static/storefront/merchant/empty-basket.jpg" mode="aspectFit" aria-hidden="true" />
          <text class="empty-title">暂无直播弹幕</text>
          <text class="empty-sub">可先发送一条置顶公告欢迎进入直播间的会员</text>
        </view>

        <view v-for="msg in reversedComments" :key="msg.id" class="comment-row">
          <view class="comment-body">
            <view class="comment-head">
              <text class="comment-role" :class="msg.sender_role">
                {{ msg.sender_role === 'merchant' ? '主播' : msg.sender_role === 'system' ? '系统' : '会员' }}
              </text>
              <text class="comment-sender">{{ msg.sender_name }}</text>
              <text v-if="msg.is_pinned" class="comment-pin-chip">置顶</text>
            </view>
            <text class="comment-text">{{ msg.content }}</text>
          </view>
          <view v-if="activeSession.status !== 'ended'" class="comment-ops">
            <button class="tiny-op" @tap="removeComment(msg.id)">删评</button>
            <button
              v-if="msg.sender_role === 'consumer' && msg.user_id"
              class="tiny-op warn"
              @tap="toggleMute(msg.user_id)"
            >
              {{ isMuted(msg.user_id) ? '解禁' : '禁言' }}
            </button>
          </view>
        </view>
      </view>
    </view>

    <!-- 新建直播场次抽屉 -->
    <view v-if="createSheetOpen" class="sheet-mask" @tap="createSheetOpen = false">
      <view class="sheet-panel" @tap.stop>
        <view class="sheet-head">
          <text class="sheet-title">新建手机直播场次</text>
          <button class="sheet-close" @tap="createSheetOpen = false">关闭</button>
        </view>

        <view class="field-row">
          <text class="field-label">直播标题</text>
          <input v-model="newTitle" class="field-input" maxlength="60" placeholder="例如：今日基地现摘 · 时令鲜蔬专场" />
        </view>

        <view class="field-row">
          <text class="field-label">推流模式</text>
          <view class="mode-chips">
            <button
              class="mode-chip"
              :class="{ active: newMode === 'self_hosted' }"
              @tap="newMode = 'self_hosted'"
            >
              自建低延迟 / 手机直推
            </button>
            <button
              class="mode-chip"
              :class="{ active: newMode === 'cloud_cdn' }"
              @tap="newMode = 'cloud_cdn'"
            >
              云直播 CDN
            </button>
          </view>
        </view>

        <view v-if="newMode === 'cloud_cdn'" class="field-row">
          <text class="field-label">云直播拉流地址（HLS .m3u8）</text>
          <input v-model="newHlsUrl" class="field-input" placeholder="https://live.example.com/.../index.m3u8" />
        </view>

        <view class="field-row">
          <text class="field-label">挂载本场在售商品（至少选 1 件，已选 {{ selectedMountIds.length }} 件）</text>
          <view v-if="!onSaleProducts.length" class="sheet-warn">暂无已审核上架的商品，请先到商品管理上架。</view>
          <view class="pick-list">
            <view
              v-for="p in onSaleProducts"
              :key="p.id"
              class="pick-chip"
              :class="{ picked: selectedMountIds.includes(p.id) }"
              @tap="togglePickProduct(p.id)"
            >
              <text class="pick-name">{{ p.name }}</text>
              <text class="pick-price">¥{{ yuan(p.price) }}</text>
            </view>
          </view>
        </view>

        <text v-if="sheetError" class="sheet-error">{{ sheetError }}</text>

        <view class="sheet-btn-row">
          <button class="sheet-outline-btn" :disabled="creating" @tap="submitCreate(false)">存为草稿</button>
          <button class="sheet-primary-btn" :disabled="creating" @tap="submitCreate(true)">
            {{ creating ? '创建中…' : '创建并立即开播' }}
          </button>
        </view>
      </view>
    </view>

    <!-- 增减挂品抽屉 -->
    <view v-if="mountSheetOpen && activeSession" class="sheet-mask" @tap="mountSheetOpen = false">
      <view class="sheet-panel" @tap.stop>
        <view class="sheet-head">
          <text class="sheet-title">管理本场挂品</text>
          <button class="sheet-close" @tap="mountSheetOpen = false">关闭</button>
        </view>
        <text class="sheet-hint">勾选要展示在直播间小黄车中的本店在售商品（已选 {{ selectedMountIds.length }} 件）</text>
        <view class="pick-list">
          <view
            v-for="p in onSaleProducts"
            :key="p.id"
            class="pick-chip"
            :class="{ picked: selectedMountIds.includes(p.id) }"
            @tap="togglePickProduct(p.id)"
          >
            <text class="pick-name">{{ p.name }}</text>
            <text class="pick-price">¥{{ yuan(p.price) }}</text>
          </view>
        </view>
        <text v-if="sheetError" class="sheet-error">{{ sheetError }}</text>
        <button class="sheet-primary-btn full" :disabled="savingMount" @tap="saveMountedProducts">
          {{ savingMount ? '保存中…' : '保存挂品列表' }}
        </button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, getCurrentInstance, onUnmounted, ref } from 'vue'
import { onHide, onPullDownRefresh, onShow } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import ProductCover from '@/components/ProductCover.vue'
import { API_BASE, yuan } from '@/services/api'
import { storefrontPhotos } from '@/services/storefront-media'
import {
  clearMerchantSession,
  createMerchantLiveSession,
  deleteMerchantLiveComment,
  fetchMerchantLiveRoomState,
  fetchMerchantLiveSessionDetail,
  fetchMerchantLiveSessions,
  fetchMerchantOverview,
  fetchMerchantProducts,
  hasMerchantSession,
  MerchantApiError,
  muteMerchantLiveViewer,
  postMerchantLiveComment,
  pushMerchantLiveCoupon,
  rotateMerchantStreamKey,
  setMerchantFeaturedProduct,
  transitionMerchantLiveSession,
  unmuteMerchantLiveViewer,
  updateMerchantLiveSession,
  type MerchantLiveCouponItem,
  type MerchantLiveProductBrief,
  type MerchantLiveRoomState,
  type MerchantLiveSessionRow,
  type MerchantProductItem,
} from '@/services/merchant'

type StudioTab = 'products' | 'coupons' | 'comments'
const studioTabs: { key: StudioTab; label: string }[] = [
  { key: 'products', label: '讲解挂品' },
  { key: 'coupons', label: '直播发券' },
  { key: 'comments', label: '弹幕场控' },
]

const activeTab = ref<StudioTab>('products')
const sessions = ref<MerchantLiveSessionRow[]>([])
const activeSession = ref<MerchantLiveSessionRow | null>(null)
const roomState = ref<MerchantLiveRoomState | null>(null)
const onSaleProducts = ref<MerchantProductItem[]>([])
const defaultStoreId = ref('')

const streamPanelOpen = ref(false)
const transitioning = ref(false)
const rotatingKey = ref(false)
const busyAction = ref('')

const commentDraft = ref('')
const pinNextComment = ref(false)
const sendingComment = ref(false)

// #ifdef MP-WEIXIN
const pusherEnabled = ref(false)
const pusherMuted = ref(false)
// #endif

const createSheetOpen = ref(false)
const newTitle = ref('')
const newMode = ref<'self_hosted' | 'cloud_cdn'>('self_hosted')
const newHlsUrl = ref('')
const selectedMountIds = ref<string[]>([])
const creating = ref(false)
const sheetError = ref('')

const mountSheetOpen = ref(false)
const savingMount = ref(false)

let pollTimer: ReturnType<typeof setInterval> | null = null

const sessionProducts = computed<MerchantLiveProductBrief[]>(() => activeSession.value?.products || [])
const reversedComments = computed(() => [...(roomState.value?.comments || [])].reverse())

function sessionStatusLabel(status?: string) {
  if (status === 'live') return '直播中'
  if (status === 'scheduled') return '预告中'
  if (status === 'draft') return '草稿待开播'
  if (status === 'ended') return '已结束'
  return '待开播'
}

function streamModeLabel(mode?: string) {
  if (mode === 'cloud_cdn') return '云直播 CDN'
  if (mode === 'wechat_channels') return '微信视频号'
  return '自建低延迟 RTMP'
}

function productThumb(item: MerchantLiveProductBrief): string | null {
  if (item.image_url) {
    return item.image_url.startsWith('http') ? item.image_url : API_BASE + item.image_url
  }
  return storefrontPhotos({ id: item.id, image_url: null, image_urls: [] })[0] || null
}

function couponSummary(c: MerchantLiveCouponItem): string {
  const minText = c.minimum_cents > 0 ? `满 ¥${(c.minimum_cents / 100).toFixed(0)} 可用` : '无门槛可用'
  const valText = c.discount_bps
    ? `${(c.discount_bps / 1000).toFixed(1)} 折`
    : `减 ¥${((c.discount_cents || 0) / 100).toFixed(0)}`
  return `${valText} · ${minText}`
}

function isMuted(userId: string) {
  return (roomState.value?.muted_user_ids || []).includes(userId)
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

function syncPolling() {
  stopPolling()
  if (activeSession.value?.status === 'live') {
    pollTimer = setInterval(() => {
      void refreshRoomState()
    }, 5000)
  }
}

async function selectSession(sessionId: string) {
  try {
    const [detail, state] = await Promise.all([
      fetchMerchantLiveSessionDetail(sessionId),
      fetchMerchantLiveRoomState(sessionId),
    ])
    activeSession.value = detail
    roomState.value = state
    syncPolling()
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '读取场次失败', icon: 'none' })
  }
}

async function refreshRoomState() {
  if (!activeSession.value) return
  try {
    const [detail, state] = await Promise.all([
      fetchMerchantLiveSessionDetail(activeSession.value.id),
      fetchMerchantLiveRoomState(activeSession.value.id),
    ])
    activeSession.value = detail
    roomState.value = state
    if (detail.status === 'ended') {
      stopPolling()
      stopPusherSafe()
    }
  } catch {
    // ignore background polling transient failure
  }
}

async function loadAll() {
  if (!hasMerchantSession()) {
    uni.redirectTo({ url: '/pages/merchant/login' })
    return
  }
  try {
    const [ov, sessPage, prodPage] = await Promise.all([
      fetchMerchantOverview(),
      fetchMerchantLiveSessions(undefined, 20),
      fetchMerchantProducts({ status: 'on_sale', limit: 60 }),
    ])
    defaultStoreId.value = ov.stores[0]?.id || ''
    sessions.value = sessPage.items
    onSaleProducts.value = prodPage.items.filter(p => p.review_status === 'approved' && p.status === 'on_sale')

    const currentId = activeSession.value?.id
    const preferred =
      sessPage.items.find(s => s.id === currentId) ||
      sessPage.items.find(s => s.status === 'live') ||
      sessPage.items.find(s => s.status === 'scheduled' || s.status === 'draft') ||
      sessPage.items[0] ||
      null

    if (preferred) {
      await selectSession(preferred.id)
    } else {
      activeSession.value = null
      roomState.value = null
      stopPolling()
    }
  } catch (err) {
    if (err instanceof MerchantApiError && err.status === 401) {
      clearMerchantSession()
      uni.redirectTo({ url: '/pages/merchant/login' })
      return
    }
    if (err instanceof MerchantApiError && err.status === 403) {
      uni.showToast({ title: err.message || '当前角色无权访问直播中控台', icon: 'none', duration: 2400 })
      setTimeout(() => uni.redirectTo({ url: '/pages/merchant/index' }), 900)
      return
    }
    uni.showToast({ title: err instanceof Error ? err.message : '加载直播中控台失败', icon: 'none' })
  }
}

function openSessionPicker() {
  if (!sessions.value.length) return
  const shown = sessions.value.slice(0, 6)
  uni.showActionSheet({
    itemList: shown.map(s => `[${sessionStatusLabel(s.status)}] ${s.title}`),
    success: res => {
      const picked = shown[res.tapIndex]
      if (picked) void selectSession(picked.id)
    },
  })
}

function openCreateSheet() {
  sheetError.value = ''
  newTitle.value = ''
  newMode.value = 'self_hosted'
  newHlsUrl.value = ''
  selectedMountIds.value = onSaleProducts.value.slice(0, 3).map(p => p.id)
  createSheetOpen.value = true
}

function openMountSheet() {
  if (!activeSession.value) return
  sheetError.value = ''
  selectedMountIds.value = sessionProducts.value.map(p => p.id)
  mountSheetOpen.value = true
}

function togglePickProduct(id: string) {
  const idx = selectedMountIds.value.indexOf(id)
  if (idx >= 0) selectedMountIds.value.splice(idx, 1)
  else selectedMountIds.value.push(id)
}

async function submitCreate(startImmediately: boolean) {
  if (creating.value) return
  if (!defaultStoreId.value) {
    sheetError.value = '当前商家暂无可用门店'
    return
  }
  if (!newTitle.value.trim()) {
    sheetError.value = '请输入直播标题'
    return
  }
  if (!selectedMountIds.value.length) {
    sheetError.value = '请至少选择 1 件在售商品挂载到直播间'
    return
  }
  if (newMode.value === 'cloud_cdn' && !newHlsUrl.value.trim()) {
    sheetError.value = '云直播模式请填写 HLS 拉流地址'
    return
  }
  creating.value = true
  sheetError.value = ''
  try {
    const created = await createMerchantLiveSession({
      store_id: defaultStoreId.value,
      title: newTitle.value.trim(),
      stream_mode: newMode.value,
      playback_hls_url: newMode.value === 'cloud_cdn' ? newHlsUrl.value.trim() : null,
      product_ids: [...selectedMountIds.value],
      featured_product_id: selectedMountIds.value[0] || null,
    })
    if (startImmediately) {
      await transitionMerchantLiveSession(created.id, 'start')
    }
    createSheetOpen.value = false
    streamPanelOpen.value = true
    uni.showToast({ title: startImmediately ? '已开播上线' : '已创建草稿场次', icon: 'success' })
    await loadAll()
    await selectSession(created.id)
  } catch (err) {
    sheetError.value = err instanceof Error ? err.message : '创建场次失败'
  } finally {
    creating.value = false
  }
}

async function saveMountedProducts() {
  if (!activeSession.value || savingMount.value) return
  if (!selectedMountIds.value.length) {
    sheetError.value = '直播场次至少保留 1 件商品'
    return
  }
  savingMount.value = true
  sheetError.value = ''
  try {
    const feat = activeSession.value.featured_product_id
    const nextFeat = feat && selectedMountIds.value.includes(feat) ? feat : selectedMountIds.value[0] || null
    await updateMerchantLiveSession(activeSession.value.id, {
      store_id: activeSession.value.store_id,
      title: activeSession.value.title,
      description: activeSession.value.description || '',
      stream_mode: activeSession.value.stream_mode,
      product_ids: [...selectedMountIds.value],
      featured_product_id: nextFeat,
    })
    mountSheetOpen.value = false
    uni.showToast({ title: '挂品列表已实时更新', icon: 'success' })
    await selectSession(activeSession.value.id)
  } catch (err) {
    sheetError.value = err instanceof Error ? err.message : '更新挂品失败'
  } finally {
    savingMount.value = false
  }
}

async function startLive() {
  if (!activeSession.value || transitioning.value) return
  transitioning.value = true
  try {
    await transitionMerchantLiveSession(activeSession.value.id, 'start')
    streamPanelOpen.value = true
    uni.showToast({ title: '直播已上线，请开始推流', icon: 'success' })
    await selectSession(activeSession.value.id)
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '开播失败', icon: 'none', duration: 2800 })
  } finally {
    transitioning.value = false
  }
}

function confirmEndLive() {
  if (!activeSession.value || transitioning.value) return
  const sid = activeSession.value.id
  uni.showModal({
    title: '确认结束本场直播？',
    content: '结束后将自动通知所有观众本场直播已下播，推流通道会同步关闭。',
    confirmText: '确认结束',
    confirmColor: '#dc2430',
    success: async res => {
      if (!res.confirm) return
      transitioning.value = true
      try {
        await transitionMerchantLiveSession(sid, 'end')
        streamPanelOpen.value = false
        stopPusherSafe()
        uni.showToast({ title: '本场直播已结束', icon: 'success' })
        await loadAll()
      } catch (err) {
        uni.showToast({ title: err instanceof Error ? err.message : '结束失败', icon: 'none' })
      } finally {
        transitioning.value = false
      }
    },
  })
}

async function rotateKey() {
  if (!activeSession.value || rotatingKey.value) return
  rotatingKey.value = true
  try {
    const cfg = await rotateMerchantStreamKey(activeSession.value.id)
    if (roomState.value) roomState.value = { ...roomState.value, stream_config: cfg }
    restartPusherIfActive()
    uni.showToast({ title: '推流密钥已重置', icon: 'success' })
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '重置失败', icon: 'none' })
  } finally {
    rotatingKey.value = false
  }
}

function copyText(value: string, label: string) {
  uni.setClipboardData({
    data: value,
    success: () => uni.showToast({ title: `已复制${label}`, icon: 'none' }),
  })
}

async function toggleFeatured(productId: string) {
  if (!activeSession.value || busyAction.value) return
  const nextId = roomState.value?.featured_product_id === productId ? null : productId
  busyAction.value = 'feat-' + productId
  try {
    await setMerchantFeaturedProduct(activeSession.value.id, nextId)
    uni.showToast({ title: nextId ? '已推送讲解商品浮卡' : '已取消讲解浮卡', icon: 'success' })
    await refreshRoomState()
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '切换讲解品失败', icon: 'none' })
  } finally {
    busyAction.value = ''
  }
}

async function pushCoupon(couponId: string | null) {
  if (!activeSession.value || busyAction.value) return
  busyAction.value = couponId ? 'coupon-' + couponId : 'coupon-clear'
  try {
    await pushMerchantLiveCoupon(activeSession.value.id, couponId)
    uni.showToast({ title: couponId ? '已向直播间推送专享券' : '已撤回优惠券弹窗', icon: 'success' })
    await refreshRoomState()
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '推送优惠券失败', icon: 'none' })
  } finally {
    busyAction.value = ''
  }
}

async function sendHostComment() {
  if (!activeSession.value || !commentDraft.value.trim() || sendingComment.value) return
  sendingComment.value = true
  try {
    await postMerchantLiveComment(activeSession.value.id, commentDraft.value, pinNextComment.value)
    commentDraft.value = ''
    uni.showToast({ title: pinNextComment.value ? '公告已置顶发送' : '已发送主播发言', icon: 'success' })
    pinNextComment.value = false
    await refreshRoomState()
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '发送失败', icon: 'none' })
  } finally {
    sendingComment.value = false
  }
}

async function removeComment(commentId: string) {
  if (!activeSession.value) return
  try {
    await deleteMerchantLiveComment(activeSession.value.id, commentId)
    uni.showToast({ title: '弹幕已删除', icon: 'none' })
    await refreshRoomState()
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '删除失败', icon: 'none' })
  }
}

async function toggleMute(userId: string) {
  if (!activeSession.value) return
  const muted = isMuted(userId)
  try {
    if (muted) await unmuteMerchantLiveViewer(activeSession.value.id, userId)
    else await muteMerchantLiveViewer(activeSession.value.id, userId)
    uni.showToast({ title: muted ? '已解除禁言' : '已禁言该观众', icon: 'none' })
    await refreshRoomState()
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '操作失败', icon: 'none' })
  }
}

// #ifdef MP-WEIXIN
const liveInstance = getCurrentInstance()
function switchCamera() {
  const ctx = uni.createLivePusherContext('merchantLivePusher', liveInstance?.proxy)
  ctx?.switchCamera?.({})
}
function onPusherState(e: { detail?: { code?: number } }) {
  if (e?.detail?.code === 1002) {
    void refreshRoomState()
  }
}
function onPusherError() {
  uni.showToast({ title: '直推初始化失败，请确认小程序 live-pusher 权限', icon: 'none' })
}
// #endif

function stopPusherSafe() {
  // #ifdef MP-WEIXIN
  if (pusherEnabled.value) {
    try {
      const ctx = uni.createLivePusherContext('merchantLivePusher', liveInstance?.proxy)
      ctx?.stop?.({})
    } catch { /* ignore */ }
  }
  // #endif
  pusherEnabled.value = false
}

function restartPusherIfActive() {
  // #ifdef MP-WEIXIN
  if (!pusherEnabled.value) return
  try {
    const ctx = uni.createLivePusherContext('merchantLivePusher', liveInstance?.proxy)
    ctx?.stop?.({
      complete: () => {
        setTimeout(() => {
          try { ctx?.start?.({}) } catch { /* ignore */ }
        }, 250)
      },
    })
  } catch { /* ignore */ }
  // #endif
}

onShow(() => {
  void loadAll()
})
onHide(() => {
  stopPolling()
  stopPusherSafe()
})
onUnmounted(() => {
  stopPolling()
  stopPusherSafe()
})
onPullDownRefresh(async () => {
  await loadAll()
  uni.stopPullDownRefresh()
})
</script>

<style scoped>
.m-live-page {
  min-height: 100vh;
  background: #f5f5f7;
  padding-bottom: calc(36px + env(safe-area-inset-bottom, 0px));
}
.m-body {
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.live-hero {
  position: relative;
  overflow: hidden;
  border-radius: 16px;
  padding: 16px;
  background: linear-gradient(135deg, #27221c 0%, #171411 100%);
  border: 1px solid rgba(243, 212, 140, 0.24);
  box-shadow: 0 8px 22px rgba(20, 16, 12, 0.14);
  color: #fff8ed;
}
.hero-bg {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  opacity: 0.65;
}
.hero-scrim {
  position: absolute;
  inset: 0;
  background: linear-gradient(110deg, rgba(23, 20, 17, 0.95) 0%, rgba(23, 20, 17, 0.82) 60%, rgba(23, 20, 17, 0.42) 100%);
}
.live-hero-content {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.live-hero-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.live-status-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.live-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 700;
  background: rgba(243, 212, 140, 0.18);
  color: #f3d48c;
}
.live-pill.live {
  background: #dc2430;
  color: #ffffff;
}
.live-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #ffffff;
}
.signal-pill {
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 10.5px;
  font-weight: 600;
  background: rgba(255, 255, 255, 0.12);
  color: rgba(255, 248, 237, 0.78);
}
.signal-pill.on {
  background: rgba(21, 128, 61, 0.35);
  color: #86efac;
}
.hero-top-actions {
  display: flex;
  gap: 6px;
  flex: none;
}
.gold-outline-btn {
  margin: 0;
  height: 26px;
  line-height: 24px;
  padding: 0 10px;
  border-radius: 999px;
  border: 1px solid rgba(243, 212, 140, 0.45);
  background: rgba(243, 212, 140, 0.12);
  color: #f3d48c;
  font-size: 11px;
  font-weight: 600;
}
.gold-outline-btn::after,
.crimson-btn::after,
.end-live-btn::after,
.stream-toggle-btn::after,
.text-red-btn::after,
.pill-outline::after,
.pill-solid::after,
.studio-tab::after,
.mount-btn::after,
.tiny-op::after,
.sheet-close::after,
.mode-chip::after,
.sheet-outline-btn::after,
.sheet-primary-btn::after {
  border: 0;
}
.session-head-copy {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.session-title {
  font-size: 18px;
  font-weight: 800;
  color: #fff8ed;
  line-height: 1.3;
}
.session-sub {
  font-size: 12px;
  color: rgba(243, 212, 140, 0.8);
}
.stats-strip {
  display: flex;
  align-items: center;
  padding: 10px 0 2px;
  border-top: 1px solid rgba(243, 212, 140, 0.18);
}
.stat-cell {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
}
.stat-val {
  font-size: 15px;
  font-weight: 800;
  color: #f3d48c;
  font-variant-numeric: tabular-nums;
}
.stat-label {
  font-size: 10.5px;
  color: rgba(255, 248, 237, 0.72);
}
.stat-divider {
  width: 1px;
  height: 22px;
  background: rgba(243, 212, 140, 0.18);
}
.broadcast-bar {
  display: flex;
  gap: 8px;
  padding-top: 4px;
}
.flex-1 {
  flex: 1;
}
.crimson-btn {
  margin: 0;
  height: 40px;
  line-height: 40px;
  border-radius: 999px;
  background: linear-gradient(90deg, #e83844 0%, #d92431 100%);
  color: #ffffff;
  font-size: 14px;
  font-weight: 700;
}
.end-live-btn {
  margin: 0;
  height: 40px;
  line-height: 38px;
  border-radius: 999px;
  background: rgba(220, 36, 48, 0.22);
  border: 1px solid rgba(248, 113, 113, 0.55);
  color: #fecaca;
  font-size: 14px;
  font-weight: 700;
}
.stream-toggle-btn {
  margin: 0;
  flex: none;
  height: 40px;
  line-height: 38px;
  padding: 0 14px;
  border-radius: 999px;
  border: 1px solid rgba(243, 212, 140, 0.45);
  background: rgba(255, 255, 255, 0.08);
  color: #f3d48c;
  font-size: 12.5px;
  font-weight: 600;
}
.surface-card {
  background: #ffffff;
  border-radius: 16px;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.025);
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.card-title {
  font-size: 15px;
  font-weight: 800;
  color: #1a1a1a;
}
.text-red-btn {
  margin: 0;
  padding: 0;
  background: transparent;
  color: #dc2430;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.4;
}
.copy-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 9px 10px;
  border-radius: 10px;
  background: #f6f7f9;
}
.copy-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.copy-label {
  font-size: 11px;
  color: #8c8c8c;
}
.copy-val {
  font-size: 12px;
  color: #1a1a1a;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pill-outline {
  margin: 0;
  flex: none;
  height: 28px;
  line-height: 26px;
  padding: 0 12px;
  border-radius: 999px;
  border: 1px solid #e56870;
  background: #fff4f5;
  color: #dc2430;
  font-size: 12px;
  font-weight: 600;
}
.pill-solid {
  margin: 0;
  flex: none;
  height: 36px;
  line-height: 36px;
  padding: 0 16px;
  border-radius: 999px;
  background: linear-gradient(90deg, #e83844 0%, #d92431 100%);
  color: #ffffff;
  font-size: 13px;
  font-weight: 700;
  cursor: pointer;
}
.pill-solid.sm {
  height: 28px;
  line-height: 28px;
  padding: 0 12px;
  font-size: 11.5px;
}
.pusher-section {
  padding-top: 8px;
  border-top: 1px dashed #ececf0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.pusher-title {
  font-size: 13px;
  font-weight: 700;
  color: #1a1a1a;
}
.pusher-note {
  font-size: 11.5px;
  color: #8c8c8c;
  line-height: 1.45;
}
.pusher-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.live-pusher-view {
  width: 100%;
  height: 320px;
  border-radius: 12px;
  background: #171411;
}
.pusher-controls {
  display: flex;
  justify-content: center;
  gap: 10px;
}
.studio-tabs {
  display: flex;
  gap: 8px;
}
.studio-tab {
  margin: 0;
  flex: 1;
  height: 34px;
  line-height: 32px;
  border-radius: 999px;
  background: #ffffff;
  border: 1px solid #ececf0;
  color: #666666;
  font-size: 13px;
  font-weight: 600;
}
.studio-tab.active {
  background: #dc2430;
  border-color: #dc2430;
  color: #ffffff;
}
.empty-inner {
  padding: 20px 10px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  text-align: center;
}
.empty-art {
  width: 96px;
  height: 96px;
}
.empty-title {
  font-size: 14px;
  font-weight: 700;
  color: #1a1a1a;
}
.empty-sub {
  font-size: 12px;
  color: #8c8c8c;
}
.mount-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 0;
  border-top: 1px solid #f1f1f4;
}
.mount-row:first-of-type {
  border-top: 0;
  padding-top: 2px;
}
.mount-index {
  width: 20px;
  height: 20px;
  border-radius: 6px;
  background: #f6f7f9;
  color: #666666;
  font-size: 11px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
  flex: none;
}
.mount-thumb {
  width: 52px;
  height: 52px;
  border-radius: 10px;
  overflow: hidden;
  flex: none;
  background: #f5f5f7;
}
.mount-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.mount-name-row {
  display: flex;
  align-items: center;
  gap: 6px;
}
.mount-name {
  font-size: 14px;
  font-weight: 700;
  color: #1a1a1a;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.explaining-tag {
  flex: none;
  padding: 1px 6px;
  border-radius: 6px;
  background: #dc2430;
  color: #ffffff;
  font-size: 10px;
  font-weight: 700;
}
.mount-meta {
  font-size: 12px;
  color: #666666;
}
.mount-btn {
  margin: 0;
  flex: none;
  height: 30px;
  line-height: 28px;
  padding: 0 12px;
  border-radius: 999px;
  border: 1px solid #e56870;
  background: #fff4f5;
  color: #dc2430;
  font-size: 12px;
  font-weight: 700;
}
.mount-btn.active {
  border-color: #d5d6da;
  background: #ffffff;
  color: #666666;
}
.active-coupon-banner {
  padding: 10px 12px;
  border-radius: 12px;
  background: linear-gradient(90deg, #fff4f5 0%, #fffaf0 100%);
  border: 1px solid rgba(220, 36, 48, 0.2);
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.active-coupon-tag {
  align-self: flex-start;
  padding: 1px 7px;
  border-radius: 999px;
  background: #dc2430;
  color: #ffffff;
  font-size: 10px;
  font-weight: 700;
}
.active-coupon-title {
  font-size: 14px;
  font-weight: 800;
  color: #1a1a1a;
}
.active-coupon-meta {
  font-size: 12px;
  color: #dc2430;
  font-weight: 600;
}
.coupon-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 0;
  border-top: 1px solid #f1f1f4;
}
.coupon-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.coupon-name {
  font-size: 14px;
  font-weight: 700;
  color: #1a1a1a;
}
.coupon-meta {
  font-size: 12px;
  color: #8c8c8c;
}
.pinned-box {
  padding: 10px 12px;
  border-radius: 10px;
  background: #fffbeb;
  border: 1px solid rgba(217, 119, 6, 0.25);
  display: flex;
  align-items: flex-start;
  gap: 8px;
}
.pinned-tag {
  flex: none;
  padding: 1px 6px;
  border-radius: 6px;
  background: #d97706;
  color: #ffffff;
  font-size: 10.5px;
  font-weight: 700;
}
.pinned-text {
  font-size: 12.5px;
  color: #78350f;
  line-height: 1.45;
}
.composer-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-bottom: 6px;
  border-bottom: 1px solid #f1f1f4;
}
.composer-row {
  display: flex;
  gap: 8px;
}
.composer-input {
  flex: 1;
  height: 36px;
  padding: 0 12px;
  border-radius: 999px;
  background: #f6f7f9;
  font-size: 13px;
}
.pin-toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
}
.pin-check {
  width: 16px;
  height: 16px;
  border-radius: 4px;
  border: 1.5px solid #c6c6ce;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  font-weight: 800;
  color: #ffffff;
}
.pin-check.checked {
  background: #dc2430;
  border-color: #dc2430;
}
.pin-label {
  font-size: 12px;
  color: #666666;
}
.comment-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  padding: 9px 0;
  border-top: 1px solid #f1f1f4;
}
.comment-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.comment-head {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.comment-role {
  padding: 1px 6px;
  border-radius: 6px;
  font-size: 10px;
  font-weight: 700;
  background: #f4f4f5;
  color: #666666;
}
.comment-role.merchant {
  background: #dc2430;
  color: #ffffff;
}
.comment-sender {
  font-size: 12px;
  font-weight: 600;
  color: #555555;
}
.comment-pin-chip {
  padding: 1px 5px;
  border-radius: 5px;
  background: #fef3c7;
  color: #b45309;
  font-size: 10px;
  font-weight: 700;
}
.comment-text {
  font-size: 13px;
  color: #1a1a1a;
  line-height: 1.45;
  word-break: break-word;
}
.comment-ops {
  display: flex;
  gap: 6px;
  flex: none;
}
.tiny-op {
  margin: 0;
  height: 24px;
  line-height: 22px;
  padding: 0 8px;
  border-radius: 999px;
  border: 1px solid #e4e4e7;
  background: #ffffff;
  color: #666666;
  font-size: 11px;
}
.tiny-op.warn {
  border-color: #f0b2b6;
  background: #fff4f5;
  color: #dc2430;
}
.sheet-mask {
  position: fixed;
  inset: 0;
  z-index: 50;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: flex-end;
}
.sheet-panel {
  width: 100%;
  max-height: 84vh;
  overflow-y: auto;
  background: #ffffff;
  border-radius: 18px 18px 0 0;
  padding: 16px 16px calc(20px + env(safe-area-inset-bottom, 0px));
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.sheet-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.sheet-title {
  font-size: 16px;
  font-weight: 800;
  color: #1a1a1a;
}
.sheet-close {
  margin: 0;
  flex: none;
  padding: 0 12px;
  height: 28px;
  line-height: 28px;
  border-radius: 999px;
  background: #f4f4f5;
  color: #52525b;
  font-size: 12px;
}
.sheet-hint {
  font-size: 12px;
  color: #8c8c8c;
}
.field-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.field-label {
  font-size: 12.5px;
  font-weight: 700;
  color: #333333;
}
.field-input {
  height: 40px;
  padding: 0 12px;
  border-radius: 10px;
  background: #f6f7f9;
  font-size: 14px;
}
.mode-chips {
  display: flex;
  gap: 8px;
}
.mode-chip {
  margin: 0;
  flex: 1;
  height: 34px;
  line-height: 32px;
  border-radius: 10px;
  background: #f6f7f9;
  border: 1px solid #e4e4e7;
  color: #555555;
  font-size: 12px;
  font-weight: 600;
}
.mode-chip.active {
  background: #fff4f5;
  border-color: #dc2430;
  color: #dc2430;
}
.pick-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.pick-chip {
  padding: 7px 12px;
  border-radius: 10px;
  background: #f6f7f9;
  border: 1px solid #e4e4e7;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  color: #333333;
}
.pick-chip.picked {
  background: #fff4f5;
  border-color: #dc2430;
  color: #dc2430;
  font-weight: 700;
}
.pick-price {
  font-size: 11.5px;
  opacity: 0.85;
}
.sheet-warn,
.sheet-error {
  padding: 8px 10px;
  border-radius: 8px;
  background: #fef2f2;
  color: #b91c1c;
  font-size: 12px;
}
.sheet-btn-row {
  display: flex;
  gap: 10px;
  margin-top: 4px;
}
.sheet-outline-btn {
  margin: 0;
  flex: 1;
  height: 42px;
  line-height: 40px;
  border-radius: 999px;
  border: 1px solid #d5d6da;
  background: #ffffff;
  color: #333333;
  font-size: 14px;
  font-weight: 600;
}
.sheet-primary-btn {
  margin: 0;
  flex: 1.4;
  height: 42px;
  line-height: 42px;
  border-radius: 999px;
  background: linear-gradient(90deg, #e83844 0%, #d92431 100%);
  color: #ffffff;
  font-size: 14px;
  font-weight: 700;
}
.sheet-primary-btn.full {
  flex: none;
  width: 100%;
}
</style>
