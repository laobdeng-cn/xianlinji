<template>
  <view class="m-home-page ui-page">
    <AccountPageHeader title="商家工作台" />

    <view v-if="loading && !overview" class="m-body">
      <view class="skeleton-card" />
      <view class="skeleton-card" />
    </view>

    <view v-else-if="errorText && !overview" class="m-body">
      <view class="empty-card">
        <text class="empty-title">无法加载商家工作台</text>
        <text class="empty-sub">{{ errorText }}</text>
        <view class="empty-actions">
          <button class="ghost-btn" @tap="backToBuyer">返回买家端</button>
          <button class="primary-btn sm" @tap="load">重试</button>
        </view>
      </view>
    </view>

    <view v-else-if="overview" class="m-body">
      <!-- 商家头部名片 -->
      <view class="store-hero">
        <image class="hero-bg" src="/static/storefront/merchant/workbench-hero.jpg" mode="aspectFill" aria-hidden="true" />
        <view class="hero-scrim" aria-hidden="true" />
        <view class="store-hero-content">
          <view class="store-hero-top">
            <view class="store-hero-copy">
              <view class="hero-pills">
                <text class="hero-pill role">{{ roleLabel(overview.role) }}</text>
                <text class="hero-pill qual">{{ overview.qualification_status === 'approved' ? '资质已认证' : '资质待完善' }}</text>
              </view>
              <text class="store-name">{{ overview.business_name }}</text>
              <text v-if="storeSubText" class="store-sub">
                {{ storeSubText }}
              </text>
            </view>
            <button class="switch-buyer-btn" @tap="backToBuyer">切回买家端</button>
          </view>

          <view v-if="canViewAnalytics || canManageProducts" class="today-strip">
            <view v-if="canViewAnalytics" class="today-cell">
              <text class="today-val">¥{{ overview.kpis.today_gmv_yuan }}</text>
              <text class="today-label">今日成交额</text>
            </view>
            <view v-if="canViewAnalytics" class="today-divider" />
            <view v-if="canViewAnalytics" class="today-cell">
              <text class="today-val">{{ overview.kpis.today_paid_orders }}</text>
              <text class="today-label">今日实付单</text>
            </view>
            <view v-if="canViewAnalytics && canManageProducts" class="today-divider" />
            <view v-if="canManageProducts" class="today-cell">
              <text class="today-val">{{ overview.kpis.on_sale_products }}/{{ overview.kpis.total_products }}</text>
              <text class="today-label">在售商品</text>
            </view>
          </view>
        </view>
      </view>

      <!-- 一键扫码核销自提（店主与自提核销员可见） -->
      <view v-if="canVerifyPickup" class="scan-banner" @tap="scanPickup">
        <view class="scan-copy">
          <text class="scan-title">扫码核销自提订单</text>
          <text class="scan-sub">扫会员自提二维码，1 秒完成到店核销</text>
        </view>
        <view class="scan-cta">扫一扫</view>
      </view>

      <!-- 待办宫格（严格按后端返回的角色能力显示，不展示无权模块的 0 值入口） -->
      <view class="section-card">
        <view class="section-head">
          <text class="section-title">实时经营待办</text>
          <text class="section-refresh" @tap="load">刷新 ›</text>
        </view>
        <view class="kpi-grid">
          <button v-if="canVerifyPickup" class="kpi-tile" @tap="openOrders('pending_pickup')">
            <text class="kpi-num" :class="{ hot: overview.kpis.pending_pickup > 0 }">{{ overview.kpis.pending_pickup }}</text>
            <text class="kpi-label">待核销自提</text>
          </button>
          <button v-if="canShipOrders" class="kpi-tile" @tap="openOrders('ready_to_ship')">
            <text class="kpi-num" :class="{ hot: overview.kpis.ready_to_ship > 0 }">{{ overview.kpis.ready_to_ship }}</text>
            <text class="kpi-label">待发货配送</text>
          </button>
          <button v-if="canReviewAfterSales" class="kpi-tile" @tap="openOrders('after_sale_requested')">
            <text class="kpi-num" :class="{ hot: overview.kpis.after_sale_requested > 0 }">{{ overview.kpis.after_sale_requested }}</text>
            <text class="kpi-label">待处理售后</text>
          </button>
          <button v-if="canManageProducts" class="kpi-tile" @tap="openProducts('low_stock')">
            <text class="kpi-num" :class="{ warn: overview.kpis.low_stock_products > 0 }">{{ overview.kpis.low_stock_products }}</text>
            <text class="kpi-label">低库存预警</text>
          </button>
        </view>
      </view>

      <!-- 工作台核心功能入口（按店主 / 主播场控 / 自提核销员自动分权展示） -->
      <view class="section-card">
        <text class="section-title">快捷工作台</text>
        <view class="action-list">
          <button v-if="canManageLive" class="action-item action-item--live" @tap="openLiveStudio">
            <view class="action-copy">
              <view class="action-title-row">
                <text class="action-name">移动直播中控台</text>
                <text v-if="overview.active_live_session?.status === 'live'" class="live-status-chip on">直播中</text>
                <text v-else-if="overview.active_live_session?.status === 'scheduled'" class="live-status-chip">预告中</text>
                <text v-else class="live-status-chip">随时开播</text>
              </view>
              <text class="action-desc">
                {{ overview.active_live_session ? `当前场次：${overview.active_live_session.title}` : '手机一键开播，实时切换讲解品、发专享券与弹幕场控' }}
              </text>
            </view>
            <text class="action-arrow">›</text>
          </button>
          <button v-if="canManageProducts" class="action-item" @tap="openProducts('all')">
            <view class="action-copy">
              <text class="action-name">商品实时快管</text>
              <text class="action-desc">秒改价格、库存与多规格，一键上下架或换图</text>
            </view>
            <text class="action-arrow">›</text>
          </button>
          <button v-if="canViewOrders" class="action-item" @tap="openOrders(canShipOrders ? 'all' : 'pending_pickup')">
            <view class="action-copy">
              <text class="action-name">{{ canReviewAfterSales ? '订单履约与售后核销' : '自提核销与订单查看' }}</text>
              <text class="action-desc">{{ canReviewAfterSales ? '自提扫码核销、快递扫码录单发货与手机端售后审核' : '自提扫码与输码核销、核对到店自提商品明细' }}</text>
            </view>
            <text class="action-arrow">›</text>
          </button>
          <button class="action-item" @tap="openStaffAndAlerts(overview.role === 'owner' ? 'staff' : 'alerts')">
            <view class="action-copy">
              <text class="action-name">{{ overview.role === 'owner' ? '员工分权与新单提醒' : '微信新单与售后提醒' }}</text>
              <text class="action-desc">
                {{ overview.role === 'owner' ? '生成一次性员工码分配主播/核销员，配置微信订单订阅提醒' : '管理本人的新订单、自提预约与低库存微信订阅提醒' }}
              </text>
            </view>
            <text class="action-arrow">›</text>
          </button>
        </view>
      </view>

      <!-- 底部退出商家会话 -->
      <view class="footer-actions">
        <button class="ghost-btn" @tap="logoutMerchant">退出商家工作台</button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onPullDownRefresh, onShow } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import {
  clearMerchantSession,
  fetchMerchantOverview,
  hasMerchantSession,
  MerchantApiError,
  previewMerchantPickupCode,
  verifyMerchantPickupCode,
  type MerchantMobileOverview,
} from '@/services/merchant'

const loading = ref(false)
const errorText = ref('')
const overview = ref<MerchantMobileOverview | null>(null)
const canVerifyPickup = computed(() => Boolean(overview.value?.capabilities?.verify_pickup ?? overview.value?.role !== 'host'))
const canShipOrders = computed(() => Boolean(overview.value?.capabilities?.ship_orders ?? overview.value?.role === 'owner'))
const canReviewAfterSales = computed(() => Boolean(overview.value?.capabilities?.review_after_sales ?? overview.value?.role === 'owner'))
const canManageProducts = computed(() => Boolean(overview.value?.capabilities?.manage_products ?? overview.value?.role !== 'verifier'))
const canManageLive = computed(() => Boolean(overview.value?.capabilities?.manage_live ?? overview.value?.role !== 'verifier'))
const canViewAnalytics = computed(() => Boolean(overview.value?.capabilities?.view_analytics ?? overview.value?.role === 'owner'))
const canViewOrders = computed(() => Boolean(overview.value?.capabilities?.view_orders ?? overview.value?.role !== 'host'))
const storeSubText = computed(() => {
  const ov = overview.value
  if (!ov) return ''
  const names = ov.stores.map(s => s.name.trim()).filter(Boolean)
  if (!names.length) return '自戎贡耕合作门店'
  const joined = names.join(' · ')
  if (joined === ov.business_name.trim()) {
    return `共 ${names.length} 家合作门店 · 手机与电脑端实时同步`
  }
  return joined
})

function roleLabel(role: string) {
  if (role === 'host') return '主播场控'
  if (role === 'verifier') return '自提核销员'
  return '合作商家 · 店主'
}

async function load() {
  if (!hasMerchantSession()) {
    uni.redirectTo({ url: '/pages/merchant/login' })
    return
  }
  loading.value = true
  errorText.value = ''
  try {
    overview.value = await fetchMerchantOverview()
  } catch (err) {
    if (err instanceof MerchantApiError && (err.status === 401 || err.status === 403)) {
      clearMerchantSession()
      uni.redirectTo({ url: '/pages/merchant/login' })
      return
    }
    errorText.value = err instanceof Error ? err.message : '加载工作台概览失败'
  } finally {
    loading.value = false
  }
}

function openProducts(filter: string) {
  uni.navigateTo({ url: '/pages/merchant/products?filter=' + encodeURIComponent(filter) })
}

function openOrders(status: string) {
  uni.navigateTo({ url: '/pages/merchant/orders?status=' + encodeURIComponent(status) })
}

function openLiveStudio() {
  uni.navigateTo({ url: '/pages/merchant/live' })
}

function openStaffAndAlerts(tab: 'staff' | 'alerts') {
  uni.navigateTo({ url: '/pages/merchant/staff?tab=' + tab })
}

async function confirmAndVerifyPickupCode(code: string) {
  try {
    const preview = await previewMerchantPickupCode(code)
    const isOffline = preview.requires_offline_payment_confirm || !preview.is_paid_online
    const title = isOffline ? '尚未付款 · 请先现场收款' : '确认核销 · 已线上付款'
    const lines = [
      `核销码：${preview.pickup_code}`,
      `提货点：${preview.pickup_point_name}`,
      `取货人：${preview.recipient_name}（${preview.recipient_phone}）`,
      `商品：${preview.items_summary}`,
      isOffline ? `应收金额：¥${preview.total_amount}（未线上付款）` : `已付金额：¥${preview.total_amount}`,
      preview.payment_notice,
    ].filter(Boolean)
    uni.showModal({
      title,
      content: lines.join('\n'),
      confirmText: isOffline ? '已现场收款并交付' : '确认核销交付',
      confirmColor: isOffline ? '#dc2626' : '#16a34a',
      cancelText: '取消',
      success: async modalRes => {
        if (!modalRes.confirm) return
        try {
          const verified = await verifyMerchantPickupCode(preview.pickup_code, isOffline)
          uni.showToast({
            title: isOffline ? `已收款核销：${verified.pickup_code}` : `核销成功：${verified.pickup_code}`,
            icon: 'success',
            duration: 2400,
          })
          void load()
        } catch (err) {
          uni.showToast({ title: err instanceof Error ? err.message : '核销失败', icon: 'none', duration: 2800 })
        }
      },
    })
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '核销码预检失败', icon: 'none', duration: 2600 })
  }
}

function scanPickup() {
  // #ifdef MP-WEIXIN
  uni.scanCode({
    onlyFromCamera: false,
    scanType: ['qrCode'],
    success: res => {
      const code = String(res.result || '').trim().toUpperCase()
      if (!code.startsWith('ZT-')) {
        uni.showToast({ title: '请扫描自提核销二维码（ZT-开头）', icon: 'none' })
        return
      }
      void confirmAndVerifyPickupCode(code)
    },
  })
  // #endif
  // #ifndef MP-WEIXIN
  uni.navigateTo({ url: '/pages/merchant/orders?status=pending_pickup&focus=verify' })
  // #endif
}

function backToBuyer() {
  uni.reLaunch({ url: '/pages/mine/index' })
}

function logoutMerchant() {
  clearMerchantSession()
  uni.showToast({ title: '已退出商家会话', icon: 'none' })
  uni.reLaunch({ url: '/pages/mine/index' })
}

onShow(() => {
  void load()
})
onPullDownRefresh(async () => {
  await load()
  uni.stopPullDownRefresh()
})
</script>

<style scoped>
.m-home-page {
  min-height: 100vh;
  background: #f5f5f7;
  padding-bottom: calc(32px + env(safe-area-inset-bottom, 0px));
}
.m-body {
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.skeleton-card {
  height: 130px;
  border-radius: 14px;
  background: #e4e4e7;
}
.empty-card {
  padding: 28px 16px;
  border-radius: 14px;
  background: #ffffff;
  text-align: center;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.empty-title {
  font-size: 16px;
  font-weight: 700;
  color: #18181b;
}
.empty-sub {
  font-size: 13px;
  color: #71717a;
}
.empty-actions {
  margin-top: 8px;
  display: flex;
  justify-content: center;
  gap: 10px;
}
.store-hero {
  position: relative;
  overflow: hidden;
  border-radius: 16px;
  padding: 18px 16px 16px;
  background: linear-gradient(135deg, #27221c 0%, #171411 100%);
  border: 1px solid rgba(243, 212, 140, 0.24);
  box-shadow: 0 8px 22px rgba(20, 16, 12, 0.14);
  color: #fff8ed;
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
  background: linear-gradient(105deg, rgba(23, 20, 17, 0.94) 0%, rgba(23, 20, 17, 0.78) 56%, rgba(23, 20, 17, 0.36) 100%);
}
.store-hero-content {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.store-hero-top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}
.store-hero-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.hero-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.hero-pill {
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 10.5px;
  font-weight: 700;
  background: rgba(243, 212, 140, 0.16);
  color: #f3d48c;
}
.hero-pill.qual {
  background: rgba(255, 255, 255, 0.12);
  color: rgba(255, 248, 237, 0.9);
}
.store-name {
  font-size: 19px;
  font-weight: 800;
  line-height: 1.25;
  color: #fff8ed;
}
.store-sub {
  font-size: 12px;
  color: rgba(243, 212, 140, 0.78);
}
.switch-buyer-btn {
  margin: 0;
  flex: none;
  height: 30px;
  line-height: 28px;
  padding: 0 12px;
  border-radius: 999px;
  border: 1px solid rgba(243, 212, 140, 0.45);
  background: rgba(243, 212, 140, 0.12);
  color: #f3d48c;
  font-size: 12px;
  font-weight: 600;
}
.switch-buyer-btn::after {
  border: 0;
}
.today-strip {
  display: flex;
  align-items: center;
  padding-top: 12px;
  border-top: 1px solid rgba(243, 212, 140, 0.18);
}
.today-cell {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
}
.today-val {
  font-size: 17px;
  font-weight: 800;
  color: #f3d48c;
  font-variant-numeric: tabular-nums;
}
.today-label {
  font-size: 11px;
  color: rgba(255, 248, 237, 0.72);
}
.today-divider {
  width: 1px;
  height: 24px;
  background: rgba(243, 212, 140, 0.2);
}
.scan-banner {
  padding: 15px 16px;
  border-radius: 16px;
  background: #ffffff;
  border: 1px solid rgba(220, 36, 48, 0.14);
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.025);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  cursor: pointer;
}
.scan-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.scan-title {
  font-size: 15px;
  font-weight: 800;
  color: #1a1a1a;
}
.scan-sub {
  font-size: 12px;
  color: #8c8c8c;
}
.scan-cta {
  flex: none;
  padding: 7px 16px;
  border-radius: 999px;
  background: linear-gradient(90deg, #e83844 0%, #d92431 100%);
  color: #ffffff;
  font-size: 13px;
  font-weight: 700;
}
.section-card {
  background: #ffffff;
  border-radius: 16px;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.025);
  padding: 15px 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.section-title {
  font-size: 15.5px;
  font-weight: 800;
  color: #1a1a1a;
}
.section-refresh {
  font-size: 12.5px;
  color: #dc2430;
  font-weight: 600;
  cursor: pointer;
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 8px;
}
.kpi-tile {
  margin: 0;
  padding: 10px 4px;
  border-radius: 12px;
  background: #f6f7f9;
  border: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  line-height: 1.2;
}
.kpi-tile::after {
  border: 0;
}
.kpi-num {
  font-size: 19px;
  font-weight: 800;
  color: #18181b;
  font-variant-numeric: tabular-nums;
}
.kpi-num.hot {
  color: #dc2430;
}
.kpi-num.warn {
  color: #d97706;
}
.kpi-label {
  font-size: 11px;
  color: #52525b;
  font-weight: 600;
}
.action-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.action-item {
  margin: 0;
  width: 100%;
  padding: 12px 14px;
  border-radius: 12px;
  background: #f6f7f9;
  border: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  text-align: left;
  line-height: 1.35;
}
.action-item--live {
  background: linear-gradient(90deg, #fff5f6 0%, #f6f7f9 100%);
  border: 1px solid rgba(220, 36, 48, 0.14);
}
.action-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.live-status-chip {
  padding: 1px 8px;
  border-radius: 999px;
  background: rgba(220, 36, 48, 0.1);
  color: #dc2430;
  font-size: 10.5px;
  font-weight: 700;
}
.live-status-chip.on {
  background: #dc2430;
  color: #ffffff;
}
.action-item::after {
  border: 0;
}
.action-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.action-name {
  font-size: 14.5px;
  font-weight: 700;
  color: #18181b;
}
.action-desc {
  font-size: 12px;
  color: #71717a;
}
.action-arrow {
  font-size: 18px;
  color: #a1a1aa;
  font-weight: 700;
}
.footer-actions {
  margin-top: 4px;
}
.ghost-btn {
  margin: 0;
  width: 100%;
  height: 42px;
  line-height: 40px;
  border-radius: 999px;
  border: 1px solid #e4e4e7;
  background: #ffffff;
  color: #666666;
  font-size: 13.5px;
  font-weight: 600;
}
.ghost-btn::after {
  border: 0;
}
.primary-btn.sm {
  height: 38px;
  line-height: 38px;
  padding: 0 20px;
  border-radius: 999px;
  background: #1b4332;
  color: #ffffff;
  font-size: 13.5px;
  font-weight: 700;
}
.primary-btn.sm::after {
  border: 0;
}
</style>
