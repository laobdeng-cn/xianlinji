<template>
  <view class="following-page">
    <view class="fol-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="fol-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="fol-nav-back" aria-label="返回" @tap="goBack">
          <view class="fol-back-chevron" aria-hidden="true" />
        </button>
        <text class="fol-nav-title" role="heading">我的关注</text>
        <view class="fol-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="following-body">
      <!-- 顶部切换白卡 -->
      <view class="fol-tabs" :class="{ 'fol-tabs--three': tabs.length === 3 }" role="tablist" aria-label="关注类型">
        <button
          v-for="(tab, idx) in tabs"
          :key="tab.key"
          class="fol-tab"
          :class="{ active: kind === tab.key, 'fol-tab--sep': idx > 0 }"
          role="tab"
          :aria-selected="kind === tab.key"
          @tap="kind = tab.key"
        >
          <image
            class="fol-tab-icon"
            :src="kind === tab.key ? tab.activeIcon : tab.idleIcon"
            mode="aspectFit"
            aria-hidden="true"
          />
          <text class="fol-tab-label">{{ tab.label }}{{ tab.count !== undefined ? ' (' + tab.count + ')' : '' }}</text>
          <view v-if="kind === tab.key" class="fol-tab-indicator" aria-hidden="true" />
        </button>
      </view>

      <!-- 轻统计行 -->
      <view v-if="(signedIn || previewing) && visible.length" class="fol-meta-row">
        <text class="fol-count-text">{{ countSummary }}</text>
      </view>

      <!-- 关注列表 -->
      <view v-if="visible.length" class="follow-list">
        <view v-for="item in visible" :key="item.id" class="follow-card" @tap="openEntry(item)">
          <view class="card-main">
            <view class="avatar-wrap" :class="{ 'avatar-wrap--live': item.live }">
              <view class="avatar-inner">
                <ProductCover class="avatar" :src="item.cover" :name="item.title" :emoji-size="36" />
              </view>
            </view>

            <view class="card-copy">
              <view class="entry-title-row">
                <text class="entry-name">{{ item.title }}</text>
                <view v-if="item.live" class="live-badge">
                  <view class="live-dot" aria-hidden="true" />
                  <text>直播中</text>
                </view>
                <text v-else-if="item.tag" class="entry-tag">{{ item.tag }}</text>
              </view>
              <text v-if="item.audience" class="audience">{{ item.audience }} 粉丝</text>
              <text class="entry-description">{{ item.description }}</text>
            </view>

            <view class="card-actions" @tap.stop>
              <button
                class="follow-toggle"
                :class="{ followed: followed.includes(item.id) }"
                :aria-pressed="followed.includes(item.id)"
                :aria-label="followed.includes(item.id) ? '取消关注 ' + item.title : '关注 ' + item.title"
                :disabled="editing"
                @tap.stop="toggleFollow(item)"
              >
                {{ followed.includes(item.id) ? '已关注' : '+ 关注' }}
              </button>
              <button
                v-if="previewing && item.kind !== 'person'"
                class="reminder-btn"
                :class="{ active: reminders.includes(item.id) }"
                :disabled="!followed.includes(item.id)"
                :aria-pressed="reminders.includes(item.id)"
                :aria-label="'预览直播提醒 ' + item.title"
                @tap.stop="toggleReminder(item.id)"
              >
                <image
                  class="reminder-icon"
                  :src="reminders.includes(item.id) ? '/static/storefront/icons/follow-bell-red.svg' : '/static/storefront/icons/follow-bell-gray.svg'"
                  mode="aspectFit"
                  aria-hidden="true"
                />
              </button>
            </view>
          </view>

          <!-- 演示相册缩略图（仅预览有图时显示） -->
          <view v-if="item.images.length" class="media-row" @tap.stop>
            <button
              v-for="(src, index) in item.images"
              :key="src"
              class="media-button"
              :aria-label="'查看 ' + item.title + ' 图片 ' + (index + 1)"
              @tap.stop="previewPhotos(item.images, src)"
            >
              <image class="thumbnail" :src="src" mode="aspectFill" aria-hidden="true" />
            </button>
            <button
              class="media-more"
              :aria-label="'查看 ' + item.title + ' 的全部图片'"
              @tap.stop="previewPhotos(item.images, item.images[0])"
            >
              ···
            </button>
          </view>

          <!-- 底部地区 + 进店 / 进直播间入口 -->
          <view v-if="item.location || item.canOpen" class="card-footer">
            <view v-if="item.location" class="footer-location">
              <image class="pin-icon" src="/static/storefront/icons/follow-pin-gray.svg" mode="aspectFit" aria-hidden="true" />
              <text class="location-text">{{ item.location }}</text>
            </view>
            <view v-else class="footer-spacer" aria-hidden="true" />

            <view v-if="item.canOpen" class="footer-link" :class="{ 'footer-link--live': item.live && !!item.liveId }">
              <text>{{ item.live && item.liveId ? '进入直播间' : '进店逛逛' }}</text>
              <text class="footer-arrow" aria-hidden="true">›</text>
            </view>
          </view>
        </view>
      </view>

      <!-- 空态 / 加载态 / 未登录态 -->
      <view v-else class="fol-empty" role="status">
        <view class="empty-circle" aria-hidden="true">
          <image
            class="empty-icon"
            :src="kind === 'host' ? '/static/storefront/icons/follow-video-gray.svg' : '/static/storefront/icons/follow-store-gray.svg'"
            mode="aspectFit"
          />
        </view>
        <text class="empty-title">
          {{ busy ? '正在加载关注…' : error || (signedIn || previewing ? (kind === 'host' ? '暂无关注的直播' : '暂无关注的店铺') : '登录后查看关注记录') }}
        </text>
        <text v-if="!busy && !error" class="empty-desc">
          {{ signedIn || previewing ? '关注喜欢的本地农场和直播间，开播和上新不错过。' : '同步你在自戎贡耕关注的店铺与直播间。' }}
        </text>
        <button v-if="error" class="fol-outline empty-btn" @tap="load()">重新加载</button>
        <button v-else-if="!signedIn && !previewing" class="fol-primary empty-btn" @tap="libraryLogin">去登录</button>
        <button v-else-if="!busy" class="fol-primary empty-btn" @tap="goDiscover">
          {{ kind === 'host' ? '去直播广场逛逛' : '去首页发现好店' }}
        </button>
      </view>

      <button v-if="more" class="fol-outline load-more-btn" :disabled="busy || editing" @tap="load(true)">
        {{ busy ? '加载中…' : error ? '重试加载' : '加载更多' }}
      </button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import ProductCover from '@/components/ProductCover.vue'
import { accountPreview, followExamples, type FollowExample } from '@/services/account-preview'
import { isLoggedIn } from '@/services/consumer'
import { libraryError, libraryLogin, saveLibraryItem, useLibraryList } from '@/services/consumer-library'
import { storefrontCover } from '@/services/storefront-media'

const navTop = ref(0)
const navHeight = ref(44)

function initNavMetrics() {
  try {
    const sys = uni.getSystemInfoSync()
    const statusBar = sys.statusBarHeight || 0
    if (typeof uni.getMenuButtonBoundingClientRect === 'function') {
      const rect = uni.getMenuButtonBoundingClientRect()
      if (rect && rect.top && rect.height) {
        navTop.value = statusBar
        navHeight.value = Math.max(44, rect.height + (rect.top - statusBar) * 2)
        return
      }
    }
    navTop.value = statusBar
    navHeight.value = 44
  } catch {
    navTop.value = 0
    navHeight.value = 44
  }
}
initNavMetrics()

function goBack() {
  const pages = getCurrentPages()
  if (pages.length > 1) {
    uni.navigateBack()
    return
  }
  uni.reLaunch({ url: '/pages/mine/index' })
}

function goDiscover() {
  uni.reLaunch({ url: kind.value === 'host' ? '/pages/live/index' : '/pages/index/index' })
}

const tabOptions = [
  {
    key: 'store',
    label: '关注的店铺',
    activeIcon: '/static/storefront/icons/follow-store-red.svg',
    idleIcon: '/static/storefront/icons/follow-store-gray.svg',
  },
  {
    key: 'host',
    label: '关注的主播',
    activeIcon: '/static/storefront/icons/follow-video-red.svg',
    idleIcon: '/static/storefront/icons/follow-video-gray.svg',
  },
  {
    key: 'person',
    label: '关注的用户',
    activeIcon: '/static/storefront/icons/follow-user-red.svg',
    idleIcon: '/static/storefront/icons/follow-user-gray.svg',
  },
]

type FollowCard = FollowExample & { canOpen?: boolean; liveId?: string | null; location?: string }
const signedIn = ref(false)
const previewing = computed(() => accountPreview && !signedIn.value)
const kind = ref('store')
const followedSamples = ref(followExamples.map(item => item.id))
const reminders = ref<string[]>([])
const editing = ref(false)

const activeKind = () => (kind.value === 'host' ? 'live_follow' : 'store_follow')
const { records, total, more, busy, error, load } = useLibraryList(activeKind)

const tabs = computed(() =>
  (previewing.value ? tabOptions : tabOptions.slice(0, 2)).map(tab => ({
    ...tab,
    label: !previewing.value && tab.key === 'host' ? '关注的直播' : tab.label,
    count: previewing.value
      ? followExamples.filter(item => item.kind === tab.key && followedSamples.value.includes(item.id)).length
      : tab.key === kind.value
        ? total.value
        : undefined,
  })),
)

const followed = computed(() => (previewing.value ? followedSamples.value : records.value.map(item => item.id)))

const visible = computed<FollowCard[]>(() =>
  previewing.value
    ? followExamples.filter(item => item.kind === kind.value)
    : records.value.map(item => ({
        id: item.id,
        kind: kind.value === 'host' ? 'host' : 'store',
        title: item.store?.name || item.label,
        audience: '',
        description: item.store
          ? kind.value === 'host'
            ? item.live_id
              ? '当前有直播场次，点击可直接进入观看'
              : item.store.description || '暂无公开场次，可先逛逛店铺'
            : item.store.description || '本地优选农产店铺，源头直发'
          : '店铺暂不可访问',
        cover: item.store ? item.store.logo_url || storefrontCover(item.store) : '',
        images: [],
        live: item.live_status === 'live',
        canOpen: !!item.store,
        liveId: item.live_id,
        location: item.store ? [item.store.city, item.store.district].filter(Boolean).join(' · ') : '',
      })),
)

const displayCount = computed(() => (previewing.value ? visible.value.length : total.value || visible.value.length))
const countSummary = computed(() => {
  const unit = kind.value === 'store' ? '家店铺' : kind.value === 'host' ? (previewing.value ? '位主播' : '个直播间') : '位用户'
  return (previewing.value ? '演示关注 · 共 ' : '共关注 ') + displayCount.value + ' ' + unit
})

watch(kind, () => {
  if (signedIn.value) void load()
})

onShow(() => {
  signedIn.value = isLoggedIn()
  if (!previewing.value && kind.value === 'person') kind.value = 'store'
  void load()
})

async function executeUnfollow(id: string) {
  if (editing.value) return
  editing.value = true
  try {
    await saveLibraryItem(activeKind(), id, false)
    await load()
    uni.showToast({ title: '已取消关注', icon: 'none' })
  } catch (reason) {
    uni.showToast({ title: libraryError(reason), icon: 'none' })
  } finally {
    editing.value = false
  }
}

function toggleFollow(item: FollowCard) {
  if (!previewing.value) {
    uni.showModal({
      title: '取消关注',
      content: `确定取消关注「${item.title}」吗？`,
      confirmColor: '#DC2430',
      success: res => {
        if (res.confirm) void executeUnfollow(item.id)
      },
    })
    return
  }
  if (followedSamples.value.includes(item.id)) {
    followedSamples.value = followedSamples.value.filter(id => id !== item.id)
    reminders.value = reminders.value.filter(id => id !== item.id)
  } else {
    followedSamples.value = [...followedSamples.value, item.id]
  }
}

function toggleReminder(id: string) {
  const active = reminders.value.includes(id)
  reminders.value = active ? reminders.value.filter(item => item !== id) : [...reminders.value, id]
  uni.showToast({ title: active ? '已取消演示提醒' : '已标记演示提醒', icon: 'none' })
}

function openEntry(item: FollowCard) {
  if (!item.canOpen) {
    return uni.showToast({ title: previewing.value ? '演示内容，仅供界面预览' : '店铺暂不可访问', icon: 'none' })
  }
  const url = item.liveId ? '/pages/live/detail?id=' + encodeURIComponent(item.liveId) : '/pages/store/detail?id=' + encodeURIComponent(item.id)
  uni.navigateTo({ url })
}

function previewPhotos(images: string[], current: string) {
  uni.previewImage({ urls: images, current })
}
</script>

<style scoped src="./following.css"></style>
