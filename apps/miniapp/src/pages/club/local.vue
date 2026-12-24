<template>
  <view class="local-page">
    <view class="local-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="local-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="nav-back" aria-label="返回" @tap="goBack">
          <text class="nav-back-arrow">‹</text>
        </button>
        <text class="nav-title">本地熟人服务</text>
        <view class="nav-spacer" />
      </view>
    </view>

    <view class="local-hero">
      <view class="hero-kicker">自戎贡耕 · 本地内部免费邀请制</view>
      <text class="hero-title">免运费自提 · 单位集采 · 邻里荐新</text>
      <text class="hero-sub">会员免费无等级门槛，内部熟人拼单自提、单位福利发卡一站搞定</text>
      <view class="tab-bar">
        <button
          class="tab-btn"
          :class="{ active: activeTab === 'pickup' }"
          @tap="activeTab = 'pickup'"
        >
          定点自提
        </button>
        <button
          class="tab-btn"
          :class="{ active: activeTab === 'group' }"
          @tap="activeTab = 'group'"
        >
          单位集采
        </button>
        <button
          class="tab-btn"
          :class="{ active: activeTab === 'referral' }"
          @tap="activeTab = 'referral'"
        >
          老带新榜
        </button>
      </view>
    </view>

    <view class="local-body">
      <!-- ==================== TAB 1: 定点自提 ==================== -->
      <template v-if="activeTab === 'pickup'">
        <view v-if="reservations.length" class="section-card">
          <view class="section-head">
            <text class="section-title">我的自提核销码</text>
            <text class="section-meta">{{ reservations.length }} 条记录</text>
          </view>
          <view v-for="res in reservations" :key="res.id" class="res-card">
            <view class="res-top">
              <view class="code-box" @tap="copyText(res.pickup_code, '核销码')">
                <text class="code-label">自提码</text>
                <text class="code-val">{{ res.pickup_code }}</text>
                <text class="code-copy">复制</text>
              </view>
              <text class="status-tag" :class="res.status">
                {{ reservationStatusLabel(res.status) }}
              </text>
            </view>
            <text class="res-prod">{{ res.product_name }} × {{ res.quantity }}（到点付 ¥{{ res.total_yuan }} · 免运费）</text>
            <text class="res-meta">自提点：{{ res.pickup_point_name }} · 预计 {{ res.pickup_date }}</text>
            <text v-if="res.expires_at" class="res-meta">预约有效至：{{ formatDeadline(res.expires_at) }}</text>
            <text class="res-meta">{{ res.pickup_point_address }}</text>
            <view v-if="res.status === 'reserved'" class="res-actions">
              <button class="ghost-btn" :disabled="busy" @tap="onCancelReservation(res)">取消预约</button>
            </view>
          </view>
        </view>

        <view class="section-card">
          <view class="section-head">
            <text class="section-title">本地自提点</text>
            <text class="section-meta">免配送费 · 鲜摘直达</text>
          </view>
          <view v-if="!points.length" class="empty-tip">
            {{ loading ? '正在加载自提点…' : '暂未开放自提点，请联系平台客服咨询' }}
          </view>
          <view v-for="pt in points" :key="pt.id" class="point-card">
            <view class="point-head">
              <text class="point-name">{{ pt.name }}</text>
              <text v-if="pt.district" class="district-pill">{{ pt.district }}</text>
            </view>
            <text class="point-line">地址：{{ pt.address }}</text>
            <text class="point-line">取货时段：{{ pt.pickup_hours }}</text>
            <text v-if="pt.contact_name || pt.contact_phone" class="point-line">
              站长联系：{{ pt.contact_name }} {{ pt.contact_phone }}
            </text>
            <text v-if="pt.note" class="point-note">{{ pt.note }}</text>
            <button class="primary-btn" @tap="openReserveModal(pt)">预约该点免运费自提</button>
          </view>
        </view>

        <!-- 自提预约表单抽屉 -->
        <view v-if="reservePoint" class="sheet-card">
          <view class="section-head">
            <text class="section-title">预约自提 · {{ reservePoint.name }}</text>
            <button class="text-btn" @tap="reservePoint = null">收起</button>
          </view>
          <view v-if="confirmedMatchForCurrentIntent" class="recovered-banner">
            <view class="recovered-head">
              <text class="recovered-title">
                已查回原预约 · {{ reservationStatusLabel(confirmedMatchForCurrentIntent.status) }}
              </text>
              <text class="recovered-code">自提码 {{ confirmedMatchForCurrentIntent.pickupCode }}</text>
            </view>
            <text class="recovered-meta">
              {{ confirmedMatchForCurrentIntent.productName }} × {{ confirmedMatchForCurrentIntent.quantity }}（{{ confirmedMatchForCurrentIntent.pickupDate }}）
            </text>
            <view class="recovered-actions">
              <button class="retry-inline-btn" @tap="copyText(confirmedMatchForCurrentIntent.pickupCode, '自提码')">
                复制自提码
              </button>
              <button class="ghost-btn" @tap="confirmStartAnotherReservation">
                {{ confirmedMatchForCurrentIntent.status === 'reserved' ? '仍要再约一笔' : '再约一笔' }}
              </button>
            </view>
          </view>
          <view class="field-group">
            <text class="field-label">选择自提鲜货</text>
            <view v-if="loadingStoreProducts && !pointProducts.length" class="empty-hint">正在加载门店在售商品…</view>
            <view v-else-if="storeProductsError && !pointProducts.length" class="empty-hint">
              <text>{{ storeProductsError }}</text>
              <button class="retry-inline-btn" @tap="retryLoadStoreProducts">重新加载商品</button>
            </view>
            <view v-else-if="!pointProducts.length" class="empty-hint">该自提门店暂无可预约在售商品</view>
            <template v-else>
              <scroll-view scroll-x class="prod-pills">
                <view class="prod-pills-row">
                  <button
                    v-for="p in pointProducts"
                    :key="p.id"
                    class="choice-pill"
                    :class="{ picked: reserveForm.product_id === p.id }"
                    :disabled="p.stock_quantity <= 0"
                    @tap="selectReserveProduct(p)"
                  >
                    {{ p.name }} ¥{{ yuan(p.price) }}{{ p.stock_quantity <= 0 ? '（已售罄）' : '' }}
                  </button>
                </view>
              </scroll-view>
              <button v-if="storeProductsHasMore" class="retry-inline-btn" :disabled="loadingStoreProducts" @tap="loadMoreStoreProducts">
                {{ loadingStoreProducts ? '加载中…' : '加载更多商品' }}
              </button>
              <text v-if="storeProductsError" class="empty-hint">{{ storeProductsError }}</text>
            </template>
          </view>
          <view v-if="activeReserveSpecs.length" class="field-group">
            <text class="field-label">选择商品规格</text>
            <scroll-view scroll-x class="prod-pills">
              <view class="prod-pills-row">
                <button
                  v-for="sp in activeReserveSpecs"
                  :key="sp.id"
                  class="choice-pill"
                  :class="{ picked: reserveForm.product_spec_id === sp.id }"
                  :disabled="sp.stock_quantity <= 0"
                  @tap="selectReserveSpec(sp.id)"
                >
                  {{ sp.label }} · ¥{{ yuan(sp.price) }}（余{{ sp.stock_quantity }}）
                </button>
              </view>
            </scroll-view>
          </view>
          <view class="field-row">
            <view class="field-col">
              <text class="field-label">预约份数（到点预计 ¥{{ reserveEstimateYuan }}）</text>
              <input v-model="reserveForm.quantity" type="number" class="field-input" placeholder="1" />
            </view>
            <view class="field-col">
              <text class="field-label">自提日期（今明两日 · 48h内有效）</text>
              <input v-model="reserveForm.pickup_date" class="field-input" placeholder="YYYY-MM-DD" />
            </view>
          </view>
          <view class="field-row">
            <view class="field-col">
              <text class="field-label">取货人姓名</text>
              <input v-model="reserveForm.contact_name" class="field-input" placeholder="请输入姓名" />
            </view>
            <view class="field-col">
              <text class="field-label">联系电话</text>
              <input v-model="reserveForm.contact_phone" type="number" class="field-input" placeholder="请输入手机号" />
            </view>
          </view>
          <view class="field-group">
            <text class="field-label">备注（选填）</text>
            <input v-model="reserveForm.note" class="field-input" placeholder="如 下班 18:30 左右顺路自提" />
          </view>
          <button class="primary-btn" :disabled="busy || loadingStoreProducts || !!storeProductsError || !pointProducts.length || !canSubmitReservation" @tap="submitReservation">
            {{
              busy
                ? '提交中…'
                : storeProductsError
                  ? '商品加载失败，请先重试'
                  : !pointProducts.length && !loadingStoreProducts
                    ? '该门店暂无可预约商品'
                    : allLoadedProductsSoldOut
                      ? '当前已加载商品均已售罄'
                      : !canSubmitReservation
                        ? '请先选择有库存商品及规格'
                        : '确认预约并生成自提码'
            }}
          </button>
        </view>
      </template>

      <!-- ==================== TAB 2: 单位集采 ==================== -->
      <template v-else-if="activeTab === 'group'">
        <view class="section-card">
          <view class="section-head">
            <text class="section-title">单位 / 企业福利集采申请</text>
            <text class="section-meta">可一键转电子提货卡</text>
          </view>
          <view class="field-group">
            <text class="field-label">单位 / 部门名称 *</text>
            <input v-model="groupForm.org_name" class="field-input" placeholder="如 宜宾临港某企业工会 / 综合部" />
          </view>
          <view class="field-row">
            <view class="field-col">
              <text class="field-label">联系人 *</text>
              <input v-model="groupForm.contact_name" class="field-input" placeholder="请输入姓名" />
            </view>
            <view class="field-col">
              <text class="field-label">联系电话 *</text>
              <input v-model="groupForm.contact_phone" type="number" class="field-input" placeholder="请输入手机号" />
            </view>
          </view>
          <view class="field-group">
            <text class="field-label">意向礼盒商品（选填）</text>
            <scroll-view scroll-x class="prod-pills">
              <view class="prod-pills-row">
                <button
                  class="choice-pill"
                  :class="{ picked: !groupForm.product_id }"
                  @tap="groupForm.product_id = ''"
                >
                  待选品顾问推荐
                </button>
                <button
                  v-for="p in products"
                  :key="p.id"
                  class="choice-pill"
                  :class="{ picked: groupForm.product_id === p.id }"
                  @tap="groupForm.product_id = p.id"
                >
                  {{ p.name }}
                </button>
              </view>
            </scroll-view>
          </view>
          <view class="field-row">
            <view class="field-col">
              <text class="field-label">预计份数 *</text>
              <input v-model="groupForm.expected_quantity" type="number" class="field-input" placeholder="30" />
            </view>
            <view class="field-col">
              <text class="field-label">单份预算（选填）</text>
              <input v-model="groupForm.budget_note" class="field-input" placeholder="如 ¥100-150/份" />
            </view>
          </view>
          <view class="field-group">
            <text class="field-label">交付偏好</text>
            <view class="mode-row">
              <button
                class="choice-pill"
                :class="{ picked: groupForm.delivery_mode === 'cards' }"
                @tap="groupForm.delivery_mode = 'cards'"
              >
                电子提货卡
              </button>
              <button
                class="choice-pill"
                :class="{ picked: groupForm.delivery_mode === 'pickup' }"
                @tap="groupForm.delivery_mode = 'pickup'"
              >
                单位定点自提
              </button>
              <button
                class="choice-pill"
                :class="{ picked: groupForm.delivery_mode === 'delivery' }"
                @tap="groupForm.delivery_mode = 'delivery'"
              >
                集中配送
              </button>
            </view>
          </view>
          <view class="field-group">
            <text class="field-label">补充需求（选填）</text>
            <input v-model="groupForm.note" class="field-input" placeholder="如 节前一周发放、需开具单位发票" />
          </view>
          <button class="primary-btn" :disabled="busy" @tap="submitGroupInquiry">
            {{ busy ? '提交中…' : '提交集采需求' }}
          </button>
        </view>

        <view v-if="inquiries.length" class="section-card">
          <view class="section-head">
            <text class="section-title">我的集采进度</text>
            <text class="section-meta">{{ inquiries.length }} 单</text>
          </view>
          <view v-for="inq in inquiries" :key="inq.id" class="inq-card">
            <view class="point-head">
              <text class="point-name">{{ inq.org_name }}</text>
              <text class="status-tag" :class="inq.status">{{ inquiryStatusText(inq.status) }}</text>
            </view>
            <text class="res-meta">
              {{ inq.product_name || '按预算定制组合' }} · 预计 {{ inq.expected_quantity }} 份 · {{ modeLabel(inq.delivery_mode) }}
            </text>
            <text v-if="inq.budget_note" class="res-meta">预算：{{ inq.budget_note }}</text>
            <view v-if="inq.admin_reply" class="reply-box">
              <text class="reply-label">平台回复：</text>
              <text class="reply-text">{{ inq.admin_reply }}</text>
            </view>
            <text v-if="inq.issued_batch_name" class="issued-pill">
              已发卡批次：{{ inq.issued_batch_name }}（共 {{ inq.issued_card_count }} 张）
            </text>
          </view>
        </view>
      </template>

      <!-- ==================== TAB 3: 老带新榜 ==================== -->
      <template v-else>
        <view v-if="!signedIn" class="section-card">
          <text class="empty-tip">登录后查看您的免费内部邀请码与邻里推荐战绩</text>
          <button class="primary-btn" @tap="openLogin">立即登录</button>
        </view>

        <view v-else-if="loading && !referral" class="section-card">
          <text class="empty-tip">正在加载邻里推荐战绩…</text>
        </view>

        <template v-else-if="referral">
          <view class="section-card">
            <view class="section-head">
              <text class="section-title">我的内部推荐战绩</text>
              <text class="free-badge">免费邀请 · 无等级</text>
            </view>
            <text class="free-note">{{ referral.free_membership_note }}</text>
            <view v-if="referral.my_invite_code" class="my-code-bar">
              <view>
                <text class="code-label">我的专属邀请码</text>
                <text class="my-code-text">{{ referral.my_invite_code }}</text>
              </view>
              <button class="copy-btn" @tap="copyText(referral.my_invite_code || '', '邀请码')">复制邀请码</button>
            </view>
            <view class="stats-grid">
              <view class="stat-box">
                <text class="stat-num">{{ referral.invited_total }}</text>
                <text class="stat-label">累计邀请邻里</text>
              </view>
              <view class="stat-box">
                <text class="stat-num">{{ referral.ordered_friends_count }}</text>
                <text class="stat-label">已成单好友</text>
              </view>
              <view class="stat-box">
                <text class="stat-num">{{ referral.earned_points }}</text>
                <text class="stat-label">获赠积分</text>
              </view>
            </view>
          </view>

          <view class="section-card">
            <view class="section-head">
              <text class="section-title">内部邻里老带新榜</text>
              <text class="section-meta">仅按实际邀请人数统计</text>
            </view>
            <view v-if="!referral.leaderboard.length" class="empty-tip">
              暂无推荐上榜记录，快把邀请码分享给身边熟人吧
            </view>
            <view v-for="row in referral.leaderboard" :key="row.rank" class="rank-row">
              <view class="rank-left">
                <text class="rank-badge" :class="{ top3: row.rank <= 3 }">{{ row.rank }}</text>
                <text class="rank-name">{{ row.display_name }}</text>
              </view>
              <view class="rank-right">
                <text class="rank-count">已邀 {{ row.invited_count }} 位邻里</text>
                <text class="rank-pts">+{{ row.points_earned }} 积分</text>
              </view>
            </view>
          </view>

          <view v-if="referral.recent_invitees.length" class="section-card">
            <view class="section-head">
              <text class="section-title">我邀请的邻里</text>
              <text class="section-meta">最近 {{ referral.recent_invitees.length }} 位</text>
            </view>
            <view v-for="(item, idx) in referral.recent_invitees" :key="idx" class="rank-row">
              <view class="rank-left">
                <text class="rank-name">{{ item.invitee_name }}</text>
                <text class="mini-pill" :class="{ ok: item.has_ordered }">
                  {{ item.has_ordered ? '已下单' : '已开通' }}
                </text>
              </view>
              <text class="rank-pts">+{{ item.reward_points }} 积分</text>
            </view>
          </view>
        </template>
        <view v-else class="section-card">
          <text class="empty-tip">暂未读取到推荐战绩，请稍后重试</text>
          <button class="primary-btn" @tap="loadAll">重新加载</button>
        </view>
      </template>
    </view>
  </view>
</template>

<script setup lang="ts">
import { onLoad, onShow } from '@dcloudio/uni-app'
import { computed, reactive, ref } from 'vue'
import { isLoggedIn, token } from '../../services/consumer'
import {
  cancelReservationNotice,
  clearPendingRequestByIntent,
  confirmedReservationStatusNotice,
  deriveUserScopeFromToken,
  getPendingEntryForIntent,
  hasSellableStock,
  hashReserveIntent,
  LEGACY_PENDING_RESERVE_KEY,
  listPendingEntriesForPoint,
  markPendingEntryConfirmed,
  pickSellableProductAndSpec,
  resolveSubmitReservationAction,
  syncConfirmedEntriesFromList,
  type ConfirmedReservationBrief,
  type StorageAdapter,
} from '../../services/pickup-reserve-helpers'
import {
  cancelPickupReservation,
  createGroupInquiry,
  createPickupReservation,
  fetchMyGroupInquiries,
  fetchMyPickupReservations,
  fetchPublicPickupPoints,
  fetchReferralSummary,
  fetchSimpleCatalogProducts,
  type ConsumerReferralSummary,
  type GroupInquiryItem,
  type PickupPointItem,
  type PickupReservationItem,
  type SimpleCatalogProduct,
} from '../../services/p2-local'

const navTop = ref(0)
const navHeight = ref(44)
try {
  const sys = typeof uni.getWindowInfo === 'function' ? uni.getWindowInfo() : uni.getSystemInfoSync()
  navTop.value = sys.statusBarHeight || 0
  // #ifdef MP-WEIXIN
  const capsule = uni.getMenuButtonBoundingClientRect?.()
  if (capsule && capsule.width > 0 && capsule.top >= navTop.value) {
    navHeight.value = Math.max(44, capsule.height + 2 * (capsule.top - navTop.value))
  }
  // #endif
} catch {
  navTop.value = 0
}

const activeTab = ref<'pickup' | 'group' | 'referral'>('pickup')
const signedIn = ref(isLoggedIn())
const loading = ref(false)
const busy = ref(false)

const points = ref<PickupPointItem[]>([])
const products = ref<SimpleCatalogProduct[]>([])
const reservations = ref<PickupReservationItem[]>([])
const inquiries = ref<GroupInquiryItem[]>([])
const referral = ref<ConsumerReferralSummary | null>(null)

const reservePoint = ref<PickupPointItem | null>(null)
const tomorrowDate = new Date(Date.now() + 86400000 + 28800000).toISOString().slice(0, 10)
const reserveForm = reactive({
  product_id: '',
  product_spec_id: '',
  client_request_id: '',
  quantity: '1',
  pickup_date: tomorrowDate,
  contact_name: '',
  contact_phone: '',
  note: '',
})

function makeClientUuid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, ch => {
    const r = (Math.random() * 16) | 0
    return (ch === 'x' ? r : (r & 0x3) | 0x8).toString(16)
  })
}

function resetReserveRequestId() {
  reserveForm.client_request_id = makeClientUuid()
}

function yuan(v: string | number) {
  const n = Number(v)
  return Number.isFinite(n) ? n.toFixed(2) : '0.00'
}

function reservationStatusLabel(status: string) {
  if (status === 'reserved') return '待自提'
  if (status === 'picked_up') return '已核销'
  if (status === 'expired') return '已过期'
  if (status === 'cancelled') return '已取消'
  return status || '未知状态'
}

function formatDeadline(iso: string) {
  const ts = Date.parse(iso)
  if (!Number.isFinite(ts)) return iso
  return new Date(ts + 8 * 3600 * 1000).toISOString().slice(0, 16).replace('T', ' ')
}

const uniStorage: StorageAdapter = {
  get(key: string) {
    try {
      return uni.getStorageSync(key)
    } catch {
      return null
    }
  },
  set(key: string, value: unknown) {
    try {
      uni.setStorageSync(key, value)
    } catch {
      // ignore storage failures
    }
  },
  remove(key: string) {
    try {
      uni.removeStorageSync(key)
    } catch {
      // ignore storage failures
    }
  },
}

// Clear legacy v1 single-slot key if present to ensure no plaintext phone/note lingers in storage.
uniStorage.remove(LEGACY_PENDING_RESERVE_KEY)

function currentUserScope(): string {
  return deriveUserScopeFromToken(token())
}

const storeProducts = ref<SimpleCatalogProduct[]>([])
const loadingStoreProducts = ref(false)
const storeProductsError = ref('')
const storeProductsOffset = ref(0)
const storeProductsHasMore = ref(false)
const STORE_PRODUCTS_PAGE_SIZE = 100
let storeProductsSeq = 0

const pointProducts = computed(() => {
  const sid = reservePoint.value?.store_id
  if (!sid) return []
  return storeProducts.value.filter(p => p.store_id === sid)
})

const selectedReserveProduct = computed(() =>
  pointProducts.value.find(p => p.id === reserveForm.product_id) || null,
)

const activeReserveSpecs = computed(() =>
  (selectedReserveProduct.value?.specs || []).filter(s => s.is_active),
)

const allLoadedProductsSoldOut = computed(() =>
  pointProducts.value.length > 0 && pointProducts.value.every(p => !hasSellableStock(p)),
)

const canSubmitReservation = computed(() => {
  const prod = selectedReserveProduct.value
  if (!prod || !hasSellableStock(prod)) return false
  if (activeReserveSpecs.value.length > 0) {
    const sp = activeReserveSpecs.value.find(s => s.id === reserveForm.product_spec_id)
    return !!sp && sp.stock_quantity > 0
  }
  return prod.stock_quantity > 0
})

const reserveEstimateYuan = computed(() => {
  const qty = Math.max(1, Number(reserveForm.quantity) || 1)
  const sp = activeReserveSpecs.value.find(s => s.id === reserveForm.product_spec_id)
  const unitPrice = Number(sp ? sp.price : selectedReserveProduct.value?.price || 0)
  return Number.isFinite(unitPrice) ? (unitPrice * qty).toFixed(2) : '0.00'
})

function selectReserveProduct(prod: SimpleCatalogProduct) {
  if (!hasSellableStock(prod)) return
  reserveForm.product_id = prod.id
  const active = (prod.specs || []).filter(s => s.is_active)
  const firstAvail = active.find(s => s.stock_quantity > 0)
  reserveForm.product_spec_id = firstAvail ? firstAvail.id : ''
}

function selectReserveSpec(specId: string) {
  const sp = activeReserveSpecs.value.find(s => s.id === specId)
  if (!sp || sp.stock_quantity <= 0) return
  reserveForm.product_spec_id = specId
}

const groupForm = reactive({
  org_name: '',
  contact_name: '',
  contact_phone: '',
  product_id: '',
  expected_quantity: '30',
  budget_note: '',
  delivery_mode: 'cards' as 'cards' | 'pickup' | 'delivery',
  note: '',
})

function goBack() {
  const pages = getCurrentPages()
  if (pages.length > 1) uni.navigateBack()
  else uni.reLaunch({ url: '/pages/mine/membership' })
}

function openLogin() {
  uni.navigateTo({ url: '/pages/auth/login' })
}

function copyText(text: string, label: string) {
  if (!text) return
  uni.setClipboardData({
    data: text,
    success: () => uni.showToast({ title: `${label}已复制`, icon: 'success' }),
  })
}

function errMsg(reason: unknown): string {
  const r = reason as { message?: string; detail?: string | { message?: string } }
  if (typeof r?.detail === 'string') return r.detail
  if (typeof r?.detail === 'object' && r.detail?.message) return r.detail.message
  return r?.message || '操作失败，请稍后重试'
}

function inquiryStatusText(status: GroupInquiryItem['status']) {
  if (status === 'pending') return '待报价'
  if (status === 'quoted') return '已报价'
  if (status === 'issued') return '已发提货卡'
  return '已完结'
}

function modeLabel(mode: GroupInquiryItem['delivery_mode']) {
  if (mode === 'cards') return '电子提货卡'
  if (mode === 'pickup') return '单位定点自提'
  return '集中配送'
}

async function fetchStoreProductsPage(pt: PickupPointItem, append = false) {
  const seq = ++storeProductsSeq
  loadingStoreProducts.value = true
  storeProductsError.value = ''
  const nextOffset = append ? storeProductsOffset.value : 0
  if (!append) {
    storeProducts.value = []
    storeProductsOffset.value = 0
    storeProductsHasMore.value = false
  }
  try {
    const res = await fetchSimpleCatalogProducts(pt.store_id, nextOffset, STORE_PRODUCTS_PAGE_SIZE)
    if (seq !== storeProductsSeq || reservePoint.value?.id !== pt.id) return
    const batch = (res.items || []).filter(p => p.store_id === pt.store_id)
    storeProducts.value = append ? [...storeProducts.value, ...batch] : batch
    storeProductsOffset.value = nextOffset + (res.items?.length || 0)
    const total = typeof res.total === 'number' ? res.total : null
    storeProductsHasMore.value = total !== null
      ? storeProductsOffset.value < total
      : (res.items?.length || 0) >= STORE_PRODUCTS_PAGE_SIZE
  } catch (e) {
    if (seq !== storeProductsSeq) return
    storeProductsError.value = `门店商品加载失败：${errMsg(e)}`
  } finally {
    if (seq === storeProductsSeq) loadingStoreProducts.value = false
  }
  // Always recompute selection across all loaded products (including newly appended pages)
  // and NEVER auto-select a sold-out product or spec.
  const picked = pickSellableProductAndSpec(
    pointProducts.value,
    reserveForm.product_id,
    reserveForm.product_spec_id,
  )
  reserveForm.product_id = picked.productId
  reserveForm.product_spec_id = picked.specId
}

const pendingMapVersion = ref(0)
let reconcileInFlight: Promise<void> | null = null

const confirmedMatchForCurrentIntent = computed<ConfirmedReservationBrief | null>(() => {
  void pendingMapVersion.value
  if (!reservePoint.value || !reserveForm.product_id) return null
  const scope = currentUserScope()
  if (!scope) return null
  const qty = Math.max(1, Number(reserveForm.quantity) || 1)
  const intentHash = currentReserveIntentHash(reservePoint.value.id, qty)
  return getPendingEntryForIntent(uniStorage, scope, intentHash)?.confirmed || null
})

function confirmStartAnotherReservation() {
  if (!reservePoint.value) return
  const scope = currentUserScope()
  const qty = Math.max(1, Number(reserveForm.quantity) || 1)
  const intentHash = currentReserveIntentHash(reservePoint.value.id, qty)
  clearPendingRequestByIntent(uniStorage, scope, intentHash)
  pendingMapVersion.value += 1
  resetReserveRequestId()
  uni.showToast({ title: '已解锁，可继续提交新一笔预约', icon: 'none' })
}

async function reconcilePendingPointReservations(pt: PickupPointItem) {
  const scope = currentUserScope()
  if (!scope) return
  const entries = listPendingEntriesForPoint(uniStorage, scope, pt.id)
  if (!entries.length) return
  let anyChanged = false
  // R7-P1-02: Refresh BOTH pending AND already-confirmed entries by original request_id so
  // cancelled/expired/picked_up transitions always show accurate status without dropping the lock.
  for (const entry of entries.slice(0, 10)) {
    try {
      const check = await fetchMyPickupReservations(entry.requestId)
      const matched = (check.items || []).find(item => item.client_request_id === entry.requestId)
      if (matched) {
        const prevStatus = entry.confirmed?.status
        markPendingEntryConfirmed(uniStorage, scope, entry.intentHash, {
          id: matched.id,
          pickupCode: matched.pickup_code,
          status: matched.status,
          productName: matched.product_name,
          quantity: matched.quantity,
          pickupDate: matched.pickup_date,
        })
        if (!entry.confirmed || prevStatus !== matched.status) {
          anyChanged = true
        }
      }
    } catch {
      // ignore network failure during passive reconciliation
    }
  }
  if (anyChanged) {
    pendingMapVersion.value += 1
    void fetchMyPickupReservations().then(r => {
      reservations.value = r.items || []
      if (syncConfirmedEntriesFromList(uniStorage, scope, reservations.value)) {
        pendingMapVersion.value += 1
      }
    }).catch(() => {})
  }
}

async function openReserveModal(pt: PickupPointItem) {
  if (!isLoggedIn()) {
    uni.showToast({ title: '请先登录后预约自提', icon: 'none' })
    openLogin()
    return
  }
  const samePoint = reservePoint.value?.id === pt.id
  reservePoint.value = pt
  if (!samePoint) {
    reserveForm.product_id = ''
    reserveForm.product_spec_id = ''
  }
  pendingMapVersion.value += 1
  const task = reconcilePendingPointReservations(pt).finally(() => {
    if (reconcileInFlight === task) reconcileInFlight = null
  })
  reconcileInFlight = task
  await fetchStoreProductsPage(pt, false)
}

function retryLoadStoreProducts() {
  if (reservePoint.value) void fetchStoreProductsPage(reservePoint.value, false)
}

function loadMoreStoreProducts() {
  if (reservePoint.value && storeProductsHasMore.value && !loadingStoreProducts.value) {
    void fetchStoreProductsPage(reservePoint.value, true)
  }
}

function currentReserveIntentHash(pointId: string, qty: number): string {
  return hashReserveIntent({
    pointId,
    productId: reserveForm.product_id,
    productSpecId: reserveForm.product_spec_id || '',
    quantity: qty,
    pickupDate: reserveForm.pickup_date.trim(),
    contactName: reserveForm.contact_name.trim(),
    contactPhone: reserveForm.contact_phone.trim(),
    note: reserveForm.note.trim(),
  })
}

async function submitReservation() {
  if (!reservePoint.value) return
  const pointId = reservePoint.value.id
  if (!reserveForm.product_id || !canSubmitReservation.value) {
    uni.showToast({ title: allLoadedProductsSoldOut.value ? '当前商品均已售罄' : '请选择有库存的自提商品', icon: 'none' })
    return
  }
  if (activeReserveSpecs.value.length > 0 && !reserveForm.product_spec_id) {
    uni.showToast({ title: '请先选择商品规格', icon: 'none' })
    return
  }
  if (!reserveForm.contact_name.trim() || !reserveForm.contact_phone.trim()) {
    uni.showToast({ title: '请填写取货人姓名与电话', icon: 'none' })
    return
  }
  busy.value = true
  try {
    // Wait for any in-flight reconcile lookup for this modal before allocating/rotating request IDs.
    if (reconcileInFlight) {
      await reconcileInFlight
    }
    const qty = Math.max(1, Number(reserveForm.quantity) || 1)
    const scope = currentUserScope()
    const intentHash = currentReserveIntentHash(pointId, qty)
    const action = resolveSubmitReservationAction(
      uniStorage,
      scope,
      intentHash,
      pointId,
      makeClientUuid,
    )
    pendingMapVersion.value += 1
    if (action.kind === 'already_confirmed') {
      uni.showToast({
        title: confirmedReservationStatusNotice(action.confirmed),
        icon: 'none',
        duration: 2800,
      })
      return
    }
    const requestId = action.requestId
    reserveForm.client_request_id = requestId
    if (action.reused) {
      // Check exact request_id on the server first before re-posting to confirm whether an earlier timed-out attempt succeeded.
      try {
        const found = await fetchMyPickupReservations(requestId)
        const existing = (found.items || []).find(item => item.client_request_id === requestId)
        if (existing) {
          const brief: ConfirmedReservationBrief = {
            id: existing.id,
            pickupCode: existing.pickup_code,
            status: existing.status,
            productName: existing.product_name,
            quantity: existing.quantity,
            pickupDate: existing.pickup_date,
          }
          markPendingEntryConfirmed(uniStorage, scope, intentHash, brief)
          pendingMapVersion.value += 1
          uni.showToast({
            title: confirmedReservationStatusNotice(brief),
            icon: 'none',
            duration: 2800,
          })
          await loadAll()
          return
        }
      } catch {
        // Proceed with idempotent POST using the same client_request_id
      }
    }
    const created = await createPickupReservation({
      pickup_point_id: pointId,
      product_id: reserveForm.product_id,
      product_spec_id: reserveForm.product_spec_id || undefined,
      client_request_id: requestId,
      quantity: qty,
      pickup_date: reserveForm.pickup_date.trim() || undefined,
      contact_name: reserveForm.contact_name.trim(),
      contact_phone: reserveForm.contact_phone.trim(),
      note: reserveForm.note.trim(),
    })
    clearPendingRequestByIntent(uniStorage, scope, intentHash)
    pendingMapVersion.value += 1
    uni.showToast({ title: `预约成功！自提码 ${created.pickup_code}`, icon: 'success' })
    reservePoint.value = null
    reserveForm.note = ''
    resetReserveRequestId()
    await loadAll()
  } catch (e) {
    const status = (e as { status?: number })?.status
    if (status && status >= 400 && status < 500) {
      const qty = Math.max(1, Number(reserveForm.quantity) || 1)
      const scope = currentUserScope()
      const intentHash = currentReserveIntentHash(pointId, qty)
      // Deterministic rejection: clear ONLY this intent's pending entry so other pending intents stay intact.
      clearPendingRequestByIntent(uniStorage, scope, intentHash)
      pendingMapVersion.value += 1
    }
    uni.showToast({ title: errMsg(e), icon: 'none' })
  } finally {
    busy.value = false
  }
}

async function onCancelReservation(res: PickupReservationItem) {
  busy.value = true
  try {
    const updated = await cancelPickupReservation(res.id)
    const scope = currentUserScope()
    if (scope && updated && syncConfirmedEntriesFromList(uniStorage, scope, [updated])) {
      pendingMapVersion.value += 1
    }
    uni.showToast({ title: cancelReservationNotice(updated?.stock_release_status), icon: 'none', duration: 2400 })
    await loadAll()
  } catch (e) {
    uni.showToast({ title: errMsg(e), icon: 'none' })
  } finally {
    busy.value = false
  }
}

async function submitGroupInquiry() {
  if (!isLoggedIn()) {
    uni.showToast({ title: '请先登录后提交集采申请', icon: 'none' })
    openLogin()
    return
  }
  if (!groupForm.org_name.trim() || !groupForm.contact_name.trim() || !groupForm.contact_phone.trim()) {
    uni.showToast({ title: '请填写单位名称、联系人与电话', icon: 'none' })
    return
  }
  busy.value = true
  try {
    await createGroupInquiry({
      org_name: groupForm.org_name.trim(),
      contact_name: groupForm.contact_name.trim(),
      contact_phone: groupForm.contact_phone.trim(),
      product_id: groupForm.product_id || null,
      expected_quantity: Math.max(1, Number(groupForm.expected_quantity) || 20),
      budget_note: groupForm.budget_note.trim(),
      delivery_mode: groupForm.delivery_mode,
      note: groupForm.note.trim(),
    })
    uni.showToast({ title: '集采需求已提交，集采专员将尽快报价', icon: 'success' })
    groupForm.org_name = ''
    groupForm.budget_note = ''
    groupForm.note = ''
    await loadAll()
  } catch (e) {
    uni.showToast({ title: errMsg(e), icon: 'none' })
  } finally {
    busy.value = false
  }
}

async function loadAll() {
  signedIn.value = isLoggedIn()
  loading.value = true
  try {
    const safe = <T>(fn: () => Promise<T>, fallback: T): Promise<T> =>
      Promise.resolve().then(fn).catch(() => fallback)
    const [pts, prods, resList, inqList, refSum] = await Promise.all([
      safe(() => fetchPublicPickupPoints(), { items: [] }),
      safe(() => fetchSimpleCatalogProducts(), { items: [] }),
      safe(() => fetchMyPickupReservations(), { items: [] }),
      safe(() => fetchMyGroupInquiries(), { items: [] }),
      safe(() => fetchReferralSummary(), null),
    ])
    points.value = pts.items || []
    products.value = prods.items || []
    reservations.value = resList.items || []
    const scope = currentUserScope()
    if (scope && syncConfirmedEntriesFromList(uniStorage, scope, reservations.value)) {
      pendingMapVersion.value += 1
    }
    inquiries.value = inqList.items || []
    referral.value = refSum
  } finally {
    loading.value = false
  }
}

onLoad((params) => {
  const tab = typeof params?.tab === 'string' ? params.tab : ''
  if (tab === 'pickup' || tab === 'group' || tab === 'referral') {
    activeTab.value = tab
  }
})

onShow(() => {
  void loadAll()
})
</script>

<style scoped>
.local-page {
  min-height: 100vh;
  background: var(--ui-bg, #F6F3EC);
  color: var(--ui-text, #202B23);
  padding-bottom: calc(36px + env(safe-area-inset-bottom, 0px));
  box-sizing: border-box;
}
.local-nav {
  background: var(--ui-green, #234B36);
  color: #FFFFFF;
}
.local-nav-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 12px;
}
.nav-back {
  width: 44px;
  height: 44px;
  border: 0;
  background: transparent;
  color: #FFFFFF;
  display: flex;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 0;
}
.nav-back::after { border: 0; }
.nav-back-arrow { font-size: 28px; line-height: 1; }
.nav-title { font-size: 18px; font-weight: 700; color: #FFFFFF; }
.nav-spacer { width: 44px; }

.local-hero {
  background: linear-gradient(155deg, #234B36 0%, #10291F 100%);
  padding: 12px 16px 18px;
  color: #FFFFFF;
}
.hero-kicker {
  display: inline-block;
  padding: 4px 12px;
  border-radius: 999px;
  background: rgba(255, 241, 214, 0.18);
  border: 1px solid rgba(255, 241, 214, 0.4);
  font-size: 13px;
  font-weight: 700;
  color: #FFF1D6;
}
.hero-title {
  display: block;
  margin-top: 8px;
  font-size: 21px;
  font-weight: 800;
  color: #FFFFFF;
}
.hero-sub {
  display: block;
  margin-top: 4px;
  font-size: 14px;
  line-height: 1.5;
  color: rgba(255, 255, 255, 0.86);
}
.tab-bar {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  margin-top: 14px;
}
.tab-btn {
  min-height: 44px;
  border-radius: 14px;
  border: 1px solid rgba(255, 241, 214, 0.32);
  background: rgba(255, 255, 255, 0.1);
  color: #FFFFFF;
  font-size: 15px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  margin: 0;
}
.tab-btn::after { border: 0; }
.tab-btn.active {
  background: var(--ui-gold-soft, #FFF1D6);
  color: var(--ui-text, #202B23);
  border-color: var(--ui-gold-soft, #FFF1D6);
  font-weight: 800;
}

.local-body {
  padding: 14px 14px 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.section-card,
.sheet-card {
  background: #fff;
  border-radius: 16px;
  padding: 16px;
  box-shadow: 0 4px 16px rgba(17, 24, 39, 0.04);
}
.sheet-card {
  border: 1.5px solid #dc2430;
}
.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 12px;
}
.section-title { font-size: 15px; font-weight: 700; color: #111827; }
.section-meta { font-size: 12px; color: #6b7280; }
.empty-tip {
  display: block;
  text-align: center;
  font-size: 13px;
  color: #6b7280;
  padding: 16px 8px;
}

.point-card,
.res-card,
.inq-card {
  border: 1px solid #ecebe6;
  border-radius: 12px;
  padding: 12px;
  margin-bottom: 10px;
  background: #fcfcfa;
}
.point-card:last-child,
.res-card:last-child,
.inq-card:last-child { margin-bottom: 0; }
.point-head,
.res-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
}
.point-name { font-size: 14px; font-weight: 700; color: #111827; flex: 1; min-width: 0; }
.district-pill {
  flex: none;
  padding: 2px 8px;
  border-radius: 999px;
  background: #fff1f2;
  color: #dc2430;
  font-size: 11px;
  font-weight: 600;
}
.point-line,
.res-meta {
  display: block;
  font-size: 12.5px;
  color: #4b5563;
  line-height: 1.5;
}
.point-note {
  display: block;
  margin-top: 4px;
  font-size: 12px;
  color: #b45309;
}
.res-prod {
  display: block;
  font-size: 13.5px;
  font-weight: 600;
  color: #111827;
  margin-bottom: 4px;
}
.code-box {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  background: #fdf7eb;
  border: 1px dashed #c89d54;
  border-radius: 8px;
  padding: 4px 10px;
}
.code-label { font-size: 11px; color: #9a6b24; }
.code-val { font-size: 14px; font-weight: 800; color: #1c1714; font-family: monospace; }
.code-copy { font-size: 11px; color: #dc2430; text-decoration: underline; }

.status-tag {
  flex: none;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  background: #f3f4f6;
  color: #4b5563;
}
.status-tag.reserved,
.status-tag.pending { background: #fef3c7; color: #92400e; }
.status-tag.picked_up,
.status-tag.issued { background: #dcfce7; color: #166534; }
.status-tag.quoted { background: #dbeafe; color: #1e40af; }

.res-actions { margin-top: 8px; display: flex; justify-content: flex-end; }
.primary-btn {
  width: 100%;
  height: 40px;
  line-height: 40px;
  margin-top: 10px;
  border-radius: 999px;
  border: 0;
  background: linear-gradient(135deg, #eb323f 0%, #dc2430 100%);
  color: #fff;
  font-size: 14px;
  font-weight: 700;
}
.primary-btn::after { border: 0; }
.primary-btn[disabled] { opacity: 0.6; }
.ghost-btn {
  height: 30px;
  line-height: 28px;
  padding: 0 12px;
  margin: 0;
  border-radius: 8px;
  border: 1px solid #d1d5db;
  background: #fff;
  color: #4b5563;
  font-size: 12px;
}
.ghost-btn::after { border: 0; }
.text-btn {
  margin: 0;
  padding: 0 6px;
  border: 0;
  background: transparent;
  color: #6b7280;
  font-size: 12.5px;
  line-height: 1.4;
}
.text-btn::after { border: 0; }

.field-group { margin-bottom: 10px; }
.field-row {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 10px;
}
.field-col { min-width: 0; }
.field-label {
  display: block;
  font-size: 12px;
  font-weight: 600;
  color: #374151;
  margin-bottom: 5px;
}
.field-input {
  width: 100%;
  height: 38px;
  padding: 0 10px;
  border: 1px solid #d1d5db;
  border-radius: 8px;
  background: #fff;
  font-size: 13px;
  box-sizing: border-box;
}
.prod-pills { width: 100%; white-space: nowrap; }
.prod-pills-row { display: inline-flex; gap: 8px; padding-bottom: 2px; }
.mode-row { display: flex; flex-wrap: wrap; gap: 8px; }
.choice-pill {
  flex: none;
  height: 32px;
  line-height: 30px;
  padding: 0 12px;
  margin: 0;
  border-radius: 999px;
  border: 1px solid #d1d5db;
  background: #fff;
  color: #374151;
  font-size: 12px;
}
.choice-pill::after { border: 0; }
.choice-pill[disabled] {
  opacity: 0.45;
  color: #9ca3af;
  border-color: #e5e7eb;
  background: #f9fafb;
}
.choice-pill.picked {
  border-color: #dc2430;
  background: #fff1f2;
  color: #dc2430;
  font-weight: 700;
}
.empty-hint {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 10px;
  background: #faf9f6;
  border: 1px dashed #e5e0d5;
  font-size: 12.5px;
  color: #6b7280;
  line-height: 1.5;
}
.retry-inline-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 28px;
  line-height: 26px;
  padding: 0 12px;
  margin: 6px 0 0;
  border-radius: 999px;
  border: 1px solid #dc2430;
  background: #fff5f5;
  color: #dc2430;
  font-size: 12px;
  font-weight: 600;
}
.retry-inline-btn::after { border: 0; }
.retry-inline-btn[disabled] { opacity: 0.55; }
.recovered-banner {
  margin-bottom: 12px;
  padding: 10px 12px;
  border-radius: 10px;
  background: #fffbeb;
  border: 1px solid #f59e0b;
}
.recovered-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.recovered-title {
  font-size: 12.5px;
  font-weight: 700;
  color: #92400e;
}
.recovered-code {
  font-size: 12px;
  font-weight: 700;
  color: #dc2430;
  font-family: monospace;
}
.recovered-meta {
  display: block;
  margin-top: 4px;
  font-size: 12px;
  color: #4b5563;
}
.recovered-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
}
.recovered-actions .retry-inline-btn {
  margin-top: 0;
}

.reply-box {
  margin-top: 8px;
  padding: 8px 10px;
  border-radius: 8px;
  background: #fdf8ee;
  border: 1px solid #f0dfc0;
  font-size: 12px;
  line-height: 1.45;
}
.reply-label { color: #9a6b24; font-weight: 700; }
.reply-text { color: #1c1917; }
.issued-pill {
  display: inline-block;
  margin-top: 6px;
  padding: 3px 8px;
  border-radius: 6px;
  background: #dcfce7;
  color: #166534;
  font-size: 11.5px;
  font-weight: 600;
}

.free-badge {
  padding: 2px 8px;
  border-radius: 999px;
  background: #fdf4e3;
  color: #9a6b24;
  font-size: 11px;
  font-weight: 700;
}
.free-note {
  display: block;
  font-size: 12.5px;
  line-height: 1.5;
  color: #4b5563;
  margin-bottom: 12px;
}
.my-code-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px;
  border-radius: 12px;
  background: linear-gradient(135deg, #27221c 0%, #171411 100%);
  margin-bottom: 12px;
}
.my-code-bar .code-label { color: rgba(243, 212, 140, 0.78); }
.my-code-text {
  display: block;
  font-size: 18px;
  font-weight: 800;
  color: #f3d48c;
  font-family: monospace;
  margin-top: 2px;
}
.copy-btn {
  flex: none;
  height: 32px;
  line-height: 32px;
  padding: 0 14px;
  margin: 0;
  border-radius: 999px;
  border: 0;
  background: linear-gradient(135deg, #f3d48c 0%, #dfa956 100%);
  color: #211810;
  font-size: 12px;
  font-weight: 700;
}
.copy-btn::after { border: 0; }
.stats-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}
.stat-box {
  background: #f9f9fb;
  border: 1px solid #ececf1;
  border-radius: 10px;
  padding: 10px 6px;
  text-align: center;
}
.stat-num { display: block; font-size: 20px; font-weight: 800; color: #dc2430; }
.stat-label { display: block; font-size: 11px; color: #6b7280; margin-top: 2px; }

.rank-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 0;
  border-bottom: 1px solid #f1f2ee;
}
.rank-row:last-child { border-bottom: 0; }
.rank-left { display: flex; align-items: center; gap: 8px; min-width: 0; }
.rank-badge {
  width: 22px;
  height: 22px;
  border-radius: 999px;
  background: #e5e7eb;
  color: #374151;
  font-size: 12px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
}
.rank-badge.top3 { background: #1c1714; color: #f3d48c; }
.rank-name { font-size: 13.5px; font-weight: 600; color: #111827; }
.rank-right { text-align: right; }
.rank-count { display: block; font-size: 12.5px; font-weight: 700; color: #1c1714; }
.rank-pts { display: block; font-size: 11.5px; color: #6b7280; }
.mini-pill {
  padding: 1px 6px;
  border-radius: 999px;
  font-size: 10.5px;
  background: #f3f4f6;
  color: #4b5563;
}
.mini-pill.ok { background: #dcfce7; color: #166534; }
</style>
