<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { money } from '../api/catalog'
import AppIcon from '../components/AppIcon.vue'
import ActionConfirmDialog from '../components/ActionConfirmDialog.vue'
import {
  clearPlatformToken, platformApi, platformSession, setPlatformToken,
  type ApplicationStatus, type MerchantOnboardingInviteItem, type ProductQueueItem,
  type ProductReviewDetail, type QualificationApplication, type QueueItem,
} from '../api/qualification'
import type { ProductReviewEvent, ProductReviewStatus } from '../api/merchant'

const email = ref('')
const password = ref('')
const showPassword = ref(false)
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const notice = ref('')
const tab = ref<'qualification' | 'products' | 'invites'>('qualification')
const filter = ref<ApplicationStatus | 'all'>('submitted')
const productFilter = ref<ProductReviewStatus | 'all'>('pending')
const items = ref<QueueItem[]>([])
const detail = ref<QualificationApplication | null>(null)
const productItems = ref<ProductQueueItem[]>([])
const productDetail = ref<ProductReviewDetail | null>(null)
const productEvents = ref<ProductReviewEvent[]>([])
const productImages = ref<string[]>([])
const merchantInvites = ref<MerchantOnboardingInviteItem[]>([])
const inviteLabel = ref('')
const inviteMaxUses = ref(1)
const inviteExpiresDays = ref(30)
const inviteSubmitting = ref(false)
const copiedCode = ref('')
const detailLoading = ref(false)
const confirmDialog = ref<InstanceType<typeof ActionConfirmDialog> | null>(null)
let queueRequest = 0
let detailRequest = 0
const note = ref('')
const statuses = { draft: '草稿', submitted: '待审核', approved: '已通过', rejected: '已驳回' }
const productStatuses = { unsubmitted: '未提交', pending: '待审核', approved: '已通过', rejected: '已驳回' }
const docNames = { identity_proof: '负责人身份证明', business_license: '营业执照', agriculture_proof: '农业生产经营证明' }
const queueKeyword = ref('')
const statusOptions = [
  { label: '待审核', qualification: 'submitted', products: 'pending' },
  { label: '审核通过', qualification: 'approved', products: 'approved' },
  { label: '审核驳回', qualification: 'rejected', products: 'rejected' },
  { label: '全部', qualification: 'all', products: 'all' },
] as const
const shownApplications = computed(() => items.value.filter(item =>
  matchesKeyword(item.business_name, item.legal_name, item.id)))
const shownProducts = computed(() => productItems.value.filter(item =>
  matchesKeyword(item.name, item.merchant_name, item.store_name, item.id)))

function matchesKeyword(...fields: string[]) {
  const keyword = queueKeyword.value.trim().toLowerCase()
  return !keyword || fields.some(field => field.toLowerCase().includes(keyword))
}

function changeFilter(option: typeof statusOptions[number]) {
  if (tab.value === 'qualification') {
    if (filter.value === option.qualification) return
    filter.value = option.qualification
  } else {
    if (productFilter.value === option.products) return
    productFilter.value = option.products
  }
  void load()
}

const eventNames: Record<string, string> = { submitted: '提交审核', approved: '审核通过', rejected: '审核驳回', revised: '资料变更', published: '上架', unpublished: '下架' }

function clearProductImage() {
  for (const url of productImages.value) URL.revokeObjectURL(url)
  productImages.value = []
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
  const request = ++queueRequest
  ++detailRequest
  loading.value = true
  detailLoading.value = false
  error.value = ''
  detail.value = null
  productDetail.value = null
  productEvents.value = []
  clearProductImage()
  try {
    if (tab.value === 'qualification') {
      const response = await platformApi.queue(filter.value)
      if (request === queueRequest) items.value = response.items
    } else if (tab.value === 'products') {
      const response = await platformApi.products(productFilter.value)
      if (request === queueRequest) productItems.value = response.items
    } else {
      const response = await platformApi.merchantInvites(50)
      if (request === queueRequest) merchantInvites.value = response.items
    }
  } catch (reason) {
    if (request === queueRequest) {
      items.value = []
      productItems.value = []
      merchantInvites.value = []
      error.value = reason instanceof Error ? reason.message : '数据加载失败'
    }
  } finally {
    if (request === queueRequest) loading.value = false
  }
}

function switchTab(next: 'qualification' | 'products' | 'invites') {
  if (busy.value || next === tab.value) return
  tab.value = next
  queueKeyword.value = ''
  notice.value = ''
  error.value = ''
  void load()
}

function inviteStatusInfo(inv: MerchantOnboardingInviteItem): { label: string; cls: string } {
  if (!inv.is_active) return { label: '已停用', cls: 'rejected' }
  if (inv.expires_at && Date.parse(inv.expires_at) <= Date.now()) return { label: '已过期', cls: 'rejected' }
  if (inv.used_count >= inv.max_uses) return { label: '名额已满', cls: 'draft' }
  return { label: '生效中', cls: 'approved' }
}

async function createInvite() {
  if (inviteSubmitting.value || busy.value) return
  const label = inviteLabel.value.trim()
  if (label.length < 2) {
    error.value = '请填写合作农户 / 基地备注名称（至少 2 个字）'
    return
  }
  const maxUses = Math.max(1, Math.min(50, Math.floor(Number(inviteMaxUses.value) || 1)))
  const expiresDays = Math.max(1, Math.min(365, Math.floor(Number(inviteExpiresDays.value) || 30)))
  inviteSubmitting.value = true
  error.value = ''
  notice.value = ''
  try {
    const created = await platformApi.createMerchantInvite({ label, max_uses: maxUses, expires_days: expiresDays })
    inviteLabel.value = ''
    inviteMaxUses.value = 1
    inviteExpiresDays.value = 30
    notice.value = `定向入驻码 ${created.code} 已签发，可点击复制发给受邀合作农户。`
    await load()
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '签发入驻码失败'
  } finally {
    inviteSubmitting.value = false
  }
}

async function copyInviteCode(code: string) {
  try {
    await navigator.clipboard.writeText(code)
    copiedCode.value = code
    notice.value = `已复制定向入驻码 ${code}`
    setTimeout(() => {
      if (copiedCode.value === code) copiedCode.value = ''
    }, 2200)
  } catch {
    notice.value = `请手动复制入驻码：${code}`
  }
}

async function disableInvite(inv: MerchantOnboardingInviteItem) {
  if (busy.value || !inv.is_active) return
  const accepted = await confirmDialog.value?.ask({
    title: '停用定向入驻码',
    description: `停用 ${inv.code}（${inv.label}）后，尚未使用的名额将立即失效，不影响已解锁并提交资质的农户。`,
    action: '确认停用',
    destructive: true,
  })
  if (!accepted) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    await platformApi.disableMerchantInvite(inv.id)
    notice.value = `入驻码 ${inv.code} 已停用。`
    await load()
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '停用失败'
  } finally {
    busy.value = false
  }
}

async function select(item: QueueItem) {
  if (busy.value || loading.value) return
  const request = ++detailRequest
  detailLoading.value = true
  detail.value = null
  error.value = ''
  notice.value = ''
  note.value = ''
  try {
    const result = await platformApi.detail(item.id)
    if (request === detailRequest) detail.value = result
  } catch (reason) {
    if (request === detailRequest) error.value = reason instanceof Error ? reason.message : '审核详情加载失败'
  } finally {
    if (request === detailRequest) detailLoading.value = false
  }
}

async function selectProduct(item: ProductQueueItem) {
  if (busy.value || loading.value) return
  const request = ++detailRequest
  detailLoading.value = true
  productDetail.value = null
  productEvents.value = []
  error.value = ''
  notice.value = ''
  note.value = ''
  clearProductImage()
  try {
    const [result, events] = await Promise.all([platformApi.productDetail(item.id), platformApi.productHistory(item.id)])
    if (request !== detailRequest) return
    productDetail.value = result
    productEvents.value = events
    if (result.product.has_image) {
      const imageIds = result.product.image_ids ?? []
      const blobs = await Promise.all((imageIds.length ? imageIds : [undefined]).map(id => platformApi.productImage(item.id, id)))
      if (request === detailRequest) productImages.value = blobs.map(blob => URL.createObjectURL(blob))
    }
  } catch (reason) {
    if (request === detailRequest) error.value = reason instanceof Error ? reason.message : '商品详情加载失败'
  } finally {
    if (request === detailRequest) detailLoading.value = false
  }
}

async function decide(decision: 'approved' | 'rejected') {
  if (!detail.value || busy.value || detailLoading.value) return
  if (decision === 'rejected' && note.value.trim().length < 5) { error.value = '驳回必须填写至少 5 个字符的原因'; return }
  const approved = decision === 'approved'
  const accepted = await confirmDialog.value?.ask({
    title: approved ? '通过商家资质' : '驳回商家资质',
    description: approved ? `通过 ${detail.value.legal_name} 的申请后，该商家可提交商品审核。` : '驳回后，商家可查看原因并补交材料。',
    action: approved ? '确认通过' : '确认驳回',
    destructive: !approved,
  })
  if (!accepted) return
  busy.value = true; error.value = ''; notice.value = ''
  try {
    await platformApi.review(detail.value.id, decision, note.value.trim())
    await load()
    notice.value = decision === 'approved' ? '资质已通过（已自动初始化草稿店铺），可在「审核通过」列表一键开通商家账号。' : '资质已驳回，商家可补充材料后重新申请。'
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '审核失败' }
  finally { busy.value = false }
}

async function activateMerchantAccount(activateStore: boolean) {
  if (!detail.value || busy.value || detailLoading.value) return
  const accepted = await confirmDialog.value?.ask({
    title: activateStore ? '开通商家并上线店铺' : '开通商家账号',
    description: activateStore
      ? `将「${detail.value.legal_name}」设为已开通商家并同步上线草稿店铺，同时推送站内信通知申请人。`
      : `将「${detail.value.legal_name}」设为已开通商家（保留草稿店铺由商家完善资料），同时推送站内信通知申请人。`,
    action: activateStore ? '确认开通并上线' : '确认开通账号',
  })
  if (!accepted) return
  busy.value = true; error.value = ''; notice.value = ''
  try {
    const res = await platformApi.activateMerchant(detail.value.merchant_id, activateStore)
    const mLabel = res.merchant_status === 'approved' ? '已开通' : res.merchant_status
    const sLabel = res.store_status === 'active' ? '营业中' : res.store_status === 'draft' ? '草稿店铺' : res.store_status
    notice.value = `开通成功：商家状态「${mLabel}」，店铺状态「${sLabel}」。`
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '商家开通失败' }
  finally { busy.value = false }
}

async function decideProduct(decision: 'approved' | 'rejected') {
  if (!productDetail.value || busy.value || detailLoading.value) return
  if (decision === 'rejected' && note.value.trim().length < 5) { error.value = '驳回必须填写至少 5 个字符的原因'; return }
  const approved = decision === 'approved'
  const accepted = await confirmDialog.value?.ask({
    title: approved ? '通过商品审核' : '驳回商品审核',
    description: approved ? `通过后，商家可自行上架「${productDetail.value.product.name}」。` : '驳回后，商家可查看原因并修改商品资料。',
    action: approved ? '确认通过' : '确认驳回',
    destructive: !approved,
  })
  if (!accepted) return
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

onMounted(async () => {
  if (!platformSession.token) return
  try { const me = await platformApi.me(); platformSession.email = me.email; await load() }
  catch (reason) { clearPlatformToken(); error.value = reason instanceof Error ? reason.message : '登录已失效' }
})
onUnmounted(() => {
  ++queueRequest
  ++detailRequest
  clearProductImage()
})
</script>

<template>
  <div class="review-page" :class="{ 'review-signin': !platformSession.token }">
    <aside v-if="!platformSession.token" class="review-login-visual">
      <RouterLink to="/login" class="review-logo"><span class="review-brand-mark"><AppIcon name="basket" :size="20" /></span>自戎贡耕</RouterLink>
      <strong>平台运营与审核</strong>
      <p>平台审核 · 运营监控 · 资金对账</p>
    </aside>
    <main class="review-container">
      <div v-if="!platformSession.token" class="review-login">
        <div class="platform-login-brand"><span class="review-brand-mark"><AppIcon name="basket" :size="20" /></span><div><strong>自戎贡耕</strong><small>平台运营中心</small></div></div>
        <h1>平台审核员登录</h1>
        <p>资质与商品审核使用独立审核员账号，与商家登录互不相通。</p>
        <form class="review-login-fields" @submit.prevent="login">
          <div>
            <label class="login-label" for="platform-email">审核员邮箱</label>
            <div class="login-input">
              <AppIcon name="users" :size="17" />
              <input id="platform-email" v-model="email" type="email" autocomplete="username" placeholder="请输入审核员邮箱" required />
            </div>
          </div>
          <div>
            <label class="login-label" for="platform-password">审核员密码</label>
            <div class="login-input">
              <AppIcon name="shield" :size="17" />
              <input id="platform-password" v-model="password" :type="showPassword ? 'text' : 'password'" autocomplete="current-password" placeholder="请输入审核员密码" required />
              <button type="button" :aria-pressed="showPassword" @click="showPassword = !showPassword">{{ showPassword ? '隐藏' : '显示' }}</button>
            </div>
          </div>
          <button class="primary-button" type="submit" :disabled="loading">{{ loading ? '正在验证…' : '登录审核台' }}<AppIcon name="arrow" :size="17" /></button>
        </form>
        <div class="review-entry"><RouterLink to="/login" class="merchant-signin-link">返回商家登录 <AppIcon name="chevron" :size="14" /></RouterLink></div>
      </div>
      <template v-else>
        <header class="page-heading"><div><h1>平台审核中心</h1><p>审核商家资质、商品资料与上架申请。</p></div>
          <button class="outline-button" type="button" :disabled="loading || busy" @click="load"><AppIcon name="refresh" :size="16" />刷新</button>
        </header>
        <div v-if="error" class="alert-error" role="alert">{{ error }}</div>
        <div v-if="notice" class="success-notice" role="status">{{ notice }}</div>
        <div class="review-tabs" aria-label="审核类型">
          <button type="button" :disabled="busy" :aria-pressed="tab === 'qualification'" :class="{ 'review-tab--active': tab === 'qualification' }" @click="switchTab('qualification')"><AppIcon name="shield" :size="17" />商家资质</button>
          <button type="button" :disabled="busy" :aria-pressed="tab === 'products'" :class="{ 'review-tab--active': tab === 'products' }" @click="switchTab('products')"><AppIcon name="package" :size="17" />商品上架</button>
          <button type="button" :disabled="busy" :aria-pressed="tab === 'invites'" :class="{ 'review-tab--active': tab === 'invites' }" @click="switchTab('invites')"><AppIcon name="store" :size="17" />定向入驻码</button>
        </div>

        <!-- Tab 3：定向合作农户入驻码管理 -->
        <div v-if="tab === 'invites'" class="invites-layout">
          <section class="panel invite-issue-panel">
            <div class="panel-header"><h2>签发定向合作农户入驻码</h2></div>
            <form class="invite-form" @submit.prevent="createInvite">
              <p class="invite-intro">自戎贡耕商家入驻实行<strong>严格定向邀请制</strong>，不对外公开开放。签发后将 <code>MCH-XXXXXX</code> 发给受邀农户，即可在小程序内拍照提交资质审核。</p>
              <label class="form-field">
                <span>合作农户 / 基地备注名称（必填）</span>
                <input v-model="inviteLabel" type="text" maxlength="120" placeholder="例如：宜宾南溪绿源生态家庭农场" :disabled="inviteSubmitting" required />
              </label>
              <div class="invite-form-grid">
                <label class="form-field">
                  <span>可用名额（1 ~ 50）</span>
                  <input v-model.number="inviteMaxUses" type="number" min="1" max="50" :disabled="inviteSubmitting" />
                </label>
                <label class="form-field">
                  <span>有效天数（1 ~ 365 天）</span>
                  <input v-model.number="inviteExpiresDays" type="number" min="1" max="365" :disabled="inviteSubmitting" />
                </label>
              </div>
              <button type="submit" class="primary-button invite-submit-btn" :disabled="inviteSubmitting">
                {{ inviteSubmitting ? '签发中…' : '签发定向入驻码（MCH-XXXXXX）' }}
              </button>
            </form>
            <div class="invite-steps">
              <h3>定向入驻协作流程</h3>
              <ol>
                <li>平台运营在此签发并复制 <strong>MCH-XXXXXX</strong> 定向入驻码发给合作农场负责人；</li>
                <li>负责人在微信小程序「我的 → 商家工作台 → 受邀合作农户入驻」输入邀请码并拍照上传证明；</li>
                <li>提交后自动进入本页左侧「商家资质」待审核队列，核验通过后一键开通店铺。</li>
              </ol>
            </div>
          </section>

          <section class="panel invite-list-panel">
            <div class="panel-header">
              <h2>已签发定向入驻码</h2>
              <span v-if="!loading" class="queue-size">{{ merchantInvites.length }} 条</span>
            </div>
            <div v-if="loading" class="state-placeholder">正在加载定向入驻码…</div>
            <div v-else-if="!merchantInvites.length" class="state-placeholder">
              <span class="review-empty"><AppIcon name="store" :size="23" />暂未签发定向入驻码，请在左侧生成首个合作农户邀请码</span>
            </div>
            <div v-else class="invite-table-wrap">
              <table class="invite-table">
                <thead>
                  <tr>
                    <th>入驻邀请码</th>
                    <th>合作农户 / 基地备注</th>
                    <th>使用进度</th>
                    <th>有效期至</th>
                    <th>状态</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="inv in merchantInvites" :key="inv.id">
                    <td><code class="invite-code-pill">{{ inv.code }}</code></td>
                    <td class="invite-label-cell">{{ inv.label }}</td>
                    <td class="mono-num">{{ inv.used_count }} / {{ inv.max_uses }}</td>
                    <td class="mono-num">{{ inv.expires_at ? new Date(inv.expires_at).toLocaleDateString('zh-CN') : '长期有效' }}</td>
                    <td>
                      <span :class="['workflow-status', inviteStatusInfo(inv).cls]">
                        {{ inviteStatusInfo(inv).label }}
                      </span>
                    </td>
                    <td>
                      <div class="invite-row-actions">
                        <button type="button" class="mini-copy-btn" @click="copyInviteCode(inv.code)">
                          {{ copiedCode === inv.code ? '已复制' : '复制' }}
                        </button>
                        <button
                          v-if="inviteStatusInfo(inv).cls === 'approved'"
                          type="button"
                          class="mini-danger-btn"
                          :disabled="busy"
                          @click="disableInvite(inv)"
                        >
                          停用
                        </button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>
        </div>

        <div v-else class="review-layout">
          <section class="panel review-list">
            <div class="panel-header"><h2>审核状态</h2><span v-if="!loading" class="queue-size">{{ tab === 'qualification' ? shownApplications.length : shownProducts.length }} 条</span></div>
            <div class="review-filter">
              <div class="status-options" aria-label="筛选审核状态">
                <button v-for="option in statusOptions" :key="option.label" type="button" :disabled="busy"
                  :aria-pressed="tab === 'qualification' ? filter === option.qualification : productFilter === option.products"
                  @click="changeFilter(option)">{{ option.label }}</button>
              </div>
              <label class="queue-search"><AppIcon name="search" :size="17" /><input v-model="queueKeyword" type="search"
                :placeholder="tab === 'qualification' ? '搜索商家名称或申请编号' : '搜索商品、商家或店铺'"
                aria-label="搜索审核列表" /></label>
            </div>
            <div v-if="loading" class="state-placeholder">正在加载 {{ tab === 'qualification' ? '资质' : '商品' }}…</div>
            <template v-else-if="tab === 'qualification'">
              <div v-if="!shownApplications.length" class="state-placeholder"><span class="review-empty"><AppIcon name="shield" :size="22" />{{ queueKeyword ? '没有匹配的资质申请' : '当前状态暂无资质申请' }}</span></div>
              <button v-for="item in shownApplications" :key="item.id" class="review-list-item" :class="{ 'review-list-item--selected': detail?.id === item.id }" :disabled="busy" @click="select(item)">
                <span class="candidate-icon"><AppIcon name="store" :size="23" /></span>
                <span class="candidate-info">
                  <span class="candidate-top"><strong>{{ item.business_name }}</strong><span :class="['workflow-status', item.status]">{{ statuses[item.status] }}</span></span>
                  <small>{{ item.legal_name }}</small>
                  <time>{{ item.submitted_at ? new Date(item.submitted_at).toLocaleString('zh-CN') : '未提交' }}</time>
                </span>
              </button>
            </template>
            <template v-else>
              <div v-if="!shownProducts.length" class="state-placeholder"><span class="review-empty"><AppIcon name="package" :size="22" />{{ queueKeyword ? '没有匹配的商品' : '当前状态暂无商品' }}</span></div>
              <button v-for="item in shownProducts" :key="item.id" class="review-list-item" :class="{ 'review-list-item--selected': productDetail?.product.id === item.id }" :disabled="busy" @click="selectProduct(item)">
                <span class="candidate-icon"><AppIcon name="package" :size="23" /></span>
                <span class="candidate-info">
                  <span class="candidate-top"><strong>{{ item.name }}</strong><span :class="['workflow-status', item.review_status]">{{ productStatuses[item.review_status] }}</span></span>
                  <small>{{ item.merchant_name }} · {{ item.store_name }}</small>
                  <time>{{ item.submitted_at ? new Date(item.submitted_at).toLocaleString('zh-CN') : '未提交' }}</time>
                </span>
              </button>
            </template>
          </section>
          <section v-if="tab === 'qualification'" class="panel review-detail">
            <div class="panel-header"><h2>商家资质审核详情</h2></div>
            <div v-if="detailLoading" class="state-placeholder">正在读取审核材料…</div>
            <div v-else-if="!detail" class="state-placeholder"><span class="review-empty"><AppIcon name="shield" :size="23" />选择一份申请核验资质</span></div>
            <div v-else class="qualification-content">
              <div class="review-detail-heading"><h2>{{ detail.legal_name }}</h2><span :class="['workflow-status', detail.status]">{{ statuses[detail.status] }}</span></div>
              <h3 class="review-subtitle">商家基本信息</h3>
              <div class="review-fields">
                <div><span>经营主体</span><strong>{{ detail.entity_type === 'farmer' ? '个人农户 / 农场' : detail.entity_type === 'company' ? '企业' : '个体工商户' }}</strong></div>
                <div><span>登记编号</span><strong>{{ detail.registration_number || '农户类型不要求' }}</strong></div>
                <div><span>负责人</span><strong>{{ detail.contact_name }}</strong></div>
                <div><span>联系电话</span><strong>{{ detail.contact_phone }}</strong></div>
                <div class="review-fields-wide"><span>经营地址</span><strong>{{ detail.business_address }}</strong></div>
              </div>
              <h3 class="review-subtitle">资质材料</h3>
              <div class="evidence-grid">
                <button v-for="doc in detail.documents" :key="doc.id" type="button" class="evidence-card" @click="download(doc.id)">
                  <AppIcon name="shield" :size="28" />
                  <strong>{{ docNames[doc.document_type] }}</strong>
                  <small>{{ doc.original_filename }}</small>
                  <span>下载核验</span>
                </button>
              </div>
              <div v-if="detail.review_note" class="qualification-callout"><strong>历史审核意见</strong><p>{{ detail.review_note }}</p></div>
              <div v-if="detail.status === 'submitted'" class="review-decision"><label class="form-field"><span>审核意见（驳回必填，至少 5 字）</span><textarea v-model="note" maxlength="1000" rows="4" placeholder="请注明核验结果或缺失材料。" /></label><div class="modal-actions"><button type="button" class="outline-button" :disabled="busy" @click="decide('rejected')">驳回申请</button><button type="button" class="primary-button" :disabled="busy" @click="decide('approved')">确认审核通过</button></div></div>
              <div v-else-if="detail.status === 'approved'" class="review-decision">
                <p class="hint">资质已通过，可一键开通商家账号（并可选同步上线初始化的草稿店铺）。</p>
                <div class="modal-actions">
                  <button type="button" class="outline-button" :disabled="busy" @click="activateMerchantAccount(false)">仅开通商家账号</button>
                  <button type="button" class="primary-button" :disabled="busy" @click="activateMerchantAccount(true)">开通账号并上线店铺</button>
                </div>
              </div>
            </div>
          </section>
          <section v-else class="panel review-detail">
            <div class="panel-header"><h2>商品上架审核详情</h2></div>
            <div v-if="detailLoading" class="state-placeholder">正在读取商品资料…</div>
            <div v-else-if="!productDetail" class="state-placeholder"><span class="review-empty"><AppIcon name="package" :size="23" />选择商品以查看审核资料</span></div>
            <div v-else class="qualification-content">
              <div class="review-detail-heading"><h2>{{ productDetail.product.name }}</h2><span :class="['workflow-status', productDetail.product.review_status]">{{ productStatuses[productDetail.product.review_status] }}</span></div>
              <div class="review-product-body">
                <div class="review-product-image">
                  <div v-if="productImages.length" class="review-gallery">
                    <figure v-for="(url, index) in productImages" :key="url">
                      <a :href="url" target="_blank" rel="noopener"><img :src="url" :alt="productDetail.product.name + ' 图 ' + (index + 1)" /></a>
                      <figcaption>{{ index === 0 ? '主图' : '商品图 ' + (index + 1) }}</figcaption>
                    </figure>
                  </div>
                  <span v-else>{{ productDetail.product.has_image ? '相册暂未加载，请重新选择商品' : '商家未提供商品图片' }}</span>
                </div>
                <div class="review-fields review-product-fields">
                <div><span>所属商家</span><strong>{{ productDetail.merchant_name }}</strong></div>
                <div><span>所属店铺</span><strong>{{ productDetail.store_name }}</strong></div>
                <div><span>商品 SKU</span><strong>{{ productDetail.product.sku }}</strong></div>
                <div><span>销售价格</span><strong>{{ money(productDetail.product.price) }} / {{ productDetail.product.unit }}</strong></div>
                <div><span>库存</span><strong>{{ productDetail.product.stock_quantity }} 件</strong></div>
                <div><span>商家认证</span><strong>{{ productDetail.qualification_status === 'approved' ? '资质已通过' : '资质未通过' }}</strong></div>
                <div class="review-fields-wide"><span>产地</span><strong>{{ productDetail.product.origin_place || '未填写' }}</strong></div>
                <div class="review-fields-wide"><span>商品介绍</span><strong>{{ productDetail.product.description || '未填写' }}</strong></div>
                </div>
              </div>
              <div v-if="productDetail.product.review_note" class="qualification-callout"><strong>最近审核意见</strong><p>{{ productDetail.product.review_note }}</p></div>
              <div v-if="productEvents.length" class="product-review-events"><h3>审核及上下架记录</h3><p v-for="event in productEvents" :key="event.id">{{ new Date(event.created_at).toLocaleString('zh-CN') }} · {{ eventNames[event.action] || event.action }}<span v-if="event.note"> · {{ event.note }}</span></p></div>
              <div v-if="productDetail.product.review_status === 'pending'" class="review-decision">
                <label class="form-field"><span>商品审核意见（驳回必填，至少 5 字）</span><textarea v-model="note" maxlength="1000" rows="4" placeholder="请核实商品图、名称、售价、产地及资质是否一致。" /></label>
                <p v-if="!productImages.length || productDetail.qualification_status !== 'approved'" class="hint">
                  {{ productDetail.qualification_status !== 'approved' ? '商家资质尚未审核通过，暂不可通过商品审核。' : '商品缺少已加载的实拍图，暂不可通过审核。' }}
                </p>
                <div class="modal-actions"><button type="button" class="outline-button" :disabled="busy" @click="decideProduct('rejected')">驳回商品</button><button type="button" class="primary-button" :disabled="busy || !productImages.length || productDetail.qualification_status !== 'approved'" @click="decideProduct('approved')">确认商品通过</button></div>
              </div>
            </div>
          </section>
        </div>
      </template>
      <div v-if="!platformSession.token && error" class="alert-error" role="alert">{{ error }}</div>
      <p class="review-footnote">资质证明为敏感信息，请仅在受控环境下核验；商品审核通过后由商家自行上架。</p>
      <ActionConfirmDialog ref="confirmDialog" />
    </main>
  </div>
</template>

<style scoped>
.review-signin { display: grid; grid-template-columns: minmax(0, 1.04fr) minmax(0, 0.96fr); background: #f5f5f7; }
.review-login-visual {
  display: flex;
  flex-direction: column;
  justify-content: center;
  min-height: 560px;
  padding: clamp(28px, 5vw, 72px);
  background: linear-gradient(140deg, rgba(20, 21, 25, 0.94) 0%, rgba(42, 16, 22, 0.86) 58%, rgba(220, 36, 48, 0.52) 100%), url('/review-orchard.jpg') center/cover;
  color: #ffffff;
}
.review-brand-mark { width: 38px; height: 38px; border-radius: 11px; display: grid; place-items: center; background: linear-gradient(135deg, #eb323f 0%, #d41c2b 100%); color: #ffffff; box-shadow: 0 4px 12px rgba(220, 36, 48, 0.3); }
.review-login-visual .review-logo { display: flex; gap: 11px; align-items: center; color: #ffffff; font-size: 22px; font-weight: 800; width: max-content; }
.review-login-visual > strong { margin-top: 28px; color: #ffffff; font-size: clamp(32px, 4.2vw, 48px); line-height: 1.2; font-weight: 830; }
.review-login-visual > p { margin: 12px 0 0; font-size: 15px; color: rgba(255, 240, 242, 0.84); }
.review-signin .review-container { display: flex; flex-direction: column; justify-content: center; align-items: center; width: 100%; max-width: none; gap: 0; padding: 32px 24px; }
.review-signin .review-login { width: min(100%, 420px); background: #ffffff; border: 1px solid #ececf1; border-radius: 20px; padding: 34px 32px; margin: 0; box-shadow: 0 14px 40px rgba(15, 23, 42, 0.06); }
.platform-login-brand { display: flex; align-items: center; gap: 11px; margin-bottom: 24px; color: #1a1a1a; }
.platform-login-brand strong { display: block; font-size: 20px; font-weight: 800; line-height: 1.1; }
.platform-login-brand small { display: block; color: #8c8c8c; font-size: 11px; margin-top: 3px; }
.review-signin .review-login h1 { margin: 0 0 8px; color: #1a1a1a; font-size: 24px; }
.review-signin .review-login p { color: #666666; margin: 0 0 8px; }
.review-signin .review-login-fields { margin-top: 20px; display: grid; gap: 14px; }
.review-signin .login-label { margin: 0 0 7px; color: #33333b; font-size: 13px; }
.review-signin .login-input svg { flex: none; color: #8c8c8c; margin-right: 9px; }
.review-signin .review-login .primary-button { background: linear-gradient(100deg, #eb323f 0%, #d41c2b 100%); border-color: #d41c2b; border-radius: 999px; height: 46px; margin-top: 10px; box-shadow: 0 8px 18px rgba(220, 36, 48, 0.24); }
.merchant-signin-link { display: inline-flex; align-items: center; gap: 4px; color: #666666; font-size: 13px; }
.merchant-signin-link:hover { color: #dc2430; }
@media (max-width: 740px) { .review-signin { display: block; } .review-login-visual { min-height: 200px; } .review-signin .review-container { padding: 20px 14px; } }

.review-tabs { display: flex; margin: 0; padding: 4px; gap: 4px; background: #ffffff; border: 1px solid var(--border); border-radius: 12px; width: fit-content; max-width: 100%; }
.review-tabs button { display: flex; justify-content: center; gap: 8px; align-items: center; border: 1px solid transparent; border-radius: 9px; color: #666666; padding: 10px clamp(14px, 3vw, 34px); background: transparent; white-space: nowrap; font-size: 13px; font-weight: 700; transition: all 0.15s ease; }
.review-tabs button:hover:not(.review-tab--active) { color: #1a1a1a; background: #f5f5f7; }
.review-tabs .review-tab--active { background: linear-gradient(100deg, #eb323f 0%, #d41c2b 100%); color: #ffffff; border-color: #d41c2b; box-shadow: 0 3px 10px rgba(220, 36, 48, 0.22); }
.review-list-item .candidate-top { display: flex; justify-content: space-between; align-items: start; gap: 7px; }
.review-list-item .candidate-top strong { min-width: 0; overflow-wrap: anywhere; }
.review-list-item time { font-size: 11px; color: #8c8c8c; }
.review-list .panel-header, .review-detail .panel-header { min-height: 56px; padding: 14px 18px; background: #fafafa; }
.review-list .panel-header h2, .review-detail .panel-header h2 { margin: 0; font-size: 16px; color: #1a1a1a; }
.queue-size { background: #fff2f3; color: #dc2430; padding: 4px 10px; border-radius: 999px; font-size: 11px; font-weight: 700; white-space: nowrap; font-variant-numeric: tabular-nums; }
.review-empty { display: grid; gap: 10px; justify-items: center; }
.review-empty svg { box-sizing: content-box; padding: 11px; border-radius: 12px; background: #fff2f3; color: #dc2430; }
.review-list .review-filter { display: grid; gap: 12px; padding: 12px 16px 16px; }
.review-list .review-list-item { grid-template-columns: auto minmax(0, 1fr); align-items: start; gap: 12px; padding: 13px; }
.review-list-item--selected .candidate-icon { background: #ffe4e7; color: #dc2430 !important; }
.candidate-icon { display: grid; place-items: center; align-self: center; width: 42px; height: 42px; border-radius: 10px; background: #f5f5f7; color: #666666 !important; }
.candidate-info { display: grid; gap: 3px; color: var(--muted); min-width: 0; }
.status-options { display: flex; flex-wrap: wrap; gap: 6px; }
.status-options button { padding: 6px 11px; border: 1px solid #e2e3ea; border-radius: 999px; background: #ffffff; color: #666666; white-space: nowrap; font-size: 12px; font-weight: 650; }
.status-options button[aria-pressed='true'] { background: #fff2f3; border-color: #f7c6ca; color: #dc2430; }
.queue-search { display: flex; align-items: center; gap: 8px; min-height: 38px; min-width: 0; padding: 0 12px; border: 1px solid #e2e3ea; border-radius: 10px; background: #ffffff; color: #8c8c8c; }
.queue-search:focus-within { border-color: #dc2430; box-shadow: 0 0 0 3px rgba(220, 36, 48, 0.08); }
.queue-search input { min-width: 0; width: 100%; border: 0; background: transparent; color: #1a1a1a; font-size: 13px; outline: none; }
.review-subtitle { display: flex; align-items: center; gap: 8px; margin: 18px 0 10px; color: #1a1a1a; font-size: 15px; }
.review-subtitle::before { width: 4px; height: 15px; border-radius: 999px; background: #dc2430; content: ''; }
.review-detail .review-fields { gap: 1px; padding: 1px; border: 1px solid #ececf1; background: #ececf1; border-radius: 12px; overflow: hidden; }
.review-detail .review-fields > div { display: grid; grid-template-columns: minmax(68px, 1fr) minmax(0, 1.4fr); align-items: center; min-height: 40px; background: #ffffff; }
.review-detail .review-fields span { align-self: stretch; display: grid; align-items: center; margin: 0; padding: 8px 12px; background: #f8f8fa; color: #666666; font-size: 12px; }
.review-detail .review-fields strong { padding: 8px 12px; color: #1a1a1a; }
.evidence-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(135px, 1fr)); gap: 10px; }
.evidence-card { display: grid; justify-items: start; min-height: 104px; gap: 4px; padding: 12px; border: 1px solid #ececf1; border-radius: 12px; text-align: left; background: #fafafa; color: #1a1a1a; transition: all 0.15s ease; }
.evidence-card:hover { background: #fff2f3; border-color: #f7c6ca; color: #dc2430; }
.evidence-card svg { color: #dc2430; }
.evidence-card small { color: var(--muted); overflow-wrap: anywhere; }
.evidence-card span { font-size: 12px; font-weight: 700; color: #dc2430; }
.review-product-body { display: grid; grid-template-columns: minmax(0, 0.9fr) minmax(0, 1.3fr); align-items: start; gap: 16px; margin-top: 16px; }
.review-product-image { min-height: 140px; display: grid; place-items: center; border-radius: 12px; color: #8c8c8c; background: #f5f5f7; border: 1px solid #ececf1; overflow: hidden; }
.review-product-image span { padding: 16px; text-align: center; }
.review-product-image img { display: block; width: 100%; max-height: 240px; object-fit: contain; }
.review-product-fields { margin: 0; padding: 14px; gap: 10px; }
.review-product-fields strong { overflow-wrap: anywhere; }
.product-review-events { margin: 18px 0; background: #fafafa; border: 1px solid #ececf1; padding: 14px 18px; border-radius: 12px; }
.product-review-events p { margin: 6px 0; color: #666666; font-size: 12px; }
@media (max-width: 1120px) { .review-product-body { grid-template-columns: minmax(0, 1fr); } }
.review-gallery { display: grid; grid-template-columns: repeat(auto-fit, minmax(100px, 1fr)); gap: 9px; width: 100%; }
.review-gallery figure { margin: 0; min-width: 0; text-align: left; }
.review-gallery a { display: block; }
.review-gallery a img { display: block; width: 100%; height: 110px; object-fit: contain; background: #f5f5f7; border-radius: 8px; }
.review-gallery figcaption { margin-top: 4px; font-size: 12px; color: var(--muted); }

.invites-layout { display: grid; grid-template-columns: minmax(300px, 380px) minmax(0, 1fr); gap: 18px; align-items: start; }
@media (max-width: 1360px) { .invites-layout { grid-template-columns: minmax(0, 1fr); } }
.invite-issue-panel .panel-header, .invite-list-panel .panel-header { min-height: 56px; padding: 14px 18px; background: #fafafa; }
.invite-issue-panel .panel-header h2, .invite-list-panel .panel-header h2 { margin: 0; font-size: 16px; color: #1a1a1a; }
.invite-form { padding: 18px; display: grid; gap: 14px; }
.invite-intro { margin: 0; font-size: 13px; color: #555555; line-height: 1.6; }
.invite-intro code { padding: 1px 6px; border-radius: 6px; background: #fff2f3; color: #dc2430; font-weight: 700; }
.invite-form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.invite-submit-btn { width: 100%; justify-content: center; }
.invite-steps { margin: 0 18px 18px; padding: 14px 16px; border-radius: 12px; background: #f8f8fa; border: 1px solid #ececf1; }
.invite-steps h3 { margin: 0 0 8px; font-size: 13px; font-weight: 700; color: #1a1a1a; }
.invite-steps ol { margin: 0; padding-left: 18px; display: grid; gap: 6px; font-size: 12px; color: #666666; line-height: 1.5; }
.invite-table-wrap { overflow-x: auto; padding: 4px 18px 18px; }
.invite-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.invite-table th { text-align: left; padding: 10px 8px; color: #8c8c8c; font-size: 12px; font-weight: 600; border-bottom: 1px solid #ececf1; white-space: nowrap; }
.invite-table td { padding: 12px 8px; border-bottom: 1px solid #f2f2f6; vertical-align: middle; color: #1a1a1a; }
.invite-code-pill { display: inline-block; padding: 4px 10px; border-radius: 8px; background: #fff2f3; color: #dc2430; font-weight: 800; font-size: 13px; letter-spacing: 0.4px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
.invite-label-cell { max-width: 220px; overflow-wrap: anywhere; font-weight: 600; }
.mono-num { font-variant-numeric: tabular-nums; white-space: nowrap; color: #555555; }
.invite-row-actions { display: flex; gap: 6px; align-items: center; }
.mini-copy-btn { padding: 4px 10px; border-radius: 999px; border: 1px solid #f0b2b6; background: #fff4f5; color: #dc2430; font-size: 12px; font-weight: 600; cursor: pointer; white-space: nowrap; }
.mini-copy-btn:hover { background: #dc2430; color: #ffffff; border-color: #dc2430; }
.mini-danger-btn { padding: 4px 10px; border-radius: 999px; border: 1px solid #e2e3ea; background: #ffffff; color: #666666; font-size: 12px; font-weight: 600; cursor: pointer; white-space: nowrap; }
.mini-danger-btn:hover { border-color: #dc2430; color: #dc2430; }
</style>
