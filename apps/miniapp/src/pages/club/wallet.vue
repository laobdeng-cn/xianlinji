<template>
  <view class="club-page ui-page">
    <view class="club-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="club-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="club-back" aria-label="返回" @tap="goBack">
          <view class="club-back-chevron" aria-hidden="true" />
        </button>
        <text class="club-nav-title">贡耕权益中心</text>
        <view class="club-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <!-- 顶部 3-Tab 导航 -->
    <view class="club-tabs-wrap">
      <view class="club-tabs">
        <button class="club-tab" :class="{ active: activeTab === 'wallet' }" @tap="activeTab = 'wallet'">会员储值</button>
        <button class="club-tab" :class="{ active: activeTab === 'subs' }" @tap="activeTab = 'subs'">周期购套餐</button>
        <button class="club-tab" :class="{ active: activeTab === 'card' }" @tap="activeTab = 'card'">企业提货卡</button>
      </view>
    </view>

    <view class="club-body">
      <!-- ==================== TAB 1: 会员储值卡 ==================== -->
      <template v-if="activeTab === 'wallet'">
        <view class="wallet-hero">
          <view class="wallet-hero-head">
            <text class="wallet-kicker">自戎贡耕 · 尊享储值账户</text>
            <text class="wallet-tag">全场通用 · 充值赠金</text>
          </view>
          <view class="wallet-bal-row">
            <text class="wallet-yen">¥</text>
            <text class="wallet-amount">{{ wallet ? wallet.balance_yuan : '0.00' }}</text>
          </view>
          <view class="wallet-split">
            <text>本金 ¥{{ wallet ? wallet.principal_yuan : '0.00' }}</text>
            <text>·</text>
            <text>赠金 ¥{{ wallet ? wallet.bonus_yuan : '0.00' }}</text>
          </view>
        </view>

        <view class="club-card">
          <view class="card-head">
            <text class="card-title">选择储值档位</text>
            <text class="card-sub">充值立享赠金</text>
          </view>
          <view v-if="loading && !tiers.length" class="empty-note">正在加载储值档位…</view>
          <view v-else-if="loadError && !tiers.length" class="empty-note">
            {{ loadError }}
          </view>
          <view v-else-if="!tiers.length" class="empty-note">暂未配置储值档位</view>
          <view v-else class="tier-grid">
            <button
              v-for="t in tiers"
              :key="t.id"
              class="tier-card"
              :class="{ selected: selectedTierId === t.id }"
              @tap="selectedTierId = t.id"
            >
              <text v-if="t.bonus_cents > 0" class="tier-bonus-pill">赠 ¥{{ Number(t.bonus_yuan).toFixed(0) }}</text>
              <text class="tier-pay">¥{{ Number(t.pay_yuan).toFixed(0) }}</text>
              <text class="tier-title">{{ t.title }}</text>
              <text class="tier-total">实到 ¥{{ Number(t.total_yuan).toFixed(0) }}</text>
            </button>
          </view>
          <text v-if="selectedTier?.perk_note" class="tier-perk-note">{{ selectedTier.perk_note }}</text>

          <button v-if="!signedIn" class="club-btn club-btn--primary" @tap="goLogin">登录后查看会员储值</button>
          <button v-else-if="features.wallet_topup_enabled" class="club-btn club-btn--primary" :disabled="!selectedTier || busy" @tap="doTopup">
            {{ busy ? '正在入账…' : selectedTier ? `立即储值 ¥${Number(selectedTier.pay_yuan).toFixed(0)}（实到 ¥${Number(selectedTier.total_yuan).toFixed(0)}）` : '请选择档位' }}
          </button>
          <view v-else class="empty-note">线上储值充值通道筹备中，现有储值余额可正常用于下单抵扣</view>
        </view>

        <view v-if="signedIn" class="club-card">
          <view class="card-head">
            <text class="card-title">储值流水明细</text>
            <text class="card-sub">最近 {{ wallet?.ledger.length || 0 }} 笔</text>
          </view>
          <view v-if="!wallet?.ledger.length" class="empty-note">暂无储值与消费记录</view>
          <view v-else class="ledger-list">
            <view v-for="row in wallet.ledger" :key="row.id" class="ledger-row">
              <view class="ledger-left">
                <text class="ledger-note">{{ row.note || row.kind }}</text>
                <text class="ledger-time">{{ fmtDate(row.created_at) }} · 余额 ¥{{ row.balance_after_yuan }}</text>
              </view>
              <text class="ledger-delta" :class="{ plus: row.sign === '+' }">
                {{ row.sign }}¥{{ row.delta_yuan }}
              </text>
            </view>
          </view>
        </view>
      </template>

      <!-- ==================== TAB 2: 贡耕周期购 ==================== -->
      <template v-else-if="activeTab === 'subs'">
        <!-- 我的周期购计划 -->
        <view v-if="signedIn && mySubs.length" class="club-card">
          <view class="card-head">
            <text class="card-title">我的配送计划</text>
            <text class="card-sub">支持随时顺延或暂停</text>
          </view>
          <view class="sub-list">
            <view v-for="s in mySubs" :key="s.id" class="my-sub-card">
              <view class="my-sub-head">
                <text class="my-sub-title">{{ s.plan_title }}</text>
                <text class="sub-status" :class="`sub-status--${s.status}`">
                  {{ s.status === 'active' ? '配送中' : s.status === 'paused' ? '已暂停' : '已完成' }}
                </text>
              </view>
              <text class="my-sub-meta">
                已配送 {{ s.delivered_cycles }} / {{ s.total_cycles }} 期 · 剩余 {{ s.remaining_cycles }} 期{{ s.skipped_cycles ? `（已顺延 ${s.skipped_cycles} 次）` : '' }}
              </text>
              <text class="my-sub-next">下次预计配送：{{ s.next_delivery_date }}（每 {{ s.cadence_days }} 天一次）</text>
              <text class="my-sub-addr">{{ s.recipient_name }} · {{ s.recipient_address }}</text>
              <view v-if="s.status === 'active' || s.status === 'paused'" class="my-sub-ops">
                <button v-if="s.status === 'active'" class="mini-btn mini-btn--outline" :disabled="busy" @tap="doSkip(s.id)">本周顺延一期</button>
                <button class="mini-btn mini-btn--gold" :disabled="busy" @tap="doTogglePause(s.id)">
                  {{ s.status === 'active' ? '暂停配送' : '恢复配送' }}
                </button>
              </view>
            </view>
          </view>
        </view>

        <!-- 在售周期购套餐 -->
        <view class="club-card">
          <view class="card-head">
            <text class="card-title">贡耕季节周期购套餐</text>
            <text class="card-sub">农场按节气直配到家</text>
          </view>
          <view v-if="!plans.length" class="empty-note">暂未上线周期购套餐</view>
          <view v-else class="plan-list">
            <view v-for="p in plans" :key="p.id" class="plan-card">
              <view class="plan-top">
                <view class="plan-thumb">
                  <ProductCover :src="p.image_url || '/static/storefront/sample-farm.jpg'" :name="p.title" :emoji-size="44" class="cover-fill" />
                  <text class="plan-cycle-tag">{{ p.total_cycles }}期</text>
                </view>
                <view class="plan-meta">
                  <text class="plan-title">{{ p.title }}</text>
                  <text class="plan-sub">{{ p.subtitle || p.unit_desc }}</text>
                  <text class="plan-cadence">每 {{ p.cadence_days }} 天配 1 次 · 折合 ¥{{ p.per_cycle_yuan }}/期</text>
                </view>
              </view>
              <view class="plan-foot">
                <view class="plan-price-wrap">
                  <text class="plan-yen">¥</text>
                  <text class="plan-price">{{ p.price_yuan }}</text>
                  <text class="plan-unit">/ {{ p.total_cycles }}期</text>
                </view>
                <button v-if="features.subscription_box_enabled" class="mini-btn mini-btn--primary" @tap="openSubscribeSheet(p)">余额开通</button>
                <text v-else class="card-sub">新订阅筹备中</text>
              </view>
            </view>
          </view>
        </view>
      </template>

      <!-- ==================== TAB 3: 企业电子提货卡 ==================== -->
      <template v-else>
        <view class="voucher-hero">
          <text class="wallet-kicker">自戎贡耕 · 企业福利电子提货卡</text>
          <text class="voucher-title">输入提货卡号 · 0 元直发到家</text>
          <text class="voucher-sub">支持企业定制礼盒卡兑换；非会员用户兑换成功同时免费解锁自戎贡耕私域会员资格。</text>

          <view class="voucher-input-row">
            <input
              v-model="cardCodeInput"
              class="voucher-input"
              maxlength="24"
              placeholder="输入卡号（如 CARD-XXXXXX）"
              placeholder-class="voucher-placeholder"
              @confirm="lookupCard"
            />
            <button class="voucher-check-btn" :disabled="!cardCodeInput.trim() || busy" @tap="lookupCard">查询</button>
          </view>
        </view>

        <view v-if="cardError" class="club-card error-card" role="alert">{{ cardError }}</view>

        <view v-if="cardPreview" class="club-card">
          <view class="card-head">
            <text class="card-title">{{ cardPreview.batch_name }}</text>
            <text class="sub-status" :class="cardPreview.status === 'unused' ? 'sub-status--active' : 'sub-status--paused'">
              {{ cardPreview.status === 'unused' ? '可兑换' : cardPreview.status === 'redeemed' ? '已兑换' : cardPreview.status === 'voided' ? '已作废' : '已过期' }}
            </text>
          </view>

          <view class="voucher-prod">
            <view class="plan-thumb">
              <ProductCover :src="cardPreview.product_image || '/static/storefront/sample-corn.jpg'" :name="cardPreview.product_name" :emoji-size="44" class="cover-fill" />
            </view>
            <view class="plan-meta">
              <text class="plan-title">{{ cardPreview.product_name }}</text>
              <text class="plan-sub">{{ cardPreview.spec_label || '礼盒装' }} × {{ cardPreview.quantity }}</text>
              <text class="plan-cadence">{{ cardPreview.store_name }} · 有效期至 {{ fmtDate(cardPreview.expires_at) }}</text>
            </view>
          </view>

          <template v-if="cardPreview.status === 'unused'">
            <view v-if="cardPreview.grants_membership_on_redeem" class="member-gift-pill">
              <text>专属福利：兑换提货卡同步免费开通自戎贡耕私域会员</text>
            </view>
            <button v-if="!signedIn" class="club-btn club-btn--primary" @tap="goLogin">登录后 0 元兑换提货卡</button>
            <template v-else>
              <view class="redeem-form">
                <input v-model="redeemAddr.recipient_name" class="form-input" maxlength="32" placeholder="收件人姓名" />
                <input v-model="redeemAddr.recipient_phone" class="form-input" type="number" maxlength="16" placeholder="联系电话（用于冷链派送）" />
                <input v-model="redeemAddr.recipient_address" class="form-input" maxlength="200" placeholder="完整收货地址（省市区 + 街道门牌）" />
              </view>
              <button class="club-btn club-btn--primary" :disabled="busy" @tap="submitRedeemCard">
                {{ busy ? '正在兑换…' : '确认地址 · 0 元兑换提货卡' }}
              </button>
            </template>
          </template>
          <view v-else-if="cardPreview.status === 'redeemed'" class="claimed-note">
            <text>该提货卡已于 {{ fmtDate(cardPreview.redeemed_at || '') }} 兑换成功，农场将新鲜现摘直发。</text>
          </view>
        </view>
      </template>
    </view>

    <!-- 开通周期购地址弹窗 -->
    <view v-if="subscribingPlan" class="sheet-mask" @tap="subscribingPlan = null">
      <view class="sheet-box" @tap.stop>
        <view class="sheet-head">
          <text class="sheet-title">开通周期购 · {{ subscribingPlan.title }}</text>
          <button class="sheet-close" @tap="subscribingPlan = null">×</button>
        </view>
        <text class="sheet-sub">
          将从您的储值余额扣减 ¥{{ subscribingPlan.price_yuan }}（当前余额 ¥{{ wallet ? wallet.balance_yuan : '0.00' }}），共 {{ subscribingPlan.total_cycles }} 期，每 {{ subscribingPlan.cadence_days }} 天配 1 次。
        </text>
        <view class="redeem-form">
          <input v-model="subAddr.recipient_name" class="form-input" maxlength="32" placeholder="收件人姓名" />
          <input v-model="subAddr.recipient_phone" class="form-input" type="number" maxlength="16" placeholder="联系电话" />
          <input v-model="subAddr.recipient_address" class="form-input" maxlength="200" placeholder="配送地址（省市区 + 详细地址）" />
        </view>
        <button class="club-btn club-btn--primary" :disabled="busy" @tap="confirmSubscribe">
          {{ busy ? '正在开通…' : `确认使用余额支付 ¥${subscribingPlan.price_yuan}` }}
        </button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import ProductCover from '@/components/ProductCover.vue'
import { fetchStorefrontFeatures, type StorefrontFeatures } from '@/services/api'
import { fetchAddresses, isLoggedIn } from '@/services/consumer'
import {
  createSubscription,
  fetchMySubscriptions,
  fetchMyWallet,
  fetchPublicSubscriptionPlans,
  fetchPublicWalletTiers,
  previewRedemptionCard,
  redeemCorporateCard,
  skipSubscriptionCycle,
  togglePauseSubscription,
  topupWallet,
  type ConsumerSubscription,
  type ConsumerWallet,
  type RedemptionCardPreview,
  type SubscriptionPlan,
  type WalletTier,
} from '@/services/p1-retention'

const navTop = ref(0)
const navHeight = ref(44)
// #ifdef MP-WEIXIN
{
  const info = typeof uni.getWindowInfo === 'function' ? uni.getWindowInfo() : uni.getSystemInfoSync()
  const capsule = uni.getMenuButtonBoundingClientRect()
  navTop.value = info.statusBarHeight || 0
  if (capsule.width > 0 && capsule.top >= navTop.value) {
    navHeight.value = Math.max(44, capsule.height + 2 * (capsule.top - navTop.value))
  }
}
// #endif

const activeTab = ref<'wallet' | 'subs' | 'card'>('wallet')
const signedIn = ref(isLoggedIn())
const loading = ref(false)
const loadError = ref('')
const busy = ref(false)

const wallet = ref<ConsumerWallet | null>(null)
const features = ref<StorefrontFeatures>({
  private_membership_gate_enabled: true,
  wallet_topup_enabled: false,
  social_gift_enabled: false,
  subscription_box_enabled: false,
})
const tiers = ref<WalletTier[]>([])
const selectedTierId = ref('')

const plans = ref<SubscriptionPlan[]>([])
const mySubs = ref<ConsumerSubscription[]>([])
const subscribingPlan = ref<SubscriptionPlan | null>(null)
const subAddr = ref({
  recipient_name: '',
  recipient_phone: '',
  recipient_address: '',
})

const cardCodeInput = ref('')
const cardPreview = ref<RedemptionCardPreview | null>(null)
const cardError = ref('')
const redeemAddr = ref({
  recipient_name: '',
  recipient_phone: '',
  recipient_address: '',
})

const selectedTier = computed(() => tiers.value.find(t => t.id === selectedTierId.value) || tiers.value[0] || null)

function fmtDate(iso: string) {
  return iso ? iso.slice(0, 10) : ''
}

async function loadAll() {
  signedIn.value = isLoggedIn()
  loading.value = true
  loadError.value = ''
  try {
    const [tierRes, planRes, featRes] = await Promise.allSettled([
      fetchPublicWalletTiers(),
      fetchPublicSubscriptionPlans(),
      fetchStorefrontFeatures(),
    ])
    if (featRes.status === 'fulfilled') {
      features.value = featRes.value
    }
    if (tierRes.status === 'fulfilled') {
      tiers.value = tierRes.value.items
      if (!selectedTierId.value && tiers.value[0]) selectedTierId.value = tiers.value[0].id
    } else {
      loadError.value = '网络异常，暂未能读取储值档位，请下拉刷新重试'
    }
    if (planRes.status === 'fulfilled') plans.value = planRes.value.items

    if (signedIn.value) {
      const [wRes, sRes] = await Promise.allSettled([fetchMyWallet(), fetchMySubscriptions()])
      if (wRes.status === 'fulfilled') {
        wallet.value = wRes.value
        if (wRes.value.tiers.length) {
          tiers.value = wRes.value.tiers
          if (!selectedTierId.value) selectedTierId.value = tiers.value[0]!.id
        }
      }
      if (sRes.status === 'fulfilled') mySubs.value = sRes.value.items
    } else {
      wallet.value = null
      mySubs.value = []
    }
  } finally {
    loading.value = false
  }
}

async function doTopup() {
  if (!selectedTier.value || busy.value) return
  busy.value = true
  try {
    const res = await topupWallet(selectedTier.value.id)
    uni.showToast({ title: `充值成功！到账 ¥${res.credited_yuan}`, icon: 'success' })
    await loadAll()
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '储值失败', icon: 'none' })
  } finally {
    busy.value = false
  }
}

async function openSubscribeSheet(plan: SubscriptionPlan) {
  if (!signedIn.value) {
    goLogin()
    return
  }
  subscribingPlan.value = plan
  if (!subAddr.value.recipient_name && !subAddr.value.recipient_address) {
    try {
      const list = await fetchAddresses()
      const preferred = list.find(a => a.is_default) || list[0]
      if (preferred) {
        subAddr.value.recipient_name = preferred.recipient_name || ''
        subAddr.value.recipient_phone = preferred.recipient_phone || ''
        subAddr.value.recipient_address = [preferred.province, preferred.city, preferred.district, preferred.detail].filter(Boolean).join(' ')
      }
    } catch {
      // keep empty and let user enter manually
    }
  }
}

const subRequestId = ref('')
let subRequestIntentSig = ''
function nextSubRequestId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, ch => {
    const r = (Math.random() * 16) | 0
    return (ch === 'x' ? r : (r & 0x3) | 0x8).toString(16)
  })
}

function buildSubIntentSig(planId: string): string {
  return JSON.stringify([
    planId,
    (subAddr.value.recipient_name || '').trim(),
    (subAddr.value.recipient_phone || '').trim(),
    (subAddr.value.recipient_address || '').trim(),
  ])
}

async function confirmSubscribe() {
  if (!subscribingPlan.value || busy.value) return
  const recName = (subAddr.value.recipient_name || '').trim()
  const recPhone = (subAddr.value.recipient_phone || '').trim()
  const recAddress = (subAddr.value.recipient_address || '').trim()
  if (!recName || !recPhone || !recAddress) {
    uni.showToast({ title: '请完整填写收货信息', icon: 'none' })
    return
  }
  const intentSig = buildSubIntentSig(subscribingPlan.value.id)
  if (!subRequestId.value || subRequestIntentSig !== intentSig) {
    subRequestId.value = nextSubRequestId()
    subRequestIntentSig = intentSig
  }
  busy.value = true
  try {
    await createSubscription({
      plan_id: subscribingPlan.value.id,
      client_request_id: subRequestId.value,
      recipient_name: recName,
      recipient_phone: recPhone,
      recipient_address: recAddress,
      use_wallet: true,
    })
    subscribingPlan.value = null
    subRequestId.value = ''
    subRequestIntentSig = ''
    uni.showToast({ title: '周期购已开通！', icon: 'success' })
    await loadAll()
  } catch (err) {
    const msg = err instanceof Error ? err.message : '开通失败'
    uni.showToast({ title: msg, icon: 'none', duration: 2500 })
    if (msg.includes('余额不足')) {
      subscribingPlan.value = null
      activeTab.value = 'wallet'
    }
  } finally {
    busy.value = false
  }
}

async function doSkip(subId: string) {
  if (busy.value) return
  busy.value = true
  try {
    await skipSubscriptionCycle(subId)
    uni.showToast({ title: '已顺延一期配送', icon: 'success' })
    await loadAll()
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '顺延失败', icon: 'none' })
  } finally {
    busy.value = false
  }
}

async function doTogglePause(subId: string) {
  if (busy.value) return
  busy.value = true
  try {
    const updated = await togglePauseSubscription(subId)
    uni.showToast({ title: updated.status === 'paused' ? '已暂停配送' : '已恢复周期配送', icon: 'none' })
    await loadAll()
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '操作失败', icon: 'none' })
  } finally {
    busy.value = false
  }
}

async function lookupCard() {
  const code = cardCodeInput.value.trim().toUpperCase()
  if (!code || busy.value) return
  cardCodeInput.value = code
  cardError.value = ''
  busy.value = true
  try {
    cardPreview.value = await previewRedemptionCard(code)
  } catch (err) {
    cardPreview.value = null
    cardError.value = err instanceof Error ? err.message : '提货卡查询失败'
  } finally {
    busy.value = false
  }
}

async function submitRedeemCard() {
  if (!cardPreview.value || busy.value) return
  if (!redeemAddr.value.recipient_name.trim() || !redeemAddr.value.recipient_phone.trim() || !redeemAddr.value.recipient_address.trim()) {
    uni.showToast({ title: '请完整填写收货信息', icon: 'none' })
    return
  }
  busy.value = true
  try {
    cardPreview.value = await redeemCorporateCard(cardPreview.value.card_code, {
      recipient_name: redeemAddr.value.recipient_name.trim(),
      recipient_phone: redeemAddr.value.recipient_phone.trim(),
      recipient_address: redeemAddr.value.recipient_address.trim(),
    })
    uni.showToast({
      title: cardPreview.value.membership_auto_granted ? '兑换成功！并已免费开通私域会员' : '兑换成功！礼盒即将现摘直发',
      icon: 'none',
      duration: 2600,
    })
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '兑换失败', icon: 'none' })
  } finally {
    busy.value = false
  }
}

function goLogin() { uni.navigateTo({ url: '/pages/auth/login' }) }
function goBack() {
  if (getCurrentPages().length > 1) uni.navigateBack()
  else uni.reLaunch({ url: '/pages/mine/index' })
}

onLoad(params => {
  if (params?.tab === 'subs' || params?.tab === 'card' || params?.tab === 'wallet') {
    activeTab.value = params.tab
  }
  if (typeof params?.code === 'string' && params.code.trim()) {
    activeTab.value = 'card'
    cardCodeInput.value = params.code.trim().toUpperCase()
    void lookupCard()
  }
})
onShow(() => {
  void loadAll()
})
</script>

<style scoped>
.club-page {
  min-height: 100vh;
  background: #f5f4f1;
  color: #1c1917;
  padding-bottom: calc(32px + env(safe-area-inset-bottom, 0px));
}
.club-nav {
  position: sticky;
  top: 0;
  z-index: 20;
  background: rgba(245, 244, 241, 0.94);
  backdrop-filter: blur(10px);
}
.club-nav-bar { display: flex; align-items: center; justify-content: space-between; padding: 0 12px; }
.club-back { width: 36px; height: 36px; margin: 0; padding: 0; border: 0; background: transparent; display: flex; align-items: center; justify-content: center; }
.club-back::after, .club-tab::after, .tier-card::after, .club-btn::after, .mini-btn::after, .voucher-check-btn::after, .sheet-close::after { border: 0; }
.club-back-chevron { width: 10px; height: 10px; border-left: 2px solid #1c1917; border-bottom: 2px solid #1c1917; transform: rotate(45deg); }
.club-nav-title { font-size: 16px; font-weight: 800; color: #1c1917; }
.club-nav-spacer { width: 36px; }
.club-tabs-wrap { max-width: 720px; margin: 0 auto; padding: 4px 14px 10px; }
.club-tabs { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; padding: 4px; border-radius: 14px; background: #e9e6df; }
.club-tab { margin: 0; padding: 0 6px; height: 36px; line-height: 36px; border-radius: 11px; background: transparent; color: #57534e; font-size: 13px; font-weight: 700; white-space: nowrap; }
.club-tab.active { background: #1c1714; color: #f5d8a2; box-shadow: 0 3px 10px rgba(28, 23, 20, 0.16); }
.club-body { max-width: 720px; margin: 0 auto; padding: 0 14px 20px; display: flex; flex-direction: column; gap: 14px; }
.wallet-hero, .voucher-hero {
  background: linear-gradient(155deg, #1b1613 0%, #302218 55%, #171310 100%);
  border: 1px solid rgba(232, 195, 130, 0.42);
  border-radius: 20px;
  padding: 18px 16px;
  color: #fff8ed;
  box-shadow: 0 12px 28px rgba(27, 22, 19, 0.2);
}
.wallet-hero-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 12px; }
.wallet-kicker { display: inline-block; font-size: 11px; font-weight: 700; color: #f5d8a2; padding: 3px 10px; border-radius: 999px; background: rgba(232, 195, 130, 0.16); border: 1px solid rgba(232, 195, 130, 0.35); }
.wallet-tag { font-size: 11px; color: rgba(255, 248, 237, 0.72); }
.wallet-bal-row { display: flex; align-items: baseline; gap: 4px; margin-bottom: 6px; }
.wallet-yen { font-size: 20px; font-weight: 700; color: #f5d8a2; }
.wallet-amount { font-size: 36px; font-weight: 800; letter-spacing: -0.02em; font-variant-numeric: tabular-nums; }
.wallet-split { display: flex; gap: 8px; font-size: 12px; color: rgba(255, 248, 237, 0.72); }
.club-card { background: #fff; border-radius: 18px; padding: 16px; display: flex; flex-direction: column; gap: 12px; box-shadow: 0 3px 14px rgba(0, 0, 0, 0.035); }
.error-card { color: #dc2430; font-size: 13px; background: #fff5f6; border: 1px solid #fecdd3; }
.card-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.card-title { font-size: 15px; font-weight: 800; color: #1c1917; }
.card-sub { font-size: 12px; color: #78716c; }
.empty-note { text-align: center; color: #9ca3af; font-size: 13px; padding: 18px 0; }
.tier-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.tier-card {
  position: relative;
  margin: 0;
  padding: 18px 8px 12px;
  border-radius: 14px;
  background: #faf9f6;
  border: 1.5px solid #e7e5e4;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  line-height: 1.3;
}
.tier-card.selected { background: #fffaf0; border-color: #d97706; box-shadow: 0 6px 14px rgba(217, 119, 6, 0.14); }
.tier-bonus-pill { position: absolute; top: -1px; right: -1px; padding: 2px 7px; border-radius: 0 12px 0 10px; background: #dc2430; color: #fff; font-size: 10px; font-weight: 700; }
.tier-pay { font-size: 20px; font-weight: 800; color: #1c1917; }
.tier-title { font-size: 11px; color: #57534e; font-weight: 600; }
.tier-total { font-size: 11px; color: #b45309; font-weight: 700; }
.tier-perk-note { font-size: 12px; color: #92400e; background: #fffbeb; padding: 8px 10px; border-radius: 10px; }
.club-btn { width: 100%; height: 44px; display: flex; align-items: center; justify-content: center; margin: 0; padding: 0; border-radius: 12px; font-size: 14px; font-weight: 700; }
.club-btn--primary { background: linear-gradient(135deg, #e02e3a 0%, #c81926 100%); color: #fff; }
.ledger-list { display: flex; flex-direction: column; }
.ledger-row { display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 10px 0; border-bottom: 1px solid #f5f5f4; }
.ledger-row:last-child { border-bottom: 0; }
.ledger-left { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.ledger-note { font-size: 13px; font-weight: 600; color: #1c1917; }
.ledger-time { font-size: 11px; color: #78716c; }
.ledger-delta { font-size: 15px; font-weight: 800; color: #1c1917; white-space: nowrap; }
.ledger-delta.plus { color: #15803d; }
.sub-list, .plan-list { display: flex; flex-direction: column; gap: 12px; }
.my-sub-card { padding: 12px; border-radius: 14px; background: #faf9f6; border: 1px solid #ece8e0; display: flex; flex-direction: column; gap: 5px; }
.my-sub-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.my-sub-title { font-size: 14px; font-weight: 800; color: #1c1917; }
.sub-status { font-size: 11px; font-weight: 700; padding: 2px 9px; border-radius: 999px; white-space: nowrap; }
.sub-status--active { background: #ecfdf3; color: #15803d; }
.sub-status--paused { background: #f3f4f6; color: #6b7280; }
.my-sub-meta { font-size: 12px; color: #44403c; font-weight: 600; }
.my-sub-next { font-size: 12px; color: #b45309; font-weight: 600; }
.my-sub-addr { font-size: 11px; color: #78716c; }
.my-sub-ops { display: flex; gap: 8px; margin-top: 6px; }
.mini-btn { margin: 0; height: 34px; padding: 0 14px; display: inline-flex; align-items: center; justify-content: center; border-radius: 999px; font-size: 12px; font-weight: 700; }
.mini-btn--outline { background: #fff; border: 1px solid #d6d3d1; color: #44403c; }
.mini-btn--gold { background: #fbf3e2; border: 1px solid #f0d8a8; color: #8c5a18; }
.mini-btn--primary { background: #dc2430; color: #fff; }
.plan-card { padding: 12px; border-radius: 14px; background: #fcfbf9; border: 1px solid #ece8e0; display: flex; flex-direction: column; gap: 10px; }
.plan-top, .voucher-prod { display: flex; gap: 12px; }
.plan-thumb { position: relative; width: 76px; height: 76px; border-radius: 12px; overflow: hidden; flex: none; }
.cover-fill { width: 100%; height: 100%; display: block; }
.plan-cycle-tag { position: absolute; top: 4px; left: 4px; padding: 1px 6px; border-radius: 999px; background: #1c1714; color: #f5d8a2; font-size: 10px; font-weight: 700; }
.plan-meta { flex: 1; min-width: 0; display: flex; flex-direction: column; justify-content: center; gap: 4px; }
.plan-title { font-size: 14px; font-weight: 800; color: #1c1917; }
.plan-sub { font-size: 12px; color: #57534e; }
.plan-cadence { font-size: 11px; color: #92400e; font-weight: 600; }
.plan-foot { display: flex; justify-content: space-between; align-items: center; padding-top: 8px; border-top: 1px solid #f1eee8; }
.plan-price-wrap { display: flex; align-items: baseline; gap: 2px; color: #dc2430; }
.plan-yen { font-size: 13px; font-weight: 700; }
.plan-price { font-size: 20px; font-weight: 800; }
.plan-unit { font-size: 11px; color: #78716c; margin-left: 2px; }
.voucher-title { display: block; font-size: 19px; font-weight: 800; margin: 10px 0 6px; }
.voucher-sub { display: block; font-size: 12px; color: rgba(255, 248, 237, 0.76); line-height: 1.55; margin-bottom: 14px; }
.voucher-input-row { display: flex; gap: 8px; }
.voucher-input { flex: 1; height: 42px; padding: 0 12px; border-radius: 11px; background: rgba(255, 255, 255, 0.1); border: 1px solid rgba(255, 255, 255, 0.22); color: #fff; font-size: 14px; font-weight: 700; letter-spacing: 0.04em; box-sizing: border-box; }
.voucher-placeholder { color: rgba(255, 255, 255, 0.45); font-weight: 400; letter-spacing: 0; }
.voucher-check-btn { flex: none; margin: 0; height: 42px; padding: 0 18px; display: inline-flex; align-items: center; justify-content: center; border-radius: 11px; background: linear-gradient(135deg, #f3d499 0%, #dfa958 100%); color: #211810; font-size: 13px; font-weight: 800; }
.member-gift-pill { padding: 8px 12px; border-radius: 10px; background: #fbf3e2; border: 1px solid #f0d8a8; color: #8c5a18; font-size: 12px; font-weight: 700; }
.redeem-form { display: flex; flex-direction: column; gap: 8px; }
.form-input { height: 40px; padding: 0 12px; border-radius: 10px; background: #fafaf9; border: 1px solid #e7e5e4; font-size: 13px; color: #1c1917; box-sizing: border-box; }
.claimed-note { padding: 10px 12px; border-radius: 10px; background: #ecfdf3; color: #15803d; font-size: 12px; font-weight: 600; }
.sheet-mask { position: fixed; inset: 0; z-index: 90; background: rgba(0, 0, 0, 0.55); display: flex; align-items: flex-end; justify-content: center; }
.sheet-box { width: min(100%, 720px); background: #fff; border-radius: 20px 20px 0 0; padding: 16px 16px calc(20px + env(safe-area-inset-bottom, 0px)); box-sizing: border-box; display: flex; flex-direction: column; gap: 12px; }
.sheet-head { display: flex; justify-content: space-between; align-items: center; }
.sheet-title { font-size: 15px; font-weight: 800; color: #1c1917; }
.sheet-close { margin: 0; width: 32px; height: 32px; padding: 0; background: #f4f4f5; border-radius: 50%; font-size: 20px; color: #52525b; display: flex; align-items: center; justify-content: center; }
.sheet-sub { font-size: 12px; color: #6b7280; line-height: 1.5; }
</style>
