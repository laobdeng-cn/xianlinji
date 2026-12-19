<template>
  <view class="m-staff-page ui-page">
    <AccountPageHeader title="员工分权与提醒" />

    <view class="m-body">
      <!-- 顶部双页签 -->
      <view class="seg-tabs">
        <button class="seg-tab" :class="{ active: activeTab === 'staff' }" @tap="activeTab = 'staff'">
          员工子账号分权
        </button>
        <button class="seg-tab" :class="{ active: activeTab === 'alerts' }" @tap="activeTab = 'alerts'">
          微信新单提醒
        </button>
      </view>

      <!-- Tab 1：员工分权管理 -->
      <template v-if="activeTab === 'staff'">
        <view v-if="currentRole !== 'owner'" class="surface-card">
          <text class="card-title">当前账号角色：{{ roleName(currentRole) }}</text>
          <text class="card-sub">员工增删与角色分权仅限店铺主理人（店主）操作。你可以在「微信新单提醒」页签管理本人的消息通知偏好。</text>
          <view class="perm-box">
            <text class="perm-line">• 主播场控：直播开播 / 讲解挂品 / 发券弹幕 / 商品库存与改价</text>
            <text class="perm-line">• 自提核销员：到店自提扫码核销 / 快递扫码录单发货</text>
          </view>
        </view>

        <template v-else>
          <!-- 生成一次性员工邀请码卡片 -->
          <view class="surface-card">
            <text class="card-title">邀请员工加入工作台</text>
            <text class="card-sub">生成 24 小时一次性邀请码发给员工微信，对方在「商家登录 → 员工邀请码绑定」输入即可按对应角色免密进入。</text>

            <view class="role-picks">
              <button
                class="role-pick"
                :class="{ active: inviteRole === 'host' }"
                @tap="inviteRole = 'host'"
              >
                <text class="rp-title">主播场控</text>
                <text class="rp-desc">直播开播 · 讲解发券 · 改价补库</text>
              </button>
              <button
                class="role-pick"
                :class="{ active: inviteRole === 'verifier' }"
                @tap="inviteRole = 'verifier'"
              >
                <text class="rp-title">自提核销员</text>
                <text class="rp-desc">扫码核销自提 · 扫码录单发货</text>
              </button>
            </view>

            <input
              v-model="inviteNote"
              class="text-input"
              maxlength="40"
              placeholder="备注员工称呼（选填，如：基地主播小李）"
            />

            <button class="primary-btn" :disabled="creatingInvite" @tap="generateInvite">
              {{ creatingInvite ? '生成中…' : `生成「${inviteRole === 'host' ? '主播场控' : '自提核销员'}」邀请码` }}
            </button>
          </view>

          <!-- 待使用邀请码列表 -->
          <view v-if="staffData?.invites?.length" class="surface-card">
            <view class="card-head">
              <text class="card-title">有效邀请码（24 小时内有效）</text>
            </view>
            <view v-for="inv in staffData.invites" :key="inv.id" class="invite-row">
              <view class="invite-copy">
                <view class="invite-code-line">
                  <text selectable class="invite-code">{{ inv.code }}</text>
                  <text class="role-tag" :class="inv.role">{{ roleName(inv.role) }}</text>
                </view>
                <text v-if="inv.note" class="invite-note">{{ inv.note }}</text>
              </view>
              <view class="row-ops">
                <button class="pill-outline" @tap="copyInviteCode(inv.code)">复制</button>
                <button class="pill-ghost" @tap="cancelInvite(inv.id)">撤销</button>
              </view>
            </view>
          </view>

          <!-- 已绑定团队成员列表 -->
          <view class="surface-card">
            <view class="card-head">
              <text class="card-title">已绑定工作台成员（{{ staffData?.staff?.length || 0 }}）</text>
              <button class="text-red-btn" @tap="loadAll">刷新</button>
            </view>

            <view v-if="!(staffData?.staff?.length)" class="empty-inner">
              <image class="empty-art" src="/static/storefront/merchant/empty-basket.jpg" mode="aspectFit" aria-hidden="true" />
              <text class="empty-title">暂无其他员工绑定</text>
              <text class="empty-sub">在上方生成邀请码后即可快速绑定主播或核销员</text>
            </view>

            <view v-for="member in staffData?.staff || []" :key="member.id" class="member-row">
              <view class="member-copy">
                <view class="member-name-line">
                  <text class="member-name">{{ member.nickname }}</text>
                  <text class="role-tag" :class="member.role">{{ roleName(member.role) }}</text>
                </view>
                <text v-if="member.label" class="member-meta">备注：{{ member.label }}</text>
              </view>
              <view v-if="!member.is_owner_account && member.role !== 'owner'" class="row-ops">
                <button class="pill-outline" @tap="switchMemberRole(member)">
                  转{{ member.role === 'host' ? '核销员' : '主播' }}
                </button>
                <button class="pill-ghost" @tap="confirmRemoveMember(member)">移除</button>
              </view>
              <text v-else class="owner-hint">主账号</text>
            </view>
          </view>
        </template>
      </template>

      <!-- Tab 2：微信新单与售后订阅提醒 -->
      <template v-else>
        <view class="alert-hero">
          <image class="hero-bg" src="/static/storefront/merchant/workbench-hero.jpg" mode="aspectFill" aria-hidden="true" />
          <view class="hero-scrim" aria-hidden="true" />
          <view class="alert-hero-inner">
            <text class="hero-tag">微信订阅消息 · 即时触达</text>
            <text class="hero-title">商家经营消息提醒</text>
            <text class="hero-sub">
              剩余微信订阅配额：{{ alerts?.subscribe_quota ?? 0 }} 次
              {{ alerts?.wechat_subscribe_ready ? ' · 微信模板已就绪' : ' · 正式环境配置模板后自动下发' }}
            </text>
            <button class="primary-btn sm-mt" :disabled="savingAlert" @tap="authorizeWechatAlerts">
              {{ savingAlert ? '同步中…' : '一键授权微信新单 / 售后提醒' }}
            </button>
          </view>
        </view>

        <view class="surface-card">
          <text class="card-title">按事件开关手机提醒</text>

          <view class="switch-row" @tap="toggleAlert('notify_new_order')">
            <view class="switch-copy">
              <text class="switch-name">新实付订单提醒</text>
              <text class="switch-desc">会员付款成功后立即通知备货发货</text>
            </view>
            <view class="toggle-pill" :class="{ on: alerts?.notify_new_order }">
              <view class="toggle-knob" />
            </view>
          </view>

          <view class="switch-row" @tap="toggleAlert('notify_pickup_order')">
            <view class="switch-copy">
              <text class="switch-name">定点自提预约提醒</text>
              <text class="switch-desc">本地会员选择免费自提并生成 ZT 核销码时提醒</text>
            </view>
            <view class="toggle-pill" :class="{ on: alerts?.notify_pickup_order }">
              <view class="toggle-knob" />
            </view>
          </view>

          <view class="switch-row" @tap="toggleAlert('notify_after_sale')">
            <view class="switch-copy">
              <text class="switch-name">售后退款 / 退货申请提醒</text>
              <text class="switch-desc">第一时间处理买家售后，避免超时纠纷</text>
            </view>
            <view class="toggle-pill" :class="{ on: alerts?.notify_after_sale }">
              <view class="toggle-knob" />
            </view>
          </view>

          <view class="switch-row" @tap="toggleAlert('notify_low_stock')">
            <view class="switch-copy">
              <text class="switch-name">低库存预警提醒（≤ 5 件）</text>
              <text class="switch-desc">直播或日常热卖库存紧张时及时补货</text>
            </view>
            <view class="toggle-pill" :class="{ on: alerts?.notify_low_stock }">
              <view class="toggle-knob" />
            </view>
          </view>
        </view>
      </template>
    </view>
  </view>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { onLoad, onPullDownRefresh, onShow } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import {
  clearMerchantSession,
  createMerchantStaffInvite,
  fetchMerchantAlerts,
  fetchMerchantOverview,
  fetchMerchantStaff,
  hasMerchantSession,
  MerchantApiError,
  removeMerchantStaffBinding,
  revokeMerchantStaffInvite,
  updateMerchantAlerts,
  updateMerchantStaffRole,
  type MerchantAlertPrefs,
  type MerchantStaffMember,
  type MerchantStaffOverview,
} from '@/services/merchant'

const activeTab = ref<'staff' | 'alerts'>('staff')
const loading = ref(true)
const currentRole = ref('')
const staffData = ref<MerchantStaffOverview | null>(null)
const alerts = ref<MerchantAlertPrefs | null>(null)

const inviteRole = ref<'host' | 'verifier'>('host')
const inviteNote = ref('')
const creatingInvite = ref(false)
const savingAlert = ref(false)

function roleName(role: string) {
  if (role === 'host') return '主播场控'
  if (role === 'verifier') return '自提核销员'
  return '店铺主理人'
}

async function loadAll() {
  if (!hasMerchantSession()) {
    uni.redirectTo({ url: '/pages/merchant/login' })
    return
  }
  loading.value = true
  try {
    const [ov, alertRes] = await Promise.all([fetchMerchantOverview(), fetchMerchantAlerts()])
    currentRole.value = ov.role || 'owner'
    alerts.value = alertRes
    if (currentRole.value === 'owner') {
      staffData.value = await fetchMerchantStaff()
    } else {
      staffData.value = null
      activeTab.value = 'alerts'
    }
  } catch (err) {
    if (err instanceof MerchantApiError && err.status === 401) {
      clearMerchantSession()
      uni.redirectTo({ url: '/pages/merchant/login' })
      return
    }
    if (err instanceof MerchantApiError && err.status === 403) {
      uni.showToast({ title: err.message || '当前角色无权查看员工管理', icon: 'none' })
      return
    }
    uni.showToast({ title: err instanceof Error ? err.message : '加载失败', icon: 'none' })
  } finally {
    loading.value = false
  }
}

async function generateInvite() {
  if (creatingInvite.value) return
  creatingInvite.value = true
  try {
    const created = await createMerchantStaffInvite(inviteRole.value, inviteNote.value)
    inviteNote.value = ''
    uni.showToast({ title: `邀请码 ${created.code} 已生成`, icon: 'success' })
    await loadAll()
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '生成失败', icon: 'none' })
  } finally {
    creatingInvite.value = false
  }
}

function copyInviteCode(code: string) {
  uni.setClipboardData({
    data: code,
    success: () => uni.showToast({ title: `已复制 ${code}，可直接发给员工`, icon: 'none' }),
  })
}

async function cancelInvite(id: string) {
  try {
    await revokeMerchantStaffInvite(id)
    uni.showToast({ title: '已撤销邀请码', icon: 'none' })
    await loadAll()
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '撤销失败', icon: 'none' })
  }
}

async function switchMemberRole(member: MerchantStaffMember) {
  const nextRole = member.role === 'host' ? 'verifier' : 'host'
  try {
    await updateMerchantStaffRole(member.id, nextRole)
    uni.showToast({ title: `已切换为${roleName(nextRole)}`, icon: 'success' })
    await loadAll()
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '角色变更失败', icon: 'none' })
  }
}

function confirmRemoveMember(member: MerchantStaffMember) {
  uni.showModal({
    title: '确认移除员工权限？',
    content: `移除后，${member.nickname} 将立即无法进入本店商家工作台。`,
    confirmText: '确认移除',
    confirmColor: '#dc2430',
    success: async res => {
      if (!res.confirm) return
      try {
        await removeMerchantStaffBinding(member.id)
        uni.showToast({ title: '已解除该员工权限', icon: 'success' })
        await loadAll()
      } catch (err) {
        uni.showToast({ title: err instanceof Error ? err.message : '移除失败', icon: 'none' })
      }
    },
  })
}

async function toggleAlert(field: 'notify_new_order' | 'notify_pickup_order' | 'notify_after_sale' | 'notify_low_stock') {
  if (!alerts.value || savingAlert.value) return
  savingAlert.value = true
  try {
    alerts.value = await updateMerchantAlerts({ [field]: !alerts.value[field] })
    uni.showToast({ title: '提醒偏好已保存', icon: 'none' })
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '保存失败', icon: 'none' })
  } finally {
    savingAlert.value = false
  }
}

async function authorizeWechatAlerts() {
  if (savingAlert.value) return
  // #ifdef MP-WEIXIN
  const tmplIds = Object.values(alerts.value?.wechat_templates || {}).filter((v): v is string => !!v)
  if (tmplIds.length) {
    uni.requestSubscribeMessage({
      tmplIds,
      success: async res => {
        const resultMap = res as unknown as Record<string, string>
        const granted = tmplIds.filter(id => resultMap[id] === 'accept').length
        if (granted > 0) {
          savingAlert.value = true
          try {
            alerts.value = await updateMerchantAlerts({ subscribe_granted_count: granted })
            uni.showToast({ title: `已增加 ${granted} 次微信提醒配额`, icon: 'success' })
          } finally {
            savingAlert.value = false
          }
        } else {
          uni.showToast({ title: '未勾选允许通知', icon: 'none' })
        }
      },
      fail: () => uni.showToast({ title: '唤起微信订阅授权失败', icon: 'none' }),
    })
    return
  }
  // #endif
  savingAlert.value = true
  try {
    alerts.value = await updateMerchantAlerts({
      notify_new_order: true,
      notify_pickup_order: true,
      notify_after_sale: true,
      subscribe_granted_count: 1,
    })
    uni.showToast({ title: '已记录提醒订阅偏好（配置微信模板后自动推送）', icon: 'none', duration: 2400 })
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '订阅保存失败', icon: 'none' })
  } finally {
    savingAlert.value = false
  }
}

onLoad(opts => {
  if (opts?.tab === 'alerts') activeTab.value = 'alerts'
})
onShow(() => {
  void loadAll()
})
onPullDownRefresh(async () => {
  await loadAll()
  uni.stopPullDownRefresh()
})
</script>

<style scoped>
.m-staff-page {
  min-height: 100vh;
  background: #f5f5f7;
  padding-bottom: calc(36px + env(safe-area-inset-bottom, 0px));
}
.m-body {
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.seg-tabs {
  display: flex;
  gap: 8px;
}
.seg-tab {
  margin: 0;
  flex: 1;
  height: 36px;
  line-height: 34px;
  border-radius: 999px;
  background: #ffffff;
  border: 1px solid #ececf0;
  color: #666666;
  font-size: 13px;
  font-weight: 600;
}
.seg-tab.active {
  background: #dc2430;
  border-color: #dc2430;
  color: #ffffff;
}
.seg-tab::after,
.role-pick::after,
.primary-btn::after,
.pill-outline::after,
.pill-ghost::after,
.text-red-btn::after {
  border: 0;
}
.surface-card {
  background: #ffffff;
  border-radius: 16px;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.025);
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.card-title {
  font-size: 15.5px;
  font-weight: 800;
  color: #1a1a1a;
}
.card-sub {
  font-size: 12px;
  color: #8c8c8c;
  line-height: 1.5;
}
.perm-box {
  padding: 10px 12px;
  border-radius: 10px;
  background: #f6f7f9;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.perm-line {
  font-size: 12px;
  color: #555555;
  line-height: 1.45;
}
.role-picks {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}
.role-pick {
  margin: 0;
  padding: 10px;
  border-radius: 12px;
  background: #f6f7f9;
  border: 1px solid #ececf0;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
  text-align: left;
  line-height: 1.3;
}
.role-pick.active {
  background: #fff4f5;
  border-color: #dc2430;
}
.rp-title {
  font-size: 13.5px;
  font-weight: 800;
  color: #1a1a1a;
}
.role-pick.active .rp-title {
  color: #dc2430;
}
.rp-desc {
  font-size: 11px;
  color: #8c8c8c;
}
.text-input {
  height: 40px;
  padding: 0 12px;
  border-radius: 10px;
  background: #f6f7f9;
  font-size: 13.5px;
}
.primary-btn {
  margin: 2px 0 0;
  width: 100%;
  height: 42px;
  line-height: 42px;
  border-radius: 999px;
  background: linear-gradient(90deg, #e83844 0%, #d92431 100%);
  color: #ffffff;
  font-size: 14px;
  font-weight: 700;
}
.primary-btn.sm-mt {
  margin-top: 8px;
}
.invite-row,
.member-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 0;
  border-top: 1px solid #f1f1f4;
}
.invite-copy,
.member-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.invite-code-line,
.member-name-line {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.invite-code {
  font-size: 15px;
  font-weight: 800;
  color: #dc2430;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}
.member-name {
  font-size: 14.5px;
  font-weight: 700;
  color: #1a1a1a;
}
.role-tag {
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 10.5px;
  font-weight: 700;
  background: #231e18;
  color: #f3d48c;
}
.role-tag.host {
  background: #fff4f5;
  color: #dc2430;
}
.role-tag.verifier {
  background: #ecfdf5;
  color: #15803d;
}
.invite-note,
.member-meta {
  font-size: 11.5px;
  color: #8c8c8c;
}
.row-ops {
  display: flex;
  gap: 6px;
  flex: none;
}
.pill-outline {
  margin: 0;
  height: 28px;
  line-height: 26px;
  padding: 0 10px;
  border-radius: 999px;
  border: 1px solid #e56870;
  background: #fff4f5;
  color: #dc2430;
  font-size: 11.5px;
  font-weight: 600;
}
.pill-ghost {
  margin: 0;
  height: 28px;
  line-height: 26px;
  padding: 0 10px;
  border-radius: 999px;
  border: 1px solid #e4e4e7;
  background: #ffffff;
  color: #666666;
  font-size: 11.5px;
}
.owner-hint {
  font-size: 11.5px;
  color: #8c8c8c;
  font-weight: 600;
}
.text-red-btn {
  margin: 0;
  padding: 0;
  background: transparent;
  color: #dc2430;
  font-size: 12.5px;
  font-weight: 600;
}
.empty-inner {
  padding: 18px 8px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  text-align: center;
}
.empty-art {
  width: 96px;
  height: 96px;
}
.empty-title {
  font-size: 14px;
  font-weight: 700;
  color: #1a1a1a;
}
.empty-sub {
  font-size: 12px;
  color: #8c8c8c;
}
.alert-hero {
  position: relative;
  overflow: hidden;
  border-radius: 16px;
  padding: 18px 16px;
  background: linear-gradient(135deg, #27221c 0%, #171411 100%);
  border: 1px solid rgba(243, 212, 140, 0.24);
  color: #fff8ed;
}
.hero-bg {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  opacity: 0.65;
}
.hero-scrim {
  position: absolute;
  inset: 0;
  background: linear-gradient(105deg, rgba(23, 20, 17, 0.94) 0%, rgba(23, 20, 17, 0.78) 60%, rgba(23, 20, 17, 0.35) 100%);
}
.alert-hero-inner {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.hero-tag {
  align-self: flex-start;
  padding: 2px 9px;
  border-radius: 999px;
  background: rgba(243, 212, 140, 0.16);
  color: #f3d48c;
  font-size: 11px;
  font-weight: 700;
}
.hero-title {
  font-size: 18px;
  font-weight: 800;
  color: #fff8ed;
}
.hero-sub {
  font-size: 12px;
  color: rgba(248, 241, 229, 0.8);
}
.switch-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 0;
  border-top: 1px solid #f1f1f4;
  cursor: pointer;
}
.switch-copy {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.switch-name {
  font-size: 14px;
  font-weight: 700;
  color: #1a1a1a;
}
.switch-desc {
  font-size: 11.5px;
  color: #8c8c8c;
}
.toggle-pill {
  width: 44px;
  height: 24px;
  border-radius: 999px;
  background: #e4e4e7;
  padding: 2px;
  box-sizing: border-box;
  display: flex;
  align-items: center;
  transition: background 0.18s;
  flex: none;
}
.toggle-pill.on {
  background: #dc2430;
  justify-content: flex-end;
}
.toggle-knob {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #ffffff;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.18);
}
</style>
