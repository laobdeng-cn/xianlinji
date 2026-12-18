<template>
  <view class="security-page">
    <view class="sec-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="sec-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="sec-nav-back" aria-label="返回" @tap="back">
          <view class="sec-back-chevron" aria-hidden="true" />
        </button>
        <text class="sec-nav-title" role="heading">{{ heading }}</text>
        <view class="sec-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="security-content phone-content">
      <view class="phone-hero" :class="{ 'result-hero': stage === 'result' }">
        <view v-if="stage === 'result'" class="success-mark" aria-hidden="true">
          <view class="success-check" />
        </view>
        <view v-else class="security-emblem" aria-hidden="true">
          <view class="security-emblem-core">
            <image
              class="hero-icon-svg"
              :src="stage === 'verify' ? '/static/storefront/icons/sec-shield-hero.svg' : '/static/storefront/icons/sec-phone-red.svg'"
              mode="aspectFit"
            />
          </view>
          <view v-if="stage !== 'verify'" class="emblem-badge">{{ stage === 'intro' && original ? '↻' : '+' }}</view>
        </view>
        <text class="security-heading">{{ title }}</text>
        <text v-if="subtitle" class="security-note">{{ subtitle }}</text>
      </view>

      <!-- 引导步骤卡片 -->
      <view v-if="stage === 'intro'" class="phone-card intro-steps">
        <view v-for="(step, index) in steps" :key="step.title" class="intro-step">
          <text class="step-number" :class="{ active: index === 0 }">{{ index + 1 }}</text>
          <view class="step-copy">
            <text class="step-title">{{ step.title }}</text>
            <text class="step-hint">{{ step.hint }}</text>
          </view>
        </view>
      </view>

      <!-- 验证码表单卡片 -->
      <view v-if="stage === 'verify' || stage === 'new'" class="phone-card phone-form">
        <view v-if="stage === 'verify'" class="phone-field readonly">
          <image class="field-icon" src="/static/storefront/icons/sec-phone-red.svg" mode="aspectFit" aria-hidden="true" />
          <text class="readonly-phone" aria-label="当前绑定手机号">{{ original }}</text>
        </view>
        <view v-else class="phone-field">
          <image class="field-icon" src="/static/storefront/icons/sec-phone-red.svg" mode="aspectFit" aria-hidden="true" />
          <input
            v-model="draft"
            class="phone-input"
            type="number"
            maxlength="11"
            :disabled="busy"
            aria-label="新手机号"
            placeholder="请输入 11 位手机号"
            placeholder-style="color:#999999"
          />
          <button v-if="draft" class="clear-phone" :disabled="busy" aria-label="清除手机号" @tap="draft = ''">×</button>
        </view>

        <view class="phone-field code-field">
          <image class="field-icon" src="/static/storefront/icons/sec-shield-dark.svg" mode="aspectFit" aria-hidden="true" />
          <input
            v-model="digits"
            class="phone-input"
            type="number"
            maxlength="6"
            :disabled="busy"
            aria-label="验证码"
            placeholder="请输入 6 位验证码"
            placeholder-style="color:#999999"
          />
          <button class="code-button" :class="{ waiting: remaining > 0 }" :disabled="busy || remaining > 0" @tap="getCode">
            {{ codeLabel }}
          </button>
        </view>

        <text v-if="activeCode && activeCode.expiresAt > now" class="code-hint" role="status">
          验证码已发送，5 分钟内有效。
        </text>
        <text v-if="error" class="form-error" role="alert">{{ error }}</text>
      </view>

      <!-- 换绑/绑定成功结果卡片 -->
      <view v-if="stage === 'result' && result" class="phone-card result-details">
        <view v-if="original" class="result-row">
          <text class="result-label">原手机号</text>
          <text class="result-val">{{ original }}</text>
        </view>
        <view class="result-row" :class="{ divided: !!original }">
          <text class="result-label">{{ original ? '新手机号' : '绑定手机号' }}</text>
          <text class="result-val result-phone">{{ result.phone }}</text>
        </view>
        <view class="result-row divided">
          <text class="result-label">生效时间</text>
          <text class="result-val">{{ result.verified_at ? securityTime(Date.parse(result.verified_at)) : '—' }}</text>
        </view>
      </view>

      <view class="phone-actions">
        <button class="security-primary" :disabled="busy || stage === 'loading'" @tap="next">
          {{ busy ? '正在处理…' : copy.action }}
        </button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { onHide, onLoad, onShow, onUnload } from '@dcloudio/uni-app'
import {
  bindConsumerPhone,
  fetchConsumerPhone,
  isLoggedIn,
  sendCurrentPhoneCode,
  sendPhoneBindCode,
  validConsumerPhone,
  verifyCurrentPhone,
  type ConsumerPhoneStatus,
} from '@/services/consumer'
import { securityHome, securityTime } from '@/services/security-preview'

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

type Stage = 'loading' | 'intro' | 'verify' | 'new' | 'result' | 'unavailable' | 'retry' | 'login'
type Challenge = { id: string; resendAt: number; expiresAt: number }

const stage = ref<Stage>('loading')
const original = ref<string | null>(null)
const result = ref<ConsumerPhoneStatus>()
const draft = ref('')
const digits = ref('')
const error = ref('')
const busy = ref(false)
const currentCode = ref<Challenge>()
const newCode = ref<Challenge>()
const currentVerified = ref(false)
const now = ref(Date.now())
let timer: ReturnType<typeof setInterval> | undefined

const activeCode = computed(() => (stage.value === 'verify' ? currentCode.value : newCode.value))
const remaining = computed(() => Math.max(0, Math.ceil(((activeCode.value?.resendAt ?? 0) - now.value) / 1000)))
const codeLabel = computed(() =>
  remaining.value ? `重新获取 (${remaining.value}s)` : activeCode.value ? '重新获取' : '获取验证码',
)

const steps = computed(() => [
  ...(original.value ? [{ title: '验证当前手机号', hint: '确认是本人操作' }] : []),
  { title: '验证新手机号', hint: '接收并填写短信验证码' },
  { title: original.value ? '完成换绑' : '完成绑定', hint: '可用新手机号登录自戎贡耕' },
])

const copy = computed(() => {
  const change = !!original.value
  switch (stage.value) {
    case 'loading':
      return { heading: '手机号', title: '正在读取绑定状态', subtitle: '', action: '请稍候' }
    case 'retry':
      return { heading: '手机号', title: '绑定状态暂时无法读取', subtitle: '请检查网络后重试。', action: '重新加载' }
    case 'login':
      return { heading: '手机号', title: '请先登录', subtitle: '登录当前微信消费者账号后管理绑定手机号。', action: '去登录' }
    case 'verify':
      return { heading: '验证当前手机号', title: '验证当前手机号', subtitle: '请输入当前号码收到的短信验证码。', action: '下一步' }
    case 'new':
      return {
        heading: change ? '绑定新手机号' : '绑定手机号',
        title: '请输入要绑定的手机号',
        subtitle: '绑定后可以使用该手机号和短信验证码登录。',
        action: '确认绑定',
      }
    case 'result':
      return {
        heading: change ? '换绑结果' : '绑定结果',
        title: change ? '换绑成功' : '绑定成功',
        subtitle: '其他设备需要重新登录。',
        action: '返回账号与安全',
      }
    case 'unavailable':
      return { heading: '手机号', title: '手机号服务暂未开放', subtitle: '当前可通过微信登录自戎贡耕。', action: '返回账号与安全' }
    default:
      return {
        heading: change ? '更换手机号' : '绑定手机号',
        title: change ? '更换绑定的手机号' : '绑定手机号',
        subtitle: change ? '更换前，请先验证当前手机号。' : '请使用可以接收短信的手机号。',
        action: change ? '开始换绑' : '开始绑定',
      }
  }
})

const heading = computed(() => copy.value.heading)
const title = computed(() => copy.value.title)
const subtitle = computed(() => copy.value.subtitle)

function goTo(nextStage: Stage) {
  error.value = ''
  digits.value = ''
  stage.value = nextStage
  uni.pageScrollTo({ scrollTop: 0, duration: 0 })
}

function exit() {
  const home = () => uni.redirectTo({ url: securityHome })
  if (getCurrentPages().length < 2) return home()
  uni.navigateBack({ delta: 1, fail: home })
}

function back() {
  if (busy.value) return
  if (stage.value === 'verify' || stage.value === 'new') {
    currentVerified.value = false
    return goTo('intro')
  }
  exit()
}

async function loadStatus() {
  if (!isLoggedIn()) return goTo('login')
  goTo('loading')
  try {
    const status = await fetchConsumerPhone()
    original.value = status.phone
    goTo(status.enabled ? 'intro' : 'unavailable')
  } catch {
    goTo(isLoggedIn() ? 'retry' : 'login')
  }
}

function showError(reason: unknown) {
  if (!isLoggedIn()) {
    goTo('login')
    return
  }
  error.value = reason instanceof Error ? reason.message : '操作失败，请重试'
}

function verifyProofFresh() {
  if (stage.value !== 'new' || !original.value || (currentVerified.value && (currentCode.value?.expiresAt ?? 0) > Date.now())) {
    return true
  }
  currentVerified.value = false
  goTo('verify')
  error.value = '当前手机号验证已过期，请重新验证'
  return false
}

async function getCode() {
  if (busy.value || remaining.value || !verifyProofFresh()) return
  error.value = ''
  if (stage.value === 'new' && !validConsumerPhone(draft.value)) {
    error.value = '请输入有效手机号'
    return
  }
  busy.value = true
  try {
    const verifying = stage.value === 'verify'
    const reply = verifying
      ? await sendCurrentPhoneCode()
      : await sendPhoneBindCode(draft.value, original.value ? currentCode.value?.id : undefined)
    now.value = Date.now()
    const challenge = {
      id: reply.challenge_id,
      resendAt: now.value + reply.resend_after * 1000,
      expiresAt: now.value + reply.expires_in * 1000,
    }
    if (verifying) currentCode.value = challenge
    else newCode.value = challenge
    digits.value = ''
  } catch (reason) {
    showError(reason)
  } finally {
    busy.value = false
  }
}

async function next() {
  if (busy.value) return
  error.value = ''
  if (stage.value === 'intro') return goTo(original.value ? 'verify' : 'new')
  if (stage.value === 'login') return uni.navigateTo({ url: '/pages/auth/login' })
  if (stage.value === 'retry') return loadStatus()
  if (stage.value !== 'verify' && stage.value !== 'new') return exit()
  now.value = Date.now()
  if (!verifyProofFresh()) return
  const challenge = activeCode.value
  if (!challenge || challenge.expiresAt <= now.value || !/^[0-9]{6}$/.test(digits.value)) {
    error.value = '请获取并填写有效的 6 位验证码'
    return
  }
  busy.value = true
  try {
    if (stage.value === 'verify') {
      await verifyCurrentPhone(challenge.id, digits.value)
      currentVerified.value = true
      goTo('new')
    } else {
      result.value = await bindConsumerPhone(draft.value, challenge.id, digits.value, original.value ? currentCode.value?.id : undefined)
      goTo('result')
    }
  } catch (reason) {
    showError(reason)
  } finally {
    busy.value = false
  }
}

function stopTimer() {
  clearInterval(timer)
  timer = undefined
}

watch(draft, () => {
  newCode.value = undefined
  digits.value = ''
  error.value = ''
})
onLoad(() => {
  void loadStatus()
})
onShow(() => {
  if (stage.value === 'login' && isLoggedIn()) void loadStatus()
  now.value = Date.now()
  if (timer === undefined) timer = setInterval(() => { now.value = Date.now() }, 1000)
})
onHide(stopTimer)
onUnload(stopTimer)
</script>

<style scoped src="./security.css"></style>
<style scoped>
.phone-hero {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 20px 10px 26px;
  text-align: center;
}

.phone-hero .security-heading {
  margin-top: 10px;
}

.hero-icon-svg {
  width: 38px;
  height: 38px;
}

.emblem-badge {
  position: absolute;
  right: 2px;
  bottom: 2px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border: 2px solid #ffffff;
  border-radius: 50%;
  background: linear-gradient(135deg, #ee3844 0%, #d41c2b 100%);
  color: #ffffff;
  font-size: 14px;
  font-weight: 800;
  line-height: 1;
}

.phone-card {
  padding: 16px;
  border-radius: 16px;
  background: #ffffff;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
}

/* 引导步骤 */
.intro-steps {
  display: flex;
  flex-direction: column;
}

.intro-step {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding-bottom: 18px;
}

.intro-step:last-child {
  padding-bottom: 0;
}

.intro-step::before {
  content: '';
  position: absolute;
  top: 26px;
  bottom: 2px;
  left: 12px;
  width: 1px;
  background: #f0d0d4;
}

.intro-step:last-child::before {
  display: none;
}

.step-number {
  position: relative;
  z-index: 1;
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 25px;
  height: 25px;
  border-radius: 50%;
  background: #fff2f3;
  color: #dc2430;
  font-size: 13px;
  font-weight: 700;
}

.step-number.active {
  background: linear-gradient(135deg, #ee3844 0%, #d41c2b 100%);
  color: #ffffff;
}

.step-copy {
  flex: 1;
  min-width: 0;
}

.step-title {
  display: block;
  color: #1a1a1a;
  font-size: 15px;
  font-weight: 700;
  line-height: 1.35;
}

.step-hint {
  display: block;
  margin-top: 3px;
  color: #8c8c8c;
  font-size: 13px;
  line-height: 1.45;
}

/* 表单 */
.phone-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.phone-field {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 48px;
  padding: 0 12px;
  border: 1px solid #ececf1;
  border-radius: 12px;
  background: #f7f7f9;
  box-sizing: border-box;
}

.phone-field.readonly {
  background: #f2f3f5;
}

.field-icon {
  flex: none;
  width: 19px;
  height: 19px;
}

.phone-input {
  flex: 1;
  min-width: 0;
  height: 44px;
  color: #1a1a1a;
  font-size: 15px;
}

.readonly-phone {
  color: #1a1a1a;
  font-size: 16px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.clear-phone {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  margin: 0;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: #d2d2d8;
  color: #ffffff;
  font-size: 14px;
  line-height: 1;
}

.clear-phone::after,
.code-button::after {
  border: 0;
}

.code-button {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 32px;
  margin: 0;
  padding: 0 12px;
  border: 1px solid #f0b7be;
  border-radius: 999px;
  background: #fff2f3;
  color: #dc2430;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
  white-space: nowrap;
}

.code-button.waiting {
  border-color: #e4e4ea;
  background: #f2f3f5;
  color: #8c8c8c;
}

.code-hint,
.form-error {
  display: block;
  padding: 9px 12px;
  border-radius: 10px;
  font-size: 13px;
  line-height: 1.45;
}

.code-hint {
  background: #f5f5f7;
  color: #555555;
}

.form-error {
  background: #fff2f3;
  color: #dc2430;
}

/* 成功结果 */
.result-hero {
  padding-top: 28px;
}

.success-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 78px;
  height: 78px;
  border-radius: 50%;
  background: linear-gradient(135deg, #ee3844 0%, #d41c2b 100%);
  box-shadow: 0 0 0 10px rgba(220, 36, 48, 0.12);
}

.success-check {
  width: 30px;
  height: 16px;
  margin-top: -5px;
  border-bottom: 4px solid #ffffff;
  border-left: 4px solid #ffffff;
  border-radius: 2px;
  transform: rotate(-45deg);
}

.result-details {
  padding: 4px 16px;
}

.result-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 13px 0;
}

.result-row.divided {
  border-top: 1px solid #f2f2f5;
}

.result-label {
  color: #8c8c8c;
  font-size: 14px;
}

.result-val {
  color: #1a1a1a;
  font-size: 14.5px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.result-phone {
  color: #dc2430;
  font-weight: 700;
}

.phone-actions {
  margin-top: 22px;
}
</style>
