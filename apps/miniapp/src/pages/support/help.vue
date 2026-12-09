<template>
  <view class="support-page help-page">
    <view class="sup-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="sup-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="sup-nav-back" aria-label="返回" @tap="goBack">
          <view class="sup-back-chevron" aria-hidden="true" />
        </button>
        <text class="sup-nav-title" role="heading">帮助中心</text>
        <view class="sup-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="support-body">
      <!-- 友好问候语 -->
      <text class="help-greeting">您好，有什么可以帮助您？</text>

      <!-- 胶囊搜索栏 -->
      <view class="help-search">
        <image class="search-icon" src="/static/storefront/icons/search-magnifier-gray.svg" mode="aspectFit" aria-hidden="true" />
        <input
          v-model="draft"
          class="search-input"
          confirm-type="search"
          placeholder="搜索您遇到的问题，如“如何下单”"
          placeholder-style="color:#999999"
          aria-label="搜索帮助问题"
          @confirm="search"
        />
        <button v-if="draft" class="clear-search" aria-label="清除搜索" @tap="clearSearch">×</button>
        <button class="search-submit" @tap="search">搜索</button>
      </view>

      <!-- 卡片 1：帮助分类 4×2 宫格 -->
      <view class="support-card">
        <view class="support-heading">
          <text class="support-title">帮助分类</text>
          <button class="support-link" @tap="showAll">
            <text>全部问题</text>
            <text class="support-link-arrow" aria-hidden="true">›</text>
          </button>
        </view>
        <view class="help-categories">
          <button
            v-for="category in helpCategories"
            :key="category.id"
            class="category-entry"
            :class="{ selected: category.id === activeCategory, accented: isCategoryHighlighted(category.id) }"
            :aria-pressed="category.id === activeCategory"
            @tap="selectCategory(category.id)"
          >
            <view class="category-circle" :class="{ 'category-circle--blush': isCategoryHighlighted(category.id) }" aria-hidden="true">
              <image class="category-svg" :src="categoryIcon(category.id)" mode="aspectFit" />
            </view>
            <text class="category-title">{{ category.title }}</text>
          </button>
        </view>
      </view>

      <!-- 卡片 2：热门问题 / 分类问题 / 搜索结果 -->
      <view id="help-questions" class="support-card questions-card">
        <view class="support-heading">
          <view class="support-title">
            <image
              v-if="isDefault"
              class="support-title-icon"
              src="/static/storefront/icons/search-flame-red.svg"
              mode="aspectFit"
              aria-hidden="true"
            />
            <text>{{ listTitle }}</text>
          </view>
          <button v-if="isDefault" class="support-link" @tap="nextQuestions">
            <image class="refresh-svg" src="/static/storefront/icons/wallet-refresh-red.svg" mode="aspectFit" aria-hidden="true" />
            <text>换一批</text>
          </button>
          <text v-else-if="query" class="support-muted">{{ questions.length }} 个问题</text>
        </view>

        <view v-if="questions.length" class="question-list">
          <button
            v-for="article in questions"
            :key="article.id"
            class="question-row"
            :class="{ chosen: selectedId === article.id }"
            :aria-pressed="selectedId === article.id"
            @tap="openArticle(article.id)"
          >
            <view class="question-main">
              <text class="question-text">{{ article.title }}</text>
              <text v-if="article.hot && isDefault" class="hot-label">热</text>
            </view>
            <text class="question-arrow" aria-hidden="true">›</text>
          </button>
        </view>

        <view v-else class="help-empty">
          <text class="empty-title">没有找到相关问题</text>
          <text class="support-muted">可更换关键词，或联系在线客服。</text>
          <button class="support-link clear-link" @tap="clearSearch">清除搜索</button>
        </view>
      </view>

      <!-- 卡片 3：当前选中问题的分步解答 -->
      <view v-if="selectedArticle" id="help-answer" class="support-card answer-card">
        <view class="answer-heading">
          <view class="answer-dot" aria-hidden="true" />
          <text class="answer-title">{{ selectedArticle.title }}</text>
        </view>
        <text v-if="selectedArticle.summary" class="answer-summary">{{ selectedArticle.summary }}</text>
        <view class="answer-steps">
          <view v-for="(step, index) in selectedArticle.steps" :key="step" class="answer-step">
            <text class="step-number">{{ index + 1 }}</text>
            <text class="step-text">{{ step }}</text>
          </view>
        </view>
        <button v-if="selectedArticle.id === 'apply'" class="support-link answer-link" @tap="openOnboarding">
          <text>查看商家入驻指引</text>
          <text class="support-link-arrow" aria-hidden="true">›</text>
        </button>
      </view>

      <!-- 卡片 4：联系客服 -->
      <view class="support-card help-contact">
        <view class="contact-badge" aria-hidden="true">
          <image class="contact-headset-svg" src="/static/storefront/icons/as-headset-red.svg" mode="aspectFit" />
        </view>
        <view class="contact-copy">
          <text class="contact-title">联系客服</text>
          <text class="support-muted">人工在线为您解答问题</text>
        </view>
        <!-- #ifdef MP-WEIXIN -->
        <button class="support-primary contact-btn" open-type="contact" session-from="consumer-help">
          <image class="contact-chat-svg" src="/static/storefront/icons/help-chat-white.svg" mode="aspectFit" aria-hidden="true" />
          <text>在线咨询</text>
        </button>
        <!-- #endif -->
        <!-- #ifndef MP-WEIXIN -->
        <button class="support-primary contact-btn" @tap="contactInWechat">
          <image class="contact-chat-svg" src="/static/storefront/icons/help-chat-white.svg" mode="aspectFit" aria-hidden="true" />
          <text>在线咨询</text>
        </button>
        <!-- #endif -->
      </view>

      <!-- 卡片 5：意见反馈与工单进度 -->
      <view class="support-card feedback-card">
        <view class="support-heading">
          <text class="support-title">意见反馈与工单</text>
          <button class="support-link" @tap="toggleFeedbackPanel">
            <text>{{ feedbackOpen ? '收起' : feedbackItems.length ? `我的记录 (${feedbackItems.length})` : '我要反馈' }}</text>
            <text class="support-link-arrow" aria-hidden="true">›</text>
          </button>
        </view>
        <text class="support-muted">遇到订单、配送或使用问题可直接提交工单，平台回复后将同步站内信通知。</text>

        <view v-if="feedbackOpen" class="feedback-body">
          <view class="fb-cats">
            <button
              v-for="item in feedbackCategoryOptions"
              :key="item.id"
              class="fb-chip"
              :class="{ active: fbCategory === item.id }"
              @tap="fbCategory = item.id"
            >
              {{ item.label }}
            </button>
          </view>

          <textarea
            v-model="fbContent"
            class="fb-textarea"
            :maxlength="1000"
            placeholder="请描述您遇到的问题或优化建议（至少 5 个字）"
            placeholder-style="color:#999999"
          />
          <input
            v-model="fbContact"
            class="fb-input"
            :maxlength="64"
            placeholder="选填：联系方式（手机号或微信号，便于回访）"
            placeholder-style="color:#999999"
          />
          <text v-if="fbError" class="fb-error" role="alert">{{ fbError }}</text>
          <button class="support-primary fb-submit" :disabled="fbSubmitting" @tap="submitFeedback">
            {{ fbSubmitting ? '正在提交…' : signedIn ? '提交反馈' : '登录后提交反馈' }}
          </button>

          <view v-if="signedIn" class="fb-history">
            <view class="fb-history-head">
              <text class="fb-history-title">我的反馈记录</text>
              <text v-if="fbLoading" class="support-muted">加载中…</text>
            </view>
            <view v-if="!fbLoading && !feedbackItems.length" class="support-muted fb-empty">暂无历史反馈记录</view>
            <view v-for="ticket in feedbackItems" :key="ticket.id" class="fb-ticket">
              <view class="fb-ticket-top">
                <text class="fb-ticket-cat">{{ categoryLabel(ticket.category) }}</text>
                <text class="fb-ticket-status" :class="'fb-status--' + ticket.status">
                  {{ feedbackStatusLabels[ticket.status] || ticket.status }}
                </text>
              </view>
              <text class="fb-ticket-content">{{ ticket.content }}</text>
              <text class="fb-ticket-time">{{ formatBeijingTime(ticket.created_at) }}</text>
              <view v-if="ticket.platform_reply" class="fb-reply-box">
                <text class="fb-reply-label">平台回复</text>
                <text class="fb-reply-text">{{ ticket.platform_reply }}</text>
              </view>
            </view>
          </view>
        </view>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { isLoggedIn, token } from '@/services/consumer'
import {
  feedbackCategoryOptions,
  feedbackStatusLabels,
  fetchConsumerFeedback,
  formatBeijingTime,
  submitConsumerFeedback,
  type ConsumerFeedbackItem,
  type FeedbackCategory,
} from '@/services/consumer-security'
import { helpArticles, helpCategories, type HelpCategory } from '@/services/support-content'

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

const categoryIconMap: Record<HelpCategory, { idle: string; active: string }> = {
  shopping: {
    idle: '/static/storefront/icons/help-cart-dark.svg',
    active: '/static/storefront/icons/help-cart-red.svg',
  },
  delivery: {
    idle: '/static/storefront/icons/help-truck-dark.svg',
    active: '/static/storefront/icons/help-truck-red.svg',
  },
  refund: {
    idle: '/static/storefront/icons/help-refund-dark.svg',
    active: '/static/storefront/icons/as-refund-red.svg',
  },
  merchant: {
    idle: '/static/storefront/icons/follow-store-gray.svg',
    active: '/static/storefront/icons/follow-store-red.svg',
  },
  account: {
    idle: '/static/storefront/icons/sec-shield-dark.svg',
    active: '/static/storefront/icons/help-shield-red.svg',
  },
  payment: {
    idle: '/static/storefront/icons/inv-receipt-dark.svg',
    active: '/static/storefront/icons/inv-receipt-red.svg',
  },
  offers: {
    idle: '/static/storefront/icons/coupon-ticket-gray.svg',
    active: '/static/storefront/icons/coupon-ticket-red.svg',
  },
  other: {
    idle: '/static/storefront/icons/help-more-dark.svg',
    active: '/static/storefront/icons/help-more-red.svg',
  },
}

const batchSize = 5
const draft = ref('')
const query = ref('')
const activeCategory = ref<HelpCategory | ''>('')
const showAllQuestions = ref(false)
const batch = ref(0)
const selectedId = ref('buy')

const isDefault = computed(() => !query.value && !activeCategory.value && !showAllQuestions.value)
const listTitle = computed(() =>
  query.value
    ? '搜索结果'
    : helpCategories.find(item => item.id === activeCategory.value)?.title || (showAllQuestions.value ? '全部问题' : '热门问题'),
)

const questions = computed(() => {
  if (query.value) {
    return helpArticles.filter(article => {
      const category = helpCategories.find(item => item.id === article.category)
      const content = [article.title, category?.title, article.summary, ...article.steps].join(' ').toLowerCase()
      return query.value.split(/\s+/).every(word => content.includes(word))
    })
  }
  if (activeCategory.value) return helpArticles.filter(article => article.category === activeCategory.value)
  if (showAllQuestions.value) return helpArticles
  return helpArticles.slice(batch.value * batchSize, (batch.value + 1) * batchSize)
})

const selectedArticle = computed(() => questions.value.find(article => article.id === selectedId.value))

function isCategoryHighlighted(id: HelpCategory) {
  if (activeCategory.value) return activeCategory.value === id
  return id === 'refund'
}

function categoryIcon(id: HelpCategory) {
  const icons = categoryIconMap[id]
  return isCategoryHighlighted(id) ? icons.active : icons.idle
}

function selectFirst() {
  selectedId.value = questions.value[0]?.id || ''
}

async function scrollTo(selector: string) {
  await nextTick()
  uni.pageScrollTo({ selector, offsetTop: -100, duration: 220 })
}

function search() {
  query.value = draft.value.trim().toLowerCase()
  activeCategory.value = ''
  showAllQuestions.value = false
  batch.value = 0
  selectFirst()
  if (query.value) void scrollTo('#help-questions')
}

function clearSearch() {
  draft.value = ''
  search()
}

function selectCategory(id: HelpCategory) {
  draft.value = ''
  query.value = ''
  activeCategory.value = activeCategory.value === id ? '' : id
  showAllQuestions.value = false
  selectFirst()
}

function showAll() {
  draft.value = ''
  query.value = ''
  activeCategory.value = ''
  showAllQuestions.value = true
  selectFirst()
}

function nextQuestions() {
  batch.value = (batch.value + 1) % Math.ceil(helpArticles.length / batchSize)
  selectFirst()
}

function openArticle(id: string) {
  selectedId.value = id
  void scrollTo('#help-answer')
}

function openOnboarding() {
  if (getCurrentPages().slice(-2, -1)[0]?.route === 'pages/support/onboarding') uni.navigateBack()
  else uni.navigateTo({ url: '/pages/support/onboarding' })
}

function contactInWechat() {
  feedbackOpen.value = true
  uni.showToast({ title: '可在下方提交意见反馈，或前往微信小程序联系客服', icon: 'none' })
}

const signedIn = ref(false)
const feedbackOpen = ref(false)
const fbCategory = ref<FeedbackCategory>('order')
const fbContent = ref('')
const fbContact = ref('')
const fbError = ref('')
const fbSubmitting = ref(false)
const fbLoading = ref(false)
const feedbackItems = ref<ConsumerFeedbackItem[]>([])

function categoryLabel(id: FeedbackCategory) {
  return feedbackCategoryOptions.find(item => item.id === id)?.label || id
}

async function loadFeedback() {
  const access = token()
  signedIn.value = !!access
  if (!access) {
    feedbackItems.value = []
    return
  }
  fbLoading.value = true
  try {
    const res = await fetchConsumerFeedback(20, 0)
    if (token() === access) feedbackItems.value = res.items
  } catch {
    signedIn.value = isLoggedIn()
  } finally {
    fbLoading.value = false
  }
}

function toggleFeedbackPanel() {
  feedbackOpen.value = !feedbackOpen.value
  if (feedbackOpen.value && signedIn.value && !feedbackItems.value.length) {
    void loadFeedback()
  }
}

async function submitFeedback() {
  if (!signedIn.value) {
    uni.navigateTo({ url: '/pages/auth/login' })
    return
  }
  const content = fbContent.value.trim()
  if (content.length < 5) {
    fbError.value = '请至少输入 5 个字描述您的问题或建议'
    return
  }
  fbError.value = ''
  fbSubmitting.value = true
  try {
    const created = await submitConsumerFeedback({
      category: fbCategory.value,
      content,
      contact: fbContact.value.trim() || undefined,
    })
    feedbackItems.value = [created, ...feedbackItems.value]
    fbContent.value = ''
    fbContact.value = ''
    uni.showToast({ title: '反馈已提交', icon: 'success' })
  } catch (err) {
    fbError.value = err instanceof Error ? err.message : '提交失败，请重试'
    signedIn.value = isLoggedIn()
  } finally {
    fbSubmitting.value = false
  }
}

onLoad(options => {
  const category = helpCategories.find(item => item.id === options?.category)
  if (category) {
    activeCategory.value = category.id
    selectFirst()
  }
})
onShow(() => {
  void loadFeedback()
})
</script>

<style scoped src="./support.css"></style>
<style scoped>
.help-greeting {
  display: block;
  padding: 6px 2px 2px;
  color: #1a1a1a;
  font-size: 21px;
  font-weight: 800;
  line-height: 1.3;
  letter-spacing: -0.01em;
}

.help-search {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 44px;
  padding: 0 4px 0 14px;
  border: 1px solid #ececf1;
  border-radius: 999px;
  background: #ffffff;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.05);
  box-sizing: border-box;
}

.search-icon {
  flex: none;
  width: 18px;
  height: 18px;
}

.search-input {
  flex: 1;
  min-width: 0;
  height: 36px;
  color: #1a1a1a;
  font-size: 13.5px;
  line-height: 36px;
}

.clear-search {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  margin: 0;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: #d2d2d8;
  color: #ffffff;
  font-size: 14px;
  line-height: 1;
}

.clear-search::after,
.search-submit::after,
.category-entry::after,
.question-row::after {
  border: 0;
}

.search-submit {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 34px;
  margin: 0;
  padding: 0 18px;
  border: 0;
  border-radius: 999px;
  background: linear-gradient(100deg, #eb323f 0%, #d41c2b 100%);
  color: #ffffff;
  font-size: 13.5px;
  font-weight: 600;
  line-height: 1;
  white-space: nowrap;
}

/* 4x2 帮助分类宫格 */
.help-categories {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px 6px;
  padding-top: 2px;
}

.category-entry {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: flex-start;
  gap: 8px;
  width: 100%;
  margin: 0;
  padding: 4px 2px;
  border: 0;
  border-radius: 12px;
  background: transparent;
  line-height: 1.25;
}

.category-circle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 46px;
  height: 46px;
  border-radius: 50%;
  background: #f2f3f5;
  transition: background-color 0.18s ease;
}

.category-circle--blush {
  background: #fff2f3;
}

.category-svg {
  width: 22px;
  height: 22px;
}

.category-title {
  color: #1a1a1a;
  font-size: 12.5px;
  font-weight: 500;
  white-space: nowrap;
}

.category-entry.selected .category-title {
  color: #dc2430;
  font-weight: 700;
}

/* 热门问题列表 */
.refresh-svg {
  width: 15px;
  height: 15px;
}

.question-list {
  display: flex;
  flex-direction: column;
}

.question-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  min-height: 46px;
  margin: 0;
  padding: 10px 8px;
  border: 0;
  border-top: 1px solid #f2f2f5;
  border-radius: 0;
  background: transparent;
  color: #1a1a1a;
  text-align: left;
  line-height: 1.4;
}

.question-row:first-child {
  border-top: 0;
}

.question-row.chosen {
  border-top-color: transparent;
  border-radius: 10px;
  background: #fff5f6;
}

.question-row.chosen + .question-row {
  border-top-color: transparent;
}

.question-main {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.question-text {
  color: #1a1a1a;
  font-size: 14px;
  font-weight: 500;
}

.question-row.chosen .question-text {
  color: #1a1a1a;
  font-weight: 600;
}

.hot-label {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 18px;
  padding: 0 5px;
  border-radius: 5px;
  background: #dc2430;
  color: #ffffff;
  font-size: 10.5px;
  font-weight: 700;
  line-height: 1;
}

.question-arrow {
  flex: none;
  color: #b4b4bc;
  font-size: 18px;
  line-height: 1;
}

.help-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 20px 8px 10px;
  text-align: center;
}

.empty-title {
  color: #1a1a1a;
  font-size: 15px;
  font-weight: 600;
}

.clear-link {
  margin-top: 4px;
}

/* 分步解答卡 */
.answer-heading {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 12px;
  background: #fff5f6;
}

.answer-dot {
  flex: none;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #dc2430;
}

.answer-title {
  color: #1a1a1a;
  font-size: 15px;
  font-weight: 700;
  line-height: 1.35;
}

.answer-summary {
  display: block;
  margin-top: 10px;
  color: #555555;
  font-size: 13.5px;
  line-height: 1.5;
}

.answer-steps {
  display: flex;
  flex-direction: column;
  gap: 9px;
  margin-top: 10px;
}

.answer-step {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.step-number {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  margin-top: 2px;
  border-radius: 50%;
  background: #fff2f3;
  color: #dc2430;
  font-size: 11px;
  font-weight: 700;
  line-height: 1;
}

.step-text {
  flex: 1;
  min-width: 0;
  color: #555555;
  font-size: 13.5px;
  line-height: 1.55;
}

.answer-link {
  margin-top: 10px;
}

/* 底部联系客服卡 */
.help-contact {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
}

.contact-badge {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  border-radius: 50%;
  background: #fff2f3;
}

.contact-headset-svg {
  width: 22px;
  height: 22px;
}

.contact-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.contact-title {
  color: #1a1a1a;
  font-size: 15.5px;
  font-weight: 700;
}

.contact-btn {
  flex: none;
  height: 36px;
  padding: 0 16px;
  font-size: 13.5px;
}

.contact-chat-svg {
  width: 16px;
  height: 16px;
}

@media (max-width: 349px) {
  .help-categories {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

/* 意见反馈卡 */
.feedback-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.feedback-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 6px;
}

.fb-cats {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.fb-chip {
  height: 30px;
  margin: 0;
  padding: 0 12px;
  border-radius: 999px;
  border: 1px solid #ececf1;
  background: #f7f7f9;
  color: #555555;
  font-size: 12.5px;
  font-weight: 500;
  line-height: 28px;
}

.fb-chip::after {
  border: 0;
}

.fb-chip.active {
  border-color: #f4b6bc;
  background: #fff2f3;
  color: #dc2430;
  font-weight: 600;
}

.fb-textarea {
  box-sizing: border-box;
  width: 100%;
  min-height: 88px;
  padding: 10px 12px;
  border-radius: 12px;
  background: #f7f7f9;
  color: #1a1a1a;
  font-size: 13.5px;
  line-height: 1.5;
}

.fb-input {
  box-sizing: border-box;
  width: 100%;
  height: 40px;
  padding: 0 12px;
  border-radius: 12px;
  background: #f7f7f9;
  color: #1a1a1a;
  font-size: 13.5px;
}

.fb-error {
  color: #dc2430;
  font-size: 12.5px;
}

.fb-submit {
  width: 100%;
  height: 42px;
  font-size: 14px;
}

.fb-history {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px solid #f2f2f5;
}

.fb-history-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.fb-history-title {
  color: #1a1a1a;
  font-size: 14px;
  font-weight: 700;
}

.fb-empty {
  padding: 6px 0;
}

.fb-ticket {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 10px 12px;
  border-radius: 12px;
  background: #f7f7f9;
}

.fb-ticket-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.fb-ticket-cat {
  color: #1a1a1a;
  font-size: 13px;
  font-weight: 600;
}

.fb-ticket-status {
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
}

.fb-status--open {
  background: #fff5e6;
  color: #c26d00;
}

.fb-status--replied {
  background: #ebf9f1;
  color: #15803d;
}

.fb-status--closed {
  background: #e9eaee;
  color: #777777;
}

.fb-ticket-content {
  color: #333333;
  font-size: 13.5px;
  line-height: 1.5;
}

.fb-ticket-time {
  color: #999999;
  font-size: 11.5px;
}

.fb-reply-box {
  margin-top: 4px;
  padding: 8px 10px;
  border-radius: 10px;
  background: #fff5f6;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.fb-reply-label {
  color: #dc2430;
  font-size: 11.5px;
  font-weight: 700;
}

.fb-reply-text {
  color: #444444;
  font-size: 13px;
  line-height: 1.5;
}
</style>
