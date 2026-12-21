<template>
  <view class="invite-gate" :class="[`invite-gate--${mode}`]">
    <view class="gate-scroll">
      <view class="gate-badge">
        <text class="gate-badge-dot" aria-hidden="true" />
        <text class="gate-badge-text">自戎贡耕 · 私域会员推荐邀请制</text>
      </view>

      <text class="gate-title">{{ headline }}</text>
      <text class="gate-sub">{{ subtitle }}</text>

      <view v-if="suspended" class="gate-suspended" role="alert">
        <text class="gate-suspended-text">您的会员资格当前已被暂停，请联系平台客服核实恢复。</text>
      </view>

      <template v-else>
        <view v-if="preview" class="preview-card" :class="{ invalid: !preview.valid }">
          <template v-if="preview.valid">
            <view class="preview-head">
              <text class="preview-inviter">{{ preview.inviter_name || '自戎贡耕官方' }} 邀请您加入</text>
              <text class="preview-quota">剩余 {{ preview.remaining_uses }} 个名额</text>
            </view>
            <view class="preview-rewards">
              <text v-if="preview.reward_points > 0" class="reward-chip">立即赠 {{ preview.reward_points }} 积分</text>
              <text v-if="preview.welcome_coupon" class="reward-chip reward-chip--coupon">
                {{ couponGiftLabel(preview.welcome_coupon) }}
              </text>
              <text class="reward-chip reward-chip--days">有效期 {{ preview.term_days }} 天</text>
            </view>
          </template>
          <text v-else class="preview-invalid">{{ preview.reason || '邀请码无效或已领完' }}</text>
        </view>

        <view class="input-group">
          <input
            v-model="code"
            class="code-input"
            type="text"
            maxlength="24"
            :cursor-spacing="24"
            placeholder="输入邀请码（如 ZRGG2026）"
            placeholder-class="code-placeholder"
            :disabled="redeeming"
            @input="onCodeInput"
            @confirm="submit"
          />
          <button class="verify-btn" :disabled="previewing || !code.trim()" @tap="checkCode">
            {{ previewing ? '核验中' : '查验' }}
          </button>
        </view>

        <text v-if="errorText" class="gate-error" role="alert">{{ errorText }}</text>

        <button
          v-if="!loggedIn"
          class="gate-primary"
          @tap="goLogin"
        >
          登录后立即凭码开通会员
        </button>
        <button
          v-else
          class="gate-primary"
          :disabled="redeeming || !code.trim()"
          @tap="submit"
        >
          {{ redeeming ? '正在核验并开通…' : '核验通过 · 立即开通私域会员' }}
        </button>

        <view class="gate-perks">
          <view class="gate-perk-row">
            <text class="gate-perk-check" aria-hidden="true">✓</text>
            <text class="gate-perk">进入产地实景直播间，边看采摘边挑好货</text>
          </view>
          <view class="gate-perk-row">
            <text class="gate-perk-check" aria-hidden="true">✓</text>
            <text class="gate-perk">解锁自戎贡耕专属下单、同城鲜配与全国冷链</text>
          </view>
          <view class="gate-perk-row">
            <text class="gate-perk-check" aria-hidden="true">✓</text>
            <text class="gate-perk">享限额好友推荐名额，双方同得积分与无门槛礼券</text>
          </view>
        </view>
      </template>
    </view>

    <view v-if="showBack" class="gate-footer">
      <button class="gate-back" @tap="emit('back')">返回继续浏览商品</button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { isLoggedIn } from '@/services/consumer'
import {
  capturePendingInvite,
  clearPendingInvite,
  couponGiftLabel,
  previewInviteCode,
  readPendingInvite,
  redeemInviteCode,
  type InvitePreview,
  type RedeemInviteResult,
} from '@/services/membership'

const props = withDefaults(defineProps<{
  mode?: 'live' | 'checkout' | 'membership'
  suspended?: boolean
  initialCode?: string
  showBack?: boolean
}>(), {
  mode: 'membership',
  suspended: false,
  initialCode: '',
  showBack: false,
})

const emit = defineEmits<{
  (e: 'activated', result: RedeemInviteResult): void
  (e: 'back'): void
  (e: 'login'): void
}>()

const code = ref('')
const loggedIn = ref(isLoggedIn())
const preview = ref<InvitePreview | null>(null)
const previewing = ref(false)
const redeeming = ref(false)
const errorText = ref('')
let previewTimer: ReturnType<typeof setTimeout> | undefined

const headline = computed(() => {
  if (props.suspended) return '会员资格已暂停'
  if (props.mode === 'live') return '受邀会员专享直播间'
  if (props.mode === 'checkout') return '受邀会员专属下单权益'
  return '凭邀请码立即开通自戎贡耕会员'
})

const subtitle = computed(() => {
  if (props.suspended) return '当前账号暂无法观看直播或下单结算'
  if (props.mode === 'live') return '未开通会员可自由浏览商品与产区介绍，观看直播需先凭邀请码激活会员资格。'
  if (props.mode === 'checkout') return '自戎贡耕采用会员推荐邀请制，输入有效邀请码立即开通即可结算，并享新人积分与无门槛礼券。'
  return '邀请码限额发放，校验通过即刻生效，开通后即享专属邀请名额、积分与礼券权益。'
})

function syncAuth() {
  loggedIn.value = isLoggedIn()
}

function onCodeInput() {
  errorText.value = ''
  if (previewTimer) clearTimeout(previewTimer)
  const trimmed = code.value.trim()
  if (trimmed.length < 4) {
    preview.value = null
    return
  }
  previewTimer = setTimeout(() => { void checkCode() }, 350)
}

async function checkCode() {
  const cleaned = code.value.trim().toUpperCase()
  if (!cleaned) return
  code.value = cleaned
  previewing.value = true
  errorText.value = ''
  try {
    preview.value = await previewInviteCode(cleaned)
  } catch (err) {
    errorText.value = err instanceof Error ? err.message : '邀请码查验失败'
  } finally {
    previewing.value = false
  }
}

function goLogin() {
  if (code.value.trim()) capturePendingInvite(code.value.trim())
  emit('login')
  if (props.mode !== 'checkout') {
    uni.navigateTo({ url: '/pages/auth/login' })
  }
}

async function submit() {
  syncAuth()
  if (!loggedIn.value) {
    goLogin()
    return
  }
  const cleaned = code.value.trim().toUpperCase()
  if (!cleaned || redeeming.value) return
  code.value = cleaned
  redeeming.value = true
  errorText.value = ''
  try {
    const result = await redeemInviteCode(cleaned)
    clearPendingInvite()
    const bonusText = result.invitee_points_granted > 0 && result.welcome_coupon
      ? `已赠 ${result.invitee_points_granted} 积分与礼券`
      : result.invitee_points_granted > 0
        ? `已赠 ${result.invitee_points_granted} 积分`
        : result.welcome_coupon
          ? '已赠欢迎礼券'
          : '会员已立即开通'
    uni.showToast({
      title: `开通成功 · ${bonusText}`,
      icon: 'none',
      duration: 2400,
    })
    emit('activated', result)
  } catch (err) {
    errorText.value = err instanceof Error ? err.message : '邀请码核验失败，请检查后重试'
  } finally {
    redeeming.value = false
  }
}

onMounted(() => {
  syncAuth()
  const seed = (props.initialCode || readPendingInvite()).trim().toUpperCase()
  if (seed) {
    code.value = seed
    void checkCode()
  }
})

watch(() => props.initialCode, (val) => {
  const cleaned = (val || '').trim().toUpperCase()
  if (cleaned && cleaned !== code.value) {
    code.value = cleaned
    void checkCode()
  }
})

defineExpose({ syncAuth })
</script>

<style scoped>
.invite-gate {
  background: linear-gradient(160deg, #1b1714 0%, #261d17 55%, #161311 100%);
  border: 1px solid rgba(232, 195, 130, 0.28);
  border-radius: 18px;
  padding: 22px 18px 20px;
  color: #f8f1e5;
  box-shadow: 0 18px 40px rgba(0, 0, 0, 0.28);
}
.invite-gate--live {
  display: flex;
  flex-direction: column;
  width: 100%;
  max-width: 344px;
  max-height: 100%;
  overflow: hidden;
  box-sizing: border-box;
  backdrop-filter: blur(16px);
}
.gate-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
}
.gate-footer {
  flex: none;
  padding-top: 10px;
}
.gate-badge {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 4px 11px;
  border-radius: 999px;
  background: rgba(232, 195, 130, 0.14);
  border: 1px solid rgba(232, 195, 130, 0.34);
  margin-bottom: 12px;
}
.gate-badge-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #e8c382;
}
.gate-badge-text {
  font-size: 11px;
  font-weight: 600;
  color: #f0d29c;
  letter-spacing: 0.04em;
}
.gate-title {
  display: block;
  font-size: 20px;
  font-weight: 800;
  color: #fff8ed;
  line-height: 1.3;
  margin-bottom: 8px;
}
.gate-sub {
  display: block;
  font-size: 13px;
  line-height: 1.6;
  color: rgba(248, 241, 229, 0.72);
  margin-bottom: 14px;
}
.gate-suspended {
  padding: 12px 14px;
  border-radius: 12px;
  background: rgba(220, 36, 48, 0.18);
  border: 1px solid rgba(220, 36, 48, 0.4);
  margin-bottom: 12px;
}
.gate-suspended-text {
  font-size: 13px;
  color: #fecaca;
  line-height: 1.5;
}
.preview-card {
  border-radius: 12px;
  padding: 11px 12px;
  background: rgba(232, 195, 130, 0.11);
  border: 1px solid rgba(232, 195, 130, 0.32);
  margin-bottom: 12px;
}
.preview-card.invalid {
  background: rgba(220, 36, 48, 0.14);
  border-color: rgba(248, 113, 113, 0.4);
}
.preview-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
.preview-inviter {
  font-size: 13px;
  font-weight: 700;
  color: #f5d8a2;
}
.preview-quota {
  font-size: 11px;
  color: rgba(248, 241, 229, 0.75);
}
.preview-rewards {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.reward-chip {
  font-size: 11px;
  font-weight: 600;
  padding: 3px 8px;
  border-radius: 999px;
  background: rgba(220, 36, 48, 0.24);
  color: #ffd5d8;
}
.reward-chip--coupon {
  background: rgba(232, 195, 130, 0.22);
  color: #fde8be;
}
.reward-chip--days {
  background: rgba(255, 255, 255, 0.1);
  color: rgba(255, 255, 255, 0.85);
}
.preview-invalid {
  font-size: 12px;
  color: #fca5a5;
}
.input-group {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}
.code-input {
  flex: 1;
  height: 44px;
  padding: 0 12px;
  border-radius: 11px;
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.16);
  color: #ffffff;
  font-size: 14px;
  font-weight: 700;
  letter-spacing: 0.06em;
}
.code-placeholder {
  color: rgba(255, 255, 255, 0.42);
  font-weight: 400;
  letter-spacing: 0;
}
.verify-btn {
  flex: none;
  height: 44px;
  line-height: 42px;
  padding: 0 16px;
  margin: 0;
  border-radius: 11px;
  background: linear-gradient(135deg, #f3d499 0%, #dfb062 100%);
  border: 1px solid rgba(243, 212, 153, 0.8);
  color: #211810;
  font-size: 13px;
  font-weight: 700;
}
.verify-btn::after,
.gate-primary::after,
.gate-back::after {
  border: 0;
}
.verify-btn[disabled] {
  background: rgba(232, 195, 130, 0.14) !important;
  border: 1px solid rgba(232, 195, 130, 0.34) !important;
  color: rgba(245, 216, 162, 0.8) !important;
  opacity: 1;
}
.gate-error {
  display: block;
  font-size: 12px;
  color: #fca5a5;
  margin-bottom: 10px;
}
.gate-primary {
  width: 100%;
  height: 46px;
  line-height: 46px;
  margin: 0;
  border-radius: 12px;
  border: 0;
  background: linear-gradient(135deg, #e02e3a 0%, #c81926 100%);
  color: #ffffff;
  font-size: 15px;
  font-weight: 700;
}
.gate-primary[disabled] {
  background: rgba(220, 36, 48, 0.42) !important;
  color: rgba(255, 255, 255, 0.86) !important;
  opacity: 1;
}
.gate-perks {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid rgba(255, 255, 255, 0.1);
}
.gate-perk-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.gate-perk-check {
  flex: none;
  width: 16px;
  height: 16px;
  line-height: 16px;
  text-align: center;
  border-radius: 50%;
  background: rgba(232, 195, 130, 0.18);
  color: #f3d499;
  font-size: 10px;
  font-weight: 800;
}
.gate-perk {
  font-size: 12px;
  line-height: 1.45;
  color: rgba(248, 241, 229, 0.8);
}
.gate-back {
  width: 100%;
  height: 40px;
  line-height: 40px;
  margin-top: 0;
  border-radius: 10px;
  background: transparent;
  border: 1px solid rgba(255, 255, 255, 0.22);
  color: rgba(255, 255, 255, 0.85);
  font-size: 13px;
  font-weight: 600;
}
@media (max-height: 520px) {
  .invite-gate--live {
    padding: 14px 14px 12px;
  }
  .invite-gate--live .gate-badge {
    margin-bottom: 6px;
  }
  .invite-gate--live .gate-title {
    font-size: 17px;
    margin-bottom: 4px;
  }
  .invite-gate--live .gate-sub {
    font-size: 12px;
    line-height: 1.45;
    margin-bottom: 10px;
  }
  .invite-gate--live .code-input,
  .invite-gate--live .verify-btn {
    height: 38px;
    line-height: 36px;
  }
  .invite-gate--live .gate-primary {
    height: 40px;
    line-height: 40px;
    font-size: 14px;
  }
  .invite-gate--live .gate-perks {
    margin-top: 10px;
    padding-top: 8px;
    gap: 5px;
  }
  .invite-gate--live .gate-footer {
    padding-top: 8px;
  }
  .invite-gate--live .gate-back {
    height: 36px;
    line-height: 36px;
  }
}
</style>
