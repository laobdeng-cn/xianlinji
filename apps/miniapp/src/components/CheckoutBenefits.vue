<template>
  <view class="benefits" :class="{ compact, 'checkout-benefits': checkout }">
    <view v-if="!hideCard" class="benefit-card">
      <button class="benefit-row" @tap="openCoupons">
        <MarketIcon name="cart-coupon" :size="32" /><text class="benefit-label">优惠券</text>
        <text class="benefit-value" :class="{ accent: selected || couponDiscount }">{{ checkout ? (couponDiscount ? '已选 1 张 · −¥' + money(couponDiscount) : couponId ? '已选优惠券 · 核对中' : '选择优惠券') : selected ? '已选 1 张 · 试算 −¥' + money(selected.reduction) : showDemo ? '选择演示券' : '查看券包' }}</text>
        <MarketIcon name="chevron" :size="20" />
      </button>
      <button v-if="!compact && !checkout" class="benefit-row divided" @tap="setPanel('details')">
        <MarketIcon name="cart-gift" :size="32" /><text class="benefit-label">{{ checkout ? '费用明细' : '商品优惠' }}</text>
        <text class="benefit-value">{{ compare.savings ? '较划线价低 ¥' + money(compare.savings) : '查看明细' }}</text>
        <MarketIcon name="chevron" :size="20" />
      </button>
      <button v-if="showDemo && !compact" class="benefit-row divided" @tap="openCampaign">
        <MarketIcon name="live-hall-flame" :size="32" /><text class="benefit-label">平台优惠</text>
        <text class="benefit-value">查看演示活动</text><MarketIcon name="chevron" :size="20" />
      </button>
      <button v-if="checkout && points && (points.limit || points.used)" class="benefit-row divided" :disabled="points.disabled" @tap="emit('toggle-points')">
        <MarketIcon name="mine-coins" :size="32" /><text class="benefit-label">积分抵扣</text>
        <text class="benefit-value" :class="{ accent: !!points.used }">{{ points.used ? '已抵 −¥' + money(points.used) : (couponPointsStackable && couponId ? '可叠加 ' : '可用 ') + points.limit + ' 积分抵 ¥' + money(points.limit) }}</text>
        <text class="points-pill" :class="{ 'points-pill--on': !!points.used }">{{ points.used ? '已用 · 取消' : '使用' }}</text>
      </button>
      <view v-else-if="!compact" class="benefit-row divided">
        <MarketIcon :name="checkout ? 'mine-coins' : 'home-crown'" :size="32" /><text class="benefit-label">{{ checkout ? '积分抵扣' : '会员优惠' }}</text>
        <text class="benefit-value">{{ checkout ? (points?.loading ? '核算中…' : (couponId && !couponPointsStackable ? '已选优惠券，本单不叠加积分' : '本单暂无可用积分')) : '结算时查看可用权益' }}</text>
      </view>
      <text v-if="checkout && couponPointsStackable && !compact" class="benefit-rule">可先用 1 张券，再按券后商品金额 10% 上限抵积分（不含运费）</text>
      <slot v-if="checkout" />
    </view>

    <view v-if="panel" class="benefit-overlay">
      <view class="benefit-shade" @tap="setPanel('')" />
      <view class="benefit-sheet" role="dialog" :aria-label="panel === 'coupons' ? '选择优惠券' : '费用与优惠明细'">
        <view class="sheet-header">
          <text class="sheet-title">{{ panel === 'coupons' ? '选择优惠券' : '费用与优惠明细' }}</text>
          <button class="sheet-close" aria-label="关闭明细" @tap="setPanel('')">×</button>
        </view>
        <template v-if="panel === 'coupons'">
          <text class="sheet-note">{{ checkout ? (couponPointsStackable ? '每单限一张券，可先用券再按券后商品金额 10% 上限抵积分（不含配送费）。' : '每单限一张券，可与积分抵扣二选一。配送费不参与用券。') : '演示券只计算优惠示例，实际报价和支付金额以订单为准。' }}</text>
          <view class="coupon-tabs" aria-label="优惠券状态">
            <button class="coupon-tab" :class="{ active: tab === 'available' }" :aria-pressed="tab === 'available'" @tap="tab = 'available'">{{ checkout ? '可用' : '可预览' }} ({{ eligible.length }})</button>
            <button class="coupon-tab" :class="{ active: tab === 'unavailable' }" :aria-pressed="tab === 'unavailable'" @tap="tab = 'unavailable'">不可用 ({{ ineligible.length }})</button>
          </view>
          <scroll-view scroll-y class="sheet-scroll coupons-scroll">
            <button v-if="tab === 'available'" class="no-coupon" :aria-pressed="!draft" @tap="draft = ''">不选择优惠券 <text v-if="!draft">✓</text></button>
            <view v-for="option in visibleOptions" :key="option.coupon.id" class="sheet-ticket" :class="{ picked: option.coupon.id === draft }">
              <CouponTicket :coupon="option.coupon" :muted="!!option.reason" :benefit="option.reason || (checkout ? '可减 ¥' : '试算可减 ¥') + money(option.reduction)"
                :action="option.reason ? '' : option.coupon.id === draft ? '已选' : '选择'" :restrained="option.coupon.id === draft" @action="draft = option.coupon.id" />
            </view>
            <text v-if="walletLoading" class="sheet-note inline-note">正在读取券包…</text>
            <button v-else-if="walletError" class="no-coupon" @tap="loadWallet">券包加载失败，点击重试</button>
            <text v-else-if="!visibleOptions.length" class="sheet-note inline-note">{{ tab === 'available' ? '当前所选商品暂无可用券。' : '当前没有不可用券。' }}</text>
          </scroll-view>
          <view class="sheet-actions">
            <button class="sheet-secondary" @tap="openWallet">查看券包</button>
            <button class="sheet-primary" @tap="confirmCoupon">{{ draft ? '确定（已选 1 张）' : '确定' }}</button>
          </view>
        </template>
        <template v-else>
          <scroll-view scroll-y class="sheet-scroll">
            <view class="amount-row"><text>{{ checkout ? '商品总额' : '现价小计' }}</text><text>{{ goods === null ? '待报价' : '¥' + yuan(goods) }}</text></view>
            <view v-if="compare.savings" class="amount-row"><text>较划线价低</text><text class="accent">¥{{ money(compare.savings) }}</text></view>
            <view class="amount-row"><text>配送费</text><text>{{ delivery === null ? '待结算报价' : '¥' + yuan(delivery) }}</text></view>
            <view class="amount-row"><text>优惠券实际抵扣</text><text>{{ couponDiscount ? '−' : '' }}¥{{ money(couponDiscount || 0) }}</text></view>
            <view v-if="points?.used" class="amount-row"><text>积分抵扣</text><text>−¥{{ money(points.used) }}</text></view>
            <view class="amount-row amount-total"><text>{{ checkout ? '实际应付' : '所选商品小计' }}</text><text class="accent">{{ actual === null ? '待报价' : '¥' + yuan(actual) }}</text></view>
            <text v-if="checkout && couponPointsStackable" class="sheet-note inline-note">支持先用一张券，再按券后商品金额 10% 上限抵扣积分（不含配送费）。</text>
            <view v-if="showDemo && selected && actual !== null" class="preview-total">
              <view class="amount-row"><text>演示券试算</text><text class="accent">−¥{{ money(selected.reduction) }}</text></view>
              <view class="amount-row"><text>{{ checkout ? '试算结果' : '试算小计（未含配送）' }}</text><text class="accent">¥{{ money(Math.max(0, cents(actual) - selected.reduction)) }}</text></view>
              <text class="sheet-note">演示试算不计入实际订单。</text>
            </view>
          </scroll-view>
          <button v-if="compact && showDemo" class="sheet-secondary" @tap="openCampaign">查看演示活动</button>
          <button class="sheet-primary close-details" @tap="setPanel('')">我知道了</button>
        </template>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import MarketIcon from './MarketIcon.vue'
import CouponTicket from './CouponTicket.vue'
import { fetchCategories, yuan } from '@/services/api'
import type { CartItem } from '@/services/cart'
import { cents, itemPriceComparison, previewCouponOptions, readCheckoutCoupon, saveCheckoutCoupon, type BenefitsPanel } from '@/services/checkout-benefits'
import { estimateCouponReduction } from '@/services/checkout-quote'
import { couponActivityUrl, couponPreview, couponWalletUrl } from '@/services/coupons-ui'
import { isLoggedIn, token } from '@/services/consumer'
import { campaignTicket, fetchCouponWallet, type CouponClaim } from '@/services/platform-coupons'

const props = defineProps<{
  panel: BenefitsPanel; items: CartItem[]; storeNames: Record<string,string>; checkout?: boolean; compact?: boolean; hideCard?: boolean
  goods: string | null; delivery: string | null; actual: string | null
  points?: { limit: number; used: number; disabled: boolean; loading?: boolean }
  couponId?: string; couponDiscount?: number; couponPointsStackable?: boolean
}>()
const emit = defineEmits<{ (event: 'update:panel', panel: BenefitsPanel): void; (event: 'toggle-points'): void; (event: 'choose-coupon', id: string): void }>()
const tab = ref<'available' | 'unavailable'>('available')
const draft = ref('')
const saved = ref(readCheckoutCoupon())
const categoryNames = ref<Record<string,string>>({})
const now = ref(Date.now())
const isAccount = ref(isLoggedIn())
const showDemo = computed(() => couponPreview && !props.checkout && !isAccount.value)
const wallet = ref<CouponClaim[]>([])
const walletLoading = ref(false), walletError = ref(false)
const compare = computed(() => itemPriceComparison(props.items))
const options = computed(() => {
  if (!props.checkout) return showDemo.value ? previewCouponOptions(props.items, props.storeNames, categoryNames.value, now.value) : []
  return wallet.value.map(row => {
    const evalResult = estimateCouponReduction(row, props.items, now.value)
    return { coupon: campaignTicket(row), reduction: evalResult.reduction, reason: evalResult.reason }
  })
})
const eligible = computed(() => options.value.filter(row => !row.reason))
const ineligible = computed(() => options.value.filter(row => !!row.reason))
const visibleOptions = computed(() => tab.value === 'available' ? eligible.value : ineligible.value)
const selected = computed(() => eligible.value.find(option => option.coupon.id === saved.value))
function money(value: number) { return yuan(value / 100) }
function setPanel(panel: BenefitsPanel) { emit('update:panel',panel) }
async function loadWallet() {
  if (walletLoading.value) return
  const account = token()
  wallet.value = []
  walletError.value = false
  walletLoading.value = true
  try {
    const items = await fetchCouponWallet()
    if (account === token()) wallet.value = items
  } catch { if (account === token()) walletError.value = true }
  finally { walletLoading.value = false }
}
function openCoupons() {
  if (props.checkout) {
    draft.value = props.couponId || ''
    tab.value = 'available'
    setPanel('coupons')
    void loadWallet()
    return
  }
  if (!showDemo.value) return openWallet()
  saved.value = readCheckoutCoupon()
  now.value = Date.now()
  draft.value = selected.value?.coupon.id || ''
  tab.value = eligible.value.length ? 'available' : 'unavailable'
  setPanel('coupons')
}
function openWallet() { setPanel(''); uni.navigateTo({ url:couponWalletUrl }) }
function openCampaign() { uni.navigateTo({ url:couponActivityUrl() }) }
function confirmCoupon() {
  if (draft.value && !eligible.value.some(row => row.coupon.id === draft.value)) {
    return uni.showToast({ title:'这张券已不适用，请重新选择', icon:'none' })
  }
  if (props.checkout) {
    emit('choose-coupon', draft.value)
    return setPanel('')
  }
  try {
    saveCheckoutCoupon(draft.value)
    saved.value = draft.value
    setPanel('')
  } catch { uni.showToast({ title:'演示券选择保存失败', icon:'none' }) }
}
watch(() => props.panel, value => {
  if (value) {
    saved.value = readCheckoutCoupon()
    now.value = Date.now()
  }
})
onShow(() => { saved.value = readCheckoutCoupon(); now.value = Date.now(); isAccount.value = isLoggedIn() })
if (showDemo.value) void fetchCategories().then(rows => { categoryNames.value = Object.fromEntries(rows.map(row => [row.id,row.name])) }).catch(() => {})
</script>

<style scoped>
.benefit-card { min-width:0; padding:4px 14px; border:1px solid var(--ui-line, #DFE4DC); border-radius:16px; background:var(--ui-surface, #FFFFFF); }
.benefit-row { display:flex; align-items:center; gap:8px; width:100%; min-height:52px; margin:0; padding:6px 0; border:0; border-radius:0; background:transparent; color:var(--ui-text, #202B23); text-align:left; line-height:1.35; }
.compact .benefit-row { min-height: 46px; }
.benefit-row.divided { border-top:1px solid var(--ui-line, #DFE4DC); }
.benefit-label { flex:1; min-width:0; font-size:16px; font-weight:700; color:var(--ui-text, #202B23); }
.benefit-value { max-width:60%; color:var(--ui-muted, #505D54); text-align:right; font-size:15px; line-height:1.35; }
.benefit-rule { display:block; padding:0 0 8px; color:var(--ui-muted, #505D54); font-size:13px; line-height:1.45; }
.accent { color:var(--ui-brand, #B92329); font-weight:800; }
.benefit-overlay { position:fixed; inset:0; z-index:90; display:flex; align-items:flex-end; justify-content:center; }
.benefit-shade { position:absolute; inset:0; background:rgba(16,41,31,0.52); }
.benefit-sheet { position:relative; display:flex; flex-direction:column; gap:10px; width:min(100%,760px); padding:14px 16px calc(16px + env(safe-area-inset-bottom, 0px)); box-sizing:border-box; border-radius:20px 20px 0 0; background:#FFFFFF; }
.sheet-header { display:flex; justify-content:space-between; align-items:center; }
.sheet-title { color:var(--ui-text, #202B23); font-size:19px; font-weight:800; }
.sheet-note { color:var(--ui-muted, #505D54); font-size:14px; line-height:1.5; }
.sheet-close,.coupon-tab,.no-coupon,.sheet-primary,.sheet-secondary { margin:0; border:0; line-height:1.35; }
.sheet-close,.coupon-tab,.no-coupon { background:transparent; color:var(--ui-text, #202B23); }
.benefit-row::after,.sheet-close::after,.coupon-tab::after,.no-coupon::after,.sheet-primary::after,.sheet-secondary::after { border:0; }
.sheet-close { display:grid; place-items:center; width:44px; min-height:44px; padding:0; font-size:24px; }
.coupon-tabs,.sheet-actions { display:flex; align-items:stretch; gap:8px; }
.coupon-tab { flex:1; min-height:44px; padding:6px; border-radius:12px; background:var(--ui-bg, #F6F3EC); font-size:15px; font-weight:700; color:var(--ui-muted, #505D54); }
.coupon-tab.active { color:var(--ui-green, #234B36); background:var(--ui-green-soft, #E8F2E8); }
.sheet-scroll { max-height:48vh; }
.coupons-scroll { min-height:100px; }
.sheet-ticket { margin:0 0 8px; padding:2px; border:1.5px solid transparent; border-radius:14px; }
.sheet-ticket.picked { border-color:var(--ui-green, #234B36); background:var(--ui-green-soft, #E8F2E8); }
.no-coupon { display:flex; justify-content:space-between; align-items:center; width:100%; min-height:44px; padding:8px 10px; font-size:15px; font-weight:600; }
.inline-note { display:block; padding:8px 10px; }
.sheet-primary,.sheet-secondary { display:flex; align-items:center; justify-content:center; min-height:48px; padding:8px 16px; border-radius:14px; font-size:16px; font-weight:700; }
.sheet-primary { flex:1; color:#FFFFFF; background:var(--ui-brand, #B92329); }
.sheet-secondary { color:var(--ui-green, #234B36); background:var(--ui-green-soft, #E8F2E8); }
.close-details { width:100%; }
.amount-row { display:flex; justify-content:space-between; gap:8px; padding:10px 4px; border-bottom:1px solid var(--ui-line, #DFE4DC); color:var(--ui-text, #202B23); font-size:16px; }
.amount-row text:last-child { text-align:right; font-variant-numeric:tabular-nums; font-weight:700; }
.amount-total { font-weight:800; color:var(--ui-text, #202B23); font-size:17px; }
.preview-total { margin-top:8px; padding:8px 12px 10px; border-radius:12px; background:var(--ui-brand-soft, #FFF0EC); }
.preview-total .sheet-note { display:block; margin:6px 4px 0; }
.checkout-benefits { margin-top:12px; }
.checkout-benefits .benefit-card { padding:4px 14px; border:1px solid var(--ui-line, #DFE4DC); border-radius:16px; background:#FFFFFF; box-shadow:none; }
.checkout-benefits .benefit-row { min-height:52px; padding:6px 0; color:var(--ui-text, #202B23); }
.checkout-benefits .benefit-row.divided { border-top:1px solid var(--ui-line, #DFE4DC); }
.checkout-benefits .benefit-label { font-size:16px; font-weight:700; color:var(--ui-text, #202B23); }
.checkout-benefits .benefit-value { max-width:62%; font-size:15px; color:var(--ui-muted, #505D54); }
.checkout-benefits .accent { color:var(--ui-brand, #B92329); }
.points-pill { flex:none; min-height:36px; padding:0 12px; border-radius:10px; border:1.5px solid var(--ui-green, #234B36); background:#FFFFFF; color:var(--ui-green, #234B36); font-size:14px; font-weight:700; display:inline-flex; align-items:center; white-space:nowrap; }
.points-pill--on { border-color:var(--ui-green, #234B36); background:var(--ui-green, #234B36); color:#FFFFFF; }
.checkout-benefits .sheet-primary { background:var(--ui-brand, #B92329); }
</style>
