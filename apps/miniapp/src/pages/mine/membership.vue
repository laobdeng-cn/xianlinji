<template>
  <view class="member-page">
    <view class="mem-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="mem-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="mem-nav-back" aria-label="返回" @tap="goBack">
          <view class="mem-back-chevron" aria-hidden="true" />
        </button>
        <text class="mem-nav-title" role="heading">会员与积分</text>
        <view class="mem-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="member-body">
      <!-- 加载 / 未登录 / 失败态 -->
      <view v-if="!membership && !signedIn && !loading && !error" class="invite-guest-wrap">
        <InviteGateCard mode="membership" :initial-code="incomingInvite" />

        <view class="mem-card guest-perks-card">
          <view class="card-head">
            <text class="card-title">私域会员四大专享礼遇</text>
            <text class="guest-perks-sub">受邀即享</text>
          </view>
          <view class="guest-perks-grid">
            <view class="guest-perk-item">
              <text class="guest-perk-kicker">01 · 产地直播</text>
              <text class="guest-perk-name">实景挑货直发</text>
              <text class="guest-perk-desc">直连核心产区直播间，现摘现发所见即所得</text>
            </view>
            <view class="guest-perk-item">
              <text class="guest-perk-kicker">02 · 邀友双奖</text>
              <text class="guest-perk-name">积分与无门槛券</text>
              <text class="guest-perk-desc">限额邀请好友开通，双方同步获赠积分与礼券</text>
            </view>
            <view class="guest-perk-item">
              <text class="guest-perk-kicker">03 · 品质溯源</text>
              <text class="guest-perk-name">一物一档可查</text>
              <text class="guest-perk-desc">平台核验产区批次与采摘档案，冷链锁鲜直达</text>
            </view>
            <view class="guest-perk-item">
              <text class="guest-perk-kicker">04 · 专属服务</text>
              <text class="guest-perk-name">鲜货预留与售后</text>
              <text class="guest-perk-desc">礼盒定制、售后优先跟进与应季鲜货优先预留</text>
            </view>
          </view>
        </view>

        <view class="mem-card guest-faq-card">
          <text class="guest-faq-title">如何获得邀请码？</text>
          <text class="guest-faq-copy">自戎贡耕仅面向受邀会员开放下单与直播服务。您可以向已入会的亲友索取个人专属邀请码，或联系平台客服咨询定向体验名额。</text>
        </view>
      </view>
      <view v-else-if="!membership" class="mem-card mem-empty" role="status">
        <view class="empty-crown-wrap" aria-hidden="true">
          <image class="empty-crown-icon" src="/static/storefront/icons/member-crown-gold.png" mode="aspectFit" />
        </view>
        <text class="empty-title">{{ loading ? '正在加载会员信息…' : error || '登录后查看会员和积分' }}</text>
        <text v-if="!loading && !error" class="empty-desc">凭老会员或官方邀请码立即开通自戎贡耕私域会员</text>
        <button v-if="!loading" class="mem-primary empty-cta" @tap="signedIn ? load() : libraryLogin()">
          {{ signedIn ? '重新加载' : '去登录' }}
        </button>
      </view>

      <template v-else>
        <!-- 卡片 1：黑金自戎贡耕会员主卡 -->
        <view class="member-hero">
          <view class="hero-sheen" aria-hidden="true" />
          <view class="hero-arc" aria-hidden="true" />

          <view class="hero-top">
            <view class="hero-badge-circle" aria-hidden="true">
              <image class="hero-crown-icon" src="/static/storefront/icons/member-crown-gold.png" mode="aspectFit" />
            </view>

            <view class="hero-copy">
              <view class="hero-title-row">
                <text class="hero-name">自戎贡耕会员</text>
                <text class="hero-status" :class="{ 'hero-status--active': membership.status === 'active' }">
                  {{ membershipLabel }}
                </text>
              </view>
              <text class="hero-expiry">
                {{
                  membership.expires_at
                    ? (membership.invited_by_name ? `受邀于 ${membership.invited_by_name} · ` : '') + '有效期至 ' + date(membership.expires_at)
                    : membership.invite_only
                      ? '会员推荐邀请制 · 凭邀请码立即开通'
                      : membership.can_activate
                        ? '开通后有效 ' + membership.term_days + ' 天'
                        : '会员资格与有效期可在此查看'
                }}
              </text>
            </view>

            <button
              v-if="membership.can_activate"
              class="hero-activate"
              :disabled="activating"
              @tap="activate"
            >
              {{ activating ? '开通中…' : '免费开通' }}
            </button>
          </view>

          <view class="hero-divider" aria-hidden="true" />

          <view v-if="membership.points_enabled" class="hero-perks">
            <view class="hero-perk">
              <image class="perk-icon" src="/static/storefront/icons/member-coins-gold.png" mode="aspectFit" aria-hidden="true" />
              <view class="perk-copy">
                <text class="perk-title">消费得积分</text>
                <text class="perk-desc">每消费 ¥1 赠 1 积分</text>
              </view>
            </view>
            <view class="hero-perk hero-perk--sep">
              <image class="perk-icon" src="/static/storefront/icons/member-tag-gold.png" mode="aspectFit" aria-hidden="true" />
              <view class="perk-copy">
                <text class="perk-title">下单抵现金</text>
                <text class="perk-desc">每单最高抵扣商品金额 10%</text>
              </view>
            </view>
          </view>
          <text v-else class="hero-closed-note">积分权益暂未开放，会员资格和有效期可在此查看。</text>
        </view>

        <!-- 非有效会员：输入邀请码立即开通 -->
        <InviteGateCard
          v-if="membership.status !== 'active' && membership.invite_only"
          mode="membership"
          :suspended="membership.status === 'suspended'"
          :initial-code="incomingInvite"
          @activated="onInviteActivated"
        />

        <!-- 有效会员：专属邀请函（限额发放） -->
        <view v-if="membership.status === 'active' && inviteInfo?.my_invite_code" class="mem-card invite-card">
          <view class="card-head">
            <text class="card-title">我的专属邀请函</text>
            <view class="quota-pill">
              <text>{{ inviteInfo.remaining_invites > 0 ? `剩余名额 ${inviteInfo.remaining_invites} / ${inviteInfo.invite_quota}` : '本期名额已用完' }}</text>
            </view>
          </view>
          <text v-if="inviteInfo.remaining_invites <= 0" class="invite-desc">
            您的本期免费邀请名额已全部用完，已成功邀请的好友权益不受影响。
          </text>
          <text v-else class="invite-desc">
            免费邀请亲友加入自戎贡耕：亲友校验通过立即加入，亲友得 {{ inviteInfo.reward_points }} 积分<template v-if="inviteInfo.welcome_coupon"> + {{ couponGiftLabel(inviteInfo.welcome_coupon) }}</template>，您获 {{ inviteInfo.inviter_reward_points }} 积分<template v-if="inviteInfo.inviter_coupon"> + {{ couponGiftLabel(inviteInfo.inviter_coupon) }}</template>。
          </text>
          <view class="invite-code-box">
            <text class="invite-code-val">{{ inviteInfo.my_invite_code }}</text>
            <text class="invite-code-tag">免费邀请码</text>
          </view>
          <view class="invite-actions">
            <button class="mem-outline invite-btn" :disabled="inviteExhausted" @tap="copyMyInviteCode">复制邀请码</button>
            <button class="mem-outline invite-btn" :disabled="inviteExhausted" @tap="copyMyInviteLink">复制邀请链接</button>
          </view>
          <button class="poster-launch-btn" :disabled="inviteExhausted" @tap="openInvitePoster">
            {{ inviteExhausted ? '本期名额已用完' : '做邀请海报' }}
          </button>
          <view class="club-quick-links">
            <button class="gift-history-link" @tap="openMyGifts">我的赠礼 ›</button>
            <button class="gift-history-link" @tap="openClubWallet('wallet')">会员储值 ›</button>
            <button class="gift-history-link" @tap="openClubWallet('subs')">周期购 ›</button>
            <button class="gift-history-link" @tap="openClubWallet('card')">提货卡 ›</button>
          </view>
          <view class="gift-history-row gift-history-row--local">
            <button class="gift-history-link" @tap="openLocalHub('pickup')">定点自提 ›</button>
            <button class="gift-history-link" @tap="openLocalHub('group')">单位集采 ›</button>
            <button class="gift-history-link" @tap="openLocalHub('referral')">老带新榜 ›</button>
          </view>
          <view v-if="inviteInfo.invited_friends.length" class="invited-list">
            <text class="invited-head">已成功邀请 {{ inviteInfo.invited_friends.length }} 位好友</text>
            <view v-for="friend in inviteInfo.invited_friends" :key="friend.id" class="invited-row">
              <text class="invited-name">{{ friend.nickname }}</text>
              <text class="invited-meta">{{ date(friend.joined_at) }} · +{{ friend.inviter_points_granted }}积分</text>
            </view>
          </view>
        </view>

        <!-- 卡片 2：我的积分 -->
        <view id="member-points" class="mem-card points-card">
          <view class="card-head">
            <text class="card-title">我的积分</text>
            <view v-if="wallet?.next_expiry" class="expiry-pill">
              <text>最近到期 {{ date(wallet.next_expiry) }}</text>
            </view>
          </view>

          <template v-if="wallet">
            <view class="balance-row">
              <text class="balance-num">{{ formatPoints(wallet.balance) }}</text>
              <text class="balance-unit">可用积分</text>
            </view>

            <view class="points-rules">
              <text class="rules-text">
                {{
                  wallet.enabled
                    ? `${wallet.points_per_yuan} 积分可抵 ¥1，积分自获得起有效 ${wallet.expiry_days} 天。每单最多抵扣商品金额的 10%，且最多使用 ${wallet.order_cap} 积分。`
                    : '积分抵扣暂未开放，当前积分余额与历史记录将为您保留。'
                }}
              </text>
            </view>

            <button v-if="wallet.enabled && wallet.balance > 0" class="mem-primary points-cta" @tap="browse">
              选购商品，到结算页兑换抵扣
            </button>
            <button v-else-if="wallet.enabled" class="mem-outline points-cta" @tap="browse">
              去逛逛，下单赚积分
            </button>
          </template>

          <view v-if="error" class="points-error" role="alert">
            <text class="error-text">{{ error }}</text>
            <button class="mem-outline retry-btn" :disabled="loading" @tap="loadPoints()">重新加载积分</button>
          </view>
        </view>

        <!-- 卡片 3：积分流水 -->
        <view v-if="wallet" class="mem-card ledger-card">
          <view class="card-head">
            <text class="card-title">积分流水</text>
          </view>

          <view v-if="!wallet.items.length" class="ledger-empty">
            <image class="ledger-empty-icon" src="/static/storefront/icons/member-clock-gray.png" mode="aspectFit" aria-hidden="true" />
            <text class="ledger-empty-title">暂无积分记录</text>
            <text class="ledger-empty-desc">有效会员确认收货后，积分变动将记录在这里。</text>
          </view>

          <view v-else class="ledger-list">
            <view
              v-for="entry in wallet.items"
              :key="entry.id"
              class="point-row"
              :class="{ 'point-row--link': !!entry.order_id }"
              @tap="openOrder(entry.order_id)"
            >
              <view class="point-icon-wrap" :class="rowIconTone(entry.kind)" aria-hidden="true">
                <image class="point-icon" :src="rowIconSrc(entry.kind)" mode="aspectFit" />
              </view>

              <view class="point-info">
                <text class="point-title">{{ eventLabels[entry.kind] || '积分调整' }}</text>
                <text class="point-date">{{ date(entry.created_at) }}</text>
              </view>

              <view class="point-right">
                <text class="point-delta" :class="{ 'point-delta--plus': entry.delta > 0, 'point-delta--muted': entry.kind === 'expire' }">
                  {{ entry.delta > 0 ? '+' : '' }}{{ entry.delta || '—' }}
                </text>
                <text v-if="entry.order_id" class="point-chevron" aria-hidden="true">›</text>
              </view>
            </view>

            <button v-if="wallet.has_more" class="mem-outline load-more-btn" :disabled="loading" @tap="loadPoints(true)">
              {{ loading ? '加载中…' : '加载更多' }}
            </button>
          </view>
        </view>
      </template>
    </view>

    <InvitePosterModal
      v-if="inviteInfo?.my_invite_code"
      :open="posterOpen"
      :inviter-name="inviterDisplayName"
      :invite-code="inviteInfo.my_invite_code"
      :remaining-invites="inviteInfo.remaining_invites"
      :invite-quota="inviteInfo.invite_quota"
      :reward-points="inviteInfo.reward_points"
      :coupon-label="inviteInfo.welcome_coupon ? couponGiftLabel(inviteInfo.welcome_coupon) : ''"
      @close="posterOpen = false"
    />
  </view>
</template>

<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import InviteGateCard from '@/components/InviteGateCard.vue'
import InvitePosterModal from '@/components/InvitePosterModal.vue'
import { fetchMe, isLoggedIn, token } from '@/services/consumer'
import { libraryError, libraryLogin } from '@/services/consumer-library'
import {
  activateMembership,
  buildInviteShareUrl,
  capturePendingInvite,
  couponGiftLabel,
  fetchMembership,
  fetchMyInvites,
  fetchPoints,
  readPendingInvite,
  type MemberInvites,
  type Membership,
  type PointsWallet,
} from '@/services/membership'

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

const membership = ref<Membership>()
const inviteInfo = ref<MemberInvites>()
const posterOpen = ref(false)
const inviterDisplayName = ref('自戎贡耕会员')
const wallet = ref<PointsWallet>()
const incomingInvite = ref('')
const signedIn = ref(false)
const error = ref('')
const loading = ref(false)
const activating = ref(false)
let focusPoints = false

const eventLabels: Record<string, string> = {
  earn: '确认收货获得积分',
  invite_welcome: '受邀开通会员赠积分',
  invite_referral: '邀请好友入会赠积分',
  hold: '订单积分占用',
  redeem: '支付核销积分',
  release: '订单关闭返还积分',
  refund_return: '退款返还抵扣积分',
  refund_reversal: '退款扣回赠送积分',
  expire: '积分到期',
}

const inviteExhausted = computed(() => Boolean(inviteInfo.value && inviteInfo.value.remaining_invites <= 0))

const membershipLabel = computed(() =>
  membership.value?.status === 'active'
    ? '权益生效中'
    : membership.value?.status === 'suspended'
      ? '已暂停'
      : membership.value?.status === 'expired'
        ? '会员已到期'
        : '待受邀开通',
)

function date(value: string) {
  return new Date(Date.parse(value) + 28800000).toISOString().slice(0, 10)
}

function formatPoints(value: number) {
  return Number(value || 0).toLocaleString('en-US')
}

function rowIconSrc(kind: string) {
  if (kind === 'earn' || kind === 'invite_welcome' || kind === 'invite_referral') return '/static/storefront/icons/member-star-red.png'
  if (kind === 'release' || kind === 'refund_return') return '/static/storefront/icons/member-return-red.png'
  if (kind === 'hold' || kind === 'redeem') return '/static/storefront/icons/member-ticket-dark.png'
  return '/static/storefront/icons/member-clock-gray.png'
}

function rowIconTone(kind: string) {
  if (kind === 'earn' || kind === 'invite_welcome' || kind === 'invite_referral' || kind === 'release' || kind === 'refund_return') return 'point-icon-wrap--blush'
  return 'point-icon-wrap--gray'
}

function copyMyInviteCode() {
  if (inviteExhausted.value) {
    uni.showToast({ title: '本期邀请名额已用完', icon: 'none' })
    return
  }
  const code = inviteInfo.value?.my_invite_code
  if (!code) return
  uni.setClipboardData({ data: code, success: () => uni.showToast({ title: '邀请码已复制', icon: 'none' }) })
}

function openInvitePoster() {
  if (inviteExhausted.value) {
    uni.showToast({ title: '本期邀请名额已用完', icon: 'none' })
    return
  }
  posterOpen.value = true
}

function openMyGifts() {
  uni.navigateTo({ url: '/pages/gift/claim' })
}

function openClubWallet(tab: 'wallet' | 'subs' | 'card') {
  uni.navigateTo({ url: '/pages/club/wallet?tab=' + tab })
}

function openLocalHub(tab: 'pickup' | 'group' | 'referral') {
  uni.navigateTo({ url: '/pages/club/local?tab=' + tab })
}

function copyMyInviteLink() {
  if (inviteExhausted.value) {
    uni.showToast({ title: '本期邀请名额已用完', icon: 'none' })
    return
  }
  const code = inviteInfo.value?.my_invite_code
  if (!code) return
  const link = buildInviteShareUrl(code)
  uni.setClipboardData({
    data: `我在自戎贡耕邀请您加入私域会员（邀请码：${code}），点击立得积分与无门槛礼券：${link}`,
    success: () => uni.showToast({ title: '专属邀请链接已复制', icon: 'none' }),
  })
}

function onInviteActivated() {
  void load()
}

function browse() {
  uni.reLaunch({ url: '/pages/index/index' })
}

function openOrder(id: string | null) {
  if (id) uni.navigateTo({ url: '/pages/orders/detail?id=' + encodeURIComponent(id) })
}

async function loadPoints(append = false) {
  const access = token()
  if (!access || loading.value) return
  loading.value = true
  error.value = ''
  try {
    const previous = append ? wallet.value?.items || [] : []
    const result = await fetchPoints(previous.length)
    if (access === token()) wallet.value = { ...result, items: [...previous, ...result.items] }
  } catch (reason) {
    if (access === token()) error.value = libraryError(reason)
  } finally {
    loading.value = false
  }
}

async function load() {
  const access = token()
  signedIn.value = isLoggedIn()
  incomingInvite.value = readPendingInvite()
  membership.value = undefined
  inviteInfo.value = undefined
  wallet.value = undefined
  error.value = ''
  if (!access) return
  loading.value = true
  try {
    const result = await fetchMembership()
    if (access === token()) membership.value = result
  } catch (reason) {
    if (access === token()) error.value = libraryError(reason)
  } finally {
    loading.value = false
  }
  if (!membership.value || access !== token()) return
  await Promise.all([
    loadPoints(),
    fetchMe().then(me => { if (access === token() && me?.nickname) inviterDisplayName.value = me.nickname }).catch(() => {}),
    membership.value.status === 'active'
      ? fetchMyInvites().then(res => { if (access === token()) inviteInfo.value = res }).catch(() => {})
      : Promise.resolve(),
  ])
  if (focusPoints) {
    focusPoints = false
    await nextTick()
    uni.pageScrollTo({ selector: '#member-points', duration: 200 })
  }
}

async function activate() {
  if (activating.value || !membership.value?.can_activate) return
  const access = token()
  activating.value = true
  try {
    const result = await activateMembership()
    if (access === token()) {
      membership.value = result
      uni.showToast({ title: '自戎贡耕会员已开通', icon: 'success' })
    }
  } catch (reason) {
    uni.showToast({ title: libraryError(reason), icon: 'none' })
  } finally {
    activating.value = false
  }
}

function parseInviteFromScene(raw?: string): string {
  if (!raw) return ''
  let decoded = raw
  try {
    decoded = decodeURIComponent(raw)
  } catch { /* keep raw */ }
  const cleaned = decoded.trim()
  if (!cleaned) return ''
  for (const part of cleaned.split('&')) {
    const [k, v] = part.split('=')
    if (v && (k === 'i' || k === 'invite' || k === 'code')) {
      return v.trim()
    }
  }
  return /^[A-Za-z0-9-]{4,24}$/.test(cleaned) ? cleaned : ''
}

onLoad(params => {
  focusPoints = params?.focus === 'points'
  const direct = typeof params?.invite === 'string' && params.invite.trim() ? params.invite.trim() : ''
  const fromScene = typeof params?.scene === 'string' ? parseInviteFromScene(params.scene) : ''
  const seed = direct || fromScene
  if (seed) {
    incomingInvite.value = capturePendingInvite(seed)
  } else {
    incomingInvite.value = readPendingInvite()
  }
})
onShow(() => {
  void load()
})
</script>

<style scoped src="./membership.css"></style>
