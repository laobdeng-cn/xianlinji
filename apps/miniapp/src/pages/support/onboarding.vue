<template>
  <view class="support-page onboarding-page">
    <view class="sup-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="sup-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="sup-nav-back" aria-label="返回" @tap="goBack">
          <view class="sup-back-chevron" aria-hidden="true" />
        </button>
        <text class="sup-nav-title" role="heading">商家入驻指引</text>
        <view class="sup-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="support-body with-dock">
      <!-- 顶部品牌红渐变入驻主卡 -->
      <view class="onboard-hero">
        <view class="hero-glow" aria-hidden="true" />
        <text class="hero-title">商家入驻指引</text>
        <text class="hero-lead">加入自戎贡耕，在线销售本地优质农产品</text>
        <view class="hero-tags">
          <text v-for="tag in heroTags" :key="tag" class="hero-tag">{{ tag }}</text>
        </view>
      </view>

      <!-- 入驻优势 -->
      <view class="support-card">
        <view class="support-heading">
          <text class="support-title">入驻优势</text>
        </view>
        <view class="onboarding-grid two">
          <view v-for="item in benefits" :key="item.title" class="benefit">
            <view class="benefit-icon" aria-hidden="true">
              <image class="grid-svg" :src="item.icon" mode="aspectFit" />
            </view>
            <view class="benefit-copy">
              <text class="item-title">{{ item.title }}</text>
              <text class="support-muted">{{ item.detail }}</text>
            </view>
          </view>
        </view>
      </view>

      <!-- 入驻条件 -->
      <view class="support-card">
        <view class="support-heading">
          <text class="support-title">入驻条件</text>
        </view>
        <view class="condition-list">
          <view v-for="condition in conditions" :key="condition" class="condition">
            <text class="condition-mark" aria-hidden="true">✓</text>
            <text class="condition-text">{{ condition }}</text>
          </view>
        </view>
      </view>

      <!-- 申请流程 -->
      <view class="support-card">
        <view class="support-heading">
          <text class="support-title">申请流程</text>
        </view>
        <view class="onboarding-grid two">
          <view v-for="(item, index) in process" :key="item.title" class="process-step">
            <view class="step-top">
              <text class="step-count">{{ index + 1 }}</text>
              <text class="item-title">{{ item.title }}</text>
            </view>
            <text class="support-muted">{{ item.detail }}</text>
          </view>
        </view>
      </view>

      <!-- 所需材料 -->
      <view class="support-card">
        <view class="support-heading">
          <text class="support-title">所需材料</text>
          <text class="support-muted">根据入驻类型准备</text>
        </view>
        <view class="onboarding-grid materials">
          <view v-for="item in materials" :key="item.title" class="material">
            <view class="material-icon" aria-hidden="true">
              <image class="grid-svg" :src="item.icon" mode="aspectFit" />
            </view>
            <text class="item-title">{{ item.title }}</text>
            <text class="support-muted">{{ item.detail }}</text>
          </view>
        </view>
      </view>

      <!-- 常见问题 -->
      <view class="support-card">
        <view class="support-heading">
          <text class="support-title">常见问题</text>
          <button class="support-link" @tap="openMerchantHelp">
            <text>查看更多</text>
            <text class="support-link-arrow" aria-hidden="true">›</text>
          </button>
        </view>
        <view class="faq-list">
          <view v-for="article in onboardingQuestions" :key="article.id" class="faq-item">
            <button class="faq-question" :aria-expanded="openId === article.id" @tap="openId = openId === article.id ? '' : article.id">
              <text class="faq-q-text">{{ article.title }}</text>
              <text class="faq-arrow" :class="{ opened: openId === article.id }" aria-hidden="true">›</text>
            </button>
            <view v-if="openId === article.id" class="faq-answer">
              <text v-for="line in article.steps" :key="line" class="faq-a-line">{{ line }}</text>
            </view>
          </view>
        </view>
      </view>
    </view>

    <!-- 底部固定操作栏 -->
    <view class="onboarding-footer">
      <button class="support-primary join-action" @tap="openApplication">申请入驻 / 查看进度</button>
      <!-- #ifdef MP-WEIXIN -->
      <button class="merchant-contact" open-type="contact" session-from="merchant-onboarding-help">
        <image class="contact-mini-svg" src="/static/storefront/icons/as-headset-red.svg" mode="aspectFit" aria-hidden="true" />
        <text>客服</text>
      </button>
      <!-- #endif -->
      <!-- #ifndef MP-WEIXIN -->
      <button class="merchant-contact" @tap="contactInWechat">
        <image class="contact-mini-svg" src="/static/storefront/icons/as-headset-red.svg" mode="aspectFit" aria-hidden="true" />
        <text>客服</text>
      </button>
      <!-- #endif -->
    </view>

    <!-- 入驻申请底部抽屉 -->
    <view v-if="applying" :key="applicationVersion" class="application-overlay" @tap.self="closeApplication">
      <view class="application-panel" role="dialog" aria-label="申请入驻">
        <view class="support-heading">
          <text class="support-title">申请商家入驻</text>
          <button class="close-application" aria-label="关闭入驻申请" :disabled="busy" @tap="closeApplication">×</button>
        </view>

        <text v-if="loading" class="application-copy" role="status">正在查询申请记录…</text>
        <template v-else-if="!signedIn">
          <text class="application-copy">登录后提交申请并查看审核进度。</text>
          <button class="support-primary sheet-primary" @tap="login">去登录</button>
        </template>
        <template v-else-if="policyBlocked">
          <text class="application-copy">请确认最新协议后继续办理入驻。</text>
          <button class="support-primary sheet-primary" :disabled="busy" @tap="reopenPolicyConfirmation">去确认协议</button>
        </template>
        <template v-else-if="!state">
          <text class="application-copy">暂时无法查询入驻进度，请重试。</text>
          <button class="support-primary sheet-primary" :disabled="busy" @tap="refreshApplication()">重新加载</button>
        </template>
        <template v-else>
          <view v-if="latest && latest.status !== 'draft'" class="application-status" role="status">
            <text class="item-title">{{ applicationStatuses[latest.status] }}</text>
            <text class="application-copy">{{ latest.legal_name }}</text>
            <text class="application-copy">
              {{
                latest.status === 'approved'
                  ? state.merchant_status === 'approved'
                    ? state.store_status === 'active'
                      ? '商家账号与店铺均已开通，可登录商家后台经营管理'
                      : '商家账号已开通，草稿店铺已就绪，可前往商家后台完善资料并上架商品'
                    : state.store_id
                      ? '资质审核已通过并已自动初始化草稿店铺，等待平台完成正式开通'
                      : '请联系平台完成店铺开通'
                  : latest.status === 'submitted'
                    ? '审核结果可在这里查看'
                    : '可根据审核意见修改资料后重新提交'
              }}
            </text>
            <text v-if="latest.review_note" class="application-copy">审核意见：{{ latest.review_note }}</text>
          </view>

          <template v-if="state.enabled && (!latest || latest.status === 'draft' || latest.status === 'rejected')">
            <view class="application-fields">
              <button class="application-picker" :disabled="busy" @tap="chooseEntity">
                <text class="picker-label">经营主体</text>
                <text class="picker-val">{{ entityLabels[entityIndex] }} ›</text>
              </button>
              <view class="field-item">
                <text class="field-label">主体名称</text>
                <input v-model="draft.legal_name" class="field-input" :disabled="busy" maxlength="150" placeholder="填写经营主体名称" />
              </view>
              <view v-if="draft.entity_type !== 'farmer'" class="field-item">
                <text class="field-label">登记编号</text>
                <input v-model="draft.registration_number" class="field-input" :disabled="busy" maxlength="40" placeholder="如统一社会信用代码" />
              </view>
              <view class="field-item">
                <text class="field-label">联系人</text>
                <input v-model="draft.contact_name" class="field-input" :disabled="busy" maxlength="80" placeholder="填写联系人姓名" />
              </view>
              <view class="field-item">
                <text class="field-label">联系电话</text>
                <input v-model="draft.contact_phone" class="field-input" :disabled="busy" maxlength="32" placeholder="填写联系电话" />
              </view>
              <view class="field-item">
                <text class="field-label">经营地址</text>
                <input v-model="draft.business_address" class="field-input" :disabled="busy" maxlength="255" placeholder="填写经营地址" />
              </view>
            </view>
            <button class="support-primary sheet-primary" :disabled="busy" @tap="saveDraft">
              {{ latest?.status === 'draft' ? '保存资料' : '保存草稿并上传材料' }}
            </button>
          </template>

          <template v-if="state.enabled && latest?.status === 'draft'">
            <text class="evidence-heading item-title">资质材料</text>
            <text class="application-copy">上传证件照片，每份不超过 8 MB。</text>
            <view v-for="item in requiredEvidence" :key="item.kind" class="evidence-row">
              <view class="evidence-info">
                <text class="evidence-label">{{ item.label }}</text>
                <text class="evidence-filename">{{ item.document?.original_filename || '待上传' }}</text>
              </view>
              <button
                class="evidence-action"
                :class="{ 'evidence-action--remove': !!item.document }"
                :disabled="busy"
                @tap="item.document ? removeDocument(item.document.id) : chooseEvidence(item.kind)"
              >
                {{ item.document ? '移除' : '上传' }}
              </button>
            </view>
            <button
              class="support-primary sheet-primary"
              :disabled="busy || draftChanged || !requiredEvidence.every(item => item.document)"
              @tap="submitApplication"
            >
              {{ draftChanged ? '请先保存已修改的资料' : '提交平台审核' }}
            </button>
          </template>

          <template v-if="!state.enabled || latest?.status === 'approved'">
            <text v-if="!latest" class="application-copy">
              {{ state.existing_merchant ? '已有商家账号，请在商家后台办理资质认证。' : '小程序申请暂未开放，请联系入驻客服。' }}
            </text>
            <!-- #ifdef MP-WEIXIN -->
            <button class="support-primary sheet-primary" open-type="contact" session-from="merchant-onboarding-apply">联系入驻客服</button>
            <!-- #endif -->
            <!-- #ifndef MP-WEIXIN -->
            <button class="support-primary sheet-primary" @tap="contactInWechat">联系入驻客服</button>
            <!-- #endif -->
          </template>
        </template>

        <text v-if="formError" class="application-error" role="alert">{{ formError }}</text>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref, shallowRef } from 'vue'
import { onLoad, onShow, onUnload } from '@dcloudio/uni-app'
import { ConsumerApiError, policyConfirmationRequired, token } from '@/services/consumer'
import {
  deleteEvidence,
  loadOnboarding,
  saveOnboarding,
  submitOnboarding,
  uploadEvidence,
  type EntityType,
  type EvidenceType,
  type OnboardingApplication,
  type OnboardingDraft,
  type OnboardingState,
} from '@/services/onboarding'
import { onboardingQuestions } from '@/services/support-content'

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

const heroTags = ['本地流量扶持', '运营指导', '入驻咨询']
const benefits = [
  { title: '触达本地顾客', detail: '展示农场和产地好物', icon: '/static/storefront/icons/follow-store-red.svg' },
  { title: '线上店铺经营', detail: '集中管理商品和订单', icon: '/static/storefront/icons/promo-bag-red.svg' },
  { title: '活动营销支持', detail: '商品推广、直播带货', icon: '/static/storefront/icons/follow-video-red.svg' },
  { title: '交易与售后', detail: '跟进订单和售后进度', icon: '/static/storefront/icons/help-shield-red.svg' },
]
const conditions = [
  '按经营主体和商品类目准备相应的经营资质。',
  '销售本地农产品、农副产品、地方特产及相关加工品。',
  '具备稳定供货和配送能力，能按时发货并保障商品质量。',
  '遵守平台规则，提供真实、合法、可追溯的商品信息。',
]
const process = [
  { title: '咨询开通', detail: '联系平台确认账号开通方式' },
  { title: '提交申请', detail: '填写店铺信息并上传资质' },
  { title: '平台审核', detail: '关注后台审核进度' },
  { title: '开通店铺', detail: '通过后按要求上架商品' },
]
const materials = [
  { title: '主体资料', detail: '按经营主体准备', icon: '/static/storefront/icons/inv-card-dark.svg' },
  { title: '营业执照', detail: '按主体要求提供', icon: '/static/storefront/icons/follow-store-gray.svg' },
  { title: '类目材料', detail: '按需准备许可', icon: '/static/storefront/icons/inv-receipt-dark.svg' },
]

const openId = ref('')
const applying = ref(false)
const loading = ref(false)
const applicationVersion = ref(0)
const signedIn = ref(false)
let access = ''
const busy = ref(false)
const state = ref<OnboardingState>()
const formError = ref('')
const entityTypes: EntityType[] = ['farmer', 'sole_proprietor', 'company']
const entityLabels = ['个人农户', '个体工商户', '企业']
const applicationStatuses = { submitted: '等待平台审核', approved: '资质审核通过', rejected: '需补充资料' }
const latest = computed(() => state.value?.applications[0])
const entityIndex = computed(() => entityTypes.indexOf(draft.value.entity_type))
const blankDraft = (): OnboardingDraft => ({
  entity_type: 'farmer',
  legal_name: '',
  registration_number: '',
  contact_name: '',
  contact_phone: '',
  business_address: '',
})
const draft = ref(blankDraft())
const draftSource = shallowRef<OnboardingApplication>()
const policyBlocked = ref(false)

const draftChanged = computed(() => {
  const row = draftSource.value ?? blankDraft()
  return (
    draft.value.entity_type !== row.entity_type ||
    draft.value.legal_name.trim() !== row.legal_name ||
    draft.value.contact_name.trim() !== row.contact_name ||
    draft.value.contact_phone.trim() !== row.contact_phone ||
    draft.value.business_address.trim() !== row.business_address ||
    (draft.value.entity_type !== 'farmer' && (draft.value.registration_number?.trim() || '') !== (row.registration_number || ''))
  )
})

const requiredEvidence = computed(() => {
  const farmer = latest.value?.entity_type === 'farmer'
  const items: { kind: EvidenceType; label: string }[] = [
    { kind: 'identity_proof', label: '负责人身份证明' },
    { kind: farmer ? 'agriculture_proof' : 'business_license', label: farmer ? '农业经营证明' : '营业执照' },
  ]
  for (const document of latest.value?.documents || []) {
    if (!items.some(item => item.kind === document.document_type)) {
      items.push({
        kind: document.document_type,
        label: document.document_type === 'agriculture_proof' ? '农业经营证明' : '营业执照',
      })
    }
  }
  return items.map(item => ({ ...item, document: latest.value?.documents.find(row => row.document_type === item.kind) }))
})

function setDraft(application?: OnboardingApplication) {
  draftSource.value = application
  draft.value = application
    ? {
        entity_type: application.entity_type,
        legal_name: application.legal_name,
        registration_number: application.registration_number || '',
        contact_name: application.contact_name,
        contact_phone: application.contact_phone,
        business_address: application.business_address,
      }
    : blankDraft()
}

function chooseEntity() {
  if (!canEdit() || (latest.value && latest.value.status !== 'draft' && latest.value.status !== 'rejected')) return
  const version = applicationVersion.value
  const source = state.value
  uni.showActionSheet({
    itemList: entityLabels,
    success({ tapIndex }) {
      if (!ownsApplication(version) || !canEdit() || state.value !== source) return
      const value = entityTypes[tapIndex]
      if (value) draft.value.entity_type = value
    },
  })
}

function resetApplication() {
  applicationVersion.value++
  state.value = undefined
  formError.value = ''
  loading.value = false
  busy.value = false
  policyBlocked.value = false
  setDraft()
}

function synchronizeSession() {
  const current = token()
  if (current === access) return false
  access = current
  signedIn.value = !!access
  resetApplication()
  return true
}

function ownsApplication(version: number) {
  if (!applying.value || version !== applicationVersion.value) return false
  if (!synchronizeSession()) return true
  void refreshApplication()
  return false
}

function canEdit() {
  return ownsApplication(applicationVersion.value) && !busy.value && !loading.value && !policyBlocked.value && !!state.value?.enabled
}

async function refreshApplication(preserveDraft = true) {
  synchronizeSession()
  if (!applying.value || !access || loading.value) return
  const version = applicationVersion.value
  policyBlocked.value = false
  formError.value = ''
  loading.value = true
  try {
    const result = await loadOnboarding()
    if (!ownsApplication(version)) return
    const application = result.applications[0]
    const source = draftSource.value
    const editable = result.enabled && (!application || application.status === 'draft' || application.status === 'rejected')
    const keepDraft =
      preserveDraft && editable && draftChanged.value && application?.id === source?.id && application?.status === source?.status
    state.value = result
    if (keepDraft) draftSource.value = application
    else setDraft(application)
  } catch (error) {
    if (!ownsApplication(version)) return
    state.value = undefined
    policyBlocked.value = policyConfirmationRequired(error)
  } finally {
    if (ownsApplication(version)) loading.value = false
  }
}

function openApplication() {
  applying.value = true
  void refreshApplication()
}

function closeApplication() {
  if (busy.value) return
  applying.value = false
  resetApplication()
}

function login() {
  uni.navigateTo({ url: '/pages/auth/login' })
}

function reopenPolicyConfirmation() {
  if (ownsApplication(applicationVersion.value) && policyBlocked.value && !busy.value && !loading.value) {
    uni.navigateTo({ url: '/pages/auth/login?policy=1' })
  }
}

async function updateApplication(operation: () => Promise<unknown>, evidenceReconciled?: () => boolean) {
  if (!canEdit()) return
  const version = applicationVersion.value
  busy.value = true
  formError.value = ''
  try {
    await operation()
    if (ownsApplication(version)) await refreshApplication(!!evidenceReconciled)
  } catch (error) {
    if (!ownsApplication(version)) return
    const message = error instanceof Error ? error.message : '操作暂未完成，请重试'
    policyBlocked.value = policyConfirmationRequired(error)
    const conflict = error instanceof ConsumerApiError && error.status === 409
    const uncertain = evidenceReconciled && (!(error instanceof ConsumerApiError) || error.status >= 500)
    if (conflict || uncertain) await refreshApplication()
    if (ownsApplication(version) && !(uncertain && evidenceReconciled())) formError.value = message
  } finally {
    if (ownsApplication(version)) busy.value = false
  }
}

function saveDraft() {
  if (!canEdit() || (latest.value && latest.value.status !== 'draft' && latest.value.status !== 'rejected')) return
  const fields = {
    ...draft.value,
    legal_name: draft.value.legal_name.trim(),
    contact_name: draft.value.contact_name.trim(),
    contact_phone: draft.value.contact_phone.trim(),
    business_address: draft.value.business_address.trim(),
    registration_number: draft.value.entity_type === 'farmer' ? null : draft.value.registration_number?.trim() || null,
  }
  if (
    fields.legal_name.length < 2 ||
    fields.contact_name.length < 2 ||
    fields.business_address.length < 5 ||
    !/^[0-9+()\- ]{6,32}$/.test(fields.contact_phone) ||
    (fields.entity_type !== 'farmer' && (fields.registration_number?.length || 0) < 8)
  ) {
    formError.value = '请完整填写主体名称、联系方式及经营信息。'
    return
  }
  const id = latest.value?.status === 'draft' ? latest.value.id : undefined
  void updateApplication(() => saveOnboarding(fields, id))
}

function chooseEvidence(kind: EvidenceType) {
  if (!canEdit() || latest.value?.status !== 'draft') return
  const application = latest.value
  const version = applicationVersion.value
  uni.chooseImage({
    count: 1,
    sizeType: ['compressed'],
    success(result) {
      if (!ownsApplication(version) || latest.value !== application) return
      const image = Array.isArray(result.tempFilePaths) ? result.tempFilePaths[0] : result.tempFilePaths
      if (image) {
        void updateApplication(
          () => uploadEvidence(application.id, kind, image),
          () => latest.value?.id === application.id && latest.value.documents.some(row => row.document_type === kind),
        )
      }
    },
  })
}

function removeDocument(document: string) {
  if (!canEdit() || latest.value?.status !== 'draft' || !latest.value.documents.some(row => row.id === document)) return
  const application = latest.value
  const version = applicationVersion.value
  uni.showModal({
    title: '移除资质材料',
    content: '移除后可重新上传。',
    confirmColor: '#DC2430',
    success: result => {
      if (result.confirm && ownsApplication(version) && latest.value === application) {
        void updateApplication(
          () => deleteEvidence(application.id, document),
          () => latest.value?.id === application.id && !latest.value.documents.some(row => row.id === document),
        )
      }
    },
  })
}

function submitApplication() {
  if (!canEdit() || latest.value?.status !== 'draft' || draftChanged.value || !requiredEvidence.value.every(item => item.document)) return
  const id = latest.value.id
  void updateApplication(() => submitOnboarding(id))
}

onLoad(query => {
  if (query?.from === 'inbox') openApplication()
})
onShow(() => {
  const changed = synchronizeSession()
  if (applying.value && (changed || policyBlocked.value)) void refreshApplication()
})
onUnload(() => {
  applying.value = false
  resetApplication()
})

function openMerchantHelp() {
  if (getCurrentPages().slice(-2, -1)[0]?.route === 'pages/support/help') uni.navigateBack()
  else uni.navigateTo({ url: '/pages/support/help?category=merchant' })
}

function contactInWechat() {
  uni.showToast({ title: '请在微信小程序内联系入驻客服', icon: 'none' })
}
</script>

<style scoped src="./support.css"></style>
<style scoped>
.onboard-hero {
  position: relative;
  overflow: hidden;
  padding: 20px 18px;
  border-radius: 16px;
  background: linear-gradient(135deg, #ee3b45 0%, #dc2430 56%, #be1523 100%);
  box-shadow: 0 6px 18px rgba(217, 36, 49, 0.22);
  color: #ffffff;
}

.hero-glow {
  position: absolute;
  right: -36px;
  bottom: -44px;
  width: 200px;
  height: 160px;
  border-radius: 50%;
  background: radial-gradient(circle, rgba(255, 255, 255, 0.22) 0%, rgba(255, 255, 255, 0) 70%);
  pointer-events: none;
}

.hero-title {
  position: relative;
  z-index: 1;
  display: block;
  font-size: 21px;
  font-weight: 800;
  line-height: 1.25;
}

.hero-lead {
  position: relative;
  z-index: 1;
  display: block;
  margin-top: 6px;
  color: rgba(255, 255, 255, 0.9);
  font-size: 13.5px;
  line-height: 1.45;
}

.hero-tags {
  position: relative;
  z-index: 1;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 12px;
}

.hero-tag {
  padding: 4px 10px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.2);
  border: 1px solid rgba(255, 255, 255, 0.32);
  color: #ffffff;
  font-size: 11.5px;
  font-weight: 600;
}

.onboarding-grid {
  display: grid;
  gap: 10px;
}

.onboarding-grid.two {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.onboarding-grid.materials {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.benefit {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 12px 10px;
  border-radius: 12px;
  background: #f7f7f9;
}

.benefit-icon {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  border-radius: 10px;
  background: #fff2f3;
}

.grid-svg {
  width: 18px;
  height: 18px;
}

.benefit-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.item-title {
  color: #1a1a1a;
  font-size: 13.5px;
  font-weight: 700;
  line-height: 1.3;
}

.condition-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.condition {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.condition-mark,
.step-count {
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

.condition-text {
  flex: 1;
  min-width: 0;
  color: #555555;
  font-size: 13.5px;
  line-height: 1.5;
}

.process-step {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 12px;
  border-radius: 12px;
  background: #f7f7f9;
}

.step-top {
  display: flex;
  align-items: center;
  gap: 7px;
}

.material {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 5px;
  padding: 12px 6px;
  border-radius: 12px;
  background: #f7f7f9;
  text-align: center;
}

.material-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border-radius: 50%;
  background: #ffffff;
}

.faq-list {
  display: flex;
  flex-direction: column;
}

.faq-item {
  border-top: 1px solid #f2f2f5;
}

.faq-item:first-child {
  border-top: 0;
}

.faq-question {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  min-height: 44px;
  margin: 0;
  padding: 8px 2px;
  border: 0;
  background: transparent;
  color: #1a1a1a;
  font-size: 14px;
  font-weight: 600;
  text-align: left;
}

.faq-question::after,
.merchant-contact::after,
.close-application::after,
.application-picker::after,
.evidence-action::after {
  border: 0;
}

.faq-arrow {
  flex: none;
  color: #b4b4bc;
  font-size: 18px;
  line-height: 1;
  transition: transform 0.2s ease;
}

.faq-arrow.opened {
  transform: rotate(90deg);
  color: #dc2430;
}

.faq-answer {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 0 2px 12px;
}

.faq-a-line {
  color: #666666;
  font-size: 13px;
  line-height: 1.55;
}

/* 固定底栏 */
.onboarding-footer {
  position: fixed;
  z-index: 25;
  left: 0;
  right: 0;
  bottom: 0;
  max-width: var(--ui-max-width, 760px);
  margin-inline: auto;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px calc(10px + env(safe-area-inset-bottom, 0px));
  border-top: 1px solid #efeff2;
  background: #ffffff;
}

.join-action {
  flex: 1;
  min-width: 0;
  height: 44px;
  font-size: 15px;
}

.merchant-contact {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  height: 44px;
  margin: 0;
  padding: 0 14px;
  border: 1px solid #e4959d;
  border-radius: 999px;
  background: #ffffff;
  color: #dc2430;
  font-size: 13.5px;
  font-weight: 600;
}

.contact-mini-svg {
  width: 17px;
  height: 17px;
}

/* 申请底部抽屉 */
.application-overlay {
  position: fixed;
  inset: 0;
  z-index: 40;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  background: rgba(15, 23, 42, 0.45);
}

.application-panel {
  box-sizing: border-box;
  width: 100%;
  max-width: 720px;
  max-height: 84vh;
  overflow-y: auto;
  padding: 16px 16px calc(20px + env(safe-area-inset-bottom, 0px));
  border-radius: 20px 20px 0 0;
  background: #ffffff;
}

.close-application {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  margin: 0;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: #f5f5f7;
  color: #666666;
  font-size: 18px;
  line-height: 1;
}

.sheet-primary {
  width: 100%;
  height: 44px;
  margin-top: 14px;
  font-size: 15px;
}

.application-copy {
  display: block;
  color: #666666;
  font-size: 13.5px;
  line-height: 1.55;
}

.application-status {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 12px 14px;
  margin-bottom: 12px;
  border-radius: 12px;
  background: #fff5f6;
}

.application-fields {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 10px;
}

.application-picker {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  height: 42px;
  margin: 0;
  padding: 0 12px;
  border: 1px solid #ececf1;
  border-radius: 10px;
  background: #f7f7f9;
  font-size: 14px;
}

.picker-label {
  color: #666666;
}

.picker-val {
  color: #1a1a1a;
  font-weight: 600;
}

.field-item {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.field-label {
  color: #333333;
  font-size: 13px;
  font-weight: 600;
}

.field-input {
  box-sizing: border-box;
  width: 100%;
  height: 42px;
  padding: 0 12px;
  border: 1px solid #ececf1;
  border-radius: 10px;
  background: #f7f7f9;
  color: #1a1a1a;
  font-size: 14px;
}

.evidence-heading {
  display: block;
  margin: 16px 0 4px;
}

.evidence-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 0;
  border-bottom: 1px solid #f2f2f5;
}

.evidence-info {
  flex: 1;
  min-width: 0;
}

.evidence-label {
  display: block;
  color: #1a1a1a;
  font-size: 14px;
  font-weight: 600;
}

.evidence-filename {
  display: block;
  margin-top: 2px;
  color: #8c8c8c;
  font-size: 12px;
  overflow-wrap: anywhere;
}

.evidence-action {
  flex: none;
  height: 32px;
  margin: 0;
  padding: 0 14px;
  border: 0;
  border-radius: 999px;
  background: #fff2f3;
  color: #dc2430;
  font-size: 13px;
  font-weight: 600;
}

.evidence-action--remove {
  background: #f2f3f5;
  color: #666666;
}

.application-error {
  display: block;
  margin-top: 10px;
  padding: 9px 12px;
  border-radius: 10px;
  background: #fff2f3;
  color: #dc2430;
  font-size: 13px;
  line-height: 1.45;
}
</style>
