<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import { merchantApi, merchantSession, type MerchantStore, type StoreImageKind, type StoreProfileUpdate } from '../api/merchant'
import { IMAGE_ACCEPT, validCatalogImage } from '../utils/catalog-media'

const kinds = [{ key: 'cover', label: '店铺封面' }, { key: 'logo', label: '店铺头像' }] as const
const stores = ref<MerchantStore[]>([])
const selectedId = ref('')
const selected = computed(() => stores.value.find(item => item.id === selectedId.value))
const loading = ref(true)
const saving = ref(false)
const uploading = ref<StoreImageKind>()
const error = ref('')
const notice = ref('')
const pictures = ref<Partial<Record<StoreImageKind, string>>>({})
const queued = ref<Partial<Record<StoreImageKind, { file: File; url: string }>>>({})
const form = ref<StoreProfileUpdate>({
  description: '', province: '', city: '', district: '', address_line: '',
  concierge_name: '', concierge_wechat: '', concierge_phone: '',
})
const isPublic = computed(() => selected.value?.status === 'active' && merchantSession.profile?.qualification_status === 'approved')
let previewSequence = 0

function clearFile(kind: StoreImageKind) {
  const entry = queued.value[kind]
  if (entry) URL.revokeObjectURL(entry.url)
  delete queued.value[kind]
}

function clearPictures() {
  ++previewSequence
  for (const url of Object.values(pictures.value)) if (url?.startsWith('blob:')) URL.revokeObjectURL(url)
  pictures.value = {}
}

async function loadPictures(store: MerchantStore) {
  clearPictures()
  const request = previewSequence
  await Promise.all(kinds.map(async ({ key }) => {
    if (!store[`uploaded_${key}`]) {
      pictures.value[key] = store[`${key}_url`] ?? undefined
      return
    }
    try {
      const blob = await merchantApi.storeImageBlob(store.id, key)
      if (request === previewSequence) pictures.value[key] = URL.createObjectURL(blob)
    } catch {
      if (request === previewSequence) error.value ||= '图片暂时读不到，可刷新后重试。'
    }
  }))
}

watch(selectedId, () => {
  for (const { key } of kinds) clearFile(key)
  error.value = ''
  notice.value = ''
  const store = selected.value
  if (!store) return
  const { description, province, city, district, address_line, concierge_name, concierge_wechat, concierge_phone } = store
  form.value = { description, province, city, district, address_line, concierge_name: concierge_name ?? '', concierge_wechat: concierge_wechat ?? '', concierge_phone: concierge_phone ?? '' }
  void loadPictures(store)
})

async function load() {
  loading.value = true
  error.value = ''
  try {
    const profile = await merchantApi.me()
    merchantSession.profile = profile
    stores.value = profile.stores
    const next = selected.value?.id ?? stores.value[0]?.id ?? ''
    if (next === selectedId.value && selected.value) await loadPictures(selected.value)
    else selectedId.value = next
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '店铺资料加载失败'
  } finally {
    loading.value = false
  }
}

function syncStore(store: MerchantStore) {
  stores.value = stores.value.map(item => item.id === store.id ? store : item)
  if (merchantSession.profile) merchantSession.profile.stores = stores.value
}

async function saveProfile() {
  if (!selected.value || saving.value || uploading.value) return
  saving.value = true
  error.value = ''
  notice.value = ''
  try {
    const store = await merchantApi.updateStoreProfile(selected.value.id, form.value)
    syncStore(store)
    notice.value = '店铺资料已保存。'
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '店铺资料保存失败'
  } finally {
    saving.value = false
  }
}

function selectFile(kind: StoreImageKind, event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  error.value = ''
  if (!validCatalogImage(file)) {
    error.value = '请选择不超过 8 MB 的 JPG、PNG 或 WebP 图片。'
    return
  }
  clearFile(kind)
  queued.value[kind] = { file, url: URL.createObjectURL(file) }
}

async function saveImage(kind: StoreImageKind) {
  const file = queued.value[kind]?.file
  if (!selected.value || !file || uploading.value || saving.value) return
  uploading.value = kind
  error.value = ''
  notice.value = ''
  try {
    const store = await merchantApi.uploadStoreImage(selected.value.id, kind, file)
    syncStore(store)
    clearFile(kind)
    notice.value = kind === 'cover' ? '店铺封面已更新。' : '店铺头像已更新。'
    await loadPictures(store)
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '店铺图片上传失败'
  } finally {
    uploading.value = undefined
  }
}

onMounted(load)
onUnmounted(() => {
  clearPictures()
  for (const { key } of kinds) clearFile(key)
})
</script>

<template>
  <div class="page-flow">
    <header class="page-heading">
      <div><h1>店铺装修</h1><p>维护小程序展示的店铺照片、经营地区与农场故事。</p></div>
      <label v-if="stores.length > 1" class="select-wrap">
        <span class="sr-only">选择店铺</span>
        <select v-model="selectedId" :disabled="saving || !!uploading">
          <option v-for="store in stores" :key="store.id" :value="store.id">{{ store.name }}</option>
        </select>
      </label>
    </header>
    <div v-if="error" class="alert-error" role="alert"><AppIcon name="info" /><span>{{ error }}</span><button type="button" :disabled="loading || saving || !!uploading" @click="load">刷新</button></div>
    <div v-if="notice" class="success-notice" role="status"><AppIcon name="check" :size="18" />{{ notice }}</div>
    <div v-if="loading" class="panel state-placeholder">正在加载店铺资料…</div>
    <div v-else-if="selected" class="decoration-layout">
      <section class="panel media-panel">
        <header class="panel-header"><h3>店铺预览</h3><span class="preview-label">小程序展示</span></header>
        <div v-for="kind in kinds" :key="kind.key" class="media-row">
          <h4>{{ kind.label }}</h4>
          <div :class="['media-preview', kind.key]">
            <img v-if="queued[kind.key]?.url || pictures[kind.key]" :src="queued[kind.key]?.url || pictures[kind.key]" :alt="kind.label" />
            <AppIcon v-else :name="kind.key === 'cover' ? 'image' : 'store'" :size="32" />
          </div>
          <div class="media-actions">
            <label class="store-file-picker">
              <input class="sr-only" type="file" :accept="IMAGE_ACCEPT" :aria-label="'选择' + kind.label"
                :disabled="saving || !!uploading" @change="selectFile(kind.key, $event)" />
              <span class="outline-button">{{ pictures[kind.key] ? '更换图片' : '选择图片' }}</span>
            </label>
            <template v-if="queued[kind.key]">
              <button class="outline-button" type="button" :disabled="!!uploading" @click="clearFile(kind.key)">取消选择</button>
              <button class="primary-button" type="button" :disabled="saving || !!uploading" @click="saveImage(kind.key)">{{ uploading === kind.key ? '上传中…' : '保存' + kind.label }}</button>
            </template>
          </div>
        </div>
        <div class="preview-profile">
          <div><strong>{{ selected.name }}</strong><span class="workflow-status" :class="{ approved: isPublic }">{{ isPublic ? '营业中' : '暂未公开' }}</span></div>
          <p>{{ [selected.city, selected.district].filter(Boolean).join(' · ') || '店铺地区待完善' }}</p>
        </div>
        <p class="media-hint">JPG、PNG 或 WebP，每张最大 8 MB。封面建议使用横图。</p>
      </section>

      <section class="panel farm-profile-panel">
        <header class="panel-header">
          <h3>店铺资料</h3>
          <RouterLink to="/qualification" :class="['workflow-status', { approved: isPublic }]">{{ isPublic ? '小程序展示中' : '暂未公开' }}</RouterLink>
        </header>
        <form class="farm-form" @submit.prevent="saveProfile">
          <div class="form-grid">
            <label class="form-field"><span>省份</span><input v-model="form.province" maxlength="80" placeholder="如 重庆市" /></label>
            <label class="form-field"><span>城市</span><input v-model="form.city" maxlength="80" placeholder="如 重庆市" /></label>
            <label class="form-field"><span>区县</span><input v-model="form.district" maxlength="80" placeholder="如 渝北区" /></label>
            <label class="form-field"><span>农场地址</span><input v-model="form.address_line" maxlength="255" placeholder="填写可公开展示的经营地址" /></label>
            <label class="form-field form-field--wide"><span>农场故事</span><textarea v-model="form.description" rows="6" maxlength="5000" placeholder="介绍农场、主要农产和种植特点" /></label>
            <label class="form-field"><span>专属会员管家称呼</span><input v-model="form.concierge_name" maxlength="60" placeholder="如 自戎贡耕 · 专属会员管家" /></label>
            <label class="form-field"><span>专属管家微信号（一键复制）</span><input v-model="form.concierge_wechat" maxlength="64" placeholder="如 ZRGG_VIP_01" /></label>
            <label class="form-field"><span>专属管家热线</span><input v-model="form.concierge_phone" maxlength="32" placeholder="如 400-880-2026" /></label>
          </div>
          <div class="farm-form-actions">
            <RouterLink class="text-link" to="/delivery-settings">管理配送范围</RouterLink>
            <button class="primary-button" type="submit" :disabled="saving || !!uploading">{{ saving ? '保存中…' : '保存店铺资料' }}</button>
          </div>
        </form>
      </section>
    </div>
    <div v-else-if="!error" class="panel state-placeholder">暂无可维护的店铺。</div>
  </div>
</template>

<style scoped>
.decoration-layout { display: grid; grid-template-columns: minmax(274px, 1.03fr) minmax(0, 1.27fr); align-items: start; gap: 15px; }
.farm-form { padding: 0 18px 18px; }
.farm-form-actions { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 9px; margin-top: 17px; }
.preview-label { color:var(--muted); font-size:12px; }
.preview-profile { margin:0 17px 12px; padding:11px 12px; background:#f8f8fa; border-radius:9px; }
.preview-profile > div { display:flex; align-items:center; justify-content:space-between; gap:10px; }
.preview-profile p { margin:5px 0 0; color:var(--muted); font-size:12px; }
.media-row { padding: 0 17px 13px; }
.media-row h4 { margin: 0 0 7px; font-size: 13px; }
.media-preview { display: grid; place-items: center; overflow: hidden; color: #dc2430; border: 1px solid var(--border); background: #f8f8fa; border-radius: 8px; }
.media-preview.cover { aspect-ratio: 16 / 7; }
.media-preview.logo { width: 86px; height: 86px; }
.media-preview img { display: block; width: 100%; height: 100%; object-fit: cover; }
.media-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 8px; }
.store-file-picker { position: relative; }
.store-file-picker span { cursor: pointer; }
.store-file-picker:focus-within span { outline: 2px solid var(--focus); outline-offset: 2px; }
.store-file-picker:has(input:disabled) span { opacity: .55; cursor: not-allowed; }
.media-hint { margin: 0 17px 15px; font-size: 12px; color: var(--muted); }
@media (max-width: 850px) { .decoration-layout { grid-template-columns: minmax(0,1fr); } }
</style>
