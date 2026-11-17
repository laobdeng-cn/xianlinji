<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { money } from '../api/catalog'
import {
  clearPlatformToken, platformApi, platformSession, setPlatformToken,
  type ApplicationStatus, type ProductQueueItem, type ProductReviewDetail,
  type QualificationApplication, type QueueItem,
} from '../api/qualification'
import type { ProductReviewEvent, ProductReviewStatus } from '../api/merchant'

const email = ref('')
const password = ref('')
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const notice = ref('')
const tab = ref<'qualification' | 'products'>('qualification')
const filter = ref<ApplicationStatus | 'all'>('submitted')
const productFilter = ref<ProductReviewStatus | 'all'>('pending')
const items = ref<QueueItem[]>([])
const detail = ref<QualificationApplication | null>(null)
const productItems = ref<ProductQueueItem[]>([])
const productDetail = ref<ProductReviewDetail | null>(null)
const productEvents = ref<ProductReviewEvent[]>([])
const productImage = ref('')
const note = ref('')
const statuses = { draft: '草稿', submitted: '待审核', approved: '已通过', rejected: '已驳回' }
const productStatuses = { unsubmitted: '未提交', pending: '待审核', approved: '已通过', rejected: '已驳回' }
const docNames = { identity_proof: '负责人身份证明', business_license: '营业执照', agriculture_proof: '农业生产经营证明' }
const eventNames: Record<string, string> = { submitted: '提交审核', approved: '审核通过', rejected: '审核驳回', revised: '资料变更', published: '上架', unpublished: '下架' }

function clearProductImage() {
  if (productImage.value) URL.revokeObjectURL(productImage.value)
  productImage.value = ''
}

async function login() {
  loading.value = true; error.value = ''
  try {
    const result = await platformApi.login(email.value.trim().toLowerCase(), password.value)
    setPlatformToken(result.access_token)
    const me = await platformApi.me()
    platformSession.email = me.email
    password.value = ''
    await load()
  } catch (reason) { clearPlatformToken(); error.value = reason instanceof Error ? reason.message : '登录失败' }
  finally { loading.value = false }
}

async function load() {
  loading.value = true; error.value = ''
  try {
    if (tab.value === 'qualification') {
      const response = await platformApi.queue(filter.value)
      items.value = response.items
      detail.value = null
    } else {
      const response = await platformApi.products(productFilter.value)
      productItems.value = response.items
      productDetail.value = null
      productEvents.value = []
      clearProductImage()
    }
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '审核列表加载失败' }
  finally { loading.value = false }
}

function switchTab(next: 'qualification' | 'products') { tab.value = next; notice.value = ''; void load() }

async function select(item: QueueItem) {
  error.value = ''; notice.value = ''
  try { detail.value = await platformApi.detail(item.id); note.value = '' }
  catch (reason) { error.value = reason instanceof Error ? reason.message : '审核详情加载失败' }
}

async function selectProduct(item: ProductQueueItem) {
  error.value = ''; notice.value = ''
  clearProductImage()
  try {
    const [result, events] = await Promise.all([platformApi.productDetail(item.id), platformApi.productHistory(item.id)])
    productDetail.value = result
    productEvents.value = events
    note.value = ''
    if (result.product.has_image) {
      const blob = await platformApi.productImage(item.id)
      productImage.value = URL.createObjectURL(blob)
    }
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '商品详情加载失败' }
}

async function decide(decision: 'approved' | 'rejected') {
  if (!detail.value) return
  if (decision === 'rejected' && note.value.trim().length < 5) { error.value = '驳回必须填写至少 5 个字符的原因'; return }
  if (!window.confirm(`确定${decision === 'approved' ? '通过' : '驳回'}该商家资质申请吗？`)) return
  busy.value = true; error.value = ''; notice.value = ''
  try {
    await platformApi.review(detail.value.id, decision, note.value.trim())
    await load()
    notice.value = decision === 'approved' ? '资质已通过，商家可提交商品审核。' : '资质已驳回，商家可补充材料后重新申请。'
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '审核失败' }
  finally { busy.value = false }
}

async function decideProduct(decision: 'approved' | 'rejected') {
  if (!productDetail.value) return
  if (decision === 'rejected' && note.value.trim().length < 5) { error.value = '驳回必须填写至少 5 个字符的原因'; return }
  if (!window.confirm(`确定${decision === 'approved' ? '通过' : '驳回'}该商品的上架审核吗？`)) return
  busy.value = true; error.value = ''; notice.value = ''
  try {
    await platformApi.reviewProduct(productDetail.value.product.id, decision, note.value.trim())
    await load()
    notice.value = decision === 'approved' ? '商品审核已通过，商家可自行点击上架。' : '商品审核已驳回，商家可修改后重新提交。'
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '商品审核失败' }
  finally { busy.value = false }
}

async function download(documentId: string) {
  if (!detail.value) return
  const document = detail.value.documents.find((item) => item.id === documentId)
  if (!document) return
  try { await platformApi.download(detail.value.id, document) }
  catch (reason) { error.value = reason instanceof Error ? reason.message : '下载失败' }
}

function logout() {
  clearPlatformToken(); items.value = []; detail.value = null; productItems.value = []; productDetail.value = null
  clearProductImage()
}

onMounted(async () => {
  if (!platformSession.token) return
  try { const me = await platformApi.me(); platformSession.email = me.email; await load() }
  catch (reason) { clearPlatformToken(); error.value = reason instanceof Error ? reason.message : '登录已失效' }
})
onUnmounted(clearProductImage)
</script>

<template>
  <div class="review-page">
    <header class="review-topbar"><RouterLink to="/login" class="review-logo">🌱 鲜邻集 <small>平台审核中心</small></RouterLink><div v-if="platformSession.token"><span class="review-user">{{ platformSession.email }}</span><button type="button" class="outline-button" @click="logout">安全退出</button></div></header>
    <main class="review-container">
      <div v-if="!platformSession.token" class="panel review-login">
        <span class="eyebrow">PLATFORM REVIEWER</span><h1>平台审核员登录</h1>
        <p>资质与商品审核使用独立审核员账号，与商家登录互不相通。</p>
        <form class="review-login-fields" @submit.prevent="login">
          <label class="form-field"><span>审核员邮箱</span><input v-model="email" type="email" autocomplete="username" required /></label>
          <label class="form-field"><span>审核员密码</span><input v-model="password" type="password" autocomplete="current-password" required /></label>
          <button class="primary-button" type="submit" :disabled="loading">{{ loading ? '正在验证...' : '登录审核台' }}</button>
        </form>
      </div>
      <template v-else>
        <div class="page-heading"><div><span class="eyebrow">PLATFORM REVIEW · 人工审核</span><h1>平台审核中心</h1><p>商家经营资质审核与商品上架审核分开处理，所有决定留存审计记录。</p></div><span class="data-badge">审核员已验证</span></div>
        <div class="review-tabs"><RouterLink class="outline-button" to="/platform-analytics">平台运营数据分析 ›</RouterLink><RouterLink class="outline-button" to="/platform-payments">支付异常对账工作台 ›</RouterLink><RouterLink class="outline-button" to="/platform-refunds">退款售后处理 ›</RouterLink>
          <button type="button" :class="{ 'review-tab--active': tab === 'qualification' }" @click="switchTab('qualification')">商家资质审核</button>
          <button type="button" :class="{ 'review-tab--active': tab === 'products' }" @click="switchTab('products')">商品上架审核</button>
        </div>
        <div v-if="tab === 'qualification'" class="review-layout">
          <section class="panel review-list">
            <div class="panel-header"><div><span class="section-kicker">APPLICATION QUEUE</span><h3>资质申请列表</h3></div><button class="outline-button" @click="load">刷新</button></div>
            <div class="review-filter"><label class="form-field"><span>审核状态</span><select v-model="filter" @change="load"><option value="submitted">待审核</option><option value="approved">已通过</option><option value="rejected">已驳回</option><option value="all">全部</option></select></label></div>
            <div v-if="loading" class="state-placeholder">正在加载审核列表...</div><div v-else-if="!items.length" class="state-placeholder">当前没有此类申请。</div>
            <button v-for="item in items" :key="item.id" class="review-list-item" :class="{ 'review-list-item--selected': detail?.id === item.id }" @click="select(item)"><strong>{{ item.business_name }}</strong><small>{{ item.legal_name }}</small><span>{{ statuses[item.status] }} · {{ item.submitted_at ? new Date(item.submitted_at).toLocaleString('zh-CN') : '未提交' }}</span></button>
          </section>
          <section class="panel review-detail">
            <div class="panel-header"><div><span class="section-kicker">REVIEW DETAILS</span><h3>资质申请详情与审核决定</h3></div></div>
            <div v-if="!detail" class="state-placeholder">从左侧选择一份申请核验资质。</div>
            <div v-else class="qualification-content">
              <div class="review-detail-heading"><h2>{{ detail.legal_name }}</h2><span class="category-chip">{{ statuses[detail.status] }}</span></div>
              <div class="review-fields">
                <div><span>经营主体</span><strong>{{ detail.entity_type === 'farmer' ? '个人农户 / 农场' : detail.entity_type === 'company' ? '企业' : '个体工商户' }}</strong></div>
                <div><span>登记编号</span><strong>{{ detail.registration_number || '农户类型不要求' }}</strong></div>
                <div><span>负责人</span><strong>{{ detail.contact_name }}</strong></div>
                <div><span>联系电话</span><strong>{{ detail.contact_phone }}</strong></div>
                <div class="review-fields-wide"><span>经营地址</span><strong>{{ detail.business_address }}</strong></div>
              </div>
              <h3>待核验原始材料</h3><p class="qualification-helper">原始证明文件仅通过审核员权限下载，请人工核对真实性。</p>
              <div v-for="doc in detail.documents" :key="doc.id" class="qualification-file-row"><div><strong>{{ docNames[doc.document_type] }}</strong><small>{{ doc.original_filename }} · {{ (doc.size_bytes / 1024 / 1024).toFixed(2) }} MB</small></div><button type="button" class="outline-button" @click="download(doc.id)">下载核验</button></div>
              <div v-if="detail.review_note" class="qualification-callout"><strong>历史审核意见</strong><p>{{ detail.review_note }}</p></div>
              <div v-if="detail.status === 'submitted'" class="review-decision"><label class="form-field"><span>审核意见（驳回必填，至少 5 字）</span><textarea v-model="note" maxlength="1000" rows="4" placeholder="请注明核验结果或缺失材料。" /></label><div class="modal-actions"><button type="button" class="outline-button" :disabled="busy" @click="decide('rejected')">驳回申请</button><button type="button" class="primary-button" :disabled="busy" @click="decide('approved')">确认审核通过</button></div></div>
            </div>
          </section>
        </div>
        <div v-else class="review-layout">
          <section class="panel review-list">
            <div class="panel-header"><div><span class="section-kicker">PRODUCT QUEUE</span><h3>商品审核列表</h3></div><button class="outline-button" @click="load">刷新</button></div>
            <div class="review-filter"><label class="form-field"><span>审核状态</span><select v-model="productFilter" @change="load"><option value="pending">待审核</option><option value="approved">已通过</option><option value="rejected">已驳回</option><option value="all">全部</option></select></label></div>
            <div v-if="loading" class="state-placeholder">正在加载商品...</div><div v-else-if="!productItems.length" class="state-placeholder">当前没有此类商品。</div>
            <button v-for="item in productItems" :key="item.id" class="review-list-item" :class="{ 'review-list-item--selected': productDetail?.product.id === item.id }" @click="selectProduct(item)"><strong>{{ item.name }}</strong><small>{{ item.merchant_name }} · {{ item.store_name }}</small><span>{{ productStatuses[item.review_status] }} · {{ item.submitted_at ? new Date(item.submitted_at).toLocaleString('zh-CN') : '未提交' }}</span></button>
          </section>
          <section class="panel review-detail">
            <div class="panel-header"><div><span class="section-kicker">PRODUCT MODERATION</span><h3>商品信息与平台审核决定</h3></div></div>
            <div v-if="!productDetail" class="state-placeholder">从左侧选择商品，核验图片、价格与来源。</div>
            <div v-else class="qualification-content">
              <div class="review-detail-heading"><h2>{{ productDetail.product.name }}</h2><span class="category-chip">{{ productStatuses[productDetail.product.review_status] }}</span></div>
              <div class="review-product-image"><img v-if="productImage" :src="productImage" :alt="productDetail.product.name" /><span v-else>暂无图片，无法通过审核</span></div>
              <div class="review-fields">
                <div><span>所属商家</span><strong>{{ productDetail.merchant_name }}</strong></div>
                <div><span>所属店铺</span><strong>{{ productDetail.store_name }}</strong></div>
                <div><span>商品 SKU</span><strong>{{ productDetail.product.sku }}</strong></div>
                <div><span>销售价格</span><strong>{{ money(productDetail.product.price) }} / {{ productDetail.product.unit }}</strong></div>
                <div><span>库存</span><strong>{{ productDetail.product.stock_quantity }} 件</strong></div>
                <div><span>商家认证</span><strong>{{ productDetail.qualification_status === 'approved' ? '资质已通过' : '资质未通过' }}</strong></div>
                <div class="review-fields-wide"><span>产地</span><strong>{{ productDetail.product.origin_place || '未填写' }}</strong></div>
                <div class="review-fields-wide"><span>商品介绍</span><strong>{{ productDetail.product.description || '未填写' }}</strong></div>
              </div>
              <div v-if="productDetail.product.review_note" class="qualification-callout"><strong>最近审核意见</strong><p>{{ productDetail.product.review_note }}</p></div>
              <div v-if="productEvents.length" class="product-review-events"><h3>审核及上下架记录</h3><p v-for="event in productEvents" :key="event.id">{{ new Date(event.created_at).toLocaleString('zh-CN') }} · {{ eventNames[event.action] || event.action }}<span v-if="event.note"> · {{ event.note }}</span></p></div>
              <div v-if="productDetail.product.review_status === 'pending'" class="review-decision"><label class="form-field"><span>商品审核意见（驳回必填，至少 5 字）</span><textarea v-model="note" maxlength="1000" rows="4" placeholder="请核实商品图、名称、售价、产地及资质是否一致。" /></label><div class="modal-actions"><button type="button" class="outline-button" :disabled="busy" @click="decideProduct('rejected')">驳回商品</button><button type="button" class="primary-button" :disabled="busy || !productImage || productDetail.qualification_status !== 'approved'" @click="decideProduct('approved')">确认商品通过</button></div></div>
            </div>
          </section>
        </div>
      </template>
      <div v-if="error" class="alert-error" role="alert">{{ error }}</div>
      <div v-if="notice" class="success-notice">{{ notice }}</div>
      <p class="review-footnote">资质证明为敏感信息，请仅在受控环境下核验；商品审核通过后由商家自行上架。</p>
    </main>
  </div>
</template>

<style scoped>
.review-tabs { display: flex; gap: 12px; margin: 0 0 20px; }
.review-tabs button { border: 1px solid #d6e7d7; border-radius: 12px; color: #496d56; padding: 12px 22px; background: #fff; font-weight: 650; cursor: pointer; }
.review-tabs .review-tab--active { background: #198f52; color: #fff; border-color: #198f52; }
.review-product-image { margin: 18px 0; min-height: 150px; display: grid; place-items: center; background: #eff8ed; border-radius: 14px; color: #76937d; overflow: hidden; }
.review-product-image img { display: block; width: 100%; max-height: 300px; object-fit: contain; }
.product-review-events { margin: 18px 0; background: #f3f8f1; padding: 14px 18px; border-radius: 12px; }
.product-review-events p { margin: 6px 0; color: #4c6855; font-size: 12px; }
</style>
