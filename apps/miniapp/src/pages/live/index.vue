<template>
  <view class="live-hall ui-page ui-tab-page">
    <!-- 顶部浅灰无缝频道导航 -->
    <view class="hall-sticky">
      <view class="hall-nav" :style="{ paddingTop: navTop + 'px' }">
        <view class="hall-nav-bar" :style="{ height: navHeight + 'px' }" role="tablist" aria-label="直播频道">
          <button
            v-for="item in tabs"
            :key="item.key"
            class="hall-tab"
            :class="{ 'hall-tab--active': tab === item.key }"
            role="tab"
            :aria-selected="tab === item.key"
            @tap="chooseTab(item.key)"
          >
            <text>{{ item.label }}</text>
            <view v-if="tab === item.key" class="hall-tab-bar" aria-hidden="true" />
          </button>
        </view>
      </view>

      <!-- 5 项主题筛选胶囊 -->
      <view class="topic-bar" aria-label="直播主题">
        <button
          v-for="item in liveTopics"
          :key="item.key"
          class="topic-pill"
          :class="{ 'topic-pill--active': topic === item.key }"
          :aria-pressed="topic === item.key"
          @tap="chooseTopic(item.key)"
        >
          {{ item.label }}
        </button>
      </view>
    </view>

    <view class="hall-body">
      <!-- 精选频道专属视图 -->
      <template v-if="tab === 'featured'">
        <!-- 1. 今日严选专场 复合主卡 -->
        <view v-if="selected" class="hall-card curated-card">
          <view class="curated-head">
            <view class="curated-title-row">
              <view class="curated-pill">
                <image class="curated-crown" src="/static/storefront/icons/live-crown-gold.svg" mode="aspectFit" aria-hidden="true" />
                <text>严选专场</text>
              </view>
              <text class="curated-title">{{ selected.title }}</text>
            </view>
            <button class="section-more" @tap="openStage(selected)">
              <text>进入专场</text>
              <view class="more-chevron" aria-hidden="true" />
            </button>
          </view>

          <view class="curated-split">
            <view class="curated-cover" @tap="openStage(selected)">
              <image
                class="stage-photo"
                :src="photo(selected)"
                mode="aspectFill"
                :aria-label="selected.title"
                @error="coverFailed(selected)"
              />
              <view class="curated-cover-scrim" aria-hidden="true" />
              <view class="curated-live-pill" :class="{ 'live-pill--sched': selected.status === 'scheduled' }">
                <view class="live-dot" aria-hidden="true" />
                <text>{{ selected.status === 'live' ? '直播中' : '直播预告' }}</text>
              </view>
              <view class="curated-play" aria-hidden="true">
                <view class="curated-play-tri" />
              </view>
              <text class="curated-cover-caption">
                {{ selected.store_name }}{{ selected.sample?.audience ? ' · ' + selected.sample.audience.replace('观看', '') : '' }}
              </text>
            </view>

            <view class="curated-mini-stack">
              <view
                v-for="item in featuredStageGoods"
                :key="item.id"
                class="curated-mini-card"
                @tap="openCuratedProduct(item)"
              >
                <view class="mini-thumb">
                  <ProductCover class="cover-fill" :src="item.photo" :name="item.name" :emoji-size="34" />
                </view>
                <view class="mini-info">
                  <view class="mini-top">
                    <text class="mini-name">{{ item.name }}</text>
                    <text v-if="item.unit" class="mini-unit">{{ item.unit }}</text>
                  </view>
                  <view class="mini-foot">
                    <view class="mini-price-wrap">
                      <text class="mini-yen">¥</text>
                      <text class="mini-price">{{ item.price }}</text>
                    </view>
                    <button class="mini-grab-btn" @tap.stop="openCuratedProduct(item)">抢</button>
                  </view>
                </view>
              </view>
            </view>
          </view>
        </view>

        <view v-else-if="busy && !error" aria-label="正在加载精选场次" role="status">
          <view class="skeleton" style="height: 360rpx; border-radius: 16px;" />
          <view class="skeleton" style="height: 220rpx; border-radius: 16px;" />
        </view>
        <view v-else-if="!error" class="hall-card stage-empty">
          <image class="empty-cam" src="/static/storefront/icons/live-cam-red.svg" mode="aspectFit" aria-hidden="true" />
          <text class="empty-text">该分类暂无精选专场</text>
        </view>

        <!-- 2. 精选直播好物 三列白卡 -->
        <view v-if="featuredGoodsShelf.length" class="hall-card section-card">
          <view class="section-head">
            <view class="section-title-group">
              <text class="section-title">精选直播好物</text>
              <text class="section-count">主播亲测 · 产地直发</text>
            </view>
            <button class="section-more" @tap="openAllGoods">
              <text>全部好物</text>
              <view class="more-chevron" aria-hidden="true" />
            </button>
          </view>

          <view class="goods3-grid">
            <view
              v-for="(item, idx) in featuredGoodsShelf"
              :key="item.id"
              class="goods3-item"
              @tap="openCuratedProduct(item)"
            >
              <view class="goods3-media">
                <ProductCover class="cover-fill" :src="item.photo" :name="item.name" :emoji-size="40" />
                <text class="goods3-badge">{{ item.tag || featuredTags[idx % featuredTags.length] }}</text>
              </view>
              <text class="goods3-name">{{ item.name }}</text>
              <view class="goods3-prices">
                <text class="goods3-yen">¥</text>
                <text class="goods3-price">{{ item.price }}</text>
                <text v-if="showListPrice(item)" class="goods3-old">¥{{ item.listPrice }}</text>
              </view>
            </view>
          </view>
        </view>

        <!-- 3. 精选直播专场 横排列表白卡 -->
        <view v-if="liveRooms.length" id="hall-live" class="hall-card section-card">
          <view class="section-head">
            <view class="section-title-group">
              <text class="section-title">精选直播专场</text>
              <text class="section-count">{{ liveRooms.length }}场</text>
            </view>
            <button v-if="!showAllLive" class="section-more" @tap="expand('live')">
              <text>查看更多</text>
              <view class="more-chevron" aria-hidden="true" />
            </button>
            <button v-else class="section-more" @tap="showAllLive = false">
              <text>收起</text>
              <view class="more-chevron" aria-hidden="true" />
            </button>
          </view>

          <view class="featured-room-list">
            <view
              v-for="(room, idx) in featuredListRooms"
              :key="room.id"
              class="featured-room-row"
              @tap="openStage(room)"
            >
              <view class="froom-thumb">
                <image
                  class="stage-photo"
                  :src="photo(room)"
                  mode="aspectFill"
                  aria-hidden="true"
                  @error="coverFailed(room)"
                />
                <view class="froom-live-pill">
                  <view class="live-dot" aria-hidden="true" />
                  <text>直播中</text>
                </view>
                <view class="froom-play" aria-hidden="true">
                  <view class="froom-play-tri" />
                </view>
              </view>

              <view class="froom-info">
                <view class="froom-top">
                  <text class="froom-title">{{ room.title }}</text>
                  <view class="froom-host">
                    <image class="room-leaf" src="/static/storefront/icons/home-leaf-fresh.svg" mode="aspectFit" aria-hidden="true" />
                    <text class="froom-store">{{ room.store_name }} · {{ idx % 2 === 0 ? '好评优选' : '产地直供' }}</text>
                  </view>
                </view>

                <view class="froom-foot">
                  <view class="froom-spotlight">
                    <text class="froom-tag">本场主推</text>
                    <view class="froom-price-wrap">
                      <text class="froom-yen">¥</text>
                      <text class="froom-price">{{ roomSpotlightPrice(room, idx) }}</text>
                    </view>
                  </view>
                  <button class="froom-cta" @tap.stop="openStage(room)">去看看</button>
                </view>
              </view>
            </view>
          </view>
        </view>
      </template>

      <!-- 默认直播频道视图 -->
      <template v-else>
      <!-- 主推直播舞台大卡 -->
      <view v-if="selected" class="hall-card stage-card">
        <view class="stage-media" @tap="openStage(selected)">
          <image
            class="stage-photo"
            :src="photo(selected)"
            mode="aspectFill"
            :aria-label="selected.title"
            @error="coverFailed(selected)"
          />
          <view class="stage-badges">
            <view class="live-pill" :class="{ 'live-pill--sched': selected.status === 'scheduled' }">
              <view class="live-dot" aria-hidden="true" />
              <text>{{ selected.status === 'live' ? '直播中' : '直播预告' }}</text>
            </view>
            <text v-if="selected.sample?.audience" class="audience-pill">{{ selected.sample.audience }}</text>
          </view>

          <view class="stage-top-tools" @tap.stop>
            <!-- #ifdef MP-WEIXIN -->
            <button class="glass-circle" open-type="share" aria-label="分享直播">
              <image class="glass-icon" src="/static/storefront/icons/live-share-white.svg" mode="aspectFit" aria-hidden="true" />
            </button>
            <!-- #endif -->
            <!-- #ifndef MP-WEIXIN -->
            <button class="glass-circle" aria-label="复制直播链接" @tap="copyShareLink">
              <image class="glass-icon" src="/static/storefront/icons/live-share-white.svg" mode="aspectFit" aria-hidden="true" />
            </button>
            <!-- #endif -->
            <button class="glass-circle" aria-label="打开直播画面" @tap="openStage(selected)">
              <image class="glass-icon" src="/static/storefront/icons/live-expand-white.svg" mode="aspectFit" aria-hidden="true" />
            </button>
          </view>

          <view class="stage-play" aria-hidden="true">
            <view class="stage-play-tri" />
          </view>
        </view>

        <view class="stage-body">
          <view class="host-row">
            <button class="host-main" :aria-label="'查看' + selected.store_name + '的场次'" @tap="openDetail(selected)">
              <image class="host-avatar" :src="photo(selected)" mode="aspectFill" aria-hidden="true" />
              <view class="host-copy">
                <text class="host-name">{{ selected.store_name }}</text>
                <text class="host-meta">{{ hostMeta(selected) }}</text>
              </view>
            </button>
            <button
              class="follow-btn"
              :class="{ 'follow-btn--done': isFollowed(selected) }"
              @tap="toggleFollow(selected)"
            >
              {{ isFollowed(selected) ? '已关注' : '+ 关注' }}
            </button>
          </view>

          <text class="stage-title">{{ selected.title }}</text>

          <!-- 置顶直播好物条 -->
          <view v-if="stageProduct && !pinHidden" class="pinned-card" @tap="openProduct(stageProduct)">
            <view class="pin-thumb">
              <ProductCover class="cover-fill" :src="stageProduct.photo" :name="stageProduct.name" :emoji-size="40" />
            </view>
            <view class="pin-info">
              <text class="pin-tag">直播好物</text>
              <text class="pin-name">{{ stageProduct.name }}</text>
              <view class="pin-prices">
                <text class="pin-yen">¥</text>
                <text class="pin-price">{{ stageProduct.price }}</text>
                <text v-if="showListPrice(stageProduct)" class="pin-old">¥{{ stageProduct.listPrice }}</text>
              </view>
            </view>
            <button class="pin-cta" @tap.stop="openProduct(stageProduct)">
              {{ selected.sample ? '立即抢购' : '查看商品' }}
            </button>
          </view>

          <!-- 底部互动条 -->
          <view class="stage-controls">
            <button class="bag-btn" aria-label="直播商品" :disabled="selected.status !== 'live'" @tap="openShelf">
              <image class="bag-icon" src="/static/storefront/icons/live-bag-red.svg" mode="aspectFit" aria-hidden="true" />
              <text v-if="products.length" class="bag-badge">{{ products.length > 99 ? '99+' : products.length }}</text>
            </button>

            <button class="chat-pill" @tap="openStage(selected)">
              {{ selected.status === 'scheduled' ? '查看预告 · 预约观看' : '进入直播，参与互动' }}
            </button>

            <button class="more-circle" aria-label="更多直播操作" @tap="openStageMenu">•••</button>

            <button
              class="heart-btn"
              :aria-pressed="likedIds.has(selected.id)"
              aria-label="点赞本场直播"
              @tap="toggleLike(selected)"
            >
              <image
                class="heart-icon"
                :src="likedIds.has(selected.id) ? '/static/storefront/icons/live-heart-filled.svg' : '/static/storefront/icons/live-heart-red.svg'"
                mode="aspectFit"
                aria-hidden="true"
              />
            </button>
          </view>
        </view>
      </view>

      <view v-else-if="busy && !error" aria-label="正在加载直播场次" role="status">
        <view class="skeleton" style="height: 420rpx; border-radius: 16px;" />
        <view class="skeleton" style="height: 220rpx; border-radius: 16px;" />
      </view>
      <view v-else-if="!error" class="hall-card stage-empty">
        <image class="empty-cam" src="/static/storefront/icons/live-cam-red.svg" mode="aspectFit" aria-hidden="true" />
        <text class="empty-text">该分类暂无直播场次</text>
      </view>

      <view v-if="error" class="hall-card hall-error" role="status">
        <text class="error-text">场次暂时无法加载</text>
        <button class="error-retry" @tap="load()">重试</button>
      </view>

      <!-- 正在直播 双列白卡 -->
      <view v-if="liveRooms.length" id="hall-live" class="hall-card section-card">
        <view class="section-head">
          <view class="section-title-group">
            <text class="section-title">正在直播</text>
            <text class="section-count">{{ liveRooms.length }}场</text>
          </view>
          <button v-if="!showAllLive" class="section-more" @tap="expand('live')">
            <text>查看更多</text>
            <view class="more-chevron" aria-hidden="true" />
          </button>
          <button v-else class="section-more" @tap="showAllLive = false">
            <text>收起</text>
            <view class="more-chevron" aria-hidden="true" />
          </button>
        </view>

        <view class="room-grid">
          <button
            v-for="room in shownLive"
            :key="room.id"
            class="room-card"
            :class="{ 'room-card--chosen': selected?.id === room.id }"
            :aria-pressed="selected?.id === room.id"
            :aria-label="room.title"
            @tap="chooseRoom(room)"
          >
            <view class="room-media">
              <image
                class="stage-photo"
                :src="photo(room)"
                mode="aspectFill"
                aria-hidden="true"
                @error="coverFailed(room)"
              />
              <view class="room-live-pill">
                <view class="live-dot" aria-hidden="true" />
                <text>直播中</text>
              </view>
            </view>
            <view class="room-copy">
              <text class="room-title">{{ room.title }}</text>
              <view class="room-host">
                <image class="room-leaf" src="/static/storefront/icons/home-leaf-fresh.svg" mode="aspectFit" aria-hidden="true" />
                <text class="room-store">{{ room.store_name }}</text>
              </view>
            </view>
          </button>
        </view>
      </view>

      <!-- 直播回放 轻量入口条 -->
      <button class="hall-card replay-bar" @tap="openReplay">
        <view class="replay-icon-wrap">
          <image class="replay-icon" src="/static/storefront/icons/live-cam-red.svg" mode="aspectFit" aria-hidden="true" />
        </view>
        <view class="replay-copy">
          <text class="replay-title">直播回放</text>
          <text class="replay-note">回看已发布的直播场次</text>
        </view>
        <view class="more-chevron more-chevron--lg" aria-hidden="true" />
      </button>

      <!-- 直播预告 白卡 -->
      <view v-if="upcomingRooms.length" id="hall-upcoming" class="hall-card section-card">
        <view class="section-head">
          <view class="section-title-group">
            <text class="section-title">直播预告</text>
            <text class="section-count">{{ upcomingRooms.length }}场</text>
          </view>
          <button v-if="!showAllUpcoming" class="section-more" @tap="expand('scheduled')">
            <text>全部预告</text>
            <view class="more-chevron" aria-hidden="true" />
          </button>
          <button v-else class="section-more" @tap="showAllUpcoming = false">
            <text>收起</text>
            <view class="more-chevron" aria-hidden="true" />
          </button>
        </view>

        <view class="schedule-list">
          <view v-for="room in shownUpcoming" :key="room.id" class="schedule-row">
            <button class="schedule-main" :aria-label="room.title" @tap="openDetail(room)">
              <image class="schedule-thumb" :src="photo(room)" mode="aspectFill" aria-hidden="true" @error="coverFailed(room)" />
              <view class="schedule-copy">
                <text class="schedule-title">{{ room.title }}</text>
                <view class="schedule-time">
                  <MarketIcon name="live-hall-calendar" :size="22" />
                  <text class="schedule-time-text">{{ upcomingTime(room.scheduled_at) }}</text>
                </view>
              </view>
            </button>
            <button
              class="remind-btn"
              :class="{ 'remind-btn--saved': demoReminders.has(room.id) }"
              :disabled="!!opening"
              @tap="openStage(room)"
            >
              <image class="remind-bell" src="/static/storefront/icons/live-bell-red.svg" mode="aspectFit" aria-hidden="true" />
              <text>{{ demoReminders.has(room.id) ? '已标记' : '提醒我' }}</text>
            </button>
          </view>
        </view>
      </view>

      <button
        v-if="hasMore && (showAllLive || showAllUpcoming || !selected)"
        class="hall-card load-more-btn"
        :disabled="busy"
        @tap="load(true)"
      >
        {{ busy ? '正在加载…' : '加载更多场次' }}
      </button>
      </template>
    </view>

    <BottomNav current="live" home-style :cart-badge="cartItems" />
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { onLoad, onPullDownRefresh, onShareAppMessage, onShow } from '@dcloudio/uni-app'
import BottomNav from '@/components/BottomNav.vue'
import MarketIcon from '@/components/MarketIcon.vue'
import ProductCover from '@/components/ProductCover.vue'
import { fetchProducts, fetchStore, yuan, type Product } from '@/services/api'
import { cartCount } from '@/services/cart'
import { isLoggedIn } from '@/services/consumer'
import { saveLibraryItem } from '@/services/consumer-library'
import { fetchLiveDetail, fetchLiveSessions, type LiveDetail } from '@/services/live'
import { liveHallPreview, liveTopics, matchesLiveTopic, sampleLiveRooms, upcomingTime, type HallProduct, type HallRoom, type LiveTopic } from '@/services/live-hall'
import { productImageSource } from '@/services/product-image'
import { marketHero, orderPreviewProducts, storefrontCover, storefrontPhotos } from '@/services/storefront-media'
import { replayListUrl } from '@/services/live-replay'
import { getWechatLiveRuntime } from '@/services/wechat-live'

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

const tabs = [{ key: 'live', label: '直播' }, { key: 'featured', label: '精选' }, { key: 'replay', label: '回放' }] as const
type Tab = typeof tabs[number]['key']
type CuratedGood = HallProduct & { unit?: string; tag?: string; catalogProduct?: boolean }
const featuredTags = ['直播价', '严选', '直发']
const likedKey = 'xianlinji:live-hall-likes:v1'
const demoRemindKey = 'xianlinji:live-hall-demo-bookmarks:v1'
const followKey = 'xianlinji:live-hall-follows:v1'
const rooms = ref<HallRoom[]>([])
const catalogProducts = ref<Product[]>([])
const samples = liveHallPreview ? sampleLiveRooms() : []
const total = ref(0)
const offset = ref(0)
const busy = ref(false)
const error = ref('')
const opening = ref('')
const cartItems = ref(0)
const tab = ref<Exclude<Tab, 'replay'>>('live')
const topic = ref<LiveTopic>('recommended')
const pickedId = ref('')
const pinHidden = ref(false)
const showAllLive = ref(false)
const showAllUpcoming = ref(false)
const covers = ref<Record<string, string>>({})
const requestedCovers = new Set<string>()
const productDetail = ref<LiveDetail>()
const likedIds = ref<Set<string>>(new Set())
const demoReminders = ref<Set<string>>(new Set())
const followedStores = ref<Set<string>>(new Set())
const wechat = getWechatLiveRuntime()
let detailSequence = 0

const hasMore = computed(() => offset.value < total.value)
const matchingSamples = computed(() => samples.filter(room => matchesLiveTopic(room, topic.value)))
const matchingRooms = computed(() => rooms.value.filter(room => matchesLiveTopic(room, topic.value)))
const featuredRooms = computed(() => {
  const candidates = matchingRooms.value.filter(room => room.featured_product_id)
  return candidates.length ? candidates : matchingRooms.value
})
const liveRooms = computed(() => {
  const publicRows = (tab.value === 'featured' ? featuredRooms.value : matchingRooms.value).filter(room => room.status === 'live')
  const demoRows = matchingSamples.value.filter(room => room.status === 'live')
  return demoRows.length && !showAllLive.value && tab.value !== 'featured' ? demoRows : [...demoRows, ...publicRows]
})
const upcomingRooms = computed(() => {
  const publicRows = matchingRooms.value.filter(room => room.status === 'scheduled')
  const demoRows = matchingSamples.value.filter(room => room.status === 'scheduled')
  return demoRows.length && !showAllUpcoming.value ? demoRows : [...demoRows, ...publicRows]
})
const shownLive = computed(() => {
  if (showAllLive.value) return liveRooms.value
  const others = liveRooms.value.filter(room => room.id !== selected.value?.id)
  return (others.length >= 2 ? others : liveRooms.value).slice(0, 2)
})
const shownUpcoming = computed(() => showAllUpcoming.value ? upcomingRooms.value : upcomingRooms.value.slice(0, 2))
const selected = computed(() => liveRooms.value.find(room => room.id === pickedId.value) ||
  liveRooms.value[0] || upcomingRooms.value[0])
const products = computed<HallProduct[]>(() => {
  const room = selected.value
  if (!room || room.status !== 'live') return []
  if (room.sample) return room.sample.product ? [room.sample.product] : []
  if (productDetail.value?.id !== room.id || productDetail.value.status !== 'live') return []
  return productDetail.value.products.map(product => ({
    id: product.id, name: product.name, photo: storefrontPhotos(product)[0] || '', price: yuan(product.price),
    listPrice: product.list_price, shop: !!product.wechat_shop,
  }))
})
const stageProduct = computed(() => products.value.find(item => item.id === selected.value?.featured_product_id) || products.value[0])

const curatedPool = computed<CuratedGood[]>(() => {
  const seen = new Set<string>()
  const seenPhotos = new Set<string>()
  const list: CuratedGood[] = []
  const sameKind = (name: string) =>
    ['草莓', '玉米', '脐橙', '小白菜', '脆梨', '番茄'].some(kind => name.includes(kind) && list.some(item => item.name.includes(kind)))
  const push = (item: CuratedGood, deduplicate = false) => {
    if (!item.id || seen.has(item.id)) return
    if (deduplicate && ((item.photo && seenPhotos.has(item.photo)) || sameKind(item.name))) return
    seen.add(item.id)
    if (item.photo) seenPhotos.add(item.photo)
    list.push(item)
  }
  for (const item of products.value) push({ ...item, tag: '直播价' })
  for (const room of liveRooms.value) {
    if (room.sample?.product) {
      push({ ...room.sample.product, tag: list.length === 0 ? '直播价' : '严选' }, true)
    }
  }
  for (const product of orderPreviewProducts(catalogProducts.value)) {
    if (product.stock_quantity <= 0) continue
    push({
      id: product.id,
      name: product.name,
      photo: storefrontPhotos(product)[0] || '',
      price: yuan(product.price),
      listPrice: product.list_price,
      unit: product.unit,
      catalogProduct: true,
    }, true)
  }
  return list
})

const featuredStageGoods = computed(() => curatedPool.value.slice(0, 2))
const featuredGoodsShelf = computed(() => curatedPool.value.slice(0, 3))
const featuredListRooms = computed(() => {
  if (showAllLive.value) return liveRooms.value
  const others = liveRooms.value.filter(room => room.id !== selected.value?.id)
  return (others.length >= 2 ? others : liveRooms.value).slice(0, 2)
})

function roomSpotlightPrice(room: HallRoom, idx: number) {
  if (room.sample?.product?.price) return room.sample.product.price
  const fallback = curatedPool.value[idx % Math.max(1, curatedPool.value.length)]
  return fallback ? fallback.price : '29.90'
}

function openAllGoods() {
  uni.navigateTo({ url: '/pages/category/index' })
}

function openCuratedProduct(item: CuratedGood) {
  if (item.catalogProduct) {
    uni.navigateTo({ url: '/pages/product/detail?id=' + encodeURIComponent(item.id) })
    return
  }
  openProduct(item)
}

function photo(room: HallRoom) { return room.sample?.photo || covers.value[room.store_id] || marketHero }
function coverFailed(room: HallRoom) { if (!room.sample && covers.value[room.store_id]) delete covers.value[room.store_id] }
function showListPrice(item: HallProduct) { return Number(item.listPrice || 0) > Number(item.price) }

function hostMeta(room: HallRoom) {
  if (room.status === 'scheduled') return upcomingTime(room.scheduled_at)
  return room.description || '产地现摘 · 鲜果直发'
}

function readIds(key: string): Set<string> {
  try {
    const stored: unknown = uni.getStorageSync(key)
    if (Array.isArray(stored)) return new Set(stored.filter((id): id is string => typeof id === 'string'))
  } catch {}
  return new Set()
}

function toggleLocal(key: string, id: string) {
  const next = readIds(key)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  const recent = [...next].slice(-100)
  uni.setStorageSync(key, recent)
  return new Set(recent)
}

function isFollowed(room: HallRoom) {
  return followedStores.value.has(room.store_id || room.id)
}

async function toggleFollow(room: HallRoom) {
  const key = room.store_id || room.id
  const nextSaved = !followedStores.value.has(key)
  if (!room.sample && room.store_id && isLoggedIn()) {
    try {
      await saveLibraryItem('store_follow', room.store_id, nextSaved)
    } catch {
      uni.showToast({ title: '关注状态更新失败', icon: 'none' })
      return
    }
  }
  try {
    followedStores.value = toggleLocal(followKey, key)
    uni.showToast({ title: followedStores.value.has(key) ? '已关注店铺' : '已取消关注', icon: 'none' })
  } catch {
    uni.showToast({ title: '关注状态保存失败', icon: 'none' })
  }
}

function toggleLike(room: HallRoom) {
  try { likedIds.value = toggleLocal(likedKey, room.id) }
  catch { uni.showToast({ title: '点赞状态保存失败', icon: 'none' }) }
}

function demoReminder(room: HallRoom) {
  try {
    demoReminders.value = toggleLocal(demoRemindKey, room.id)
    const saved = demoReminders.value.has(room.id)
    uni.showToast({ title: saved ? '已标记演示预告' : '已取消标记', icon: 'none' })
  } catch {
    uni.showToast({ title: '标记保存失败', icon: 'none' })
  }
}

function loadCovers(rows: HallRoom[]) {
  for (const storeId of new Set(rows.map(row => row.store_id))) {
    if (requestedCovers.has(storeId)) continue
    requestedCovers.add(storeId)
    void fetchStore(storeId).then(store => productImageSource(storefrontCover(store)))
      .then(source => { covers.value[storeId] = source })
      .catch(() => { requestedCovers.delete(storeId) })
  }
}

async function load(append = false) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const result = await fetchLiveSessions(append ? offset.value : 0)
    const previous = append ? rooms.value : []
    const merged = new Map(previous.map(room => [room.id, room]))
    for (const room of result.items) merged.set(room.id, room)
    rooms.value = [...merged.values()]
    offset.value = (append ? offset.value : 0) + result.items.length
    total.value = result.items.length ? result.total : offset.value
    loadCovers(result.items)
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '读取直播场次失败'
  } finally {
    busy.value = false
  }
}

async function loadShelf(room: HallRoom) {
  const request = ++detailSequence
  productDetail.value = undefined
  pinHidden.value = false
  if (room.sample || room.status !== 'live') return
  try {
    const data = await fetchLiveDetail(room.id)
    if (request === detailSequence) productDetail.value = data
  } catch {
    // Room stays navigable even if shelf preview fails.
  }
}

watch(selected, room => {
  if (room) void loadShelf(room)
  else {
    ++detailSequence
    productDetail.value = undefined
  }
}, { immediate: true })

function openReplay() { uni.navigateTo({ url: replayListUrl }) }

function chooseTab(key: Tab) {
  if (key === 'replay') return openReplay()
  tab.value = key
  pickedId.value = ''
  showAllLive.value = false
  showAllUpcoming.value = false
}

function chooseTopic(key: LiveTopic) {
  topic.value = key
  pickedId.value = ''
  showAllLive.value = false
  showAllUpcoming.value = false
}

function chooseRoom(room: HallRoom) {
  pickedId.value = room.id
  uni.pageScrollTo({ scrollTop: 0, duration: 220 })
}

function expand(kind: 'live' | 'scheduled') {
  if (kind === 'live') showAllLive.value = true
  else showAllUpcoming.value = true
  if (hasMore.value) void load(true)
}

function roomUrl(id: string, products = false) {
  return '/pages/live/detail?id=' + encodeURIComponent(id) + (products ? '&focus=products' : '')
}

function showDemoRoom(room: HallRoom) {
  const publicRoom = matchingRooms.value.find(item => item.status === 'live') || rooms.value.find(item => item.status === 'live')
  uni.showModal({
    title: '演示场次',
    content: [room.title, room.description].filter(Boolean).join('\n'),
    showCancel: !!publicRoom,
    confirmText: publicRoom ? '看实际场次' : '我知道了',
    success: result => { if (result.confirm && publicRoom) uni.navigateTo({ url: roomUrl(publicRoom.id) }) },
  })
}

function openDetail(room: HallRoom, focusProducts = false) {
  if (room.sample) return showDemoRoom(room)
  uni.navigateTo({ url: roomUrl(room.id, focusProducts) })
}

async function openStage(room: HallRoom) {
  if (room.sample) {
    if (room.status === 'scheduled') return demoReminder(room)
    return showDemoRoom(room)
  }
  if (opening.value) return
  opening.value = room.id
  try {
    const detail = await fetchLiveDetail(room.id)
    // Self-hosted & Cloud CDN modes always enter our immersive in-app live room directly
    if (detail.stream_mode && detail.stream_mode !== 'wechat_channels') {
      return openDetail(room)
    }
    const entry = detail.wechat_channels
    if (!entry) {
      if (room.status === 'scheduled') uni.showToast({ title: '该场次暂未开放视频号预约', icon: 'none' })
      return openDetail(room)
    }
    const fail = (reason: { errMsg?: string }) => {
      if (!reason.errMsg?.toLowerCase().includes('cancel')) {
        uni.showToast({ title: '视频号入口暂时无法打开', icon: 'none' })
        openDetail(room)
      }
    }
    if (detail.status === 'live' && wechat?.openChannelsLive) {
      wechat.openChannelsLive({
        finderUserName: entry.finder_id,
        ...(entry.feed_id && entry.nonce_id ? { feedId: entry.feed_id, nonceId: entry.nonce_id } : {}),
        fail,
      })
    } else if (detail.status === 'scheduled' && wechat?.openChannelsLiveNoticeInfo) {
      wechat.openChannelsLiveNoticeInfo({ finderUserName: entry.finder_id, fail })
    } else {
      openDetail(room)
    }
  } catch {
    openDetail(room)
  } finally {
    opening.value = ''
  }
}

function openProduct(product: HallProduct) {
  const room = selected.value
  if (!room) return
  if (room.sample) {
    uni.showModal({ title: product.name, content: '此商品卡用于直播布局演示。实际商品和价格请在正式场次中查看。', showCancel: false })
    return
  }
  if (product.shop) return openDetail(room, true)
  const source = '&live=' + encodeURIComponent(room.id)
  uni.navigateTo({ url: '/pages/product/detail?id=' + encodeURIComponent(product.id) + source })
}

function openShelf() {
  const room = selected.value
  if (!room) return
  if (!products.value.length) return openDetail(room, true)
  if (products.value.length === 1 && pinHidden.value) {
    pinHidden.value = false
    return
  }
  const items = products.value.slice(0, 5)
  uni.showActionSheet({
    itemList: [...items.map(item => item.name.slice(0, 18)), ...(products.value.length > 5 ? ['查看全部直播商品'] : [])],
    success: result => {
      const item = items[result.tapIndex]
      if (item) openProduct(item)
      else openDetail(room, true)
    },
  })
}

function openStageMenu() {
  const room = selected.value
  if (!room) return
  uni.showActionSheet({
    itemList: [room.status === 'scheduled' ? '查看开播预告' : '打开直播', '查看场次详情'],
    success: result => { if (result.tapIndex === 0) void openStage(room); else openDetail(room) },
  })
}

// #ifndef MP-WEIXIN
function copyShareLink() {
  const room = selected.value
  const url = new URL(window.location.href)
  url.hash = room && !room.sample ? roomUrl(room.id) : '/pages/live/index'
  uni.setClipboardData({ data: url.toString() })
}
// #endif

// #ifdef MP-WEIXIN
onShareAppMessage(() => {
  const room = selected.value
  return room && !room.sample
    ? { title: room.title, path: roomUrl(room.id) }
    : { title: '自戎贡耕 · 本地农产直播', path: '/pages/live/index' }
})
// #endif

async function loadCatalogGoods() {
  try {
    const result = await fetchProducts({ limit: 8 })
    catalogProducts.value = result.items
  } catch {
    // Curated shelf falls back to live room products cleanly.
  }
}

onLoad(options => {
  if (options?.tab === 'featured') tab.value = 'featured'
})
onShow(() => {
  cartItems.value = cartCount()
  likedIds.value = readIds(likedKey)
  demoReminders.value = readIds(demoRemindKey)
  followedStores.value = readIds(followKey)
  void load()
  if (!catalogProducts.value.length) void loadCatalogGoods()
})
onPullDownRefresh(async () => {
  try { await load() } finally { uni.stopPullDownRefresh() }
})
</script>

<style scoped src="./live.css"></style>
