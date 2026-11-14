<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import {
  clearPlatformToken, platformApi, platformSession, setPlatformToken,
  type ApplicationStatus, type QualificationApplication, type QueueItem,
} from '../api/qualification'

const email = ref('')
const password = ref('')
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const notice = ref('')
const filter = ref<ApplicationStatus | 'all'>('submitted')
const items = ref<QueueItem[]>([])
const detail = ref<QualificationApplication | null>(null)
const note = ref('')
const statuses = { draft: '草稿', submitted: '待审核', approved: '已通过', rejected: '已驳回' }
const docNames = { identity_proof: '负责人身份证明', business_license: '营业执照', agriculture_proof: '农业生产经营证明' }

async function login() {
  loading.value = true; error.value = ''
  try {
    const result = await platformApi.login(email.value.trim().toLowerCase(), password.value)
    setPlatformToken(result.access_token)
    const me = await platformApi.me()
    platformSession.email = me.email
    password.value = ''
    await load()
  } catch (reason) { clearPlatformToken(); error.value = reason instanceof Error ? reason.message : '登录失败' }
  finally { loading.value = false }
}

async function load() {
  loading.value = true; error.value = ''
  try { const response = await platformApi.queue(filter.value); items.value = response.items; detail.value = null }
  catch (reason) { error.value = reason instanceof Error ? reason.message : '审核列表加载失败' }
  finally { loading.value = false }
}

async function select(item: QueueItem) {
  error.value = ''; notice.value = ''
  try { detail.value = await platformApi.detail(item.id); note.value = '' }
  catch (reason) { error.value = reason instanceof Error ? reason.message : '审核详情加载失败' }
}

async function decide(decision: 'approved' | 'rejected') {
  if (!detail.value) return
  if (decision === 'rejected' && note.value.trim().length < 5) { error.value = '驳回必须填写至少 5 个字符的原因'; return }
  if (!window.confirm(`确定${decision === 'approved' ? '通过' : '驳回'}该商家的资质申请吗？`)) return
  busy.value = true; error.value = ''; notice.value = ''
  try {
    await platformApi.review(detail.value.id, decision, note.value.trim())
    notice.value = decision === 'approved' ? '已审核通过，商家可以公开上架商品。' : '已驳回，商家可以查看原因并重新申请。'
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '审核失败' }
  finally { busy.value = false }
}

async function download(documentId: string) {
  if (!detail.value) return
  const document = detail.value.documents.find((doc) => doc.id === documentId)
  if (!document) return
  try { await platformApi.download(detail.value.id, document) }
  catch (reason) { error.value = reason instanceof Error ? reason.message : '下载失败' }
}

function logout() { clearPlatformToken(); items.value = []; detail.value = null }
onMounted(async () => {
  if (!platformSession.token) return
  try { const me = await platformApi.me(); platformSession.email = me.email; await load() }
  catch (reason) { clearPlatformToken(); error.value = reason instanceof Error ? reason.message : '登录已失效' }
})
</script>

<template>
  <div class="review-page"><header class="review-topbar"><RouterLink to="/login" class="review-logo">🌱 鲜邻集 <small>平台资质审核</small></RouterLink><div v-if="platformSession.token"><span class="review-user">{{ platformSession.email }}</span><button type="button" class="outline-button" @click="logout">安全退出</button></div></header>
    <main class="review-container"><div v-if="!platformSession.token" class="panel review-login"><span class="eyebrow">PLATFORM REVIEWER</span><h1>平台审核员登录</h1><p>资质审核与商家账号独立，必须使用通过本地命令创建的平台审核员账号。</p><form class="review-login-fields" @submit.prevent="login"><label class="form-field"><span>审核员邮箱</span><input v-model="email" type="email" autocomplete="username" required /></label><label class="form-field"><span>审核员密码</span><input v-model="password" type="password" autocomplete="current-password" required /></label><button class="primary-button" type="submit" :disabled="loading">{{ loading ? '正在验证...' : '登录审核台' }}</button></form></div>
      <template v-else><div class="page-heading"><div><span class="eyebrow">QUALIFICATION REVIEW · 人工审核</span><h1>商家资质审核</h1><p>严格核对经营主体、身份证明及经营证明，所有审核动作留存记录。</p></div><span class="data-badge">审核员已验证</span></div>
        <div class="review-layout"><section class="panel review-list"><div class="panel-header"><div><span class="section-kicker">APPLICATION QUEUE</span><h3>申请列表</h3></div><button class="outline-button" @click="load">刷新</button></div><div class="review-filter"><label class="form-field"><span>审核状态</span><select v-model="filter" @change="load"><option value="submitted">待审核</option><option value="approved">已通过</option><option value="rejected">已驳回</option><option value="all">全部</option></select></label></div><div v-if="loading" class="state-placeholder">正在加载审核列表...</div><div v-else-if="!items.length" class="state-placeholder">当前没有此类申请。</div><button v-for="item in items" :key="item.id" class="review-list-item" :class="{ 'review-list-item--selected': detail?.id === item.id }" @click="select(item)"><strong>{{ item.business_name }}</strong><small>{{ item.legal_name }}</small><span>{{ statuses[item.status] }} · {{ item.submitted_at ? new Date(item.submitted_at).toLocaleString('zh-CN') : '未提交' }}</span></button></section>
          <section class="panel review-detail"><div class="panel-header"><div><span class="section-kicker">REVIEW DETAILS</span><h3>申请详情与审核决定</h3></div></div><div v-if="!detail" class="state-placeholder">从左侧选择一份申请以核验其证明材料。</div><div v-else class="qualification-content"><div class="review-detail-heading"><h2>{{ detail.legal_name }}</h2><span class="category-chip">{{ statuses[detail.status] }}</span></div><div class="review-fields"><div><span>经营主体</span><strong>{{ detail.entity_type === 'farmer' ? '个人农户 / 农场' : detail.entity_type === 'company' ? '企业' : '个体工商户' }}</strong></div><div><span>登记编号</span><strong>{{ detail.registration_number || '农户类型不要求' }}</strong></div><div><span>负责人</span><strong>{{ detail.contact_name }}</strong></div><div><span>联系电话</span><strong>{{ detail.contact_phone }}</strong></div><div class="review-fields-wide"><span>经营地址</span><strong>{{ detail.business_address }}</strong></div></div><h3>待核验原始材料</h3><p class="qualification-helper">文件仅经审核员认证接口下载，请人工核对真实性及主体一致性。</p><div v-for="doc in detail.documents" :key="doc.id" class="qualification-file-row"><div><strong>{{ docNames[doc.document_type] }}</strong><small>{{ doc.original_filename }} · {{ (doc.size_bytes / 1024 / 1024).toFixed(2) }} MB</small></div><button type="button" class="outline-button" @click="download(doc.id)">下载核验</button></div><div v-if="detail.review_note" class="qualification-callout"><strong>历史审核意见</strong><p>{{ detail.review_note }}</p></div><div v-if="detail.status === 'submitted'" class="review-decision"><label class="form-field"><span>审核意见（驳回必填，至少 5 字）</span><textarea v-model="note" maxlength="1000" rows="4" placeholder="请注明核验结果，驳回时需提供明确补充要求。" /></label><div class="modal-actions"><button type="button" class="outline-button" :disabled="busy" @click="decide('rejected')">驳回申请</button><button type="button" class="primary-button" :disabled="busy" @click="decide('approved')">{{ busy ? '审核处理中...' : '确认审核通过' }}</button></div></div></div></section></div>
      </template><div v-if="error" class="alert-error" role="alert">{{ error }}</div><div v-if="notice" class="success-notice">{{ notice }}</div><p class="review-footnote">证明文件为敏感个人信息，仅用于商家资质认证；请在受控的本地环境使用，切勿随意转发。</p>
    </main>
  </div>
</template>
