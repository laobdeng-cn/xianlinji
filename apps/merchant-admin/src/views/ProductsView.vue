<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { catalogApi, money, type Category } from '../api/catalog'
import { merchantApi, merchantSession, type MerchantProduct, type MerchantStore, type ProductCreate, type ProductReviewEvent } from '../api/merchant'
import AppIcon from '../components/AppIcon.vue'
import ProductVisual from '../components/ProductVisual.vue'

const route = useRoute()
const router = useRouter()
const loading = ref(true)
const error = ref('')
const notice = ref('')
const products = ref<MerchantProduct[]>([])
const categories = ref<Category[]>([])
const stores = ref<MerchantStore[]>([])
const searchTerm = ref(typeof route.query.q === 'string' ? route.query.q : '')
const selectedCategory = ref('')
const selectedStatus = ref('all')
const selectedReview = ref('all')
const page = ref(1)
const pageSize = 8
const categoryNames = computed(() => new Map(categories.value.map((item) => [item.id, item.name])))
const storeNames = computed(() => new Map(stores.value.map((item) => [item.id, item.name])))
const filtered = computed(() => products.value.filter((item) => {
  if (searchTerm.value.trim() && !item.name.toLowerCase().includes(searchTerm.value.trim().toLowerCase())) return false
  if (selectedCategory.value && item.category_id !== selectedCategory.value) return false
  if (selectedStatus.value !== 'all' && item.status !== selectedStatus.value) return false
  if (selectedReview.value !== 'all' && item.review_status !== selectedReview.value) return false
  return true
}))
const pageCount = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize)))
const visible = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
watch([searchTerm, selectedCategory, selectedStatus, selectedReview], () => { page.value = 1 })
watch(() => route.query.q, (query) => { searchTerm.value = typeof query === 'string' ? query : '' })

const modalOpen = ref(false)
const editingId = ref('')
const saving = ref(false)
const formError = ref('')
const busyId = ref('')
const chosenImage = ref<File | null>(null)
const chosenImagePreview = ref('')
const imagePreviews = ref<Record<string, string>>({})
const history = ref<ProductReviewEvent[]>([])
const reviewLabels = { unsubmitted: '未提交审核', pending: '审核中', approved: '审核已通过', rejected: '审核已驳回' }
const eventLabels: Record<string, string> = {
  submitted: '提交审核', approved: '审核通过', rejected: '审核驳回',
  revised: '资料变更需重审', published: '商品上架', unpublished: '商品下架',
}
const blankForm = (): ProductCreate => ({
  store_id: stores.value[0]?.id || '', category_id: categories.value[0]?.id || '',
  sku: '', name: '', description: null, unit: '500g', price: '0.00', list_price: null,
  stock_quantity: 0, origin_place: null,
})
const form = ref<ProductCreate>(blankForm())

function clearImagePreview() {
  if (chosenImagePreview.value) URL.revokeObjectURL(chosenImagePreview.value)
  chosenImage.value = null
  chosenImagePreview.value = ''
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [response, categoryData, profile] = await Promise.all([
      merchantApi.products(), catalogApi.categories(), merchantApi.me(),
    ])
    products.value = response.items
    categories.value = categoryData
    stores.value = profile.stores
    merchantSession.profile = profile
    for (const url of Object.values(imagePreviews.value)) URL.revokeObjectURL(url)
    imagePreviews.value = {}
    const rows = await Promise.allSettled(response.items.filter((item) => item.has_image).map(async (item) => {
      const blob = await merchantApi.imageBlob(item.id)
      return { id: item.id, url: URL.createObjectURL(blob) }
    }))
    for (const row of rows) if (row.status === 'fulfilled') imagePreviews.value[row.value.id] = row.value.url
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '商品加载失败。' }
  finally { loading.value = false }
}

function openCreate() {
  editingId.value = ''
  formError.value = ''
  history.value = []
  clearImagePreview()
  form.value = blankForm()
  modalOpen.value = true
  void nextTick(() => document.getElementById('product-name')?.focus())
}

function openEdit(item: MerchantProduct) {
  editingId.value = item.id
  formError.value = ''
  clearImagePreview()
  form.value = {
    store_id: item.store_id, category_id: item.category_id, sku: item.sku, name: item.name,
    description: item.description, unit: item.unit, price: item.price, list_price: item.list_price,
    stock_quantity: item.stock_quantity, origin_place: item.origin_place,
  }
  modalOpen.value = true
  history.value = []
  void merchantApi.reviewEvents(item.id).then((result) => { if (editingId.value === item.id) history.value = result }).catch(() => {})
  void nextTick(() => document.getElementById('product-name')?.focus())
}

function selectImage(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0] || null
  clearImagePreview()
  formError.value = ''
  if (!file) return
  if (file.size > 8 * 1024 * 1024 || !['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
    formError.value = '图片必须为 JPG/PNG/WebP，且不超过 8MB。'
    input.value = ''
    return
  }
  chosenImage.value = file
  chosenImagePreview.value = URL.createObjectURL(file)
}

async function save() {
  formError.value = ''
  if (!form.value.store_id || !form.value.category_id) { formError.value = '请选择店铺和商品分类。'; return }
  if (!form.value.name.trim() || !form.value.sku.trim()) { formError.value = '商品名称和 SKU 不能为空。'; return }
  saving.value = true
  try {
    const data: ProductCreate = {
      ...form.value, sku: form.value.sku.trim(), name: form.value.name.trim(),
      unit: form.value.unit.trim(), list_price: form.value.list_price === '' ? null : form.value.list_price,
      origin_place: form.value.origin_place?.trim() || null,
      description: form.value.description?.trim() || null,
    }
    let productId = editingId.value
    if (productId) {
      const { store_id: _storeId, stock_quantity: _stock, ...changes } = data
      await merchantApi.updateProduct(productId, changes)
    } else {
      const created = await merchantApi.createProduct(data)
      productId = created.id
      editingId.value = productId
    }
    if (chosenImage.value) await merchantApi.uploadImage(productId, chosenImage.value)
    notice.value = '商品资料已保存。需要通过平台审核后才能上架。'
    modalOpen.value = false
    clearImagePreview()
    await load()
  } catch (reason) { formError.value = reason instanceof Error ? reason.message : '保存失败，请重试。' }
  finally { saving.value = false }
}

function actionLabel(item: MerchantProduct) {
  if (item.status === 'on_sale') return '下架'
  if (item.review_status === 'approved') return '上架'
  if (item.review_status === 'pending') return '审核中'
  return item.review_status === 'rejected' ? '重新提交' : '提交审核'
}

async function handleAction(item: MerchantProduct) {
  if (item.review_status === 'pending') return
  const action = actionLabel(item)
  if (action === '提交审核' || action === '重新提交') {
    if (!window.confirm(`确定提交「${item.name}」审核吗？提交后至审核结束无法修改商品资料。`)) return
  }
  busyId.value = item.id
  error.value = ''
  try {
    if (item.status === 'on_sale') await merchantApi.unpublish(item.id)
    else if (item.review_status === 'approved') await merchantApi.publish(item.id)
    else await merchantApi.submitReview(item.id)
    notice.value = item.status === 'on_sale' ? '商品已下架，可随时重新上架。'
      : item.review_status === 'approved' ? '商品已经上架，公开商品目录可以查看。'
        : '已提交平台审核，请等待审核员处理。'
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '操作失败。' }
  finally { busyId.value = '' }
}

async function remove(item: MerchantProduct) {
  if (!window.confirm(`确定删除「${item.name}」吗？库存流水会保留。`)) return
  busyId.value = item.id
  error.value = ''
  try {
    await merchantApi.deleteProduct(item.id)
    notice.value = '商品已删除，历史库存流水仍保留。'
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '删除失败。' }
  finally { busyId.value = '' }
}

onMounted(async () => {
  await load()
  if (route.query.create === '1' && stores.value.length) {
    openCreate()
    const query = { ...route.query }
    delete query.create
    void router.replace({ query })
  }
})
onUnmounted(() => { clearImagePreview(); for (const url of Object.values(imagePreviews.value)) URL.revokeObjectURL(url) })
</script>

<template>
  <div class="page-flow">
    <div class="page-heading">
      <div><h1>商品管理</h1><p>管理商品资料、审核进度和上架状态</p></div>
      <button class="primary-button" type="button" :disabled="loading || !stores.length" @click="openCreate">＋ 新增商品</button>
    </div>
    <div v-if="merchantSession.profile && merchantSession.profile.qualification_status !== 'approved'" class="qualification-callout">
      <strong>请先完成商家资质认证</strong><p>可先建档和维护库存，资质通过后才能提交商品审核。<RouterLink to="/qualification" class="text-link">前往资质认证 →</RouterLink></p>
    </div>
    <div v-if="error" class="alert-error" role="alert"><AppIcon name="info" :size="19" /><span>{{ error }}</span><button @click="load">重试</button></div>
    <div v-if="notice" class="success-notice"><AppIcon name="check" :size="18" />{{ notice }}</div>
    <section class="panel listing-panel">
      <div class="listing-header"><h3>商品列表</h3><button type="button" class="outline-button" :disabled="loading" @click="load"><AppIcon name="refresh" :size="17" />刷新</button></div>
      <div class="filter-bar">
        <label class="filter-search"><AppIcon name="search" :size="18" /><input v-model="searchTerm" type="search" placeholder="搜索商品名称" /></label>
        <label class="select-wrap"><span class="sr-only">商品分类</span><select v-model="selectedCategory"><option value="">全部分类</option><option v-for="category in categories" :key="category.id" :value="category.id">{{ category.name }}</option></select></label>
        <label class="select-wrap"><span class="sr-only">展示状态</span><select v-model="selectedStatus"><option value="all">全部展示状态</option><option value="draft">草稿</option><option value="on_sale">在售</option><option value="off_sale">已下架</option></select></label>
        <label class="select-wrap"><span class="sr-only">审核状态</span><select v-model="selectedReview"><option value="all">全部审核状态</option><option value="unsubmitted">未提交</option><option value="pending">审核中</option><option value="approved">已通过</option><option value="rejected">已驳回</option></select></label>
      </div>
      <div class="table-scroller"><table class="data-table"><thead><tr><th>商品信息</th><th>分类</th><th>售价</th><th>库存</th><th>展示状态</th><th>审核状态</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="item in visible" :key="item.id">
            <td><div class="table-product"><ProductVisual :name="item.name" :image-url="imagePreviews[item.id] || (item.image_url?.startsWith('/api/v1/products/') ? null : item.image_url)" /><div><strong>{{ item.name }}</strong><small>{{ storeNames.get(item.store_id) }} · {{ item.sku }}</small></div></div></td>
            <td><span class="category-chip">{{ categoryNames.get(item.category_id) || '未分类' }}</span></td>
            <td><strong class="table-price">{{ money(item.price) }}</strong></td>
            <td><span :class="item.stock_quantity <= 10 ? 'stock-low' : 'stock-normal'">{{ item.stock_quantity }} 件</span></td>
            <td><span class="status-pill" :class="{ 'status-pill--muted': item.status !== 'on_sale' }"><span />{{ item.status === 'on_sale' ? '在售' : item.status === 'draft' ? '草稿' : '已下架' }}</span></td>
            <td><span class="category-chip">{{ reviewLabels[item.review_status] }}</span><small v-if="item.review_status === 'rejected' && item.review_note" class="review-note">{{ item.review_note }}</small></td>
            <td><div class="row-actions">
              <button :disabled="busyId === item.id || item.review_status === 'pending'" @click="openEdit(item)">编辑</button>
              <button :disabled="busyId === item.id || item.review_status === 'pending'" @click="handleAction(item)">{{ actionLabel(item) }}</button>
              <button class="action-danger" :disabled="busyId === item.id || item.status === 'on_sale' || item.review_status === 'pending'" @click="remove(item)">删除</button>
            </div></td>
          </tr>
          <tr v-if="loading"><td colspan="7" class="table-empty">正在加载商品...</td></tr>
          <tr v-else-if="visible.length === 0"><td colspan="7" class="table-empty">暂无符合条件的商品。</td></tr>
        </tbody>
      </table></div>
      <div class="table-footer"><span>共 {{ filtered.length }} 件 · 第 {{ page }} / {{ pageCount }} 页</span><div class="page-actions"><button :disabled="page <= 1" @click="page--">上一页</button><button :disabled="page >= pageCount" @click="page++">下一页</button></div></div>
    </section>
    <p class="page-footnote">商品审核与商家资质审核相互独立；图片和信息变更会触发重新审核。库存请到 <RouterLink to="/inventory" class="text-link">库存管理</RouterLink> 调整。</p>
    <div v-if="modalOpen" class="modal-backdrop" role="presentation" @click.self="modalOpen = false">
      <section class="product-modal" role="dialog" aria-modal="true" aria-labelledby="product-modal-title">
        <div class="modal-heading"><div><span class="section-kicker">MERCHANT PRODUCT</span><h2 id="product-modal-title">{{ editingId ? '编辑商品' : '新增商品' }}</h2></div><button type="button" class="modal-close" aria-label="关闭" @click="modalOpen = false">✕</button></div>
        <form class="product-form" @submit.prevent="save">
          <div class="form-grid">
            <label class="form-field"><span>所属店铺 *</span><select v-model="form.store_id" :disabled="!!editingId" required><option value="" disabled>请选择店铺</option><option v-for="store in stores" :key="store.id" :value="store.id">{{ store.name }}</option></select></label>
            <label class="form-field"><span>商品分类 *</span><select v-model="form.category_id" required><option v-for="category in categories" :key="category.id" :value="category.id">{{ category.name }}</option></select></label>
            <label class="form-field"><span>商品名称 *</span><input id="product-name" v-model="form.name" maxlength="150" required placeholder="例如：有机小白菜" /></label>
            <label class="form-field"><span>SKU 编号 *</span><input v-model="form.sku" maxlength="64" required placeholder="例如：QH-BOKCHOY-500G" /></label>
            <label class="form-field"><span>销售价格（元）*</span><input v-model="form.price" type="number" min="0" step="0.01" required /></label>
            <label class="form-field"><span>划线价格（元）</span><input v-model="form.list_price" type="number" min="0" step="0.01" placeholder="选填" /></label>
            <label class="form-field"><span>销售规格 *</span><input v-model="form.unit" maxlength="32" required placeholder="例如：500g" /></label>
            <label v-if="!editingId" class="form-field"><span>初始库存（件）</span><input v-model.number="form.stock_quantity" type="number" min="0" step="1" /></label>
            <label class="form-field"><span>产地</span><input v-model="form.origin_place" maxlength="150" placeholder="例如：重庆渝北" /></label>
            <label class="form-field form-field--wide"><span>商品实拍图片（JPG / PNG / WebP，≤ 8MB）</span><input type="file" accept="image/jpeg,image/png,image/webp" @change="selectImage" /></label>
            <div v-if="chosenImagePreview || (editingId && imagePreviews[editingId])" class="form-field form-field--wide"><img :src="chosenImagePreview || imagePreviews[editingId]" alt="商品图片预览" class="product-image-preview" /></div>
            <label class="form-field form-field--wide"><span>商品介绍</span><textarea v-model="form.description" rows="3" maxlength="5000" placeholder="介绍产地、口感与配送特色" /></label>
          </div>
          <div class="form-tip"><AppIcon name="info" :size="17" />商品保存为草稿，需要上传真实图片并提交审核。修改已通过商品会自动下架。库存调整请使用库存管理。</div>
          <div v-if="history.length" class="product-audit-history"><strong>商品操作历史</strong><p v-for="event in history" :key="event.id">{{ new Date(event.created_at).toLocaleString('zh-CN') }} · {{ eventLabels[event.action] || event.action }}<span v-if="event.note"> · {{ event.note }}</span></p></div>
          <p v-if="formError" class="login-error" role="alert">{{ formError }}</p>
          <div class="modal-actions"><button class="outline-button" type="button" @click="modalOpen = false">取消</button><button class="primary-button" type="submit" :disabled="saving">{{ saving ? '保存中...' : '保存商品' }}</button></div>
        </form>
      </section>
    </div>
  </div>
</template>

<style scoped>
.product-image-preview { max-width: 220px; max-height: 150px; border-radius: 14px; object-fit: cover; border: 1px solid #e0e9dc; }
.product-audit-history { padding: 12px 16px; border-radius: 12px; background: #f2f8ef; color: #3f644b; }
.product-audit-history p { margin: 5px 0 0; font-size: 12px; }
.review-note { display: block; max-width: 160px; color: #b15a40; overflow-wrap: anywhere; margin-top: 4px; }
</style>
