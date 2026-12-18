<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import ActionConfirmDialog from '../components/ActionConfirmDialog.vue'
import { privateMembershipApi, type PlatformInviteCode, type PlatformMemberRow, type PrivateMembershipOverview } from '../api/privateMembership'
import { request } from '../api/qualification'
import { pushToast } from '../utils/toast'

interface CouponOption {
  id: string
  title: string
  minimum_cents: number
  discount_cents: number
  discount_bps: number | null
}

const tab = ref<'invites' | 'members'>('invites')
const kindFilter = ref<'' | 'platform' | 'member'>('')
const memberSearch = ref('')
const memberStatusFilter = ref<'' | 'active' | 'suspended'>('')
const loading = ref(false)
const saving = ref(false)
const overview = ref<PrivateMembershipOverview | null>(null)
const invites = ref<PlatformInviteCode[]>([])
const members = ref<PlatformMemberRow[]>([])
const couponOptions = ref<CouponOption[]>([])

const form = ref({
  code: '',
  label: '创始尊享邀请码',
  max_uses: 20,
  reward_points: 200,
  inviter_reward_points: 300,
  welcome_coupon_campaign_id: '',
  inviter_coupon_campaign_id: '',
  expires_days: 90,
})

const confirmDialog = ref<{
  open: boolean
  title: string
  description: string
  confirmLabel: string
  danger: boolean
  action: (() => Promise<void>) | null
}>({
  open: false,
  title: '',
  description: '',
  confirmLabel: '确认',
  danger: false,
  action: null,
})

const filteredMembers = computed(() => {
  if (!memberStatusFilter.value) return members.value
  return members.value.filter(m =>
    memberStatusFilter.value === 'suspended' ? m.raw_status === 'suspended' : m.status === 'active',
  )
})

function fmtTime(iso: string | null) {
  if (!iso) return '长期有效'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const parts = new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).formatToParts(d)
  const get = (t: string) => parts.find(p => p.type === t)?.value || ''
  return `${get('year')}-${get('month')}-${get('day')} ${get('hour')}:${get('minute')}`
}

function couponLabel(c: CouponOption) {
  const minText = c.minimum_cents === 0 ? '无门槛' : `满¥${(c.minimum_cents / 100).toFixed(0)}`
  const benefit = c.discount_bps ? `${(c.discount_bps / 1000).toFixed(1)}折` : `减¥${(c.discount_cents / 100).toFixed(0)}`
  return `${c.title}（${minText} · ${benefit}）`
}

async function loadAll() {
  loading.value = true
  try {
    const [ov, inv, mem, coupons] = await Promise.all([
      privateMembershipApi.overview(),
      privateMembershipApi.invites(kindFilter.value || undefined),
      privateMembershipApi.members(memberSearch.value),
      request<{ items: CouponOption[] }>('/coupon-campaigns?offset=0', 'platform').catch(() => ({ items: [] })),
    ])
    overview.value = ov
    invites.value = inv.items
    members.value = mem.items
    couponOptions.value = coupons.items
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '私域会员数据加载失败', 'error')
  } finally {
    loading.value = false
  }
}

async function createInvite() {
  if (saving.value) return
  saving.value = true
  try {
    const created = await privateMembershipApi.createInvite({
      code: form.value.code.trim() || null,
      label: form.value.label.trim() || '创始尊享邀请码',
      max_uses: Math.max(1, Number(form.value.max_uses) || 1),
      reward_points: Math.max(0, Number(form.value.reward_points) || 0),
      inviter_reward_points: Math.max(0, Number(form.value.inviter_reward_points) || 0),
      welcome_coupon_campaign_id: form.value.welcome_coupon_campaign_id || null,
      inviter_coupon_campaign_id: form.value.inviter_coupon_campaign_id || null,
      expires_days: form.value.expires_days ? Math.max(1, Number(form.value.expires_days)) : null,
    })
    form.value.code = ''
    pushToast(`已生成邀请码 ${created.code}`, 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '生成邀请码失败', 'error')
  } finally {
    saving.value = false
  }
}

async function copyCode(code: string) {
  try {
    await navigator.clipboard.writeText(code)
    pushToast(`已复制邀请码 ${code}`, 'success')
  } catch {
    pushToast(`邀请码：${code}`, 'info')
  }
}

function askToggleInvite(row: PlatformInviteCode) {
  const next = !row.is_active
  confirmDialog.value = {
    open: true,
    title: next ? '启用邀请码' : '停用邀请码',
    description: `${next ? '启用' : '停用'}邀请码「${row.code}」（${row.label}）？`,
    confirmLabel: next ? '确认启用' : '确认停用',
    danger: !next,
    action: async () => {
      await privateMembershipApi.patchInvite(row.id, { is_active: next })
      pushToast(`已${next ? '启用' : '停用'} ${row.code}`, 'success')
      await loadAll()
    },
  }
}

async function bumpInviteQuota(row: PlatformInviteCode, delta: number) {
  const target = Math.max(row.used_count || 1, row.max_uses + delta)
  try {
    await privateMembershipApi.patchInvite(row.id, { max_uses: target })
    pushToast(`已将 ${row.code} 限额调整为 ${target} 次`, 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '调整限额失败', 'error')
  }
}

async function adjustMemberQuota(member: PlatformMemberRow, delta: number) {
  const next = Math.max(0, member.invite_quota + delta)
  try {
    await privateMembershipApi.patchMember(member.user_id, { invite_quota: next })
    pushToast(`已将「${member.nickname}」邀请名额调整为 ${next}`, 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '调整名额失败', 'error')
  }
}

function askToggleMember(member: PlatformMemberRow) {
  const suspend = member.raw_status !== 'suspended'
  confirmDialog.value = {
    open: true,
    title: suspend ? '暂停私域会员资格' : '恢复私域会员资格',
    description: suspend
      ? `暂停「${member.nickname}」后，该账号将无法观看直播或下单，其个人邀请码也将暂时失效。`
      : `恢复「${member.nickname}」的有效会员资格？`,
    confirmLabel: suspend ? '确认暂停' : '确认恢复',
    danger: suspend,
    action: async () => {
      await privateMembershipApi.patchMember(member.user_id, { status: suspend ? 'suspended' : 'active' })
      pushToast(`已${suspend ? '暂停' : '恢复'}「${member.nickname}」`, 'success')
      await loadAll()
    },
  }
}

async function runConfirm() {
  const fn = confirmDialog.value.action
  confirmDialog.value.open = false
  if (!fn) return
  try {
    await fn()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '操作失败', 'error')
  }
}

onMounted(loadAll)
</script>

<template>
  <section class="page-stack">
    <header class="page-head">
      <div>
        <h1>私域会员与邀请制管理</h1>
        <p class="muted">限额发放创始/会员邀请码，核验通过立即开通会员并自动发放积分与无门槛礼券；非会员可浏览商品与商家，禁止观看直播和下单。</p>
      </div>
      <div class="head-actions">
        <span class="status-pill" :class="overview?.private_gate_enabled ? 'ok' : 'warn'">
          {{ overview?.private_gate_enabled ? '私域门禁已开启' : '私域门禁未开启（环境变量控制）' }}
        </span>
        <button class="btn-secondary" :disabled="loading" @click="loadAll">刷新数据</button>
      </div>
    </header>

    <div class="kpi-grid" v-if="overview">
      <article class="kpi-card">
        <span class="kpi-label">有效私域会员</span>
        <strong class="kpi-value">{{ overview.active_members }}</strong>
        <span class="kpi-sub">已暂停 {{ overview.suspended_members }} 位</span>
      </article>
      <article class="kpi-card">
        <span class="kpi-label">生效邀请码</span>
        <strong class="kpi-value">{{ overview.active_codes }}</strong>
        <span class="kpi-sub">新会员默认限额 {{ overview.default_invite_quota }} 人</span>
      </article>
      <article class="kpi-card">
        <span class="kpi-label">累计受邀开通</span>
        <strong class="kpi-value">{{ overview.total_redemptions }}</strong>
        <span class="kpi-sub">核验通过即刻激活</span>
      </article>
      <article class="kpi-card">
        <span class="kpi-label">累计发放邀请积分</span>
        <strong class="kpi-value">{{ overview.total_points_granted }}</strong>
        <span class="kpi-sub">默认新人 {{ overview.default_welcome_points }} / 推荐人 {{ overview.default_inviter_points }}</span>
      </article>
    </div>

    <div class="tab-bar">
      <button class="tab-btn" :class="{ active: tab === 'invites' }" @click="tab = 'invites'">邀请码管理（{{ invites.length }}）</button>
      <button class="tab-btn" :class="{ active: tab === 'members' }" @click="tab = 'members'">会员与推荐链（{{ members.length }}）</button>
    </div>

    <template v-if="tab === 'invites'">
      <section class="panel">
        <div class="panel-head">
          <h2>发放平台创始 / 定向邀请码</h2>
        </div>
        <form class="invite-form" @submit.prevent="createInvite">
          <label>
            <span>自定义邀请码（留空自动生成）</span>
            <input v-model="form.code" placeholder="如 ZRGG2026" maxlength="24" />
          </label>
          <label>
            <span>邀请码名称 / 批次备注</span>
            <input v-model="form.label" required maxlength="80" />
          </label>
          <label>
            <span>限额次数</span>
            <input v-model.number="form.max_uses" type="number" min="1" max="10000" required />
          </label>
          <label>
            <span>有效天数</span>
            <input v-model.number="form.expires_days" type="number" min="1" max="3650" />
          </label>
          <label>
            <span>新人赠送积分</span>
            <input v-model.number="form.reward_points" type="number" min="0" max="100000" />
          </label>
          <label>
            <span>推荐人赠送积分</span>
            <input v-model.number="form.inviter_reward_points" type="number" min="0" max="100000" />
          </label>
          <label>
            <span>新人无门槛礼券</span>
            <select v-model="form.welcome_coupon_campaign_id">
              <option value="">不绑礼券（仅送积分）</option>
              <option v-for="c in couponOptions" :key="c.id" :value="c.id">{{ couponLabel(c) }}</option>
            </select>
          </label>
          <label>
            <span>推荐人礼券</span>
            <select v-model="form.inviter_coupon_campaign_id">
              <option value="">不绑礼券（仅送积分）</option>
              <option v-for="c in couponOptions" :key="c.id" :value="c.id">{{ couponLabel(c) }}</option>
            </select>
          </label>
          <div class="form-actions">
            <button type="submit" class="btn-primary" :disabled="saving">{{ saving ? '生成中…' : '立即生成邀请码' }}</button>
          </div>
        </form>
      </section>

      <section class="panel">
        <div class="panel-head">
          <h2>邀请码列表</h2>
          <div class="inline-filters">
            <select v-model="kindFilter" @change="loadAll">
              <option value="">全部类型</option>
              <option value="platform">平台官方码</option>
              <option value="member">会员专属码</option>
            </select>
          </div>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>邀请码</th>
                <th>类型 / 持有人</th>
                <th>限额进度</th>
                <th>奖励配置</th>
                <th>有效期</th>
                <th>状态</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in invites" :key="row.id">
                <td>
                  <strong class="code-badge">{{ row.code }}</strong>
                  <div class="sub-line">{{ row.label }}</div>
                </td>
                <td>
                  <span class="tag" :class="row.kind === 'platform' ? 'tag-red' : 'tag-dark'">
                    {{ row.kind === 'platform' ? '平台官方' : '会员专属' }}
                  </span>
                  <div class="sub-line">{{ row.owner_name }}</div>
                </td>
                <td>
                  <strong>{{ row.used_count }} / {{ row.max_uses }}</strong>
                  <div class="sub-line">剩余 {{ row.remaining_uses }} 个名额</div>
                </td>
                <td>
                  <div>新人 {{ row.reward_points }} 积分<template v-if="row.kind === 'member'"> · 推荐人 {{ row.inviter_reward_points }} 积分</template></div>
                  <div class="sub-line" v-if="row.welcome_coupon_title">礼券：{{ row.welcome_coupon_title }}</div>
                </td>
                <td>{{ fmtTime(row.expires_at) }}</td>
                <td>
                  <span class="status-pill" :class="row.is_active ? 'ok' : 'muted'">{{ row.is_active ? '启用中' : '已停用' }}</span>
                </td>
                <td class="row-actions">
                  <button class="btn-link" @click="copyCode(row.code)">复制</button>
                  <button class="btn-link" @click="bumpInviteQuota(row, 5)">+5名额</button>
                  <button class="btn-link" :class="{ danger: row.is_active }" @click="askToggleInvite(row)">
                    {{ row.is_active ? '停用' : '启用' }}
                  </button>
                </td>
              </tr>
              <tr v-if="!invites.length">
                <td colspan="7" class="empty-cell">暂无邀请码，请先在上方生成一个创始邀请码。</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>

    <template v-else>
      <section class="panel">
        <div class="panel-head">
          <h2>私域会员与推荐关系</h2>
          <div class="inline-filters">
            <select v-model="memberStatusFilter">
              <option value="">全部状态</option>
              <option value="active">有效会员</option>
              <option value="suspended">已暂停</option>
            </select>
            <input v-model="memberSearch" class="member-search-input" placeholder="搜索会员昵称或手机号…" @keyup.enter="loadAll" />
            <button class="btn-secondary" @click="loadAll">查询</button>
          </div>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>会员</th>
                <th>推荐来源</th>
                <th>专属邀请码</th>
                <th>邀请名额</th>
                <th>可用积分</th>
                <th>状态 / 到期</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="m in filteredMembers" :key="m.user_id">
                <td>
                  <strong>{{ m.nickname }}</strong>
                  <div class="sub-line">{{ m.phone || m.user_id.slice(0, 8) }}</div>
                </td>
                <td>{{ m.invited_by_name || '直接开通' }}</td>
                <td>
                  <button v-if="m.my_invite_code" class="code-copy-btn" @click="copyCode(m.my_invite_code)">
                    {{ m.my_invite_code }}
                  </button>
                  <span v-else class="muted">—</span>
                </td>
                <td>
                  <strong>{{ m.invites_used }} / {{ m.invite_quota }}</strong>
                  <div class="sub-line">剩余 {{ m.remaining_invites }}</div>
                </td>
                <td><strong>{{ m.points_balance }}</strong></td>
                <td>
                  <span class="status-pill" :class="m.status === 'active' ? 'ok' : 'danger'">
                    {{ m.status === 'active' ? '有效' : m.status === 'suspended' ? '已暂停' : '已过期' }}
                  </span>
                  <div class="sub-line">至 {{ fmtTime(m.expires_at) }}</div>
                </td>
                <td class="row-actions">
                  <button class="btn-link" @click="adjustMemberQuota(m, 3)">+3名额</button>
                  <button class="btn-link" :disabled="m.invite_quota <= 0" @click="adjustMemberQuota(m, -1)">-1名额</button>
                  <button class="btn-link" :class="{ danger: m.raw_status !== 'suspended' }" @click="askToggleMember(m)">
                    {{ m.raw_status === 'suspended' ? '恢复' : '暂停' }}
                  </button>
                </td>
              </tr>
              <tr v-if="!filteredMembers.length">
                <td colspan="7" class="empty-cell">{{ memberStatusFilter || memberSearch ? '暂无符合筛选条件的私域会员记录。' : '暂无已激活的私域会员记录。' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>

    <ActionConfirmDialog
      :open="confirmDialog.open"
      :title="confirmDialog.title"
      :description="confirmDialog.description"
      :confirm-label="confirmDialog.confirmLabel"
      :danger="confirmDialog.danger"
      @cancel="confirmDialog.open = false"
      @confirm="runConfirm"
    />
  </section>
</template>

<style scoped>
.page-stack { display: flex; flex-direction: column; gap: 18px; }
.page-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
.page-head h1 { margin: 0 0 6px; font-size: 22px; }
.muted { color: var(--muted, #6b7280); margin: 0; font-size: 13px; }
.head-actions { display: flex; align-items: center; gap: 10px; }
.kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 14px; }
.kpi-card { background: #fff; border: 1px solid #eceef2; border-radius: 14px; padding: 16px 18px; display: flex; flex-direction: column; gap: 4px; }
.kpi-label { font-size: 12px; color: #6b7280; }
.kpi-value { font-size: 26px; font-weight: 700; color: #111827; font-variant-numeric: tabular-nums; }
.kpi-sub { font-size: 12px; color: #9ca3af; }
.tab-bar { display: flex; gap: 8px; }
.tab-btn { padding: 8px 16px; border-radius: 999px; border: 1px solid #e5e7eb; background: #fff; color: #374151; font-weight: 600; cursor: pointer; }
.tab-btn.active { background: #dc2430; border-color: #dc2430; color: #fff; }
.panel { background: #fff; border: 1px solid #eceef2; border-radius: 16px; padding: 18px 20px; }
.panel-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 14px; flex-wrap: wrap; }
.panel-head h2 { margin: 0; font-size: 16px; }
.invite-form { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; align-items: end; }
.invite-form label { display: flex; flex-direction: column; gap: 6px; font-size: 12px; color: #4b5563; }
.invite-form input, .invite-form select, .inline-filters input, .inline-filters select {
  height: 38px; box-sizing: border-box; border: 1px solid #d1d5db; border-radius: 8px; padding: 0 10px; font-size: 13px; line-height: 36px; background: #fff; color: #111827;
}
.member-search-input { min-width: 240px; }
.form-actions { display: flex; align-items: flex-end; }
.inline-filters { display: flex; gap: 8px; align-items: center; }
.table-wrap { overflow-x: auto; }
.data-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.data-table th, .data-table td { text-align: left; padding: 10px 8px; border-bottom: 1px solid #f1f3f5; vertical-align: middle; }
.data-table th { font-size: 12px; color: #6b7280; font-weight: 600; background: #fafafa; white-space: nowrap; }
.code-badge { font-family: ui-monospace, SFMono-Regular, monospace; font-size: 14px; letter-spacing: 0.04em; color: #111827; }
.code-copy-btn { font-family: ui-monospace, SFMono-Regular, monospace; padding: 3px 8px; border-radius: 6px; border: 1px dashed #d1d5db; background: #fafafa; cursor: pointer; font-weight: 600; }
.sub-line { font-size: 12px; color: #6b7280; margin-top: 2px; }
.tag { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; white-space: nowrap; }
.tag-red { background: #fef2f2; color: #dc2430; }
.tag-dark { background: #f3f4f6; color: #1f2937; }
.status-pill { display: inline-flex; align-items: center; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; white-space: nowrap; }
.status-pill.ok { background: #ecfdf3; color: #15803d; }
.status-pill.warn { background: #fff7ed; color: #c2410c; }
.status-pill.danger { background: #fef2f2; color: #b91c1c; }
.status-pill.muted { background: #f3f4f6; color: #6b7280; }
.row-actions { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: center; }
.btn-primary { height: 36px; padding: 0 16px; border: none; border-radius: 9px; background: #dc2430; color: #fff; font-weight: 600; cursor: pointer; }
.btn-secondary { height: 34px; padding: 0 14px; border: 1px solid #d1d5db; border-radius: 9px; background: #fff; color: #374151; font-weight: 600; cursor: pointer; }
.btn-link { border: none; background: transparent; color: #2563eb; cursor: pointer; font-size: 13px; padding: 0; font-weight: 500; }
.btn-link.danger { color: #dc2626; }
.empty-cell { text-align: center !important; color: #9ca3af; padding: 32px 16px !important; }
</style>
