<template>
  <view class="review-page result-page ui-page">
    <AccountPageHeader title="评价提交成功" banner :preview="sample" />
    <view v-if="review" class="result-body review-body">
      <view class="result-hero">
        <view class="success-art" aria-hidden="true">
          <view class="success-land" />
          <MarketIcon class="success-leaf left" name="greens" :size="68" light-green />
          <MarketIcon class="success-leaf right" name="greens" :size="50" light-green />
          <view class="success-ring"><view class="success-mark"><text>✓</text></view></view>
          <text class="success-spark">✦</text>
        </view>
        <text class="result-title">评价提交成功</text>
        <text class="result-description">{{ sample ? '已保存演示评价，可继续查看评价页' : review.status === 'pending' ? '评价已收到，审核通过后将公开展示' : review.status === 'hidden' ? '评价当前未公开' : '感谢您的反馈，评价已发布' }}</text>
      </view>

      <view class="review-panel">
        <ReviewProductSummary :name="review.target.name" :image="review.target.image" @open="openProduct">
          <view class="saved-rating"><ReviewStars :value="review.score" /><text class="review-pill">{{ ratingLabel(review.score) }}</text></view>
        </ReviewProductSummary>
        <view v-if="review.images.length" class="saved-photos">
          <text class="saved-heading">已添加的评价图片（{{ review.images.length }}）</text>
          <view class="saved-grid">
            <image v-for="(path, index) in review.images" :key="index" :src="path" mode="aspectFill"
              :aria-label="'评价图片 ' + (index + 1)" @tap="viewPhoto(path)" />
          </view>
        </view>
      </view>

      <view class="result-note"><MarketIcon name="settings-info" :size="34" /><text>{{ sample ? '可在商品评价与店铺评价中查看本次演示记录' : review.status === 'hidden' ? review.moderation_note || '可在订单详情查看本次评价记录' : '可在订单详情查看本次评价和审核进度' }}</text></view>
      <view class="result-actions">
        <button class="review-outline" @tap="openReviews">查看评价</button>
        <button class="review-outline" @tap="continueShopping">{{ more ? '评价下一件' : '继续逛逛' }}</button>
        <button class="review-primary" @tap="goHome">返回首页</button>
      </view>
    </view>
    <view v-else class="review-body">
      <view class="review-panel review-empty"><text>{{ loading ? '正在读取评价…' : '暂时找不到这条评价' }}</text>
        <button v-if="!loading" class="review-secondary" @tap="goHome">返回首页</button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import MarketIcon from '@/components/MarketIcon.vue'
import ReviewProductSummary from '@/components/ReviewProductSummary.vue'
import ReviewStars from '@/components/ReviewStars.vue'
import { token } from '@/services/consumer'
import { DEMO_REVIEW_OWNER, downloadReviewPhoto, fetchAccountReview, ratingLabel, readReviews, reviewFeedUrl, reviewFormUrl, reviewPreview, type Review } from '@/services/reviews'

const sample = ref(false)
const more = ref(false)
const loading = ref(true)
const review = ref<Review>()

function goHome() { uni.reLaunch({ url: '/pages/index/index' }) }
function openProduct() {
  if (review.value) uni.navigateTo({ url: '/pages/product/detail?id=' + encodeURIComponent(review.value.target.productId) })
}
function openReviews() {
  if (review.value) uni.navigateTo({ url: reviewFeedUrl('product', review.value.target.productId, sample.value) })
}
function continueShopping() {
  if (more.value && review.value) {
    const { orderId, storeOrderId } = review.value.target
    return uni.redirectTo({ url: reviewFormUrl(orderId, storeOrderId, sample.value) })
  }
  uni.reLaunch({ url: '/pages/category/index' })
}

async function load(id: string) {
  try {
    const account = token()
    if (sample.value) { review.value = readReviews(DEMO_REVIEW_OWNER).find(row => row.target.id === id); return }
    if (!account || !id) return
    const saved = await fetchAccountReview(id)
    if (account !== token()) return
    const photos = await Promise.allSettled(saved.images.map(downloadReviewPhoto))
    if (account === token()) review.value = { ...saved, images:photos.flatMap(photo => photo.status === 'fulfilled' ? [photo.value] : []) }
  } catch {
    review.value = undefined
  } finally {
    loading.value = false
  }
}
function viewPhoto(path: string) {
  if (review.value) uni.previewImage({ current:path, urls:review.value.images })
}
onLoad(options => {
  sample.value = reviewPreview && options?.demo === '1'
  more.value = options?.more === '1'
  void load(String(options?.id || ''))
})
</script>

<style scoped src="./review.css"></style>
<style scoped>
.result-page { background:linear-gradient(#e6f3e6 115px,#f6f8f6 360px); }
.result-body { padding-bottom:calc(var(--ui-section-gap) + var(--ui-safe-bottom)); }
.result-hero { display:grid; justify-items:center; padding:clamp(11px,5vw,27px) 0 12px; text-align:center; }
.success-art { position:relative; display:grid; place-items:center; width:100%; max-width:295px; height:clamp(112px,34vw,162px); }
.success-ring { position:relative; display:grid; place-items:center; width:106px; height:106px; border-radius:50%; background:#e3f3dc; }
.success-mark { display:grid; place-items:center; width:79px; height:79px; border-radius:50%; background:linear-gradient(150deg,#7ed63d,#247d0f); color:#fff; font-size:51px; line-height:1; font-weight:850; box-shadow:0 7px 16px #5ba9482a; }
.success-land { position:absolute; right:10%; bottom:0; left:10%; height:40px; border-radius:100% 100% 0 0; background:radial-gradient(ellipse at 50% 20%,#b4e495,#e6f4df 62%,#f5f8f5 75%); }
.success-leaf { position:absolute; bottom:6px; opacity:.95; }
.success-leaf.left { left:16%; transform:rotate(-18deg); }
.success-leaf.right { right:17%; transform:rotate(18deg); }
.success-spark { position:absolute; top:8%; right:26%; color:#349121; font-size:26px; }
.result-title { margin-top:6px; color:#141d17; font-size:clamp(24px,7.1vw,38px); font-weight:860; line-height:1.23; }
.result-description { margin-top:7px; color:#56675d; font-size:clamp(13px,3.8vw,16px); }
.saved-rating { display:flex; align-items:center; flex-wrap:wrap; gap:4px 7px; margin-top:7px; --review-star-size:clamp(17px,5.3vw,25px); }
.saved-photos { margin-top:10px; padding-top:9px; border-top:1px solid #eaf0e7; }
.saved-heading { display:block; margin-bottom:8px; font-size:15px; font-weight:810; }
.saved-grid { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:7px; }
.saved-grid image { display:block; width:100%; height:auto; aspect-ratio:1; border-radius:8px; background:#e7f0e4; }
.result-note { display:flex; align-items:center; gap:8px; min-height:49px; padding:7px 12px; border-radius:13px; background:#eaf6e6; color:#31513a; font-size:13px; font-weight:700; }
.result-actions { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:9px; padding-top:6px; }
.result-actions .review-primary { grid-column:1/-1; }
</style>
