<script setup lang="ts">
import { onMounted, ref } from 'vue'
import ActionConfirmDialog from '../components/ActionConfirmDialog.vue'
import {
  storefrontCmsApi,
  type BannerLinkType,
  type ProductionReadiness,
  type StorefrontBanner,
} from '../api/storefrontCms'
import { pushToast } from '../utils/toast'

const tab = ref<'cms' | 'readiness'>('cms')
const loading = ref(false)
const saving = ref(false)
const banners = ref<StorefrontBanner[]>([])
const hotSearchInput = ref('')
const clubBannerCopy = ref('')
const readiness = ref<ProductionReadiness | null>(null)
const uploadingId = ref('')
const editingBanner = ref<{
  id: string
  kicker: string
  title: string
  headline: string
  caption: string
  link_type: BannerLinkType
  link_target: string
  sort_order: number
} | null>(null)

const confirmDialog = ref<{
  open: boolean
  title: string
  description: string
  action: (() => Promise<void>) | null
}>({ open: false, title: '', description: '', action: null })

const presetImages = [
  { label: '当季草莓庄园图', url: '/static/storefront/strawberry-gallery-banner.jpg' },
  { label: '生态农田实景图', url: '/static/storefront/sample-farm.jpg' },
  { label: '有机果园风景图', url: '/static/storefront/sample-orchard.jpg' },
]

const linkTypeLabels: Record<BannerLinkType, string> = {
  category: '商品分类',
  product: '指定商品',
  live: '直播专场',
  membership: '私域会员邀请页',
  none: '仅展示不跳转',
}

const form = ref({
  kicker: '时令鲜采',
  title: '',
  headline: '',
  caption: '',
  image_url: presetImages[0]!.url,
  link_type: 'membership' as BannerLinkType,
  link_target: '',
  sort_order: 0,
  is_active: true,
})

async function loadAll() {
  loading.value = true
  try {
    const [bRes, sRes, rRes] = await Promise.all([
      storefrontCmsApi.banners(),
      storefrontCmsApi.settings(),
      storefrontCmsApi.readiness(),
    ])
    banners.value = bRes.items
    hotSearchInput.value = sRes.hot_searches.join('、')
    clubBannerCopy.value = sRes.club_banner_copy
    readiness.value = rRes
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '加载首页配置失败', 'error')
  } finally {
    loading.value = false
  }
}

async function createBanner() {
  if (saving.value || !form.value.title.trim()) return
  saving.value = true
  try {
    await storefrontCmsApi.createBanner({
      kicker: form.value.kicker.trim() || '时令鲜采',
      title: form.value.title.trim(),
      headline: form.value.headline.trim(),
      caption: form.value.caption.trim(),
      image_url: form.value.image_url.trim() || null,
      link_type: form.value.link_type,
      link_target: form.value.link_target.trim(),
      sort_order: Number(form.value.sort_order) || 0,
      is_active: form.value.is_active,
    })
    form.value.title = ''
    form.value.headline = ''
    form.value.caption = ''
    pushToast('已发布首页活动 Banner', 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '发布失败', 'error')
  } finally {
    saving.value = false
  }
}

function openEditBanner(row: StorefrontBanner) {
  editingBanner.value = {
    id: row.id,
    kicker: row.kicker,
    title: row.title,
    headline: row.headline || '',
    caption: row.caption || '',
    link_type: row.link_type,
    link_target: row.link_target || '',
    sort_order: row.sort_order,
  }
}

async function saveEditBanner() {
  if (!editingBanner.value || saving.value) return
  saving.value = true
  try {
    await storefrontCmsApi.updateBanner(editingBanner.value.id, {
      kicker: editingBanner.value.kicker.trim() || '时令鲜采',
      title: editingBanner.value.title.trim(),
      headline: editingBanner.value.headline.trim(),
      caption: editingBanner.value.caption.trim(),
      link_type: editingBanner.value.link_type,
      link_target: editingBanner.value.link_target.trim(),
      sort_order: Number(editingBanner.value.sort_order) || 0,
    })
    editingBanner.value = null
    pushToast('已更新首页 Banner 配置', 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '更新失败', 'error')
  } finally {
    saving.value = false
  }
}

async function toggleBanner(row: StorefrontBanner) {
  try {
    await storefrontCmsApi.updateBanner(row.id, { is_active: !row.is_active })
    pushToast(`已${row.is_active ? '下线' : '上线'}「${row.title}」`, 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '切换状态失败', 'error')
  }
}

async function uploadImage(row: StorefrontBanner, event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  uploadingId.value = row.id
  try {
    await storefrontCmsApi.uploadBannerImage(row.id, file)
    pushToast('已更新 Banner 头图', 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '头图上传失败', 'error')
  } finally {
    uploadingId.value = ''
  }
}

function askDeleteBanner(row: StorefrontBanner) {
  confirmDialog.value = {
    open: true,
    title: '删除首页 Banner',
    description: `确定删除活动「${row.title}」吗？删除后首页轮播将立即移除该项。`,
    action: async () => {
      await storefrontCmsApi.deleteBanner(row.id)
      pushToast('已删除 Banner', 'success')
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

async function saveSettings() {
  if (saving.value) return
  const hot = hotSearchInput.value
    .split(/[\n,，、]+/)
    .map(item => item.trim())
    .filter(Boolean)
    .slice(0, 12)
  saving.value = true
  try {
    await storefrontCmsApi.saveSettings({
      hot_searches: hot,
      club_banner_copy: clubBannerCopy.value.trim(),
    })
    pushToast('已保存热搜词与私域横幅文案（小程序首页即时生效）', 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '保存失败', 'error')
  } finally {
    saving.value = false
  }
}

onMounted(loadAll)
</script>

<template>
  <section class="page-stack">
    <header class="page-head">
      <div>
        <h1>首页运营配置 & 生产上线自检</h1>
        <p class="muted">可视化配置小程序/H5 首页活动 Banner、热搜词与私域横幅文案；实时核对 OSS/COS、支付、短信与门禁上线状态。</p>
      </div>
      <button class="btn-secondary" :disabled="loading" @click="loadAll">刷新状态</button>
    </header>

    <div class="tab-bar">
      <button class="tab-btn" :class="{ active: tab === 'cms' }" @click="tab = 'cms'">首页运营配置（{{ banners.length }}）</button>
      <button class="tab-btn" :class="{ active: tab === 'readiness' }" @click="tab = 'readiness'">
        生产上线自检（{{ readiness ? `${readiness.ready_count}/${readiness.total_count} 就绪` : '检查中' }}）
      </button>
    </div>

    <template v-if="tab === 'cms'">
      <section class="panel">
        <div class="panel-head"><h2>热搜词与私域会员横幅</h2></div>
        <form class="settings-form" @submit.prevent="saveSettings">
          <label>
            <span>首页热门搜索词（逗号、顿号或换行分隔，最多 12 个）</span>
            <input v-model="hotSearchInput" placeholder="如 嫩甜玉米、现摘小白菜、贡耕礼盒、有机草莓" />
          </label>
          <label class="settings-wide">
            <span>首页黑金私域会员横幅文案</span>
            <input v-model="clubBannerCopy" maxlength="120" required />
          </label>
          <div class="settings-submit">
            <button type="submit" class="btn-primary" :disabled="saving">{{ saving ? '保存中…' : '保存首页运营文案' }}</button>
          </div>
        </form>
      </section>

      <section class="panel">
        <div class="panel-head"><h2>新增首页主视觉 Banner</h2></div>
        <form class="banner-form" @submit.prevent="createBanner">
          <label><span>角标文案</span><input v-model="form.kicker" maxlength="32" required /></label>
          <label><span>主标题</span><input v-model="form.title" maxlength="60" required placeholder="如 冬至贡耕礼盒专场" /></label>
          <label><span>副标题</span><input v-model="form.headline" maxlength="80" placeholder="如 满99包邮直达" /></label>
          <label><span>说明描述</span><input v-model="form.caption" maxlength="160" placeholder="如 川南核心产区直供，清晨现采冷链直发" /></label>
          <label>
            <span>跳转类型</span>
            <select v-model="form.link_type">
              <option value="membership">私域会员邀请页</option>
              <option value="category">商品分类</option>
              <option value="product">指定商品（填商品 UUID）</option>
              <option value="live">直播专场（留空进大厅或填场次 ID）</option>
              <option value="none">仅展示不跳转</option>
            </select>
          </label>
          <label><span>跳转目标（选填）</span><input v-model="form.link_target" maxlength="120" placeholder="商品/场次 UUID 或分类关键字" /></label>
          <label>
            <span>预置背景图（创建后也可上传实拍图）</span>
            <select v-model="form.image_url">
              <option v-for="p in presetImages" :key="p.url" :value="p.url">{{ p.label }}</option>
            </select>
          </label>
          <label><span>排序权重（越小越靠前）</span><input v-model.number="form.sort_order" type="number" min="0" max="1000" /></label>
          <div class="form-actions">
            <button type="submit" class="btn-primary" :disabled="saving">{{ saving ? '发布中…' : '+ 发布首页 Banner' }}</button>
          </div>
        </form>
      </section>

      <section class="panel">
        <div class="panel-head"><h2>已配置 Banner 列表</h2></div>
        <div v-if="!banners.length" class="empty-cell">暂未配置自定义 Banner，当前小程序首页将展示内置默认推荐轮播。</div>
        <div v-else class="banner-card-list">
          <article v-for="row in banners" :key="row.id" class="banner-item">
            <div class="banner-thumb-wrap">
              <img v-if="row.image_url" :src="row.image_url" :alt="row.title" class="banner-thumb" />
              <div v-else class="banner-thumb-empty">未上传头图</div>
              <span class="banner-order-badge">#{{ row.sort_order }}</span>
            </div>
            <div class="banner-meta">
              <div class="banner-title-line">
                <span class="tag tag-red">{{ row.kicker }}</span>
                <strong>{{ row.title }}</strong>
                <span v-if="row.headline" class="muted">· {{ row.headline }}</span>
              </div>
              <p v-if="row.caption" class="banner-caption">{{ row.caption }}</p>
              <div class="banner-target-line">
                <span class="target-chip">跳转：{{ linkTypeLabels[row.link_type] }}</span>
                <span v-if="row.link_target" class="target-code">{{ row.link_target }}</span>
              </div>
            </div>
            <div class="banner-side">
              <span class="status-pill" :class="row.is_active ? 'ok' : 'muted'">{{ row.is_active ? '展示中' : '已下线' }}</span>
              <div class="row-actions">
                <button type="button" class="btn-link" @click="openEditBanner(row)">编辑</button>
                <label class="upload-link">
                  <input type="file" accept="image/jpeg,image/png,image/webp" class="sr-only" @change="uploadImage(row, $event)" />
                  <span>{{ uploadingId === row.id ? '上传中…' : '上传实拍图' }}</span>
                </label>
                <button type="button" class="btn-link" @click="toggleBanner(row)">{{ row.is_active ? '下线' : '上线' }}</button>
                <button type="button" class="btn-link danger" @click="askDeleteBanner(row)">删除</button>
              </div>
            </div>
          </article>
        </div>
      </section>

      <div v-if="editingBanner" class="edit-backdrop" @click.self="editingBanner = null">
        <section class="edit-modal">
          <header class="edit-head">
            <h3>编辑首页活动 Banner</h3>
            <button type="button" class="btn-secondary" @click="editingBanner = null">关闭</button>
          </header>
          <form class="banner-form" @submit.prevent="saveEditBanner">
            <label><span>角标文案</span><input v-model="editingBanner.kicker" maxlength="32" required /></label>
            <label><span>主标题</span><input v-model="editingBanner.title" maxlength="60" required /></label>
            <label><span>副标题</span><input v-model="editingBanner.headline" maxlength="80" /></label>
            <label><span>说明描述</span><input v-model="editingBanner.caption" maxlength="160" /></label>
            <label>
              <span>跳转类型</span>
              <select v-model="editingBanner.link_type">
                <option value="membership">私域会员邀请页</option>
                <option value="category">商品分类</option>
                <option value="product">指定商品（填商品 UUID）</option>
                <option value="live">直播专场（留空进大厅或填场次 ID）</option>
                <option value="none">仅展示不跳转</option>
              </select>
            </label>
            <label><span>跳转目标（选填）</span><input v-model="editingBanner.link_target" maxlength="120" /></label>
            <label><span>排序权重（越小越靠前）</span><input v-model.number="editingBanner.sort_order" type="number" min="0" max="1000" /></label>
            <div class="form-actions">
              <button type="submit" class="btn-primary" :disabled="saving">{{ saving ? '保存中…' : '保存修改' }}</button>
            </div>
          </form>
        </section>
      </div>
    </template>

    <template v-else>
      <section class="panel" v-if="readiness">
        <div class="panel-head">
          <h2>生产上线通道与安全门禁自检</h2>
          <span class="status-pill" :class="readiness.blocked_count ? 'danger' : 'ok'">
            已就绪 {{ readiness.ready_count }} / {{ readiness.total_count }} · 阻塞项 {{ readiness.blocked_count }}
          </span>
        </div>
        <div class="readiness-grid">
          <article v-for="item in readiness.checks" :key="item.key" class="ready-card" :class="item.status">
            <div class="ready-head">
              <strong>{{ item.title }}</strong>
              <span class="status-pill" :class="item.status === 'ready' ? 'ok' : item.status === 'blocked' ? 'danger' : 'warn'">
                {{ item.status === 'ready' ? '已就绪' : item.status === 'blocked' ? '阻塞' : '待配置' }}
              </span>
            </div>
            <p class="ready-detail">{{ item.detail }}</p>
            <p class="ready-action">上线动作：{{ item.action }}</p>
          </article>
        </div>
      </section>
    </template>

    <ActionConfirmDialog
      :open="confirmDialog.open"
      :title="confirmDialog.title"
      :description="confirmDialog.description"
      confirm-label="确认删除"
      :danger="true"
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
.tab-bar { display: flex; gap: 8px; }
.tab-btn { padding: 8px 16px; border-radius: 999px; border: 1px solid #e5e7eb; background: #fff; color: #374151; font-weight: 600; cursor: pointer; }
.tab-btn.active { background: #dc2430; border-color: #dc2430; color: #fff; }
.panel { background: #fff; border: 1px solid #eceef2; border-radius: 16px; padding: 18px 20px; }
.panel-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 14px; flex-wrap: wrap; }
.panel-head h2 { margin: 0; font-size: 16px; }
.settings-form { display: grid; grid-template-columns: 1fr 1.6fr; gap: 12px; align-items: end; }
.settings-wide { min-width: 0; }
.settings-submit { grid-column: 1 / -1; display: flex; justify-content: flex-start; }
.banner-form { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; align-items: end; }
.settings-form label, .banner-form label { display: flex; flex-direction: column; gap: 6px; font-size: 12px; color: #4b5563; }
.settings-form input, .banner-form input, .banner-form select { height: 38px; box-sizing: border-box; border: 1px solid #d1d5db; border-radius: 8px; padding: 0 10px; font-size: 13px; line-height: 36px; background: #fff; color: #111827; }
.banner-card-list { display: flex; flex-direction: column; gap: 12px; }
.banner-item { display: grid; grid-template-columns: 148px minmax(0, 1fr) auto; gap: 16px; align-items: center; padding: 14px; border: 1px solid #eceef2; border-radius: 12px; background: #fcfcfd; }
.banner-thumb-wrap { position: relative; width: 148px; height: 82px; border-radius: 10px; overflow: hidden; background: #f3f4f6; border: 1px solid #e5e7eb; }
.banner-thumb { width: 100%; height: 100%; object-fit: cover; display: block; }
.banner-thumb-empty { width: 100%; height: 100%; display: flex; align-items: center; justify-content: center; font-size: 12px; color: #9ca3af; }
.banner-order-badge { position: absolute; top: 6px; left: 6px; padding: 2px 7px; border-radius: 999px; background: rgba(17, 24, 39, 0.78); color: #fff; font-size: 11px; font-weight: 700; }
.banner-meta { min-width: 0; display: flex; flex-direction: column; gap: 6px; }
.banner-title-line { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 14px; }
.banner-caption { margin: 0; font-size: 12px; color: #6b7280; line-height: 1.5; }
.banner-target-line { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.target-chip { font-size: 11px; color: #374151; background: #f3f4f6; padding: 2px 8px; border-radius: 999px; font-weight: 600; }
.target-code { font-size: 11px; font-family: ui-monospace, SFMono-Regular, monospace; color: #6b7280; word-break: break-all; }
.banner-side { display: flex; flex-direction: column; align-items: flex-end; gap: 10px; }
.edit-backdrop { position: fixed; inset: 0; z-index: 70; background: rgba(15, 23, 42, 0.45); display: flex; align-items: center; justify-content: center; padding: 20px; }
.edit-modal { width: 100%; max-width: 720px; background: #fff; border-radius: 16px; padding: 20px 22px; box-shadow: 0 24px 60px rgba(0, 0, 0, 0.22); }
.edit-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
.edit-head h3 { margin: 0; font-size: 17px; }
.tag { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; }
.tag-red { background: #fef2f2; color: #dc2430; }
.status-pill { display: inline-flex; align-items: center; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; }
.status-pill.ok { background: #ecfdf3; color: #15803d; }
.status-pill.warn { background: #fff7ed; color: #c2410c; }
.status-pill.danger { background: #fef2f2; color: #b91c1c; }
.status-pill.muted { background: #f3f4f6; color: #6b7280; }
.row-actions { display: flex; gap: 12px; align-items: center; white-space: nowrap; }
.upload-link { color: #15803d; font-size: 13px; font-weight: 600; cursor: pointer; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0,0,0,0); }
.btn-primary { height: 36px; padding: 0 16px; border: none; border-radius: 9px; background: #dc2430; color: #fff; font-weight: 600; cursor: pointer; }
.btn-secondary { height: 34px; padding: 0 14px; border: 1px solid #d1d5db; border-radius: 9px; background: #fff; color: #374151; font-weight: 600; cursor: pointer; }
.btn-link { border: none; background: transparent; color: #2563eb; cursor: pointer; font-size: 13px; padding: 0; font-weight: 500; }
.btn-link.danger { color: #dc2626; }
.empty-cell { text-align: center; color: #9ca3af; padding: 28px !important; }
.readiness-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 12px; }
.ready-card { border: 1px solid #e5e7eb; border-radius: 12px; padding: 14px 16px; background: #fafafa; }
.ready-card.ready { border-color: #bbf7d0; background: #f0fdf4; }
.ready-card.blocked { border-color: #fecaca; background: #fef2f2; }
.ready-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 8px; }
.ready-detail { margin: 0 0 6px; font-size: 13px; color: #1f2937; line-height: 1.5; }
.ready-action { margin: 0; font-size: 12px; color: #6b7280; }
@media (max-width: 960px) { .settings-form { grid-template-columns: 1fr; } .banner-item { grid-template-columns: 1fr; } .banner-side { align-items: flex-start; } }
</style>
