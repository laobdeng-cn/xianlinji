<template>
  <view class="gift-page ui-page">
    <view class="gift-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="gift-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="gift-back" aria-label="返回" @tap="goBack">
          <view class="gift-back-chevron" aria-hidden="true" />
        </button>
        <text class="gift-nav-title">{{ giftCode ? '自戎贡耕 · 好友赠礼' : '我的赠礼记录' }}</text>
        <view class="gift-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="gift-body">
      <!-- 模式 A：查看 / 转发 / 领取指定礼盒卡片 -->
      <template v-if="giftCode">
        <view v-if="loading" class="gift-state-card">正在开启自戎贡耕礼盒…</view>

        <view v-else-if="errorText || !card" class="gift-state-card">
          <text class="state-title">暂时无法打开礼盒</text>
          <text class="state-sub">{{ errorText || '请核对赠礼链接是否完整' }}</text>
          <button class="gift-btn gift-btn--primary" @tap="loadCard">重新加载</button>
        </view>

        <template v-else>
          <!-- 黑金朱红信封礼盒主卡 -->
          <view class="envelope-card">
            <view class="env-head">
              <text class="env-kicker">自戎贡耕 · 挚友心意礼盒</text>
              <text class="env-status" :class="`env-status--${card.status}`">{{ statusLabel(card.status) }}</text>
            </view>

            <text class="env-sender">{{ card.sender_name }} 送您一份产地好礼</text>
            <view class="env-blessing-box">
              <text class="env-blessing">“{{ card.blessing_text }}”</text>
            </view>

            <view class="env-product">
              <view class="env-thumb">
                <ProductCover :src="card.product_image || '/static/storefront/sample-corn.jpg'" :name="card.product_name" :emoji-size="48" class="cover-fill" />
              </view>
              <view class="env-prod-meta">
                <text class="env-prod-name">{{ card.product_name }}</text>
                <text class="env-prod-spec">{{ card.spec_label || card.unit }} × {{ card.quantity }}</text>
                <text class="env-prod-store">{{ card.store_name }} · 冷链直发</text>
              </view>
            </view>

            <view class="env-foot">
              <text class="env-code">礼盒编号 {{ card.gift_code }}</text>
              <text class="env-expire">{{ card.status === 'pending_claim' ? '有效期至 ' + fmtDate(card.expires_at) : card.claimed_at ? '领取于 ' + fmtDate(card.claimed_at) : '' }}</text>
            </view>
          </view>

          <!-- 状态 1：已领取 -->
          <view v-if="card.status === 'claimed'" class="gift-panel">
            <view class="claimed-banner">
              <text class="claimed-title">好礼已成功领取</text>
              <text class="claimed-sub">农场将按地址新鲜现摘直发，物流与签收进展可在订单详情或平台客服处查询。</text>
            </view>
            <view v-if="card.membership_auto_granted && card.is_claimer" class="auto-member-box">
              <text class="auto-member-title">已为您同步开通自戎贡耕私域会员</text>
              <text class="auto-member-sub">新人积分与专属邀友名额已到账，可直接观看直播与选购全场农产。</text>
              <button class="gift-btn gift-btn--gold" @tap="goMembership">查看我的会员与邀请函</button>
            </view>
            <view v-if="card.recipient_summary" class="addr-summary">
              <text class="addr-summary-label">收件信息</text>
              <text class="addr-summary-val">{{ card.recipient_summary.name }} · {{ card.recipient_summary.phone_masked }}</text>
              <text class="addr-summary-val">{{ card.recipient_summary.region }} {{ card.recipient_summary.address_line || '' }}</text>
            </view>
            <button class="gift-btn gift-btn--outline" @tap="goHome">逛逛自戎贡耕首页</button>
          </view>

          <!-- 状态 2：已撤回或过期 -->
          <view v-else-if="card.status !== 'pending_claim'" class="gift-panel">
            <text class="panel-title">{{ card.status === 'cancelled' ? '该礼盒已被送礼人撤回' : '该礼盒已超过 7 天领取期' }}</text>
            <text class="panel-sub">您可以返回首页逛逛更多当季直供农产。</text>
            <button class="gift-btn gift-btn--primary" @tap="goHome">返回首页</button>
          </view>

          <!-- 状态 3：待领取（送礼人视角：转发给好友 / 撤回；也提供演练预览领取表单开关） -->
          <view v-else-if="card.is_sender && !previewClaimForm" class="gift-panel">
            <text class="panel-title">礼盒已备好，快转发给微信好友吧</text>
            <text class="panel-sub">好友点开链接即可自己填写收货地址 0 元领取，无需提前询问地址；若好友尚非会员，领取同时还将免费解锁自戎贡耕私域会员资格。</text>

            <!-- #ifdef MP-WEIXIN -->
            <button class="gift-btn gift-btn--primary" open-type="share">直接转发给微信好友</button>
            <!-- #endif -->
            <!-- #ifndef MP-WEIXIN -->
            <button class="gift-btn gift-btn--primary" @tap="copyShareLink">复制赠礼链接发给好友</button>
            <!-- #endif -->
            <view class="sender-sub-actions">
              <button class="gift-btn gift-btn--outline" @tap="previewClaimForm = true">预览好友领取表单</button>
              <button class="gift-btn gift-btn--danger" :disabled="submitting" @tap="cancelGift">
                {{ submitting ? '处理中…' : '撤回并退还库存' }}
              </button>
            </view>
          </view>

          <!-- 状态 4：待领取（收礼人视角 / 演练预览：填写地址 0 元领取） -->
          <view v-else class="gift-panel">
            <view v-if="card.grants_membership_on_claim" class="member-gift-pill">
              <text>受邀专属福利：领取好礼同步免费开通自戎贡耕私域会员</text>
            </view>
            <text class="panel-title">填写收货地址 · 0 元领取好礼</text>
            <text v-if="!signedIn" class="panel-sub">请先登录账号，填写收货地址后即可立即领取这份心意好礼。</text>

            <template v-if="!signedIn">
              <button class="gift-btn gift-btn--primary" @tap="goLogin">登录后 0 元领取好礼</button>
            </template>

            <template v-else>
              <view class="claim-form">
                <view class="form-row">
                  <text class="form-label">收件人姓名</text>
                  <input v-model="addr.recipient_name" class="form-input" maxlength="32" placeholder="请填写收件人姓名" />
                </view>
                <view class="form-row">
                  <text class="form-label">联系电话</text>
                  <input v-model="addr.recipient_phone" class="form-input" type="number" maxlength="16" placeholder="用于冷链派送联系" />
                </view>
                <view class="form-grid-3">
                  <view class="form-row">
                    <text class="form-label">省份</text>
                    <input v-model="addr.recipient_province" class="form-input" maxlength="32" placeholder="如 四川省" />
                  </view>
                  <view class="form-row">
                    <text class="form-label">城市</text>
                    <input v-model="addr.recipient_city" class="form-input" maxlength="32" placeholder="如 成都市" />
                  </view>
                  <view class="form-row">
                    <text class="form-label">区县</text>
                    <input v-model="addr.recipient_district" class="form-input" maxlength="32" placeholder="如 高新区" />
                  </view>
                </view>
                <view class="form-row">
                  <text class="form-label">详细地址</text>
                  <input v-model="addr.recipient_address_line" class="form-input" maxlength="180" placeholder="街道、小区、门牌号" />
                </view>
              </view>

              <text v-if="claimError" class="claim-error" role="alert">{{ claimError }}</text>

              <button class="gift-btn gift-btn--primary" :disabled="submitting" @tap="submitClaim">
                {{ submitting ? '正在领取…' : '确认地址 · 0 元领取好礼' }}
              </button>
              <button v-if="card.is_sender" class="gift-btn gift-btn--outline" style="margin-top: 10px;" @tap="previewClaimForm = false">
                返回送礼人转发视图
              </button>
            </template>
          </view>
        </template>
      </template>

      <!-- 模式 B：我的赠礼记录（我送出的 / 我收到的） -->
      <template v-else>
        <view class="mine-tabs">
          <button class="mine-tab" :class="{ active: listTab === 'sent' }" @tap="listTab = 'sent'">
            我送出的（{{ myGifts.sent.length }}）
          </button>
          <button class="mine-tab" :class="{ active: listTab === 'received' }" @tap="listTab = 'received'">
            我收到的（{{ myGifts.received.length }}）
          </button>
        </view>

        <view v-if="loading" class="gift-state-card">正在加载赠礼记录…</view>
        <view v-else-if="!signedIn" class="gift-state-card">
          <text class="state-title">登录后查看您的赠礼记录</text>
          <button class="gift-btn gift-btn--primary" @tap="goLogin">去登录</button>
        </view>
        <view v-else-if="!shownList.length" class="gift-state-card">
          <text class="state-title">{{ listTab === 'sent' ? '还没有送出过礼盒' : '还没有收到过好友赠礼' }}</text>
          <text class="state-sub">在任意商品详情页点击「送给好友」，无需问地址即可一键赠礼。</text>
          <button class="gift-btn gift-btn--primary" @tap="goHome">去挑一份好礼</button>
        </view>
        <view v-else class="gift-list">
          <view v-for="item in shownList" :key="item.id" class="gift-list-card" @tap="openGift(item.gift_code)">
            <view class="list-card-head">
              <text class="list-code">{{ item.gift_code }}</text>
              <text class="env-status" :class="`env-status--${item.status}`">{{ statusLabel(item.status) }}</text>
            </view>
            <view class="list-card-body">
              <view class="list-thumb">
                <ProductCover :src="item.product_image || '/static/storefront/sample-corn.jpg'" :name="item.product_name" :emoji-size="40" class="cover-fill" />
              </view>
              <view class="list-meta">
                <text class="list-name">{{ item.product_name }}</text>
                <text class="list-spec">{{ item.spec_label || item.unit }} × {{ item.quantity }} · ¥{{ item.total_amount }}</text>
                <text class="list-blessing">“{{ item.blessing_text }}”</text>
              </view>
            </view>
          </view>
        </view>
      </template>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onShareAppMessage, onShow } from '@dcloudio/uni-app'
import ProductCover from '@/components/ProductCover.vue'
import { isLoggedIn } from '@/services/consumer'
import {
  cancelGiftOrder,
  claimGiftOrder,
  fetchMyGifts,
  fetchPublicGift,
  type GiftCard,
} from '@/services/gifts-presale'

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

const giftCode = ref('')
const signedIn = ref(isLoggedIn())
const loading = ref(true)
const submitting = ref(false)
const errorText = ref('')
const claimError = ref('')
const card = ref<GiftCard | null>(null)
const previewClaimForm = ref(false)
const listTab = ref<'sent' | 'received'>('sent')
const myGifts = ref<{ sent: GiftCard[]; received: GiftCard[] }>({ sent: [], received: [] })

const addr = ref({
  recipient_name: '',
  recipient_phone: '',
  recipient_province: '四川省',
  recipient_city: '宜宾市',
  recipient_district: '翠屏区',
  recipient_address_line: '',
})

const shownList = computed(() => (listTab.value === 'sent' ? myGifts.value.sent : myGifts.value.received))

function statusLabel(status: GiftCard['status']) {
  if (status === 'pending_claim') return '待领取'
  if (status === 'claimed') return '已领取'
  if (status === 'cancelled') return '已撤回'
  return '已过期'
}

function fmtDate(iso: string) {
  return iso ? iso.slice(0, 10) : ''
}

function buildGiftShareUrl() {
  const path = `/pages/gift/claim?code=${encodeURIComponent(giftCode.value)}`
  // #ifdef H5
  if (typeof window !== 'undefined' && window.location?.origin) {
    return `${window.location.origin}/#${path}`
  }
  // #endif
  return `礼盒编号 ${giftCode.value}`
}

async function loadCard() {
  signedIn.value = isLoggedIn()
  loading.value = true
  errorText.value = ''
  try {
    if (giftCode.value) {
      card.value = await fetchPublicGift(giftCode.value)
    } else if (signedIn.value) {
      myGifts.value = await fetchMyGifts()
    }
  } catch (err) {
    errorText.value = err instanceof Error ? err.message : '加载失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

function copyShareLink() {
  const text = `送你一份「自戎贡耕」产地好礼，点击填地址 0 元领取：${buildGiftShareUrl()}`
  uni.setClipboardData({
    data: text,
    success: () => uni.showToast({ title: '赠礼链接已复制，快去微信粘贴给好友', icon: 'none', duration: 2400 }),
  })
}

async function cancelGift() {
  if (!card.value || submitting.value) return
  submitting.value = true
  try {
    card.value = await cancelGiftOrder(card.value.gift_code)
    uni.showToast({ title: '已撤回礼盒并退还库存', icon: 'success' })
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '撤回失败', icon: 'none' })
  } finally {
    submitting.value = false
  }
}

async function submitClaim() {
  if (!card.value || submitting.value) return
  claimError.value = ''
  if (!addr.value.recipient_name.trim() || !addr.value.recipient_phone.trim() || !addr.value.recipient_address_line.trim()) {
    claimError.value = '请完整填写收件人姓名、联系电话与详细地址'
    return
  }
  submitting.value = true
  try {
    card.value = await claimGiftOrder(card.value.gift_code, {
      recipient_name: addr.value.recipient_name.trim(),
      recipient_phone: addr.value.recipient_phone.trim(),
      recipient_province: addr.value.recipient_province.trim() || '四川省',
      recipient_city: addr.value.recipient_city.trim() || '宜宾市',
      recipient_district: addr.value.recipient_district.trim(),
      recipient_address_line: addr.value.recipient_address_line.trim(),
    })
    previewClaimForm.value = false
    uni.showToast({ title: '领取成功！好礼将新鲜直发', icon: 'success' })
  } catch (err) {
    claimError.value = err instanceof Error ? err.message : '领取失败，请重试'
  } finally {
    submitting.value = false
  }
}

function openGift(code: string) {
  uni.navigateTo({ url: '/pages/gift/claim?code=' + encodeURIComponent(code) })
}
function goLogin() { uni.navigateTo({ url: '/pages/auth/login' }) }
function goMembership() { uni.navigateTo({ url: '/pages/mine/membership' }) }
function goHome() { uni.reLaunch({ url: '/pages/index/index' }) }
function goBack() {
  if (getCurrentPages().length > 1) uni.navigateBack()
  else goHome()
}

onLoad(params => {
  giftCode.value = typeof params?.code === 'string' ? params.code.trim().toUpperCase() : ''
})
onShow(() => {
  void loadCard()
})
onShareAppMessage(() => ({
  title: card.value ? `${card.value.sender_name}送你一份「${card.value.product_name}」，点击 0 元领取` : '自戎贡耕 · 好友心意礼盒',
  path: giftCode.value ? `/pages/gift/claim?code=${encodeURIComponent(giftCode.value)}` : '/pages/gift/claim',
}))
</script>

<style scoped>
.gift-page {
  min-height: 100vh;
  background: #f5f4f1;
  color: #1c1917;
  padding-bottom: calc(32px + env(safe-area-inset-bottom, 0px));
}
.gift-nav {
  position: sticky;
  top: 0;
  z-index: 20;
  background: rgba(245, 244, 241, 0.94);
  backdrop-filter: blur(10px);
}
.gift-nav-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 12px;
}
.gift-back {
  width: 36px;
  height: 36px;
  margin: 0;
  padding: 0;
  border: 0;
  background: transparent;
  display: flex;
  align-items: center;
  justify-content: center;
}
.gift-back::after, .gift-btn::after, .mine-tab::after { border: 0; }
.gift-back-chevron {
  width: 10px;
  height: 10px;
  border-left: 2px solid #1c1917;
  border-bottom: 2px solid #1c1917;
  transform: rotate(45deg);
}
.gift-nav-title { font-size: 16px; font-weight: 700; color: #1c1917; }
.gift-nav-spacer { width: 36px; }
.gift-body {
  max-width: 720px;
  margin: 0 auto;
  padding: 12px 14px 24px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.gift-state-card {
  background: #fff;
  border-radius: 16px;
  padding: 28px 18px;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  color: #6b7280;
  font-size: 14px;
}
.state-title { font-size: 16px; font-weight: 700; color: #1c1917; }
.state-sub { font-size: 13px; color: #6b7280; line-height: 1.5; }
.envelope-card {
  background: linear-gradient(155deg, #211813 0%, #3a1f1b 55%, #1c1411 100%);
  border: 1px solid rgba(232, 195, 130, 0.45);
  border-radius: 20px;
  padding: 18px 16px;
  color: #fff8ed;
  box-shadow: 0 14px 32px rgba(33, 24, 19, 0.24);
}
.env-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}
.env-kicker {
  font-size: 11px;
  font-weight: 700;
  color: #f5d8a2;
  padding: 3px 10px;
  border-radius: 999px;
  background: rgba(232, 195, 130, 0.16);
  border: 1px solid rgba(232, 195, 130, 0.35);
}
.env-status {
  font-size: 11px;
  font-weight: 700;
  padding: 3px 9px;
  border-radius: 999px;
}
.env-status--pending_claim { background: rgba(234, 179, 8, 0.24); color: #fde68a; }
.env-status--claimed { background: rgba(34, 197, 94, 0.24); color: #86efac; }
.env-status--cancelled, .env-status--expired { background: rgba(255, 255, 255, 0.14); color: #d4d4d8; }
.env-sender {
  display: block;
  font-size: 19px;
  font-weight: 800;
  margin-bottom: 10px;
}
.env-blessing-box {
  padding: 10px 12px;
  border-radius: 12px;
  background: rgba(255, 248, 237, 0.08);
  border-left: 3px solid #e8c382;
  margin-bottom: 14px;
}
.env-blessing {
  font-size: 13px;
  line-height: 1.55;
  color: #fae7c4;
}
.env-product {
  display: flex;
  gap: 12px;
  padding: 10px;
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.08);
}
.env-thumb {
  width: 68px;
  height: 68px;
  border-radius: 10px;
  overflow: hidden;
  flex: none;
}
.cover-fill { width: 100%; height: 100%; display: block; }
.env-prod-meta {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 4px;
}
.env-prod-name { font-size: 15px; font-weight: 700; color: #fff; }
.env-prod-spec { font-size: 12px; color: #f5d8a2; font-weight: 600; }
.env-prod-store { font-size: 11px; color: rgba(255, 248, 237, 0.68); }
.env-foot {
  display: flex;
  justify-content: space-between;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid rgba(255, 255, 255, 0.12);
  font-size: 11px;
  color: rgba(255, 248, 237, 0.65);
}
.env-code { font-family: ui-monospace, SFMono-Regular, monospace; }
.gift-panel {
  background: #fff;
  border-radius: 18px;
  padding: 18px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  box-shadow: 0 4px 18px rgba(0, 0, 0, 0.04);
}
.panel-title { font-size: 16px; font-weight: 800; color: #1c1917; }
.panel-sub { font-size: 13px; color: #6b7280; line-height: 1.55; }
.member-gift-pill {
  padding: 8px 12px;
  border-radius: 10px;
  background: #fbf3e2;
  border: 1px solid #f0d8a8;
  color: #8c5a18;
  font-size: 12px;
  font-weight: 700;
}
.gift-btn {
  width: 100%;
  height: 44px;
  line-height: 44px;
  margin: 0;
  border-radius: 12px;
  font-size: 14px;
  font-weight: 700;
}
.gift-btn--primary { background: linear-gradient(135deg, #e02e3a 0%, #c81926 100%); color: #fff; }
.gift-btn--gold { background: linear-gradient(135deg, #f3d499 0%, #dfa958 100%); color: #241911; }
.gift-btn--outline { background: #fff; border: 1px solid #d6d3d1; color: #44403c; }
.gift-btn--danger { background: #fff5f6; border: 1px solid #fecdd3; color: #dc2430; }
.sender-sub-actions {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}
.claim-form { display: flex; flex-direction: column; gap: 10px; }
.form-grid-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
.form-row { display: flex; flex-direction: column; gap: 4px; }
.form-label { font-size: 12px; color: #57534e; font-weight: 600; }
.form-input {
  height: 40px;
  padding: 0 10px;
  border-radius: 10px;
  background: #fafaf9;
  border: 1px solid #e7e5e4;
  font-size: 13px;
  color: #1c1917;
  box-sizing: border-box;
}
.claim-error { font-size: 12px; color: #dc2430; }
.claimed-banner {
  padding: 12px;
  border-radius: 12px;
  background: #ecfdf3;
  border: 1px solid #bbf7d0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.claimed-title { font-size: 15px; font-weight: 800; color: #15803d; }
.claimed-sub { font-size: 12px; color: #166534; line-height: 1.5; }
.auto-member-box {
  padding: 14px;
  border-radius: 14px;
  background: linear-gradient(135deg, #211914 0%, #33251a 100%);
  color: #fff8ed;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.auto-member-title { font-size: 14px; font-weight: 800; color: #f5d8a2; }
.auto-member-sub { font-size: 12px; color: rgba(255, 248, 237, 0.8); line-height: 1.5; }
.addr-summary {
  padding: 10px 12px;
  border-radius: 10px;
  background: #fafaf9;
  border: 1px solid #e7e5e4;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.addr-summary-label { font-size: 11px; color: #78716c; }
.addr-summary-val { font-size: 13px; color: #1c1917; font-weight: 600; }
.mine-tabs { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.mine-tab {
  margin: 0;
  height: 38px;
  line-height: 38px;
  border-radius: 999px;
  background: #fff;
  color: #57534e;
  font-size: 13px;
  font-weight: 700;
  border: 1px solid #e7e5e4;
}
.mine-tab.active { background: #dc2430; border-color: #dc2430; color: #fff; }
.gift-list { display: flex; flex-direction: column; gap: 12px; }
.gift-list-card {
  background: #fff;
  border-radius: 16px;
  padding: 14px;
  box-shadow: 0 3px 12px rgba(0, 0, 0, 0.04);
}
.list-card-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.list-code { font-size: 12px; font-family: ui-monospace, SFMono-Regular, monospace; color: #78716c; }
.list-card-body { display: flex; gap: 12px; }
.list-thumb { width: 64px; height: 64px; border-radius: 10px; overflow: hidden; flex: none; }
.list-meta { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.list-name { font-size: 14px; font-weight: 700; color: #1c1917; }
.list-spec { font-size: 12px; color: #dc2430; font-weight: 600; }
.list-blessing { font-size: 12px; color: #78716c; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
