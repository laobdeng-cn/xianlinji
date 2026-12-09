<template>
  <view class="replay-page ui-page ui-tab-page">
    <!-- 顶部无缝浅灰三标签导航 + 搜索栏 -->
    <view class="replay-sticky">
      <view class="hall-nav" :style="{ paddingTop: navTop + 'px' }">
        <view class="hall-nav-bar" :style="{ height: navHeight + 'px' }" role="tablist" aria-label="直播频道">
          <button class="hall-tab" role="tab" :aria-selected="false" @tap="openHall('live')">
            <text>直播</text>
          </button>
          <button class="hall-tab" role="tab" :aria-selected="false" @tap="openHall('featured')">
            <text>精选</text>
          </button>
          <button class="hall-tab hall-tab--active" role="tab" :aria-selected="true">
            <text>回放</text>
            <view class="hall-tab-bar" aria-hidden="true" />
          </button>
        </view>
      </view>

      <view class="replay-search-wrap">
        <view class="replay-search-bar">
          <MarketIcon name="search" :size="30" />
          <input
            v-model="keyword"
            class="search-input"
            maxlength="80"
            placeholder="搜索回放、农场或主题"
            placeholder-class="search-placeholder"
            aria-label="搜索回放、农场或主题"
            confirm-type="search"
            @confirm="search()"
          />
          <button v-if="keyword" class="clear-search" aria-label="清空回放搜索" @tap="clearSearch">×</button>
          <button class="search-submit" @tap="search()">搜索</button>
        </view>
      </view>
    </view>

    <view class="replay-body">
      <!-- 全部回放 / 我看过 + 5 枚主题筛选白卡 -->
      <view class="filter-panel">
        <view class="status-row" aria-label="回放状态">
          <button
            v-for="(item, idx) in filters"
            :key="item.id"
            class="status-btn"
            :class="{ 'status-btn--active': filter === item.id, 'status-btn--sep': idx > 0 }"
            :aria-pressed="filter === item.id"
            @tap="selectFilter(item.id)"
          >
            <text>{{ item.label }}</text>
            <view v-if="filter === item.id" class="status-bar" aria-hidden="true" />
          </button>
        </view>

        <view class="topic-row" aria-label="回放主题">
          <button
            class="topic-pill"
            :class="{ 'topic-pill--active': !topic }"
            :aria-pressed="!topic"
            @tap="selectTopic('')"
          >
            全部主题
          </button>
          <button
            v-for="item in replayTopics"
            :key="item"
            class="topic-pill"
            :class="{ 'topic-pill--active': topic === item }"
            :aria-pressed="topic === item"
            @tap="selectTopic(item)"
          >
            {{ item }}
          </button>
        </view>
      </view>

      <!-- 回放列表 -->
      <view v-if="hasEntries" class="replay-list">
        <template v-if="usingPreviewSamples">
          <ReplayCard
            v-for="row in shownPreviewReplays"
            :key="row.entry.id"
            :entry="row.entry"
            :watch="row.watch"
            preview-sample
          />
        </template>
        <template v-else-if="filter === 'all'">
          <ReplayCard
            v-for="entry in entries"
            :key="entry.id"
            :entry="entry"
            :watch="signedIn ? undefined : guestProgress(entry, guestWatches[entry.id])"
          />
        </template>
        <template v-else>
          <view v-for="item in watchedEntries" :key="item.id">
            <ReplayCard
              v-if="item.replay"
              :entry="item.replay"
              :watch="item.watch ?? undefined"
              :note="item.availability === 'updated' ? '片源已更新' : undefined"
            />
            <view v-else class="history-card">
              <MarketIcon name="mine-video" :size="40" />
              <view class="history-copy">
                <text class="history-title">{{ item.title }}</text>
                <text v-if="item.store_name" class="history-store">{{ item.store_name }}</text>
              </view>
              <text class="history-status">{{ historyStatus[item.availability] }}</text>
            </view>
          </view>
        </template>
      </view>

      <!-- 加载 / 错误 / 空态 -->
      <view v-if="loading && !hasEntries" class="state-card" role="status">
        <text class="state-note">正在加载直播回放…</text>
      </view>

      <view v-else-if="loadFailed && !hasEntries" class="state-card">
        <text class="state-title">暂时无法加载回放</text>
        <text class="state-note">请检查网络后重试。</text>
        <view class="state-actions">
          <button class="btn-primary" @tap="loadPage(true)">重新加载</button>
          <button class="btn-outline" @tap="openHall('live')">返回直播大厅</button>
        </view>
      </view>

      <view v-else-if="!hasEntries" class="state-card">
        <image class="state-cam" src="/static/storefront/icons/live-cam-red.svg" mode="aspectFit" aria-hidden="true" />
        <text class="state-title">{{ emptyTitle }}</text>
        <text class="state-note">{{ emptyText }}</text>
        <button v-if="filtered" class="btn-primary" @tap="reset">查看全部回放</button>
        <button v-else class="btn-primary" @tap="openHall('live')">返回直播大厅</button>
      </view>

      <view v-if="hasEntries && !usingPreviewSamples && (hasMore || loadFailed)" class="replay-pagination">
        <text v-if="loadFailed" class="state-note">更多回放暂时无法加载。</text>
        <button class="btn-outline" :disabled="loading" @tap="loadPage(false)">
          {{ loading ? '加载中…' : loadFailed ? '重试加载更多' : '加载更多回放' }}
        </button>
      </view>
    </view>

    <BottomNav current="live" home-style :cart-badge="cartItems" />
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { onPullDownRefresh, onReachBottom, onShow } from '@dcloudio/uni-app'
import BottomNav from '@/components/BottomNav.vue'
import MarketIcon from '@/components/MarketIcon.vue'
import { cartCount } from '@/services/cart'
import { token } from '@/services/consumer'
import { fetchReplays, replayTopics, type ReplayEntry, type ReplayTopic, type ReplayWatch } from '@/services/live-replay'
import { fetchAccountWatchHistory, fetchGuestWatchHistory, guestProgress, readGuestWatches,
  type WatchedReplay, type ReplayAvailability } from '@/services/replay-watch'
import ReplayCard from './ReplayCard.vue'

const navTop = ref(0)
const navHeight = ref(44)
// #ifdef MP-WEIXIN
function measureNav() {
  const info = typeof uni.getWindowInfo === 'function' ? uni.getWindowInfo() : uni.getSystemInfoSync()
  const capsule = uni.getMenuButtonBoundingClientRect()
  navTop.value = info.statusBarHeight || 0
  const valid = capsule.width > 0 && capsule.top >= navTop.value
  navHeight.value = valid ? Math.max(44, capsule.height + 2 * (capsule.top - navTop.value)) : 44
}
measureNav()
onMounted(() => uni.onWindowResize?.(measureNav))
onUnmounted(() => uni.offWindowResize?.(measureNav))
// #endif

const previewEnabled = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'
const previewSamples: { entry: ReplayEntry; watch?: ReplayWatch }[] = [
  {
    entry: {
      id: 'preview-replay-strawberry',
      recording_id: 'rec-strawberry',
      store_id: 'pilot-farm',
      store_name: '富顺青禾农场',
      title: '富顺红颜草莓开园现摘全记录',
      description: '走进草莓大棚，直击现摘分拣。',
      topic: '农产直供',
      cover_url: '/static/storefront/home/strawberry-live.jpg',
      started_at: '2025-12-03T02:30:00Z',
      ended_at: '2025-12-03T03:12:18Z',
      duration_seconds: 2538,
      expires_at: '2027-12-03T03:12:18Z',
    },
    watch: { seconds: 755, finished: false },
  },
  {
    entry: {
      id: 'preview-replay-orange',
      recording_id: 'rec-orange',
      store_id: 'business-demo-orchard',
      store_name: '城郊绿源家庭农场',
      title: '奉节高山脐橙果园采摘专场',
      description: '果园直采，当季鲜橙现摘直发。',
      topic: '农产直供',
      cover_url: '/static/storefront/home/orchard-live.jpg',
      started_at: '2025-12-02T11:00:00Z',
      ended_at: '2025-12-02T11:36:05Z',
      duration_seconds: 2165,
      expires_at: '2027-12-02T11:36:05Z',
    },
  },
  {
    entry: {
      id: 'preview-replay-veg',
      recording_id: 'rec-veg',
      store_id: 'eco-farm',
      store_name: '富顺生态农场',
      title: '生态菜园清晨采收与分拣实录',
      description: '清晨采收有机青菜与时令鲜蔬。',
      topic: '产地溯源',
      cover_url: '/static/storefront/sample-bokchoy.jpg',
      started_at: '2025-12-01T00:30:00Z',
      ended_at: '2025-12-01T00:58:40Z',
      duration_seconds: 1720,
      expires_at: '2027-12-01T00:58:40Z',
    },
  },
  {
    entry: {
      id: 'preview-replay-rice',
      recording_id: 'rec-rice',
      store_id: 'rice-farm',
      store_name: '稻香农庄',
      title: '富顺当季新米稻田直击专场',
      description: '当季新米收割与稻田溯源。',
      topic: '活动专场',
      cover_url: '/static/storefront/live/new-rice.jpg',
      started_at: '2025-11-30T12:00:00Z',
      ended_at: '2025-11-30T12:51:12Z',
      duration_seconds: 3072,
      expires_at: '2027-11-30T12:51:12Z',
    },
    watch: { seconds: 3072, finished: true },
  },
]

type ReplayFilter = 'all' | 'watched'
const filters: { id: ReplayFilter; label: string }[] = [{ id: 'all', label: '全部回放' }, { id: 'watched', label: '我看过' }]
const historyStatus: Record<ReplayAvailability, string> = {
  playable: '', updated: '片源已更新', withdrawn: '已下架', expired: '已到期', unavailable: '暂不可观看',
}
const entries = ref<ReplayEntry[]>([])
const watchedEntries = ref<WatchedReplay[]>([])
const filter = ref<ReplayFilter>('all')
const topic = ref<ReplayTopic | ''>('')
const keyword = ref('')
const appliedKeyword = ref('')
const cartItems = ref(0)
const signedIn = ref(false)
const guestWatches = ref(readGuestWatches())
const loading = ref(false)
const loadFailed = ref(false)
const nextCursor = ref<string | null>(null)
const hasMore = computed(() => !!nextCursor.value)

const shownPreviewReplays = computed(() => {
  const q = appliedKeyword.value.toLowerCase()
  return previewSamples.filter(row => {
    if (filter.value === 'watched' && !row.watch) return false
    if (topic.value && row.entry.topic !== topic.value) return false
    if (q && ![row.entry.title, row.entry.store_name, row.entry.topic].join(' ').toLowerCase().includes(q)) return false
    return true
  })
})
const hasRealEntries = computed(() => filter.value === 'all' ? entries.value.length > 0 : watchedEntries.value.length > 0)
const usingPreviewSamples = computed(() => previewEnabled && !loading.value && !hasRealEntries.value && shownPreviewReplays.value.length > 0)
const hasEntries = computed(() => hasRealEntries.value || usingPreviewSamples.value)
const filtered = computed(() => filter.value !== 'all' || !!topic.value || !!appliedKeyword.value)
const emptyHistory = computed(() => filter.value === 'watched' && !topic.value && !appliedKeyword.value)
const emptyTitle = computed(() => emptyHistory.value ? '暂无观看记录' : filtered.value ? '暂无匹配的回放' : '暂无直播回放')
const emptyText = computed(() => emptyHistory.value
  ? (signedIn.value ? '观看回放后，其他设备登录同一账号也能继续观看。' : '游客观看记录保存在本机。')
  : filtered.value ? '试试其他关键词，或调整筛选条件。' : '当前还没有可观看的直播回放内容。')
let requestId = 0

async function loadPage(reset: boolean) {
  if (!reset && (loading.value || !hasMore.value)) return
  const id = ++requestId
  const access = token()
  signedIn.value = !!access
  if (reset) {
    entries.value = []
    watchedEntries.value = []
    nextCursor.value = null
  }
  loading.value = true
  loadFailed.value = false
  try {
    const params = { cursor: nextCursor.value || undefined, topic: topic.value, q: appliedKeyword.value }
    if (filter.value === 'watched') {
      const page = await (access ? fetchAccountWatchHistory(params) : fetchGuestWatchHistory(params))
      if (id !== requestId || access !== token()) return
      const seen = new Set(watchedEntries.value.map(item => item.id))
      watchedEntries.value = [...watchedEntries.value, ...page.items.filter(item => !seen.has(item.id))]
      nextCursor.value = page.next_cursor
    } else {
      const page = await fetchReplays(params)
      if (id !== requestId) return
      const seen = new Set(entries.value.map(item => item.id))
      entries.value = [...entries.value, ...page.items.filter(item => !seen.has(item.id))]
      nextCursor.value = page.next_cursor
    }
  } catch {
    if (id === requestId && !previewEnabled) loadFailed.value = true
  } finally {
    if (id === requestId) loading.value = false
  }
}

function search() {
  appliedKeyword.value = keyword.value.trim()
  void loadPage(true)
  uni.pageScrollTo({ scrollTop: 0, duration: 0 })
}
function clearSearch() { keyword.value = ''; search() }
function selectFilter(value: ReplayFilter) {
  if (value === filter.value) return
  filter.value = value
  search()
}
function selectTopic(value: ReplayTopic | '') {
  if (value === topic.value) return
  topic.value = value
  search()
}
function reset() { filter.value = 'all'; topic.value = ''; clearSearch() }
function openHall(target: 'live' | 'featured') {
  const url = target === 'featured' ? '/pages/live/index?tab=featured' : '/pages/live/index'
  uni.reLaunch({ url })
}

onShow(() => {
  cartItems.value = cartCount()
  guestWatches.value = token() ? {} : readGuestWatches()
  void loadPage(true)
})
onReachBottom(() => { if (!loadFailed.value && !usingPreviewSamples.value) void loadPage(false) })
onPullDownRefresh(async () => {
  try { await loadPage(true) } finally { uni.stopPullDownRefresh() }
})
</script>

<style scoped src="./replay-list.css"></style>
