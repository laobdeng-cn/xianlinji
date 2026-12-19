<template>
  <view class="m-login-page ui-page">
    <AccountPageHeader title="商家工作台入口" />

    <view class="m-login-body">
      <view class="hero-card">
        <image class="hero-bg" src="/static/storefront/merchant/workbench-hero.jpg" mode="aspectFill" aria-hidden="true" />
        <view class="hero-scrim" aria-hidden="true" />
        <view class="hero-inner">
          <view class="hero-badge">自戎贡耕 · 合作农场</view>
          <text class="hero-title">商家移动工作台</text>
          <text class="hero-sub">与消费者账号物理隔离 · 支持实时改价改库存、扫码核销自提与移动履约</text>
        </view>
      </view>

      <!-- 已绑定当前微信：一键免密进入 -->
      <view v-if="portalStatus?.linked && portalStatus.can_enter" class="card quick-enter-card">
        <view class="quick-head">
          <text class="quick-tag">已绑定微信</text>
          <text class="quick-role">{{ roleLabel(portalStatus.role) }}</text>
        </view>
        <text class="quick-name">{{ portalStatus.business_name }}</text>
        <text class="quick-meta">资质状态：{{ portalStatus.qualification_status === 'approved' ? '已认证通过' : '待认证' }}</text>
        <button class="primary-btn" :disabled="busy" @tap="enterBound">
          {{ busy ? '正在进入…' : '一键进入商家工作台' }}
        </button>
      </view>

      <!-- 已关联入驻申请但尚未开通/审核中 -->
      <view v-else-if="portalStatus?.linked && !portalStatus.can_enter" class="card quick-enter-card">
        <view class="quick-head">
          <text class="quick-tag">{{ portalStatus.status === 'suspended' ? '账号受限' : '入驻审核中' }}</text>
          <text class="quick-role">{{ roleLabel(portalStatus.role) }}</text>
        </view>
        <text class="quick-name">{{ portalStatus.business_name || '合作农户入驻申请' }}</text>
        <text class="quick-meta">
          {{
            portalStatus.status === 'suspended'
              ? '当前商家账号已暂停使用，请联系平台运营专员核实。'
              : portalStatus.qualification_status === 'approved'
                ? '资质已审核通过，等待平台完成正式开通后即可一键进入。'
                : '资质材料正在审核或待补充，可前往入驻进度页查看详情。'
          }}
        </text>
        <button class="primary-btn" @tap="openOnboarding">查看入驻与审核进度</button>
      </view>

      <!-- 商家账号密码登录 / 员工邀请码绑定 -->
      <view class="card form-card">
        <view class="mode-tabs">
          <button class="mode-tab" :class="{ active: loginMode === 'password' }" @tap="loginMode = 'password'; errorText = ''">
            店主账号登录
          </button>
          <button class="mode-tab" :class="{ active: loginMode === 'staff' }" @tap="loginMode = 'staff'; errorText = ''">
            员工邀请码绑定
          </button>
        </view>

        <template v-if="loginMode === 'password'">
          <text class="card-title">{{ portalStatus?.linked ? '切换其他合作商家账号' : '商家账号密码登录' }}</text>
          <text class="card-desc">请输入平台审核通过的合作商家邮箱与密码，登录凭证独立保存，不影响买家端体验。</text>

          <view class="field">
            <text class="label">商家登录邮箱</text>
            <input
              v-model="email"
              class="input"
              type="text"
              placeholder="例如 merchant@farm.com"
              :disabled="busy"
              confirm-type="next"
            />
          </view>

          <view class="field">
            <text class="label">登录密码</text>
            <input
              v-model="password"
              class="input"
              password
              placeholder="请输入商家登录密码"
              :disabled="busy"
              confirm-type="done"
              @confirm="submitLogin"
            />
          </view>

          <view v-if="consumerSignedIn" class="bind-row" @tap="bindWechat = !bindWechat">
            <view class="checkbox" :class="{ checked: bindWechat }">{{ bindWechat ? '✓' : '' }}</view>
            <text class="bind-text">绑定到当前微信账号（下次在「我的」免密一键进入）</text>
          </view>

          <text v-if="errorText" class="error-box" role="alert">{{ errorText }}</text>

          <button class="primary-btn" :disabled="busy" @tap="submitLogin">
            {{ busy ? '验证中…' : '登录商家工作台' }}
          </button>
        </template>

        <template v-else>
          <text class="card-title">员工一次性邀请码绑定</text>
          <text class="card-desc">向店铺主理人获取 24 小时有效的 STF-XXXXXX 邀请码，绑定当前微信后即可按「主播场控 / 自提核销员」角色进入工作台。</text>

          <view class="field">
            <text class="label">员工邀请码</text>
            <input
              v-model="staffCode"
              class="input code-upper"
              maxlength="24"
              placeholder="请输入 STF-XXXXXX"
              :disabled="busy"
              confirm-type="done"
              @confirm="submitStaffInvite"
            />
          </view>

          <text v-if="errorText" class="error-box" role="alert">{{ errorText }}</text>

          <button v-if="!consumerSignedIn" class="primary-btn" @tap="goConsumerLogin">
            先登录微信账号再绑定员工码
          </button>
          <button v-else class="primary-btn" :disabled="busy || !staffCode.trim()" @tap="submitStaffInvite">
            {{ busy ? '核验中…' : '核验邀请码并进入工作台' }}
          </button>
        </template>
      </view>

      <!-- 定向受邀合作农户入驻入口（严格凭平台邀请码进入） -->
      <view class="invite-onb-card" @tap="openOnboarding">
        <view class="invite-onb-copy">
          <text class="invite-onb-title">受邀合作农户 / 基地入驻</text>
          <text class="invite-onb-sub">凭平台签发的定向入驻码（MCH-XXXXXX）在手机端提交资质</text>
        </view>
        <text class="invite-onb-cta">凭码入驻 ›</text>
      </view>

      <view class="tips-card">
        <text class="tips-title">账号隔离说明</text>
        <text class="tips-line">1. 商家端与消费者端采用完全独立的登录令牌与权限校验，互不串权。</text>
        <text class="tips-line">2. 仅平台定向审核通过的合作农场可登录工作台，随时可一键切回买家模式。</text>
        <text class="tips-line">3. 复杂批量配置与财务对账请使用电脑端商家中心。</text>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import { isLoggedIn } from '@/services/consumer'
import {
  acceptMerchantStaffInvite,
  bindAndEnterMerchantPortal,
  enterLinkedMerchantPortal,
  fetchMerchantPortalStatus,
  hasMerchantSession,
  loginMerchantDirect,
  type MerchantPortalStatus,
} from '@/services/merchant'

const consumerSignedIn = ref(isLoggedIn())
const portalStatus = ref<MerchantPortalStatus | null>(null)
const loginMode = ref<'password' | 'staff'>('password')
const email = ref('')
const password = ref('')
const staffCode = ref('')
const bindWechat = ref(true)
const busy = ref(false)
const errorText = ref('')

function roleLabel(role: string | null | undefined) {
  if (role === 'host') return '主播场控'
  if (role === 'verifier') return '自提核销员'
  return '店铺主理人'
}

function goWorkbench() {
  uni.redirectTo({ url: '/pages/merchant/index' })
}
function goConsumerLogin() {
  uni.navigateTo({ url: '/pages/auth/login' })
}
function openOnboarding() {
  uni.navigateTo({ url: '/pages/merchant/onboarding' })
}
async function submitStaffInvite() {
  if (busy.value || !staffCode.value.trim()) return
  busy.value = true
  errorText.value = ''
  try {
    const res = await acceptMerchantStaffInvite(staffCode.value)
    uni.showToast({ title: `已按${roleLabel(res.role)}绑定进入`, icon: 'success' })
    goWorkbench()
  } catch (err) {
    errorText.value = err instanceof Error ? err.message : '员工邀请码核验失败'
  } finally {
    busy.value = false
  }
}

async function loadStatus() {
  consumerSignedIn.value = isLoggedIn()
  if (hasMerchantSession()) {
    return goWorkbench()
  }
  if (!consumerSignedIn.value) {
    portalStatus.value = null
    return
  }
  try {
    portalStatus.value = await fetchMerchantPortalStatus()
  } catch {
    portalStatus.value = null
  }
}

async function enterBound() {
  if (busy.value) return
  busy.value = true
  errorText.value = ''
  try {
    await enterLinkedMerchantPortal()
    goWorkbench()
  } catch (err) {
    errorText.value = err instanceof Error ? err.message : '进入商家工作台失败'
  } finally {
    busy.value = false
  }
}

async function submitLogin() {
  if (busy.value) return
  if (!email.value.trim() || !password.value) {
    errorText.value = '请输入商家登录邮箱和密码'
    return
  }
  busy.value = true
  errorText.value = ''
  try {
    if (consumerSignedIn.value && bindWechat.value) {
      await bindAndEnterMerchantPortal(email.value, password.value, true)
    } else {
      await loginMerchantDirect(email.value, password.value)
    }
    uni.showToast({ title: '已进入商家工作台', icon: 'success' })
    goWorkbench()
  } catch (err) {
    errorText.value = err instanceof Error ? err.message : '商家登录失败，请检查账号密码'
  } finally {
    busy.value = false
  }
}

onShow(() => {
  void loadStatus()
})
</script>

<style scoped>
.m-login-page {
  min-height: 100vh;
  background: #f5f5f7;
  padding-bottom: calc(32px + env(safe-area-inset-bottom, 0px));
}
.m-login-body {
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
  opacity: 0.78;
}
.hero-scrim {
  position: absolute;
  inset: 0;
  background: linear-gradient(90deg, rgba(23, 20, 17, 0.94) 0%, rgba(23, 20, 17, 0.76) 58%, rgba(23, 20, 17, 0.24) 100%);
}
.hero-inner {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: 7px;
  max-width: 74%;
}
.hero-badge {
  align-self: flex-start;
  padding: 3px 10px;
  border-radius: 999px;
  background: rgba(243, 212, 140, 0.16);
  border: 1px solid rgba(243, 212, 140, 0.32);
  color: #f3d48c;
  font-size: 11px;
  font-weight: 700;
}
.hero-title {
  font-size: 20px;
  font-weight: 800;
  color: #fff8ed;
}
.hero-sub {
  font-size: 12.5px;
  color: rgba(248, 241, 229, 0.78);
  line-height: 1.5;
}
.card {
  background: #ffffff;
  border-radius: 16px;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.025);
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.quick-enter-card {
  border: 1px solid rgba(220, 36, 48, 0.16);
  background: linear-gradient(180deg, #fff6f7 0%, #ffffff 55%);
}
.quick-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.quick-tag {
  padding: 2px 9px;
  border-radius: 999px;
  background: #231e18;
  color: #f3d48c;
  font-size: 11px;
  font-weight: 700;
}
.quick-role {
  font-size: 12px;
  color: #dc2430;
  font-weight: 600;
}
.quick-name {
  font-size: 17px;
  font-weight: 800;
  color: #18181b;
}
.quick-meta {
  font-size: 12.5px;
  color: #52525b;
}
.card-title {
  font-size: 16px;
  font-weight: 800;
  color: #18181b;
}
.card-desc {
  font-size: 12px;
  color: #71717a;
  line-height: 1.45;
}
.field {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.label {
  font-size: 12.5px;
  font-weight: 600;
  color: #3f3f46;
}
.input {
  height: 42px;
  padding: 0 12px;
  border-radius: 10px;
  background: #f4f4f5;
  font-size: 14px;
  color: #18181b;
}
.bind-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 0;
}
.checkbox {
  width: 18px;
  height: 18px;
  border-radius: 5px;
  border: 1.5px solid #a1a1aa;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 800;
  color: #ffffff;
  flex: none;
}
.checkbox.checked {
  background: #dc2430;
  border-color: #dc2430;
}
.bind-text {
  font-size: 12.5px;
  color: #3f3f46;
  line-height: 1.4;
}
.error-box {
  padding: 8px 10px;
  border-radius: 8px;
  background: #fef2f2;
  color: #b91c1c;
  font-size: 12.5px;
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
.primary-btn::after {
  border: 0;
}
.tips-card {
  padding: 14px 16px;
  border-radius: 16px;
  background: #ffffff;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.025);
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.tips-title {
  font-size: 12.5px;
  font-weight: 700;
  color: #3f3f46;
  margin-bottom: 2px;
}
.tips-line {
  font-size: 11.5px;
  color: #71717a;
  line-height: 1.5;
}
.mode-tabs {
  display: flex;
  gap: 8px;
  margin-bottom: 4px;
}
.mode-tab {
  margin: 0;
  flex: 1;
  height: 34px;
  line-height: 32px;
  border-radius: 999px;
  background: #f6f7f9;
  border: 1px solid #ececf0;
  color: #666666;
  font-size: 12.5px;
  font-weight: 600;
}
.mode-tab.active {
  background: #fff4f5;
  border-color: #dc2430;
  color: #dc2430;
  font-weight: 700;
}
.mode-tab::after {
  border: 0;
}
.code-upper {
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}
.invite-onb-card {
  padding: 14px 16px;
  border-radius: 16px;
  background: #ffffff;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.025);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  cursor: pointer;
}
.invite-onb-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.invite-onb-title {
  font-size: 14px;
  font-weight: 700;
  color: #1a1a1a;
}
.invite-onb-sub {
  font-size: 11.5px;
  color: #8c8c8c;
}
.invite-onb-cta {
  flex: none;
  font-size: 12.5px;
  font-weight: 700;
  color: #dc2430;
}
</style>
