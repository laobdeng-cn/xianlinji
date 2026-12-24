<template>
  <view class="login-page" :class="{ 'purchase-login': !!purchase || confirmingPolicies }">
    <view class="auth-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="auth-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="auth-nav-back" aria-label="返回" @tap="handleBack">
          <view class="auth-back-chevron" aria-hidden="true" />
        </button>
        <view class="auth-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="login-body">
      <view class="brand">
        <view class="brand-badge" aria-hidden="true">
          <image class="brand-sprout" :src="loginArt + 'auth-sprout.png'" mode="aspectFit" />
        </view>
        <text class="brand-name">自戎贡耕</text>
        <text class="brand-slogan">本地农产直供 · 更快更近到家</text>
      </view>

      <view class="login-card">
        <view v-if="purchase || confirmingPolicies" class="purchase-context">
          <text class="purchase-title">{{ confirmingPolicies ? '请确认当前协议' : sessionExpired ? '登录已过期' : '登录后继续下单' }}</text>
          <text class="purchase-note">{{ confirmingPolicies ? '请阅读当前生效的协议及隐私指引，确认后可继续使用。' : '已保留所选商品和数量，登录后将重新核对价格和库存。' }}</text>
        </view>

        <view v-if="!confirmingPolicies && method !== 'test'" class="login-tabs" role="tablist" aria-label="登录方式">
          <button
            class="login-tab"
            :class="{ active: method === 'wechat' }"
            role="tab"
            :aria-selected="method === 'wechat'"
            :disabled="!!signingIn"
            @tap="setMethod('wechat')"
          >
            <image class="tab-icon" :src="loginArt + 'auth-wechat-outline.png'" mode="aspectFit" aria-hidden="true" />
            <text class="tab-text">微信快捷登录</text>
          </button>
          <button
            class="login-tab"
            :class="{ active: method === 'phone' }"
            role="tab"
            :aria-selected="method === 'phone'"
            :disabled="!!signingIn"
            @tap="setMethod('phone')"
          >
            <image class="tab-icon tab-icon--phone" :src="loginArt + 'auth-phone-outline.png'" mode="aspectFit" aria-hidden="true" />
            <text class="tab-text">手机号登录</text>
          </button>
        </view>

        <!-- 微信快捷登录 / 协议确认 -->
        <view v-if="confirmingPolicies || method === 'wechat'" class="wechat-panel">
          <text v-if="!purchase && !confirmingPolicies" class="wechat-hint">授权微信账号，快速同步订单与收货地址</text>

          <button
            class="login-submit"
            :disabled="!!signingIn || policyLoading || !!policyNotice"
            @tap="confirmingPolicies ? confirmPolicies() : signIn('wechat')"
          >
            <image v-if="!confirmingPolicies" class="submit-icon" :src="loginArt + 'auth-wechat-white.png'" mode="aspectFit" aria-hidden="true" />
            <text class="submit-label">{{ signingIn ? '正在处理…' : confirmingPolicies ? '同意并继续' : '微信一键登录' }}</text>
          </button>

          <view v-if="policyLoading" class="policy-note" role="status">
            <text>正在读取协议版本…</text>
          </view>
          <view v-else-if="policyNotice" class="policy-note" role="status">
            <text>{{ policyNotice }}</text>
            <button class="feedback-action" @tap="reloadPolicies">重新加载</button>
          </view>
          <view v-else class="login-consent">
            <button
              class="consent-check"
              role="checkbox"
              aria-label="我已阅读并同意当前协议及隐私指引"
              :aria-checked="agreed"
              :disabled="!!signingIn"
              @tap="toggleConsent"
            >
              <view class="consent-circle" :class="{ checked: agreed }" aria-hidden="true" />
              <text class="consent-text">我已阅读并同意</text>
            </button>
            <view class="consent-links">
              <template v-for="(document, idx) in policyDocuments" :key="document.kind">
                <text v-if="idx > 0" class="consent-join">和</text>
                <button class="policy-link" @tap="openPolicy(document.kind, document.version === 'preview' ? undefined : document.version)">
                  《{{ document.kind === 'terms' ? '用户协议' : '隐私指引' }}》
                </button>
              </template>
            </view>
          </view>
          <text v-if="consentError" class="consent-error" role="alert">请先勾选同意当前协议及隐私指引</text>
        </view>

        <!-- 手机号登录 -->
        <view v-else-if="method === 'phone'" class="phone-panel">
          <text v-if="phoneAvailable === undefined && !phoneUnavailable" class="phone-state" role="status">正在检查手机号登录…</text>
          <template v-else-if="!phoneAvailable">
            <text class="phone-state" role="status">{{ phoneUnavailable ? '暂时无法检查手机号服务' : '手机号登录暂未开通' }}</text>
            <button v-if="phoneUnavailable" class="secondary-pill" @tap="loadPhoneAvailability">重新检查</button>
            <button class="login-submit" @tap="setMethod('wechat')">
              <text class="submit-label">切换微信登录</text>
            </button>
          </template>
          <template v-else>
            <text class="panel-hint">使用已绑定的手机号登录自戎贡耕</text>
            <view class="login-field">
              <image class="field-icon" :src="loginArt + 'auth-phone-outline.png'" mode="aspectFit" aria-hidden="true" />
              <input
                v-model="phone"
                class="field-input"
                type="number"
                maxlength="11"
                :disabled="!!signingIn || sendingCode"
                aria-label="手机号"
                placeholder="请输入已绑定的手机号"
                placeholder-class="login-placeholder"
              />
            </view>
            <view class="login-field">
              <image class="field-icon" :src="loginArt + 'auth-benefit-shield.png'" mode="aspectFit" aria-hidden="true" />
              <input
                v-model="phoneCode"
                class="field-input"
                type="number"
                maxlength="6"
                :disabled="!!signingIn"
                aria-label="短信验证码"
                placeholder="请输入 6 位验证码"
                placeholder-class="login-placeholder"
                @confirm="signIn('phone')"
              />
              <button class="sms-action" :disabled="sendingCode || !!signingIn || phoneDelay > 0" @tap="sendLoginCode">
                {{ phoneDelay ? phoneDelay + ' 秒后重试' : sendingCode ? '发送中…' : '获取验证码' }}
              </button>
            </view>
            <button class="login-submit" :disabled="!!signingIn || sendingCode || !phoneChallenge" @tap="signIn('phone')">
              <text class="submit-label">{{ signingIn === 'phone' ? '正在登录…' : '手机号登录' }}</text>
            </button>
          </template>
        </view>

        <!-- 本地开发者 / 远程演练测试登录 -->
        <view v-else class="test-panel">
          <view class="test-heading">
            <view class="test-avatar">
              <image class="test-avatar-icon" :src="loginArt + 'auth-user-outline.png'" mode="aspectFit" aria-hidden="true" />
            </view>
            <view class="test-copy">
              <text class="test-title">{{ passcodeRequired ? '开发测试登录' : oneClickTestLogin ? '演练消费者' : '本地测试账号' }}</text>
              <text class="test-note">{{ passcodeRequired ? '输入临时测试口令，登录演练消费者账号' : oneClickTestLogin ? '体验订单、菜篮子和收货地址' : '使用本机创建的测试邮箱和密码' }}</text>
            </view>
          </view>
          <view v-if="passcodeRequired" class="login-field">
            <image class="field-icon" :src="loginArt + 'auth-benefit-shield.png'" mode="aspectFit" aria-hidden="true" />
            <input
              v-model="previewPasscode"
              class="field-input"
              password
              :disabled="!!signingIn"
              maxlength="64"
              aria-label="测试口令"
              placeholder="请输入临时测试口令"
              placeholder-class="login-placeholder"
              confirm-type="go"
              @confirm="signIn('test')"
            />
          </view>
          <template v-else-if="!oneClickTestLogin">
            <view class="login-field">
              <image class="field-icon" :src="loginArt + 'auth-user-outline.png'" mode="aspectFit" aria-hidden="true" />
              <input
                v-model="email"
                class="field-input"
                :disabled="!!signingIn"
                :maxlength="255"
                aria-label="测试消费者邮箱"
                placeholder="请输入测试邮箱"
                placeholder-class="login-placeholder"
              />
            </view>
            <view class="login-field">
              <image class="field-icon" :src="loginArt + 'auth-benefit-shield.png'" mode="aspectFit" aria-hidden="true" />
              <input
                v-model="password"
                class="field-input"
                password
                :disabled="!!signingIn"
                aria-label="测试消费者密码"
                placeholder="请输入测试密码"
                placeholder-class="login-placeholder"
                confirm-type="go"
                @confirm="signIn('test')"
              />
            </view>
          </template>
          <button class="login-submit" :disabled="!!signingIn" @tap="signIn('test')">
            <text class="submit-label">{{ signingIn === 'test' ? '正在登录…' : passcodeRequired ? '确认测试登录' : oneClickTestLogin ? '一键测试登录' : '登录测试账号' }}</text>
          </button>
          <button class="back-wechat-link" :disabled="!!signingIn" @tap="setMethod('wechat')">返回微信快捷登录</button>
        </view>

        <view v-if="loginError" class="login-feedback" role="status">
          <text class="feedback-text">{{ loginError }}</text>
          <button v-if="retryMethod" class="feedback-action" :disabled="!!signingIn" @tap="retryLogin">重新登录</button>
        </view>

        <button v-if="purchase" class="return-purchase" :disabled="!!signingIn" @tap="returnToPurchase">
          {{ checkoutSourceLabel(purchase) }}
        </button>
      </view>

      <!-- 本地预览/开发模式快捷入口（仅本地或显式开启的临时测试环境可见，不破坏主卡片双 Tab 视觉） -->
      <view v-if="testLoginAvailable && !confirmingPolicies && method !== 'test'" class="dev-entry">
        <button v-if="oneClickTestLogin && !passcodeRequired" class="dev-test-pill" :disabled="!!signingIn" @tap="signIn('test')">
          <image class="dev-test-icon" :src="loginArt + 'auth-user-outline.png'" mode="aspectFit" aria-hidden="true" />
          <text>{{ signingIn === 'test' ? '正在登录测试账号…' : '一键测试登录（演练消费者）' }}</text>
        </button>
        <button v-else-if="passcodeRequired || remotePreviewTestLogin" class="dev-test-pill" :disabled="!!signingIn" @tap="setMethod('test')">
          <image class="dev-test-icon" :src="loginArt + 'auth-user-outline.png'" mode="aspectFit" aria-hidden="true" />
          <text>开发测试登录（口令验证）</text>
        </button>
        <button v-else class="skip-login" :disabled="!!signingIn" @tap="setMethod('test')">使用本地测试账号登录</button>
      </view>

      <button v-if="!purchase && !confirmingPolicies" class="skip-login" :disabled="!!signingIn" @tap="skipLogin">
        暂不登录，先逛逛
      </button>

      <view v-if="!purchase && !confirmingPolicies" class="login-benefits">
        <view v-for="benefit in benefits" :key="benefit.label" class="benefit">
          <view class="benefit-circle">
            <image class="benefit-icon" :src="loginArt + benefit.icon" mode="aspectFit" aria-hidden="true" />
          </view>
          <text class="benefit-label">{{ benefit.label }}</text>
        </view>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { onLoad, onUnload } from '@dcloudio/uni-app'
import { API_BASE } from '@/services/api'
import { syncCart } from '@/services/cart'
import { checkoutSourceLabel, checkoutUrl, parseCheckoutEntry, returnToCheckoutSource, type PurchaseEntry } from '@/services/checkout-entry'
import {
  acceptConsumerPolicies, ConsumerApiError, fetchConsumerPolicies, fetchPolicyConsent, isLoggedIn,
  loginDeveloper, loginStorefrontTest, loginWechat, consumerPhoneAvailable, sendPhoneLoginCode, loginByPhone,
  validConsumerPhone, type ConsumerPolicyDocument, type ConsumerPolicyVersions,
} from '@/services/consumer'
import { openPolicy } from '@/services/policies'

type LoginMethod = 'wechat' | 'phone' | 'test'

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

const benefits = [
  { icon: 'auth-benefit-leaf.png', label: '本地直采' },
  { icon: 'auth-benefit-truck.png', label: '新鲜配送' },
  { icon: 'auth-benefit-shield.png', label: '品质保障' },
]

const previewMode = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'
const previewTestLoginEnabled = previewMode && import.meta.env.VITE_STOREFRONT_TEST_LOGIN === '1'
const previewPolicyDocs: ConsumerPolicyDocument[] = [
  { kind: 'terms', version: 'preview', title: '用户协议', body: '', effective_at: '' },
  { kind: 'privacy', version: 'preview', title: '隐私指引', body: '', effective_at: '' },
]
const loopback = /^https?:\/\/(?:localhost|127\.0\.0\.1)(?::\d+)?$/
let localDevApi = loopback.test(API_BASE)
// #ifdef H5
if (!API_BASE && typeof window !== 'undefined') localDevApi = loopback.test(window.location.origin)
// #endif
const oneClickTestLogin = localDevApi && previewTestLoginEnabled
const remotePreviewTestLogin = !localDevApi && previewTestLoginEnabled
const loginArt = '/static/storefront/icons/'
const testLoginAvailable = oneClickTestLogin || remotePreviewTestLogin || (import.meta.env.DEV && localDevApi)

const method = ref<LoginMethod>('wechat')
const agreed = ref(false)
const consentError = ref(false)
const email = ref('')
const password = ref('')
const previewPasscode = ref('')
const passcodeRequired = ref(remotePreviewTestLogin)
const loginError = ref('')
const retryMethod = ref<LoginMethod | ''>('')
const signingIn = ref<LoginMethod | 'policy' | ''>('')
const phoneAvailable = ref<boolean>()
const phoneUnavailable = ref(false)
const phone = ref('')
const phoneCode = ref('')
const phoneChallenge = ref<{ id: string; phone: string }>()
const sendingCode = ref(false)
const phoneDelay = ref(0)
let phoneTimer: ReturnType<typeof setInterval> | undefined
const purchase = ref<PurchaseEntry>()
const sessionExpired = ref(false)
const confirmingPolicies = ref(false)
const policyDocuments = ref<ConsumerPolicyDocument[]>([])
const policyLoading = ref(false)
const policyNotice = ref('')
let active = true

onLoad(params => {
  if (params?.checkout === '1') {
    const entry = parseCheckoutEntry(params)
    if (entry.mode !== 'invalid') {
      purchase.value = entry
      sessionExpired.value = params.expired === '1'
    }
  }
  if (params?.policy === '1' && isLoggedIn()) confirmingPolicies.value = true
  if (params?.method === 'phone') {
    method.value = 'phone'
    void loadPhoneAvailability()
  } else if (params?.method === 'test' && testLoginAvailable) {
    method.value = 'test'
  }
  if (confirmingPolicies.value || method.value === 'wechat') void reloadPolicies()
})
onUnload(() => { active = false; clearInterval(phoneTimer) })

function handleBack() {
  if (signingIn.value) return
  if (purchase.value) {
    returnToPurchase()
    return
  }
  const pages = getCurrentPages()
  if (pages.length > 1) {
    uni.navigateBack()
  } else {
    uni.reLaunch({ url: '/pages/index/index' })
  }
}

function skipLogin() {
  if (signingIn.value) return
  const pages = getCurrentPages()
  if (pages.length > 1) {
    uni.navigateBack()
  } else {
    uni.reLaunch({ url: '/pages/index/index' })
  }
}

function clearFeedback() {
  loginError.value = ''
  retryMethod.value = ''
  consentError.value = false
}

function setMethod(next: LoginMethod) {
  if (signingIn.value || method.value === next) return
  method.value = next
  clearFeedback()
  if (next === 'wechat') void reloadPolicies()
  if (next === 'phone' && phoneAvailable.value === undefined) void loadPhoneAvailability()
}

async function loadPhoneAvailability() {
  phoneUnavailable.value = false
  try {
    phoneAvailable.value = (await consumerPhoneAvailable()).enabled
  } catch {
    phoneUnavailable.value = true
  }
}

async function sendLoginCode() {
  if (sendingCode.value || signingIn.value || phoneDelay.value || !phoneAvailable.value) return
  clearFeedback()
  const target = phone.value
  if (!validConsumerPhone(target)) { loginError.value = '请输入有效手机号'; return }
  sendingCode.value = true
  try {
    const result = await sendPhoneLoginCode(target)
    if (!active) return
    phoneChallenge.value = { id: result.challenge_id, phone: target }
    phoneCode.value = ''
    const end = Date.now() + result.resend_after * 1000
    phoneDelay.value = result.resend_after
    clearInterval(phoneTimer)
    phoneTimer = setInterval(() => {
      phoneDelay.value = Math.max(0, Math.ceil((end - Date.now()) / 1000))
      if (!phoneDelay.value) clearInterval(phoneTimer)
    }, 1000)
  } catch (reason) {
    loginError.value = reason instanceof Error ? reason.message : '验证码发送失败'
  } finally { sendingCode.value = false }
}

function toggleConsent() {
  agreed.value = !agreed.value
  if (agreed.value) consentError.value = false
}

function shownVersions(): ConsumerPolicyVersions {
  return Object.fromEntries(policyDocuments.value.map(document => [document.kind, document.version]))
}

function showPolicyConsent(documents: ConsumerPolicyDocument[]) {
  confirmingPolicies.value = true
  policyDocuments.value = documents
  agreed.value = false
  clearFeedback()
}

async function reloadPolicies() {
  if (policyLoading.value) return
  policyLoading.value = true
  policyNotice.value = ''
  agreed.value = false
  clearFeedback()
  try {
    if (confirmingPolicies.value) {
      try {
        const result = await fetchPolicyConsent()
        if (!active) return
        if (!result.required) return afterLogin('已确认当前协议')
        policyDocuments.value = result.documents
        return
      } catch (reason) {
        if (!(reason instanceof ConsumerApiError && reason.status === 401)) throw reason
        confirmingPolicies.value = false
        sessionExpired.value = true
      }
    }
    if (method.value === 'wechat') {
      policyDocuments.value = await fetchConsumerPolicies()
      if (policyDocuments.value.length !== 2) {
        if (previewMode) policyDocuments.value = previewPolicyDocs
        else policyNotice.value = '用户协议或隐私指引尚未发布'
      }
    }
  } catch {
    if (previewMode && !confirmingPolicies.value && method.value === 'wechat') {
      policyDocuments.value = previewPolicyDocs
    } else {
      policyNotice.value = '暂时无法加载协议，请重试'
    }
  } finally {
    policyLoading.value = false
  }
}

function returnToPurchase() {
  if (!purchase.value || signingIn.value) return
  const previous = getCurrentPages().slice(-2, -1)[0]
  returnToCheckoutSource(purchase.value, previous?.route === 'pages/checkout/index' ? 2 : 1)
}

function afterLogin(title = '登录成功') {
  void syncCart().catch(() => {})
  uni.showToast({ title, icon: 'success' })
  const currentPurchase = purchase.value
  const fallback = () => {
    if (!currentPurchase) return uni.reLaunch({ url: '/pages/mine/index' })
    const url = checkoutUrl(currentPurchase)
    uni.redirectTo({ url, fail: () => uni.reLaunch({ url }) })
  }
  const pages = getCurrentPages()
  if (pages.length < 2) return fallback()
  if (currentPurchase && pages[pages.length - 2]?.route !== 'pages/checkout/index') return fallback()
  uni.navigateBack({ delta: 1, fail: fallback })
}

function retryLogin() {
  if (retryMethod.value) void signIn(retryMethod.value)
}

async function confirmPolicies() {
  if (signingIn.value || policyLoading.value || policyNotice.value) return
  clearFeedback()
  if (!agreed.value) {
    consentError.value = true
    return
  }
  signingIn.value = 'policy'
  try {
    const result = await acceptConsumerPolicies(shownVersions())
    if (!active) return
    if (result.required) showPolicyConsent(result.documents)
    else afterLogin('已确认当前协议')
  } catch (reason) {
    if (!active) return
    if (reason instanceof ConsumerApiError && (reason.status === 409 || reason.status === 401)) {
      await reloadPolicies()
      if (reason.status === 409 && active) loginError.value = reason.message
    } else loginError.value = '确认未完成，请重试'
  } finally {
    signingIn.value = ''
  }
}

async function signIn(provider: LoginMethod) {
  if (signingIn.value) return
  clearFeedback()
  if (provider === 'wechat' && (policyLoading.value || policyNotice.value || policyDocuments.value.length !== 2)) return
  if (provider === 'wechat' && !agreed.value) {
    consentError.value = true
    return
  }
  if (provider === 'test' && !testLoginAvailable) return
  const challenge = phoneChallenge.value
  if (provider === 'phone' && (!challenge || challenge.phone !== phone.value || !/^[0-9]{6}$/.test(phoneCode.value))) {
    loginError.value = '请获取并填写当前手机号的 6 位验证码'
    return
  }
  if (provider === 'test' && passcodeRequired.value && !previewPasscode.value.trim()) {
    method.value = 'test'
    loginError.value = '请输入临时测试口令'
    return
  }
  if (provider === 'test' && !oneClickTestLogin && !remotePreviewTestLogin && (!email.value.trim() || !password.value)) {
    loginError.value = '请填写测试邮箱和密码'
    return
  }
  signingIn.value = provider
  const versions = shownVersions()
  try {
    if (provider === 'wechat') await loginWechat()
    else if (provider === 'phone' && challenge) await loginByPhone(phone.value, challenge.id, phoneCode.value)
    else if (passcodeRequired.value) await loginStorefrontTest(previewPasscode.value.trim())
    else if (oneClickTestLogin) await loginStorefrontTest()
    else await loginDeveloper(email.value.trim(), password.value)
    if (!active) return
    password.value = ''
    previewPasscode.value = ''
    phoneCode.value = ''
    const result = provider === 'wechat' ? await acceptConsumerPolicies(versions) : await fetchPolicyConsent()
    if (!active) return
    if (result.required) showPolicyConsent(result.documents)
    else afterLogin()
  } catch (reason) {
    if (!active) return
    if (reason instanceof ConsumerApiError && reason.code === 'consumer_policy_changed' && isLoggedIn()) {
      confirmingPolicies.value = true
      await reloadPolicies()
      if (active) loginError.value = reason.message
      return
    }
    const message = reason instanceof Error ? reason.message : ''
    if (provider === 'test' && oneClickTestLogin && !passcodeRequired.value && (
      (reason instanceof ConsumerApiError && reason.status === 401) || message.includes('口令')
    )) {
      passcodeRequired.value = true
      method.value = 'test'
      loginError.value = '已开启口令保护，请输入临时测试口令'
      return
    }
    if (provider === 'phone') loginError.value = message || '手机号登录失败，请重试。'
    else if (provider === 'test') loginError.value = message || '测试登录失败，请重试。'
    else if (/\bcancel(?:ed|led)?\b|取消/i.test(message)) loginError.value = '已取消微信登录，可以重新登录。'
    else if (/\b(?:deny|denied)\b|拒绝/i.test(message)) loginError.value = '微信登录未获授权，请重新登录。'
    else if (message.startsWith('请在微信小程序内')) loginError.value = '请在微信小程序内使用微信登录。'
    else loginError.value = '登录失败，请稍后重试。'
    if (provider === 'wechat') retryMethod.value = provider
  } finally {
    signingIn.value = ''
  }
}
</script>

<style scoped src="./login.css"></style>
