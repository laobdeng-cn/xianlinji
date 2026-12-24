<template>
  <view class="review-page review-feed ui-page ui-dock-page">
    <AccountPageHeader :title="kind === 'store' ? '店铺评价' : '商品评价'" banner :preview="showsExamples" />
    <view class="review-body">
      <view v-if="loading || !subject" class="review-panel review-empty" role="status">
        <text>{{ loading ? '正在加载评价…' : error }}</text>
        <button v-if="!loading && id" class="review-secondary" @tap="load">重新加载</button>
      </view>
      <template v-else>
        <view class="review-panel">
          <ReviewProductSummary v-if="kind === 'product'" :name="subject.name" :price="subject.price" :image="subject.image" @open="openSubject">
            <text class="summary-meta review-muted">{{ total ? '平均评分 ' + average + ' · 共 ' + total + ' 条评价' : '暂无评价' }}</text>
          </ReviewProductSummary>
          <view v-else class="store-head" @tap="openSubject">
            <ProductCover class="store-photo" :src="subject.image" :name="subject.name" :emoji-size="48" />
            <view class="store-head-copy"><text class="store-name">{{ subject.name }}</text><text class="review-muted">{{ subject.description }}</text></view>
            <MarketIcon name="chevron" :size="23" />
          </view>

          <view v-if="kind === 'store'" class="stats store-stats">
            <view class="overall"><text class="overall-title">店铺服务评分</text><text class="average store-average">{{ average }}</text>
              <ReviewStars :value="Number(average) || 0" /><text class="review-muted">共 {{ total }} 条评价</text></view>
            <view class="breakdown">
              <view v-for="field in averageServices" :key="field.key" class="aspect-row">
                <MarketIcon :name="field.icon" :size="25" /><text>{{ field.title }}</text>
                <ReviewStars :value="Number(field.average) || 0" /><text class="review-pill">{{ field.average }}</text>
              </view>
            </view>
          </view>
        </view>

        <view v-if="kind === 'product'" class="review-panel">
          <view class="stats">
            <view class="overall"><text class="overall-title">商品评价</text><text class="average">{{ average }}</text>
              <ReviewStars :value="Number(average) || 0" /><text class="review-muted">共 {{ total }} 条评价</text></view>
            <view class="breakdown">
              <view v-for="row in distribution" :key="row.score" class="distribution-row">
                <text>{{ row.score }}星</text><text class="rate">{{ row.percent }}%</text>
                <view class="track"><view class="fill" :style="{ width: row.percent + '%' }" /></view>
                <text class="quantity">{{ row.count }}</text>
              </view>
            </view>
          </view>
          <view v-if="popularTags.length" class="tag-row popular-tags">
            <text v-for="tag in popularTags" :key="tag" class="review-pill">✓ {{ tag }}</text>
          </view>
        </view>

        <scroll-view class="review-filters" scroll-x aria-label="评价筛选">
          <view class="filter-row">
            <button v-for="filter in filters" :key="filter.key" class="filter-pill" :class="{ active: active === filter.key }"
              :aria-pressed="active === filter.key" @tap="setFilter(filter.key)">{{ filter.label }}</button>
          </view>
        </scroll-view>

        <view v-if="!visibleReviews.length" class="review-panel review-empty">
          <text>{{ total ? '没有符合条件的评价' : '暂无评价' }}</text>
          <text v-if="!total" class="review-muted empty-hint">完成订单后可从「我的订单」发表评价。</text>
          <button v-else class="review-secondary" @tap="setFilter('all')">查看全部评价</button>
        </view>
        <view v-for="item in visibleReviews" :key="item.target.id" class="review-panel comment-card">
          <view class="comment-top">
            <image v-if="item.avatar && !item.anonymous" class="author-avatar" mode="aspectFill" :src="item.avatar" aria-hidden="true" />
            <view v-else class="author-avatar avatar-placeholder"><MarketIcon name="user" :size="30" /></view>
            <view class="author-info">
              <view class="author-title">
                <text>{{ item.anonymous ? '匿名用户' : item.author }}</text>
                <text v-if="!item.sample && !explicitDemo" class="local-label">已购评价</text>
                <ReviewStars :value="displayRating(item)" />
              </view>
              <text class="review-muted">{{ reviewTime(item.createdAt) }}<template v-if="kind === 'product' && item.target.unit"> · 规格 {{ item.target.unit }}</template></text>
            </view>
          </view>
          <view class="comment-body">
            <text v-if="item.comment" class="review-copy">{{ item.comment }}</text>
            <view v-if="item.images.length" class="review-photos">
              <image v-for="(imagePath, index) in item.images" :key="index" :src="imagePath" mode="aspectFill" :aria-label="'评价图片 ' + (index + 1)"
                @tap="preview(item.images, imagePath)" />
            </view>
            <view v-if="item.tags.length && kind === 'product'" class="tag-row">
              <text v-for="tag in item.tags" :key="tag" class="review-pill">{{ tag }}</text>
            </view>
            <view v-if="item.reply" class="merchant-reply"><text class="reply-label">商家回复</text><text>{{ item.reply }}</text></view>
            <button v-if="kind === 'product'" class="helpful" :class="{ voted: helpful.includes(item.target.id) }"
              :aria-pressed="helpful.includes(item.target.id)" @tap="toggleHelpful(item.target.id)">
              {{ helpful.includes(item.target.id) ? '✓ 已标记有用' : '有用' }} ({{ (item.helpful || 0) + Number(helpful.includes(item.target.id)) }})
            </button>
          </view>
        </view>
        <button v-if="matched.length > limit" class="review-secondary more-reviews" @tap="limit += 12">加载更多评价</button>
      </template>
    </view>

    <view v-if="subject" class="review-footer ui-fixed">
      <template v-if="kind === 'product'">
        <!-- #ifdef MP-WEIXIN -->
        <button class="dock-icon" open-type="contact" :session-from="'review-product-' + id"><MarketIcon name="headset" :size="32" /><text>客服</text></button>
        <!-- #endif -->
        <button class="dock-icon" @tap="openStore"><MarketIcon name="store" :size="32" /><text>店铺</text></button>
        <button class="review-outline" :disabled="!product?.stock_quantity" @tap="add">加入菜篮子</button>
        <button class="review-primary" :disabled="!product?.stock_quantity" @tap="buy">立即购买</button>
      </template>
      <template v-else>
        <!-- #ifdef MP-WEIXIN -->
        <button class="review-secondary" open-type="contact" :session-from="'review-store-' + id"><MarketIcon name="mine-chat" :size="28" />联系商家</button>
        <!-- #endif -->
        <button class="review-primary" @tap="openSubject">进入店铺</button>
      </template>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import MarketIcon from '@/components/MarketIcon.vue'
import ProductCover from '@/components/ProductCover.vue'
import ReviewProductSummary from '@/components/ReviewProductSummary.vue'
import ReviewStars from '@/components/ReviewStars.vue'
import { fetchProduct, fetchStore, type Product } from '@/services/api'
import { addToCart, resolveQuickAddSpec } from '@/services/cart'
import { checkoutUrl } from '@/services/checkout-entry'
import { reviewExamples, reviewSampleStore, reviewSampleTarget } from '@/services/review-examples'
import { DEMO_REVIEW_OWNER, DEMO_REVIEW_PRODUCT, DEMO_REVIEW_STORE, fetchPublicReviews, readReviews, reviewPreview, reviewTime, serviceFields, type Review } from '@/services/reviews'
import { storefrontCover, storefrontPhotos } from '@/services/storefront-media'

type Filter = 'all' | 'photos' | 'latest' | 'good' | 'fair' | 'poor' | 'delivery' | 'service' | 'packing'
const kind = ref<'product' | 'store'>('product')
const id = ref('')
const product = ref<Product>()
const subject = ref<{ name: string; price?: string; image?: string; description?: string }>()
const local = ref<Review[]>([])
const loading = ref(true)
const error = ref('')
const active = ref<Filter>('all')
const limit = ref(12)
const helpful = ref<string[]>([])
const explicitDemo = ref(false)
const showsExamples = computed(() => reviewPreview && explicitDemo.value
  && (kind.value === 'product' ? id.value === DEMO_REVIEW_PRODUCT : id.value === DEMO_REVIEW_STORE))

const items = computed(() => {
  const owned = local.value.filter(review => kind.value === 'product'
    ? review.target.productId === id.value : review.target.storeId === id.value)
  const combined = [...owned, ...(showsExamples.value ? reviewExamples : [])]
  if (kind.value === 'product') return combined
  const seen = new Set<string>()
  return combined.filter(item => {
    if (seen.has(item.target.storeOrderId)) return false
    seen.add(item.target.storeOrderId)
    return true
  })
})
const total = computed(() => items.value.length)
function displayRating(item: Review) {
  if (kind.value === 'product') return item.score
  return serviceFields.reduce((sum, field) => sum + item.service[field.key], 0) / serviceFields.length
}
const average = computed(() => total.value
  ? (items.value.reduce((sum, item) => sum + displayRating(item), 0) / total.value).toFixed(1) : '—')
const averageServices = computed(() => serviceFields.map(field => ({ ...field,
  average: total.value ? (items.value.reduce((sum, item) => sum + item.service[field.key], 0) / total.value).toFixed(1) : '—',
})))
const distribution = computed(() => [5, 4, 3, 2, 1].map(score => {
  const count = items.value.filter(item => item.score === score).length
  return { score, count, percent: total.value ? Math.round(count * 1000 / total.value) / 10 : 0 }
}))
const popularTags = computed(() => {
  const counts = new Map<string, number>()
  for (const item of items.value) {
    for (const tag of item.tags) counts.set(tag, (counts.get(tag) || 0) + 1)
  }
  return [...counts].sort((a,b) => b[1] - a[1]).slice(0,4).map(([name]) => name)
})
function matches(item: Review, filter: Filter) {
  switch (filter) {
    case 'all':
    case 'latest': return true
    case 'photos': return item.images.length > 0
    case 'good': return item.score >= 4
    case 'fair': return item.score === 3
    case 'poor': return item.score <= 2
    default: return item.service[filter] >= 4
  }
}
const filters = computed<{ key: Filter; label: string }[]>(() => {
  const options: { key: Filter; title: string }[] = [
    { key: 'all', title: '全部' }, { key: 'photos', title: '有图' }, { key: 'latest', title: '最新' },
    ...(kind.value === 'product'
      ? [{ key: 'good' as const, title: '好评' }, { key: 'fair' as const, title: '中评' }, { key: 'poor' as const, title: '差评' }]
      : serviceFields.map(field => ({ key: field.key, title: field.filter }))),
  ]
  return options.map(({key,title}) => ({ key, label: key === 'latest' ? title : title + ' (' + items.value.filter(item => matches(item,key)).length + ')' }))
})
const matched = computed(() => {
  const rows = items.value.filter(item => matches(item, active.value))
  if (active.value === 'latest') rows.sort((a,b) => Date.parse(b.createdAt) - Date.parse(a.createdAt))
  return rows
})
const visibleReviews = computed(() => matched.value.slice(0, limit.value))

async function load() {
  loading.value = true
  error.value = ''
  try {
    if (!id.value) throw new Error('请选择需要查看的商品或店铺')
    if (kind.value === 'product') {
      product.value = await fetchProduct(id.value).catch(reason => {
        if (!explicitDemo.value || !showsExamples.value) throw reason
        return undefined
      })
      if (explicitDemo.value && showsExamples.value) {
        const { name, price, image } = reviewSampleTarget
        subject.value = { name, price, image }
      } else if (product.value) {
        subject.value = { name: product.value.name, price: product.value.price, image: storefrontPhotos(product.value)[0] }
      }
    } else if (explicitDemo.value && showsExamples.value) {
      subject.value = reviewSampleStore
    } else {
      const store = await fetchStore(id.value)
      subject.value = { name: store.name, image: store.logo_url || storefrontCover(store), description: store.description || '自戎贡耕农场店铺' }
    }
    local.value = showsExamples.value ? readReviews(DEMO_REVIEW_OWNER) : await fetchPublicReviews(kind.value,id.value)
  } catch (reason) {
    subject.value = undefined
    error.value = reason instanceof Error ? reason.message : '加载失败，请重试'
  } finally {
    loading.value = false
  }
}

function setFilter(filter: Filter) { active.value = filter; limit.value = 12 }
function preview(urls: string[], current: string) { uni.previewImage({ urls, current }) }
function toggleHelpful(id: string) {
  helpful.value = helpful.value.includes(id) ? helpful.value.filter(item => item !== id) : [...helpful.value, id]
}
function openSubject() {
  const path = kind.value === 'store' ? 'store/detail' : 'product/detail'
  if (getCurrentPages().slice(-2, -1)[0]?.route === 'pages/' + path) uni.navigateBack()
  else uni.navigateTo({ url: '/pages/' + path + '?id=' + encodeURIComponent(id.value) })
}
function openStore() {
  const storeId = product.value?.store_id || (showsExamples.value ? DEMO_REVIEW_STORE : '')
  if (storeId) uni.navigateTo({ url: '/pages/store/detail?id=' + encodeURIComponent(storeId) })
}
async function add() {
  try {
    const current = await fetchProduct(id.value)
    product.value = current
    const specChoice = resolveQuickAddSpec(current)
    if (specChoice.needsPicker) {
      uni.showToast({ title: '该商品有多种规格，请先选择规格', icon: 'none' })
      openSubject()
      return
    }
    if (!await addToCart(current, 1, specChoice.specId)) throw new Error('商品暂无库存')
    uni.showToast({ title: '已加入菜篮子', icon: 'success' })
  } catch (reason) {
    uni.showToast({ title: reason instanceof Error ? reason.message : '加入菜篮子失败', icon: 'none' })
  }
}
function buy() {
  const current = product.value
  if (!current?.stock_quantity) return
  const specChoice = resolveQuickAddSpec(current)
  if (specChoice.needsPicker) {
    uni.showToast({ title: '该商品有多种规格，请先选择规格', icon: 'none' })
    openSubject()
    return
  }
  uni.navigateTo({ url: checkoutUrl({ mode:'direct', productId:id.value, specId: specChoice.specId, quantity:1 }) })
}

onLoad(options => {
  kind.value = options?.kind === 'store' ? 'store' : 'product'
  id.value = String(options?.id || '')
  explicitDemo.value = reviewPreview && options?.demo === '1'
})
onShow(() => { void load() })
</script>

<style scoped src="./review.css"></style>
<style scoped>
.summary-meta { display:block; margin-top:5px; }
.store-head { display:flex; align-items:center; gap:9px; }
.store-photo { display:block; width:clamp(50px,15vw,85px); height:clamp(50px,15vw,85px); flex:none; border-radius:50%; overflow:hidden; background:#e7f3e3; }
.store-head-copy { flex:1; min-width:0; }
.store-head-copy text { display:block; }
.store-name { margin-bottom:5px; font-size:clamp(16px,4.6vw,22px); line-height:1.22; font-weight:840; overflow-wrap:anywhere; }
.store-head-copy .review-muted { display:-webkit-box; overflow:hidden; -webkit-line-clamp:2; -webkit-box-orient:vertical; }
.stats { display:grid; grid-template-columns:minmax(82px,29%) minmax(0,1fr); align-items:center; gap:8px; }
.store-stats { margin-top:10px; padding-top:10px; border-top:1px solid #edf1ec; }
.overall { display:flex; flex-direction:column; align-items:center; gap:2px; min-width:0; border-right:1px solid #edf1ec; --review-star-size:clamp(12px,3.5vw,18px); --review-star-gap:1px; }
.overall-title { font-size:clamp(12px,3.4vw,15px); line-height:1.25; font-weight:780; }
.average { font-size:clamp(27px,7.5vw,39px); font-weight:870; line-height:1.18; }
.store-average { color:#d3222b; }
.breakdown { display:grid; gap:4px; min-width:0; padding-right:2px; }
.distribution-row { display:grid; grid-template-columns:max-content 35px minmax(10px,1fr) 23px; align-items:center; gap:4px; color:#46554b; font-size:clamp(10px,2.8vw,12px); line-height:1.15; }
.rate, .quantity { text-align:right; font-variant-numeric:tabular-nums; }
.track { height:6px; overflow:hidden; border-radius:9px; background:#e0efdd; }
.fill { height:100%; border-radius:9px; background:linear-gradient(90deg,#329623,#267b1e); }
.aspect-row { display:flex; justify-content:flex-start; align-items:center; flex-wrap:wrap; gap:3px 4px; font-size:clamp(11px,3vw,14px); white-space:nowrap; --review-star-size:clamp(11px,3.4vw,17px); --review-star-gap:0px; }
.aspect-row .review-pill { padding-inline:5px; margin-left:auto; }
.tag-row { display:flex; flex-wrap:wrap; align-items:center; gap:4px; }
.popular-tags { margin-top:9px; }
.review-filters { width:100%; white-space:nowrap; }
.filter-row { display:inline-flex; align-items:center; gap:6px; padding:0 0 3px; }
.filter-pill { flex:none; min-height:34px; margin:0; padding:2px 10px; border:0; border-radius:19px; background:#eaf2e8; color:#355440; font-size:clamp(11px,3vw,14px); font-weight:730; line-height:1.3; white-space:nowrap; }
.filter-pill.active { color:#fff; background:#23751c; }
.comment-top { display:flex; gap:7px; align-items:flex-start; }
.author-avatar { display:block; flex:none; width:clamp(32px,9.3vw,46px); aspect-ratio:1; height:auto; border-radius:50%; }
.avatar-placeholder { display:grid; place-items:center; background:#e8f3e6; }
.author-info { flex:1; min-width:0; }
.author-title { display:flex; flex-wrap:wrap; align-items:center; gap:3px 6px; font-size:14px; line-height:1.25; font-weight:810; }
.author-title .review-stars { margin-left:auto; --review-star-size:clamp(14px,4vw,18px); }
.local-label { padding:2px 4px; color:#375542; background:#edf5e8; border-radius:7px; font-size:10px; }
.comment-body { display:grid; gap:7px; margin:4px 0 0 clamp(15px,6vw,33px); }
.review-copy { color:#26312a; font-size:clamp(13px,3.55vw,15px); line-height:1.52; white-space:pre-wrap; overflow-wrap:anywhere; }
.review-photos { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:5px; }
.review-photos image { display:block; width:100%; height:auto; aspect-ratio:1.35; background:#e8f1e6; border-radius:8px; }
.merchant-reply { display:block; padding:7px 8px; border-radius:8px; background:#edf5ea; color:#495c50; font-size:12px; line-height:1.5; }
.reply-label { margin-right:5px; color:#246a29; font-weight:780; }
.helpful { justify-self:end; min-height:31px; margin:0; padding:0 3px; color:#59685e; background:transparent; font-size:12px; line-height:1.2; }
.helpful.voted { color:#246a29; font-weight:800; }
.dock-icon { display:flex; flex:none; flex-direction:column; align-items:center; justify-content:center; gap:1px; width:clamp(28px,9vw,46px); min-height:42px; margin:0; padding:0; background:transparent; color:#34493a; font-size:10px; line-height:1.2; }
.more-reviews { align-self:center; }
.empty-hint { display:block; margin-top:5px; }
</style>
