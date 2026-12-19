<template>
  <view class="m-onb-page ui-page">
    <AccountPageHeader title="受邀合作农户入驻" />

    <view class="m-body">
      <view class="hero-card">
        <image class="hero-bg" src="/static/storefront/merchant/workbench-hero.jpg" mode="aspectFill" aria-hidden="true" />
        <view class="hero-scrim" aria-hidden="true" />
        <view class="hero-inner">
          <text class="hero-badge">自戎贡耕 · 定向邀请入驻</text>
          <text class="hero-title">合作农户 / 基地入驻通道</text>
          <text class="hero-sub">仅限平台定向邀请的优质本地农场与基地，不对外公开开放；审核通过即可免密开通商家工作台。</text>
        </view>
      </view>

      <!-- 未登录消费者微信账号 -->
      <view v-if="!consumerSignedIn" class="surface-card center-card">
        <text class="card-title">请先登录微信账号</text>
        <text class="card-sub">入驻资质将绑定至您当前的微信账号，方便审核通过后一键进入商家工作台。</text>
        <button class="primary-btn" @tap="goConsumerLogin">前往登录</button>
      </view>

      <!-- 加载中占位 -->
      <view v-else-if="loading && !state" class="surface-card center-card">
        <text class="card-sub">正在读取入驻进度…</text>
      </view>

      <!-- 已审核通过且正式开通 -->
      <view v-else-if="state?.merchant_status === 'approved'" class="surface-card center-card">
        <text class="status-badge approved">已通过审核并开通</text>
        <text class="card-title">您的合作商家账号已就绪</text>
        <text class="card-sub">可在「我的 → 商家工作台」一键进入，随时管理商品、开播和核销自提。</text>
        <button class="primary-btn" @tap="goMerchantLogin">前往商家工作台</button>
      </view>

      <!-- 尚未解锁：输入平台定向入驻邀请码 MCH-XXXXXX -->
      <view v-else-if="!state?.enabled && !state?.invited" class="surface-card">
        <text class="card-title">第一步：输入平台定向入驻邀请码</text>
        <text class="card-sub">请输入自戎贡耕运营专员签发的 MCH-XXXXXX 定向邀请码以开启手机端资质提交通道。</text>
        <input
          v-model="inviteCode"
          class="text-input code-input"
          maxlength="24"
          placeholder="请输入邀请码（如 MCH-8K2P9Q）"
          :disabled="busy"
        />
        <text v-if="errorText" class="err-box">{{ errorText }}</text>
        <button class="primary-btn" :disabled="busy || !inviteCode.trim()" @tap="unlockInvite">
          {{ busy ? '核验中…' : '校验邀请码并开启入驻' }}
        </button>
      </view>

      <!-- 已提交待审核 -->
      <view v-else-if="latestApp?.status === 'submitted'" class="surface-card center-card">
        <text class="status-badge pending">资质审核中</text>
        <text class="card-title">{{ latestApp.legal_name }}</text>
        <text class="card-sub">您的入驻材料已提交至自戎贡耕平台审核团队，审核结果将通过站内消息通知。</text>
        <button class="outline-btn" @tap="loadState">刷新审核进度</button>
      </view>

      <!-- 资质审核通过但待平台正式开通 -->
      <view v-else-if="latestApp?.status === 'approved'" class="surface-card center-card">
        <text class="status-badge approved">资质已通过 · 待开通门店</text>
        <text class="card-title">{{ latestApp.legal_name }}</text>
        <text class="card-sub">资质审核已通过，平台正在为您激活合作店铺，开通后即可登录商家工作台。</text>
        <button class="outline-btn" @tap="loadState">刷新开通状态</button>
      </view>

      <!-- 已解锁：填写主体信息并拍照上传资质证明 -->
      <template v-else>
        <view v-if="latestApp?.status === 'rejected'" class="reject-banner">
          <text class="reject-title">上次审核未通过</text>
          <text class="reject-note">{{ latestApp.review_note || '请核对材料清晰度后重新提交' }}</text>
        </view>

        <!-- 草稿尚未创建：填写主体信息 -->
        <view v-if="!draftApp" class="surface-card">
          <text class="card-title">填写合作主体信息</text>

          <view class="field-row">
            <text class="field-label">经营主体类型</text>
            <view class="entity-chips">
              <button
                v-for="opt in entityTypes"
                :key="opt.key"
                class="entity-chip"
                :class="{ active: entityType === opt.key }"
                @tap="entityType = opt.key"
              >
                {{ opt.label }}
              </button>
            </view>
          </view>

          <view class="field-row">
            <text class="field-label">农场 / 主体名称</text>
            <input v-model="legalName" class="text-input" placeholder="如：宜宾翠屏青禾生态家庭农场" />
          </view>
          <view class="field-row">
            <text class="field-label">负责人姓名</text>
            <input v-model="contactName" class="text-input" placeholder="请输入真实姓名" />
          </view>
          <view class="field-row">
            <text class="field-label">联系电话</text>
            <input v-model="contactPhone" class="text-input" placeholder="如：13800138000" />
          </view>
          <view class="field-row">
            <text class="field-label">产地 / 经营详细地址</text>
            <input v-model="businessAddress" class="text-input" placeholder="省市区 + 乡镇村社或详细门牌" />
          </view>

          <text v-if="errorText" class="err-box">{{ errorText }}</text>

          <button class="primary-btn" :disabled="busy" @tap="saveDraft">
            {{ busy ? '保存中…' : '保存主体信息，下一步上传证明' }}
          </button>
        </view>

        <!-- 已有草稿：手机拍照/相册上传资质证明并提交审核 -->
        <view v-else class="surface-card">
          <text class="card-title">上传资质证明照片（{{ draftApp.legal_name }}）</text>
          <text class="card-sub">证明材料仅存放在平台私有加密目录，仅供资质审核员人工核验，绝不对外公开。</text>

          <view v-for="docSlot in requiredDocSlots" :key="docSlot.type" class="doc-row">
            <view class="doc-copy">
              <text class="doc-name">{{ docSlot.label }}</text>
              <text class="doc-state" :class="{ ok: hasDoc(docSlot.type) }">
                {{ hasDoc(docSlot.type) ? '已上传 ✓' : '必传 · 支持拍照或相册选图' }}
              </text>
            </view>
            <button
              class="pill-outline"
              :disabled="uploadingType === docSlot.type"
              @tap="pickAndUploadDoc(docSlot.type)"
            >
              {{ uploadingType === docSlot.type ? '上传中…' : hasDoc(docSlot.type) ? '重新上传' : '拍照上传' }}
            </button>
          </view>

          <text v-if="errorText" class="err-box">{{ errorText }}</text>

          <button class="primary-btn" :disabled="busy || !allDocsReady" @tap="submitFinal">
            {{ busy ? '提交中…' : '提交平台人工审核' }}
          </button>
        </view>
      </template>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import { isLoggedIn } from '@/services/consumer'
import {
  createConsumerOnboardingApp,
  deleteConsumerOnboardingDoc,
  fetchConsumerOnboardingState,
  submitConsumerOnboardingApp,
  unlockConsumerOnboardingInvite,
  uploadConsumerOnboardingDoc,
  type ConsumerOnboardingApp,
  type ConsumerOnboardingState,
} from '@/services/merchant'

const entityTypes: { key: 'farmer' | 'individual' | 'company'; label: string }[] = [
  { key: 'farmer', label: '农户 / 家庭农场' },
  { key: 'individual', label: '个体工商户' },
  { key: 'company', label: '合作社 / 企业' },
]

const consumerSignedIn = ref(isLoggedIn())
const loading = ref(false)
const state = ref<ConsumerOnboardingState | null>(null)
const inviteCode = ref('')
const entityType = ref<'farmer' | 'individual' | 'company'>('farmer')
const legalName = ref('')
const contactName = ref('')
const contactPhone = ref('')
const businessAddress = ref('')
const busy = ref(false)
const uploadingType = ref('')
const errorText = ref('')

const latestApp = computed<ConsumerOnboardingApp | null>(() => state.value?.applications?.[0] || null)
const draftApp = computed<ConsumerOnboardingApp | null>(
  () => state.value?.applications?.find(a => a.status === 'draft') || null,
)

type DocSlot = { type: 'identity_proof' | 'agriculture_proof' | 'business_license'; label: string }

const requiredDocSlots = computed<DocSlot[]>(() => {
  const ent = draftApp.value?.entity_type || entityType.value
  if (ent === 'farmer') {
    return [
      { type: 'identity_proof' as const, label: '负责人身份证正反面照片' },
      { type: 'agriculture_proof' as const, label: '产地证明 / 土地承包或合作社证明' },
    ]
  }
  return [
    { type: 'identity_proof' as const, label: '法人 / 负责人身份证照片' },
    { type: 'business_license' as const, label: '营业执照高清照片' },
  ]
})

function hasDoc(type: string) {
  return Boolean(draftApp.value?.documents?.some(d => d.document_type === type))
}

const allDocsReady = computed(() => requiredDocSlots.value.every(slot => hasDoc(slot.type)))

async function loadState() {
  consumerSignedIn.value = isLoggedIn()
  if (!consumerSignedIn.value) {
    state.value = null
    return
  }
  loading.value = true
  try {
    state.value = await fetchConsumerOnboardingState()
  } catch (err) {
    errorText.value = err instanceof Error ? err.message : '读取入驻状态失败'
  } finally {
    loading.value = false
  }
}

function goConsumerLogin() {
  uni.navigateTo({ url: '/pages/auth/login' })
}

function goMerchantLogin() {
  uni.redirectTo({ url: '/pages/merchant/login' })
}

async function unlockInvite() {
  if (busy.value || !inviteCode.value.trim()) return
  busy.value = true
  errorText.value = ''
  try {
    await unlockConsumerOnboardingInvite(inviteCode.value)
    uni.showToast({ title: '邀请码核验通过，请填写主体资料', icon: 'success' })
    await loadState()
  } catch (err) {
    errorText.value = err instanceof Error ? err.message : '邀请码核验失败'
  } finally {
    busy.value = false
  }
}

async function saveDraft() {
  if (busy.value) return
  if (!legalName.value.trim() || !contactName.value.trim() || !contactPhone.value.trim() || !businessAddress.value.trim()) {
    errorText.value = '请完整填写农场名称、联系人、电话和产地地址'
    return
  }
  busy.value = true
  errorText.value = ''
  try {
    await createConsumerOnboardingApp({
      entity_type: entityType.value,
      legal_name: legalName.value.trim(),
      contact_name: contactName.value.trim(),
      contact_phone: contactPhone.value.trim(),
      business_address: businessAddress.value.trim(),
    })
    uni.showToast({ title: '已保存草稿，请上传证明照片', icon: 'success' })
    await loadState()
  } catch (err) {
    errorText.value = err instanceof Error ? err.message : '保存资料失败'
  } finally {
    busy.value = false
  }
}

function pickAndUploadDoc(docType: 'identity_proof' | 'agriculture_proof' | 'business_license') {
  if (!draftApp.value || uploadingType.value) return
  const appId = draftApp.value.id
  uni.chooseImage({
    count: 1,
    sizeType: ['compressed'],
    sourceType: ['camera', 'album'],
    success: async res => {
      const filePath = res.tempFilePaths?.[0]
      if (!filePath) return
      uploadingType.value = docType
      errorText.value = ''
      try {
        const existing = draftApp.value?.documents?.find(d => d.document_type === docType)
        if (existing) {
          await deleteConsumerOnboardingDoc(appId, existing.id)
        }
        await uploadConsumerOnboardingDoc(appId, docType, filePath)
        uni.showToast({ title: existing ? '证明材料已替换上传' : '证明材料已上传', icon: 'success' })
        await loadState()
      } catch (err) {
        errorText.value = err instanceof Error ? err.message : '上传失败'
      } finally {
        uploadingType.value = ''
      }
    },
  })
}

async function submitFinal() {
  if (!draftApp.value || busy.value) return
  busy.value = true
  errorText.value = ''
  try {
    await submitConsumerOnboardingApp(draftApp.value.id)
    uni.showToast({ title: '已提交平台审核', icon: 'success' })
    await loadState()
  } catch (err) {
    errorText.value = err instanceof Error ? err.message : '提交审核失败'
  } finally {
    busy.value = false
  }
}

onShow(() => {
  void loadState()
})
</script>

<style scoped>
.m-onb-page {
  min-height: 100vh;
  background: #f5f5f7;
  padding-bottom: calc(36px + env(safe-area-inset-bottom, 0px));
}
.m-body {
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.hero-card {
  position: relative;
  overflow: hidden;
  padding: 20px 18px;
  border-radius: 16px;
  background: linear-gradient(135deg, #27221c 0%, #171411 100%);
  border: 1px solid rgba(243, 212, 140, 0.24);
  box-shadow: 0 8px 22px rgba(20, 16, 12, 0.14);
  color: #ffffff;
}
.hero-bg {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  opacity: 0.72;
}
.hero-scrim {
  position: absolute;
  inset: 0;
  background: linear-gradient(95deg, rgba(23, 20, 17, 0.94) 0%, rgba(23, 20, 17, 0.78) 58%, rgba(23, 20, 17, 0.28) 100%);
}
.hero-inner {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-width: 78%;
}
.hero-badge {
  align-self: flex-start;
  padding: 2px 9px;
  border-radius: 999px;
  background: rgba(243, 212, 140, 0.16);
  color: #f3d48c;
  font-size: 11px;
  font-weight: 700;
}
.hero-title {
  font-size: 19px;
  font-weight: 800;
  color: #fff8ed;
}
.hero-sub {
  font-size: 12px;
  color: rgba(248, 241, 229, 0.78);
  line-height: 1.5;
}
.surface-card {
  background: #ffffff;
  border-radius: 16px;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.025);
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 11px;
}
.center-card {
  align-items: center;
  text-align: center;
  padding: 24px 18px;
}
.card-title {
  font-size: 15.5px;
  font-weight: 800;
  color: #1a1a1a;
}
.card-sub {
  font-size: 12.5px;
  color: #8c8c8c;
  line-height: 1.5;
}
.status-badge {
  padding: 3px 12px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 700;
}
.status-badge.approved {
  background: #ecfdf5;
  color: #15803d;
}
.status-badge.pending {
  background: #fffbeb;
  color: #b45309;
}
.reject-banner {
  padding: 12px 14px;
  border-radius: 12px;
  background: #fef2f2;
  border: 1px solid rgba(220, 36, 48, 0.2);
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.reject-title {
  font-size: 13px;
  font-weight: 700;
  color: #b91c1c;
}
.reject-note {
  font-size: 12px;
  color: #7f1d1d;
}
.field-row {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.field-label {
  font-size: 12.5px;
  font-weight: 700;
  color: #333333;
}
.text-input {
  height: 42px;
  padding: 0 12px;
  border-radius: 10px;
  background: #f6f7f9;
  font-size: 14px;
}
.code-input {
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}
.entity-chips {
  display: flex;
  gap: 6px;
}
.entity-chip {
  margin: 0;
  flex: 1;
  height: 34px;
  line-height: 32px;
  padding: 0 6px;
  border-radius: 10px;
  background: #f6f7f9;
  border: 1px solid #ececf0;
  color: #555555;
  font-size: 11.5px;
  font-weight: 600;
}
.entity-chip.active {
  background: #fff4f5;
  border-color: #dc2430;
  color: #dc2430;
}
.doc-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 12px;
  background: #f6f7f9;
}
.doc-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.doc-name {
  font-size: 13.5px;
  font-weight: 700;
  color: #1a1a1a;
}
.doc-state {
  font-size: 11.5px;
  color: #8c8c8c;
}
.doc-state.ok {
  color: #15803d;
  font-weight: 600;
}
.pill-outline {
  margin: 0;
  flex: none;
  height: 30px;
  line-height: 28px;
  padding: 0 12px;
  border-radius: 999px;
  border: 1px solid #e56870;
  background: #fff4f5;
  color: #dc2430;
  font-size: 12px;
  font-weight: 700;
}
.err-box {
  padding: 8px 10px;
  border-radius: 8px;
  background: #fef2f2;
  color: #b91c1c;
  font-size: 12px;
}
.primary-btn {
  margin: 4px 0 0;
  width: 100%;
  height: 44px;
  line-height: 44px;
  border-radius: 999px;
  background: linear-gradient(90deg, #e83844 0%, #d92431 100%);
  color: #ffffff;
  font-size: 15px;
  font-weight: 700;
}
.outline-btn {
  margin: 4px 0 0;
  width: 100%;
  height: 40px;
  line-height: 38px;
  border-radius: 999px;
  border: 1px solid #d5d6da;
  background: #ffffff;
  color: #333333;
  font-size: 14px;
  font-weight: 600;
}
.entity-chip::after,
.pill-outline::after,
.primary-btn::after,
.outline-btn::after {
  border: 0;
}
</style>
