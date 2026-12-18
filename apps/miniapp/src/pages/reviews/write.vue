<template>
  <view class="review-page write-page ui-page ui-dock-page">
    <AccountPageHeader title="发表评价" banner :preview="sample" />
    <view class="review-body">
      <view v-if="loading || error || !target" class="review-panel review-empty" role="status">
        <text>{{ loading ? '正在读取订单…' : error || '没有可评价的商品' }}</text>
        <button v-if="!loading && error && orderId" class="review-secondary" @tap="load">重新加载</button>
      </view>

      <template v-if="target">
        <view v-if="targets.length > 1" class="review-panel item-options">
          <text class="review-muted">选择本次评价的商品</text>
          <scroll-view class="item-scroll" scroll-x>
            <view class="item-list">
              <button v-for="item in targets" :key="item.id" class="review-pill item-chip" :class="{ selected: target.id === item.id }"
                :disabled="item.id !== target.id && hasDraft" @tap="select(item.id)">{{ item.name }}</button>
            </view>
          </scroll-view>
        </view>
        <view class="review-panel">
          <ReviewProductSummary :name="target.name" :price="target.price" :image="target.image" @open="openProduct">
            <view class="order-line"><text class="review-muted">订单编号 {{ target.orderNumber || target.orderId }}</text>
              <button class="copy-order" aria-label="复制订单编号" @tap.stop="copyOrder">▣</button>
            </view>
            <view class="order-dates review-muted">
              <text>下单 {{ reviewTime(target.orderedAt) }}</text><text v-if="target.completedAt">完成 {{ reviewTime(target.completedAt) }}</text>
            </view>
          </ReviewProductSummary>
        </view>

        <view class="review-panel">
          <view class="review-heading"><text>商品评价 <text class="required">*</text></text><text class="review-muted">请选择商品的整体评分</text></view>
          <view class="score-row">
            <ReviewStars v-model:value="score" label="商品评价" interactive :disabled="submitting" />
            <text class="review-pill">{{ ratingLabel(score) }}</text>
          </view>
          <view class="comment-box">
            <textarea v-model="comment" :maxlength="MAX_REVIEW_LENGTH" :disabled="submitting" aria-label="评价内容"
              placeholder="分享一下您的购买体验吧～&#10;例如商品的口感、品质、新鲜度、包装和配送体验。" />
            <text class="comment-count review-muted">{{ comment.length }}/{{ MAX_REVIEW_LENGTH }}</text>
          </view>

          <view class="review-heading form-heading"><text>评价图片（{{ photos.length }}/{{ MAX_REVIEW_IMAGES }}）</text><text class="review-muted">最多添加 4 张</text></view>
          <view class="photo-grid">
            <view v-for="(path, index) in photos" :key="index" class="photo-tile">
              <image :src="path" mode="aspectFill" :aria-label="'评价图片 ' + (index + 1)" @tap="previewPhoto(index)" />
              <button class="remove-photo" :aria-label="'移除评价图片 ' + (index + 1)" :disabled="submitting" @tap="removePhoto(index)">×</button>
            </view>
            <button v-if="photos.length < MAX_REVIEW_IMAGES" class="add-photo" :disabled="submitting" @tap="choosePhotos">
              <text class="photo-plus">+</text><text>添加图片</text>
            </button>
          </view>

          <view class="review-heading form-heading"><text>商品亮点 <text class="optional">（可多选）</text></text><text class="review-muted">选择印象最深的特点</text></view>
          <view class="review-tags">
            <button v-for="tag in reviewTags" :key="tag" class="review-pill tag" :class="{ selected: tags.includes(tag) }"
              :aria-pressed="tags.includes(tag)" :disabled="submitting" @tap="toggleTag(tag)">{{ tags.includes(tag) ? '✓ ' : '' }}{{ tag }}</button>
          </view>
          <view class="anonymous-row">
            <view><text class="anonymous-title">匿名评价</text><text class="review-muted">开启后，昵称将显示为「匿名用户」。</text></view>
            <switch :checked="anonymous" :disabled="submitting" color="#248323" aria-label="匿名评价" @change="changeAnonymous" />
          </view>
        </view>

        <view class="review-panel">
          <view class="review-heading"><text>店铺服务评价</text><text class="review-muted">为每项服务选择评分</text></view>
          <view v-for="field in serviceFields" :key="field.key" class="service-row">
            <view class="service-label"><MarketIcon :name="field.icon" :size="26" /><text>{{ field.title }} <text class="required">*</text></text></view>
            <ReviewStars v-model:value="service[field.key]" :label="field.title" interactive :disabled="submitting" />
            <text class="review-pill service-score">{{ service[field.key] ? service[field.key] + '星' : '待评分' }}</text>
          </view>
        </view>
        <text class="review-muted storage-note">{{ sample ? '演示评价仅保存在当前设备。' : '评价提交后将进行审核。' }}</text>
        <text v-if="notice" class="submit-error" role="alert">{{ notice }}</text>
      </template>
    </view>

    <view v-if="target" class="review-footer ui-fixed">
      <button class="review-primary" :disabled="submitting" @tap="submit">{{ submitting ? '正在保存…' : '提交评价' }}</button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import MarketIcon from '@/components/MarketIcon.vue'
import ReviewProductSummary from '@/components/ReviewProductSummary.vue'
import ReviewStars from '@/components/ReviewStars.vue'
import { fetchProduct } from '@/services/api'
import { fetchMe, fetchOrder, newRequestId, token } from '@/services/consumer'
import { reviewSampleImages, reviewSampleTarget } from '@/services/review-examples'
import { DEMO_REVIEW_OWNER, MAX_REVIEW_IMAGES, MAX_REVIEW_LENGTH, ratingLabel, readReviews, reviewableItems, reviewPreview, reviewTags, reviewTime, saveAccountReview, saveReview, serviceFields, uploadReviewPhoto, type ReviewTarget, type ServiceRatings } from '@/services/reviews'
import { storefrontPhotos } from '@/services/storefront-media'

declare const wx: { env: { USER_DATA_PATH: string } }

const orderId = ref('')
const storeOrderId = ref('')
const sample = ref(false)
const loading = ref(true)
const error = ref('')
const notice = ref('')
const owner = ref('')
const nickname = ref('')
const account = ref('')
const targets = ref<ReviewTarget[]>([])
const selectedId = ref('')
const target = computed(() => targets.value.find(item => item.id === selectedId.value))
const score = ref(0)
const service = ref<ServiceRatings>({ delivery: 0, service: 0, packing: 0 })
const comment = ref('')
const photos = ref<string[]>([])
const tags = ref<string[]>([])
const anonymous = ref(false)
const submitting = ref(false)
const hasDraft = computed(() => !!(score.value || comment.value || photos.value.length || tags.value.length || anonymous.value
  || serviceFields.some(field => service.value[field.key])))

function resultUrl(id: string, another: boolean) {
  return '/pages/reviews/result?id=' + encodeURIComponent(id)
    + (sample.value ? '&demo=1' : '') + (another ? '&more=1' : '')
}

function select(id: string) { if (!hasDraft.value) selectedId.value = id }

async function load() {
  loading.value = true
  error.value = ''
  targets.value = []
  try {
    if (sample.value) {
      if (orderId.value !== reviewSampleTarget.orderId || storeOrderId.value !== reviewSampleTarget.storeOrderId) throw new Error('演示订单不存在')
      owner.value = DEMO_REVIEW_OWNER
      nickname.value = '演示消费者'
      if (readReviews(owner.value).some(review => review.target.id === reviewSampleTarget.id)) {
        uni.redirectTo({ url: resultUrl(reviewSampleTarget.id, false) })
        return
      }
      targets.value = [reviewSampleTarget]
      selectedId.value = reviewSampleTarget.id
      score.value = 5
      service.value = { delivery: 5, service: 5, packing: 5 }
      photos.value = [...reviewSampleImages]
      tags.value = ['描述相符', '新鲜度高', '包装很好', '物流很快']
      anonymous.value = true
      return
    }
    if (!orderId.value || !storeOrderId.value) throw new Error('缺少订单信息，请从我的订单进入')
    const currentToken = token()
    if (!currentToken) throw new Error('请登录后从我的订单发表评价')
    const [order, profile] = await Promise.all([fetchOrder(orderId.value), fetchMe()])
    if (token() !== currentToken) throw new Error('登录状态已变更，请重新打开订单')
    const shop = order.stores.find(store => store.id === storeOrderId.value)
    if (!shop) throw new Error('未找到对应的店铺订单')
    owner.value = profile.id
    nickname.value = profile.nickname || '自戎贡耕用户'
    account.value = currentToken
    targets.value = reviewableItems(order, shop).filter(item => !item.review_submitted).map(item => ({
      id: item.id, orderId: order.id, storeOrderId: shop.id, storeId: shop.store_id, storeName: shop.store_name,
      productId: item.product_id, name: item.name, unit: item.unit, price: item.unit_price,
      orderedAt: order.created_at, completedAt: shop.completed_at,
    }))
    selectedId.value = targets.value[0]?.id || ''
    if (!targets.value.length) {
      const existing = shop.items.find(item => item.review_submitted)
      if (existing) uni.redirectTo({ url: resultUrl(existing.id, false) })
    }
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '读取订单失败，请重试'
  } finally {
    loading.value = false
  }
}

watch(() => target.value?.id, async id => {
  const item = target.value
  if (!id || !item || item.image) return
  try {
    const product = await fetchProduct(item.productId)
    targets.value = targets.value.map(row => row.id === id ? { ...row, image: storefrontPhotos(product)[0] } : row)
  } catch {
    // The order snapshot can still be reviewed even when the catalog item is offline.
  }
})

function openProduct() {
  if (target.value) uni.navigateTo({ url: '/pages/product/detail?id=' + encodeURIComponent(target.value.productId) })
}
function copyOrder() {
  if (target.value) uni.setClipboardData({ data: target.value.orderNumber || target.value.orderId })
}
function toggleTag(tag: string) {
  tags.value = tags.value.includes(tag) ? tags.value.filter(item => item !== tag) : [...tags.value, tag]
}
function changeAnonymous(event: Event) { anonymous.value = (event as CustomEvent<{ value: boolean }>).detail.value }
function removePhoto(index: number) { photos.value = photos.value.filter((_path, i) => i !== index) }
function previewPhoto(index: number) { uni.previewImage({ urls: photos.value, current: photos.value[index] }) }
function choosePhotos() {
  uni.chooseImage({
    count: MAX_REVIEW_IMAGES - photos.value.length, sizeType: ['compressed'], sourceType: ['album', 'camera'],
    success(result) {
      const paths = Array.isArray(result.tempFilePaths) ? result.tempFilePaths : [result.tempFilePaths]
      photos.value = [...new Set([...photos.value, ...paths.filter(Boolean)])].slice(0, MAX_REVIEW_IMAGES)
    },
    fail(reason) {
      if (!/cancel/i.test(reason.errMsg || '')) uni.showToast({ title: '无法添加图片，请重试', icon: 'none' })
    },
  })
}

function copyPhoto(path: string) {
  // #ifdef MP-WEIXIN
  const suffix = path.match(/\.(png|jpe?g|webp|gif|heic)$/i)?.[0] || '.jpg'
  const destPath = wx.env.USER_DATA_PATH + '/review-' + newRequestId() + suffix
  return new Promise<string>((resolve, reject) => uni.getFileSystemManager().copyFile({
    srcPath: path, destPath, success: () => resolve(destPath),
    fail: () => reject(new Error('图片保存失败，请减少图片数量后重试')),
  }))
  // #endif
  // #ifndef MP-WEIXIN
  return Promise.reject(new Error('请使用微信小程序保存评价图片'))
  // #endif
}

async function submit() {
  const item = target.value
  if (!item || submitting.value) return
  notice.value = ''
  if (!score.value || serviceFields.some(field => !service.value[field.key])) {
    notice.value = '请选择商品评分和全部店铺服务评分'
    uni.showToast({ title: notice.value, icon: 'none' })
    return
  }
  const savedFiles: string[] = []
  submitting.value = true
  try {
    if (!sample.value && token() !== account.value) throw new Error('登录状态已变更，请重新打开订单')
    const content = { score:score.value, service:{ ...service.value }, comment:comment.value.trim(), tags:[...tags.value], anonymous:anonymous.value }
    if (!sample.value) {
      const slots = []
      for (const [slot, path] of photos.value.entries()) {
        if (token() !== account.value) throw new Error('登录状态已变更，请重新打开订单')
        await uploadReviewPhoto(item.id, slot, path)
        slots.push(slot)
      }
      if (token() !== account.value) throw new Error('登录状态已变更，请重新打开订单')
      await saveAccountReview(item.id, content, slots)
    } else {
    const images: string[] = []
    for (const path of photos.value) {
      if (path.startsWith('/static/')) {
        images.push(path)
        continue
      }
      const saved = await copyPhoto(path)
      images.push(saved)
      savedFiles.push(saved)
    }
    saveReview(owner.value, {
      target: item, ...content, images, author: anonymous.value ? '匿名用户' : nickname.value,
      createdAt: new Date().toISOString(), sample: sample.value,
    })
    }
  } catch (reason) {
    // #ifdef MP-WEIXIN
    savedFiles.forEach(filePath => uni.getFileSystemManager().unlink({ filePath }))
    // #endif
    notice.value = reason instanceof Error ? reason.message : '评价保存失败，请重试'
    uni.showToast({ title: notice.value, icon: 'none' })
    submitting.value = false
    return
  }
  const url = resultUrl(item.id, targets.value.length > 1)
  uni.redirectTo({ url, fail: () => uni.navigateTo({ url, fail: () => {
    notice.value = '评价已保存，可返回订单查看'
    submitting.value = false
  } }) })
}

onLoad(options => {
  orderId.value = String(options?.order || '')
  storeOrderId.value = String(options?.shop || '')
  sample.value = reviewPreview && options?.demo === '1'
  void load()
})
</script>

<style scoped src="./review.css"></style>
<style scoped>
.order-line,.order-dates { display:flex; align-items:center; flex-wrap:wrap; gap:0 6px; margin-top:4px; overflow-wrap:anywhere; }
.copy-order { min-width:25px; min-height:23px; margin:0; padding:0; background:transparent; color:#476653; font-size:15px; line-height:1; }
.item-list { display:inline-flex; gap:6px; padding-top:5px; white-space:nowrap; }
.item-chip { margin:0; border:1px solid #d9e6d3; }
.item-chip.selected { border-color:#67a463; }
.required { color:#d1322e !important; font-size:14px !important; }
.optional { font-size:13px !important; }
.score-row { display:flex; align-items:center; flex-wrap:wrap; gap:4px 9px; --review-star-size:clamp(23px,6.7vw,34px); --review-star-target:clamp(27px,8.7vw,49px); }
.comment-box { position:relative; margin-top:6px; padding:9px 10px 24px; border:1px solid #e6ebe5; border-radius:10px; background:#f5f7f5; }
.comment-box textarea { width:100%; height:76px; color:#233629; font-size:14px; line-height:1.5; }
.comment-count { position:absolute; right:9px; bottom:5px; }
.form-heading { margin-top:13px; margin-bottom:8px; }
.photo-grid { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:7px; }
.photo-tile,.add-photo { position:relative; width:100%; aspect-ratio:1; min-height:0; border-radius:9px; overflow:hidden; }
.photo-tile { background:#eaf3e7; }
.photo-tile image { width:100%; height:100%; display:block; }
.remove-photo { position:absolute; top:2px; right:2px; display:grid; place-items:center; width:23px; height:23px; margin:0; padding:0; border:0; border-radius:50%; background:#4a524ddd; color:#fff; font-size:18px; line-height:1; }
.add-photo { display:flex; flex-direction:column; align-items:center; justify-content:center; margin:0; padding:0; border:1px dashed #b7c4b8; background:#f8faf7; color:#5b6a60; font-size:11px; line-height:1.25; }
.photo-plus { font-size:27px; }
.review-tags { display:flex; flex-wrap:wrap; gap:5px; }
.review-tags .tag { min-height:33px; margin:0; padding:4px 8px; border:1px solid transparent; background:#f0f2f0; color:#46564d; }
.review-tags .tag.selected { border-color:#cde7c7; background:#e9f6e4; color:#236d23; }
.anonymous-row { display:flex; align-items:center; justify-content:space-between; gap:7px; margin-top:10px; padding-top:7px; border-top:1px solid #eef1ed; }
.anonymous-row text { display:block; }
.anonymous-title { font-size:15px; font-weight:820; }
.anonymous-row switch { flex:none; transform:scale(.83); transform-origin:right center; }
.service-row { display:flex; align-items:center; flex-wrap:wrap; gap:0 5px; min-height:44px; border-bottom:1px solid #eef1ed; --review-star-size:clamp(16px,5vw,23px); --review-star-target:clamp(23px,7.5vw,36px); --review-star-gap:1px; }
.service-row:last-child { border-bottom:0; }
.service-label { display:flex; align-items:center; gap:4px; min-width:0; margin-right:auto; font-size:clamp(12px,3.55vw,15px); font-weight:700; }
.service-score { flex:none; }
.submit-error { margin:0 3px 6px; color:#ab3024; font-size:13px; }
.storage-note { margin:0 2px 3px; }
</style>
