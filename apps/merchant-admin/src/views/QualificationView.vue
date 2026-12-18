<script setup lang="ts">
import ActionConfirmDialog from '../components/ActionConfirmDialog.vue'
import AppIcon from '../components/AppIcon.vue'
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { merchantApi, merchantSession } from '../api/merchant'
import { pushToast } from '../utils/toast'
import {
  qualificationApi, type DocumentType, type QualificationApplication,
  type QualificationForm, type QualificationState,
} from '../api/qualification'

const state = ref<QualificationState | null>(null)
const loading = ref(true)
const busy = ref(false)
const error = ref('')
const notice = ref('')
const confirmDialog = ref<InstanceType<typeof ActionConfirmDialog> | null>(null)
const form = ref<QualificationForm>({ entity_type: 'farmer', legal_name: '', registration_number: null, contact_name: '', contact_phone: '', business_address: '' })
const current = computed(() => state.value?.applications[0] ?? null)
const canStart = computed(() => !current.value || current.value.status === 'rejected')
const labels = { business_license: '营业执照', agriculture_proof: '农业经营 / 产地证明', identity_proof: '负责人身份证明' }
const statusNames = { unverified: '尚未认证', pending: '等待平台审核', approved: '资质认证通过', rejected: '审核未通过', draft: '资料草稿', submitted: '审核中' }
const requiredProof = computed<DocumentType>(() => current.value?.entity_type === 'farmer' ? 'agriculture_proof' : 'business_license')
const requiredDocuments = computed<DocumentType[]>(() => ['identity_proof', requiredProof.value])

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [profile, result] = await Promise.all([merchantApi.me(), qualificationApi.mine()])
    merchantSession.profile = profile
    state.value = result
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '加载失败' }
  finally { loading.value = false }
}

async function create() {
  busy.value = true; error.value = ''; notice.value = ''
  try {
    await qualificationApi.create({ ...form.value, registration_number: form.value.registration_number?.trim() || null })
    notice.value = '草稿已保存。请上传两类证明文件后提交审核。'
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '创建失败' }
  finally { busy.value = false }
}

async function upload(type: DocumentType, event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file || !current.value) return
  if (file.size > 8 * 1024 * 1024) { error.value = '单份证明文件不能超过 8MB'; input.value = ''; return }
  busy.value = true; error.value = ''; notice.value = ''
  try {
    await qualificationApi.upload(current.value.id, type, file)
    notice.value = `${labels[type]}上传成功。`
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '上传失败' }
  finally { busy.value = false; input.value = '' }
}

async function removeDocument(application: QualificationApplication, documentId: string) {
  const ok = await confirmDialog.value?.ask({
    title: '移除证明材料',
    description: '确定移除这份已上传的资质证明材料吗？移除后需重新上传。',
    action: '确认移除',
    destructive: true,
  })
  if (!ok) return
  busy.value = true; error.value = ''
  try { await qualificationApi.removeDocument(application.id, documentId); pushToast('已移除证明材料', 'success'); await load() }
  catch (reason) { error.value = reason instanceof Error ? reason.message : '删除失败' }
  finally { busy.value = false }
}

async function submit() {
  if (!current.value) return
  const ok = await confirmDialog.value?.ask({
    title: '提交资质审核',
    description: '提交后将进入平台审核队列，审核期间无法修改本次材料。确认提交？',
    action: '确认提交',
  })
  if (!ok) return
  busy.value = true; error.value = ''; notice.value = ''
  try { await qualificationApi.submit(current.value.id); notice.value = '申请已提交，等待平台审核。'; pushToast(notice.value, 'success'); await load() }
  catch (reason) { error.value = reason instanceof Error ? reason.message : '提交失败' }
  finally { busy.value = false }
}

async function download(application: QualificationApplication, documentId: string) {
  const doc = application.documents.find((value) => value.id === documentId)
  if (!doc) return
  try { await qualificationApi.downloadOwn(application.id, doc) }
  catch (reason) { error.value = reason instanceof Error ? reason.message : '下载失败' }
}

onMounted(load)
</script>

<template>
  <div class="page-flow qualification-page">
    <ActionConfirmDialog ref="confirmDialog" />
    <div class="page-heading"><div><h1>商家资质认证</h1><p>提交真实经营主体资料，由独立平台审核员人工审核。</p></div></div>
    <div class="qualification-banner" :class="{ verified: state?.qualification_status === 'approved' }">
      <span class="qualification-emblem"><AppIcon :name="state?.qualification_status === 'approved' ? 'check' : 'shield'" :size="25" /></span>
      <div><strong>{{ statusNames[state?.qualification_status ?? 'unverified'] }}</strong>
        <p>{{ state?.qualification_status === 'approved' ? '已通过经营资质审核，可提交商品上架申请。' : '通过经营资质审核后可在小程序公开店铺和商品。' }}</p>
      </div>
    </div>
    <div v-if="error" class="alert-error" role="alert">{{ error }} <button type="button" @click="load">重试</button></div>
    <div v-if="notice" class="success-notice">{{ notice }}</div>
    <div v-if="loading" class="panel state-placeholder">正在加载商家认证信息...</div>
    <template v-else>
      <section v-if="canStart" class="panel qualification-panel"><div class="panel-header"><div><h3>{{ current ? '重新申请认证' : '建立资质申请' }}</h3></div></div>
        <form class="qualification-form" @submit.prevent="create"><div class="form-grid">
          <label class="form-field"><span>经营主体类型 *</span><select v-model="form.entity_type" required><option value="farmer">个人农户 / 农场</option><option value="sole_proprietor">个体工商户</option><option value="company">企业</option></select></label>
          <label class="form-field"><span>主体名称 / 真实姓名 *</span><input v-model="form.legal_name" minlength="2" maxlength="150" required placeholder="填写登记主体名称" /></label>
          <label v-if="form.entity_type !== 'farmer'" class="form-field"><span>统一社会信用代码 / 登记编号 *</span><input v-model="form.registration_number" minlength="8" maxlength="40" required /></label>
          <label class="form-field"><span>负责人姓名 *</span><input v-model="form.contact_name" minlength="2" maxlength="80" required /></label>
          <label class="form-field"><span>联系电话 *</span><input v-model="form.contact_phone" minlength="6" maxlength="32" required /></label>
          <label class="form-field form-field--wide"><span>经营或生产地址 *</span><input v-model="form.business_address" minlength="5" maxlength="255" required placeholder="填写具体经营地点" /></label>
        </div><div class="modal-actions"><button class="primary-button" :disabled="busy" type="submit">{{ busy ? '正在保存...' : '创建申请并上传材料' }}</button></div></form>
      </section>
      <section v-else-if="current" class="panel qualification-panel"><div class="panel-header"><div><h3>本次认证：{{ statusNames[current.status] }}</h3></div><span class="category-chip">{{ current.legal_name }}</span></div>
        <div class="qualification-content"><div class="qual-summary"><span>主体类型：{{ current.entity_type === 'farmer' ? '个人农户 / 农场' : current.entity_type === 'company' ? '企业' : '个体工商户' }}</span><span>负责人：{{ current.contact_name }}</span><span>提交时间：{{ current.submitted_at ? new Date(current.submitted_at).toLocaleString('zh-CN') : '未提交' }}</span></div>
          <div v-if="current.review_note" class="qualification-callout" :class="{ 'qualification-callout--warn': current.status === 'rejected' }"><strong>平台审核意见</strong><p>{{ current.review_note }}</p></div>
          <h3>资质证明材料</h3><p class="qualification-helper">PDF / PNG / JPG，单份最大 8MB。需要负责人身份证明及对应主体的经营证明。</p>
          <div class="qualification-materials">
          <div v-for="type in requiredDocuments" :key="type" class="qualification-file-row">
            <AppIcon name="shield" :size="28" />
            <div><strong>{{ labels[type] }}</strong><small>{{ current.documents.find((doc) => doc.document_type === type)?.original_filename || '尚未上传' }}</small></div>
            <div class="qualification-actions"><button v-if="current.documents.some((doc) => doc.document_type === type)" type="button" class="outline-button" @click="download(current, current.documents.find((doc) => doc.document_type === type)!.id)">下载查看</button><button v-if="current.status === 'draft' && current.documents.some((doc) => doc.document_type === type)" type="button" class="outline-button" :disabled="busy" @click="removeDocument(current, current.documents.find((doc) => doc.document_type === type)!.id)">移除</button><label v-if="current.status === 'draft' && !current.documents.some((doc) => doc.document_type === type)" class="upload-button"><input type="file" accept=".pdf,.jpg,.jpeg,.png" :disabled="busy" @change="upload(type, $event)" />选择文件</label></div>
          </div>
          </div><div v-if="current.status === 'draft'" class="modal-actions"><button type="button" class="primary-button" :disabled="busy || !current.documents.some((doc) => doc.document_type === 'identity_proof') || !current.documents.some((doc) => doc.document_type === requiredProof)" @click="submit">确认提交审核 →</button></div>
        </div>
      </section>
      <section v-if="state?.applications.length" class="panel qualification-panel"><div class="panel-header"><div><h3>申请与审核记录</h3></div></div><div class="qualification-content"><div v-for="application in state.applications" :key="application.id" class="qualification-history"><strong>{{ application.legal_name }}</strong><span>{{ statusNames[application.status] }}</span><small>{{ application.submitted_at ? new Date(application.submitted_at).toLocaleString('zh-CN') : '草稿' }}</small><p v-if="application.review_note">审核意见：{{ application.review_note }}</p></div></div></section>
    </template><p class="page-footnote"><RouterLink to="/store" class="text-link">返回店铺信息</RouterLink> · 提交的证明材料包含敏感信息，请勿在商品图片或公开店铺资料中发布。</p>
  </div>
</template>


<style scoped>
.qualification-banner { display:flex; align-items:center; gap:14px; min-height:72px; padding:14px 18px; border:1px solid #fde4b2; border-radius:14px; background:#fff9eb; color:#92540d; }
.qualification-banner.verified { background:#ebf9f1; border-color:#ccefd8; color:#15803d; }
.qualification-banner p { margin:4px 0 0; font-size:13px; color:inherit; opacity:0.88; }
.qualification-banner strong { font-size:16px; }
.qualification-emblem { flex:none; display:grid; place-items:center; width:42px; height:42px; border-radius:50%; background:#f59e0b; color:#ffffff; }
.qualification-banner.verified .qualification-emblem { background:#16a34a; }
.qualification-materials { display:grid; grid-template-columns:repeat(auto-fit,minmax(175px,1fr)); gap:10px; }
.qualification-materials .qualification-file-row { display:grid; align-content:start; align-items:start; gap:8px; min-width:0; padding:12px; margin:0; background:#fafafa; border:1px solid #ececf1; border-radius:10px; color:#1a1a1a; }
.qualification-materials .qualification-file-row svg { color:#dc2430; }
</style>
