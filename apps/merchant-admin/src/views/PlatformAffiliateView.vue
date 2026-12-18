<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import AffiliateLedger from '../components/AffiliateLedger.vue'
import {
  affiliatePageSize, affiliateStatusLabels, type AffiliateLedger as Ledger, type AffiliatePage, type AffiliateProfile, type AffiliateStatus,
} from '../api/affiliate'
import { platformApi, platformSession } from '../api/qualification'

const tab = ref<'profiles' | 'ledger'>('profiles')
const filter = ref<AffiliateStatus>('pending')
const page = ref(1)
const profiles = ref<AffiliatePage<AffiliateProfile> | null>(null)
const ledger = ref<Ledger | null>(null)
const selected = ref<AffiliateProfile | null>(null)
const decision = ref<Exclude<AffiliateStatus, 'pending'>>('approved')
const note = ref('')
const busy = ref(false)
const error = ref('')
const notice = ref('')
const total = computed(() => (tab.value === 'profiles' ? profiles.value?.total : ledger.value?.total) ?? 0)
const pages = computed(() => Math.max(1, Math.ceil(total.value / affiliatePageSize)))
const dates = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Shanghai' })

async function load(next = page.value) {
  if (!platformSession.token || busy.value) return
  busy.value = true
  error.value = ''
  try {
    if (tab.value === 'profiles') profiles.value = await platformApi.affiliateProfiles(filter.value, next)
    else ledger.value = await platformApi.affiliateLedger(next)
    page.value = next
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '读取分销管理数据失败'
  } finally {
    busy.value = false
  }
}

function changeTab(value: typeof tab.value) {
  if (busy.value || value === tab.value) return
  tab.value = value
  selected.value = null
  notice.value = ''
  void load(1)
}

function open(row: AffiliateProfile) {
  selected.value = row
  decision.value = row.status === 'approved' ? 'disabled' : 'approved'
  note.value = ''
  notice.value = ''
}

async function saveReview() {
  if (!selected.value || busy.value || note.value.trim().length < 2) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    const updated = await platformApi.reviewAffiliate(selected.value.user_id, decision.value, note.value.trim())
    notice.value = '已保存审核决定 · ' + affiliateStatusLabels[updated.status]
    selected.value = null
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '保存审核决定失败'
    return
  } finally {
    busy.value = false
  }
  await load(1)
}

onMounted(() => load())
</script>

<template>
  <div class="page-flow platform-promotion">
    <header class="page-heading">
      <div><RouterLink to="/platform-review" class="text-link">‹ 平台审核中心</RouterLink><h1>分销管理</h1><p>审核推广资格，查看支付与退款对应的佣金流水</p></div>
      <div v-if="platformSession.token" class="affiliate-toolbar header-tools">
        <RouterLink to="/platform-withdrawals" class="outline-button">佣金提现审核</RouterLink>
        <button class="outline-button" type="button" :disabled="busy" @click="load()">刷新</button>
      </div>
    </header>
    <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
    <p v-if="notice" class="affiliate-notice" role="status">{{ notice }}</p>
    <div v-if="!platformSession.token" class="panel state-placeholder">
      请先到 <RouterLink class="text-link" to="/platform-review">平台审核中心登录</RouterLink>
    </div>
    <template v-else>
      <section class="panel">
        <div class="affiliate-toolbar">
          <button type="button" class="outline-button affiliate-tab" :aria-pressed="tab === 'profiles'" @click="changeTab('profiles')">推广审核</button>
          <button type="button" class="outline-button affiliate-tab" :aria-pressed="tab === 'ledger'" @click="changeTab('ledger')">佣金流水</button>
          <label v-if="tab === 'profiles'">状态
            <select v-model="filter" :disabled="busy" @change="selected = null; load(1)">
              <option v-for="(label, value) in affiliateStatusLabels" :key="value" :value="value">{{ label }}</option>
            </select>
          </label>
        </div>
        <div v-if="tab === 'profiles'" class="table-scroller">
          <table class="data-table profiles-table">
            <thead><tr><th>申请人</th><th>申请时间（北京时间）</th><th>状态</th><th>审核意见</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-if="!profiles?.items.length"><td colspan="5" class="table-empty">{{ busy ? '正在读取…' : '暂无符合条件的推广员' }}</td></tr>
              <tr v-for="row in profiles?.items" :key="row.user_id">
                <td><strong>{{ row.nickname }}</strong><small>{{ row.user_id }}</small></td>
                <td>{{ dates.format(new Date(row.applied_at)) }}</td><td><span :class="['workflow-status', row.status]">{{ affiliateStatusLabels[row.status] }}</span></td><td>{{ row.review_note || '—' }}</td>
                <td><button type="button" class="outline-button" :disabled="busy" @click="open(row)">查看与审核</button></td>
              </tr>
            </tbody>
          </table>
        </div>
        <AffiliateLedger v-else :ledger="ledger" :busy="busy" />
        <footer v-if="total > affiliatePageSize" class="affiliate-toolbar page-tools">
          <span>共 {{ total }} 条</span><div>
            <button type="button" class="outline-button" :disabled="busy || page <= 1" @click="load(page - 1)">上一页</button>
            <span> {{ page }} / {{ pages }} </span>
            <button type="button" class="outline-button" :disabled="busy || page >= pages" @click="load(page + 1)">下一页</button>
          </div>
        </footer>
      </section>
      <form v-if="selected" class="panel review-affiliate" @submit.prevent="saveReview">
        <h2>审核 {{ selected.nickname }}</h2>
        <label>审核决定
          <select v-model="decision" :disabled="busy">
            <option v-if="selected.status !== 'approved'" value="approved">{{ selected.status === 'pending' ? '通过申请' : '恢复推广' }}</option>
            <option v-if="selected.status === 'pending'" value="rejected">驳回申请</option>
            <option v-if="selected.status === 'approved'" value="disabled">停用推广</option>
          </select>
        </label>
        <label>审核意见 <textarea v-model.trim="note" required minlength="2" maxlength="500" rows="2" :disabled="busy" /></label>
        <div class="affiliate-toolbar review-actions">
          <button type="button" class="outline-button" :disabled="busy" @click="selected = null">关闭</button>
          <button type="submit" class="primary-button" :disabled="busy || note.length < 2 || selected.status === decision">保存审核决定</button>
        </div>
      </form>
    </template>
  </div>
</template>

<style scoped>

.affiliate-toolbar .affiliate-tab { border-color:transparent; background:#f8f8fa; }
.affiliate-toolbar .affiliate-tab[aria-pressed=true] { background:#f7d8dc; color:#dc2430; }
.profiles-table thead th { background:#f8f8fa; }

.platform-promotion { max-width:1380px; margin:auto; padding:28px clamp(14px,4vw,48px); }
.affiliate-toolbar { display:flex; gap:12px; align-items:center; padding:15px 18px; flex-wrap:wrap; }
.affiliate-toolbar button[aria-pressed="true"] { background:var(--brand-soft); color:var(--brand); border-color:var(--brand-border); }
.affiliate-toolbar select,.review-affiliate select,.review-affiliate textarea { padding:8px 10px; border:1px solid var(--border); border-radius:8px; color:var(--ink); background:#fff; }
.header-tools { padding:0; }
.affiliate-notice { color:var(--success); }.profiles-table { min-width:700px; }
.profiles-table small { display:block; font-size:12px; color:var(--muted); margin-top:4px; overflow-wrap:anywhere; }
.page-tools { justify-content:space-between; border-top:1px solid var(--border); color:var(--muted); }
.review-affiliate { padding:20px; display:grid; gap:12px; max-width:650px; }
.review-affiliate h2 { margin:0; font-size:18px; }.review-affiliate label { display:grid; gap:7px; }
.review-actions { padding:0; }
</style>
