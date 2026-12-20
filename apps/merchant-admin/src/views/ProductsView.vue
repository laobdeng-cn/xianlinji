<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { catalogApi, money, type Category } from '../api/catalog'
import { merchantApi, merchantSession, type MerchantProduct, type MerchantStore, type ProductCreate, type ProductReviewEvent } from '../api/merchant'
import AppIcon from '../components/AppIcon.vue'
import ActionConfirmDialog from '../components/ActionConfirmDialog.vue'
import ProductSpecsModal from '../components/ProductSpecsModal.vue'
import ProductVisual from '../components/ProductVisual.vue'
import { GALLERY_LIMIT, IMAGE_ACCEPT, validCatalogImage } from '../utils/catalog-media'

const route = useRoute()
const router = useRouter()
const loading = ref(true)
const error = ref('')
const notice = ref('')
const products = ref<MerchantProduct[]>([])
const specsProduct = ref<MerchantProduct | null>(null)
const categories = ref<Category[]>([])
const stores = ref<MerchantStore[]>([])
const searchTerm = ref(typeof route.query.q === 'string' ? route.query.q : '')
const selectedCategory = ref('')
const selectedStatus = ref('all')
const selectedReview = ref('all')
const productStatuses = [
  { key: 'all', label: '全部商品' },
  { key: 'on_sale', label: '在售' },
  { key: 'off_sale', label: '已下架' },
  { key: 'draft', label: '草稿' },
] as const
const page = ref(1)
const pageSize = 8
const categoryNames = computed(() => new Map(categories.value.map((item) => [item.id, item.name])))
const storeNames = computed(() => new Map(stores.value.map((item) => [item.id, item.name])))
const matchingProducts = computed(() => {
  const keyword = searchTerm.value.trim().toLowerCase()
  return products.value.filter((item) => {
    if (keyword && !item.name.toLowerCase().includes(keyword) && !item.sku.toLowerCase().includes(keyword)) return false
    if (selectedCategory.value && item.category_id !== selectedCategory.value) return false
    return selectedReview.value === 'all' || item.review_status === selectedReview.value
  })
})
const statusCounts = computed(() => {
  const counts = { all: matchingProducts.value.length, on_sale: 0, off_sale: 0, draft: 0 }
  for (const item of matchingProducts.value) counts[item.status]++
  return counts
})
const filtered = computed(() => selectedStatus.value === 'all' ? matchingProducts.value
  : matchingProducts.value.filter(item => item.status === selectedStatus.value))
const hasFilters = computed(() => Boolean(searchTerm.value.trim() || selectedCategory.value ||
  selectedReview.value !== 'all' || selectedStatus.value !== 'all'))
const pageCount = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize)))
const visible = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
watch([searchTerm, selectedCategory, selectedStatus, selectedReview], () => { page.value = 1 })
watch(pageCount, (count) => { page.value = Math.min(page.value, count) })
watch(() => route.query.q, (query) => { searchTerm.value = typeof query === 'string' ? query : '' })

const productDialog = ref<HTMLDialogElement | null>(null)
const productNameInput = ref<HTMLInputElement | null>(null)
const confirmDialog = ref<InstanceType<typeof ActionConfirmDialog> | null>(null)
const editingId = ref('')
const saving = ref(false)
const formError = ref('')
const imageError = ref('')
const busyId = ref('')
type GalleryRow = { id: string; url: string; file?: File }
const gallery = ref<GalleryRow[]>([])
const galleryBase = ref<string[]>([])
let galleryRequest = 0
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
  is_presale: false, solar_term: null, presale_ship_date: null, presale_limit: null,
})
const form = ref<ProductCreate>(blankForm())

function resetFilters() {
  searchTerm.value = ''
  selectedCategory.value = ''
  selectedStatus.value = 'all'
  selectedReview.value = 'all'
  if (route.query.q !== undefined) void router.replace({ query: { ...route.query, q: undefined } })
}

function clearGallery() {
  ++galleryRequest
  for (const row of gallery.value) if (row.url) URL.revokeObjectURL(row.url)
  gallery.value = []
  galleryBase.value = []
  imageError.value = ''
}

async function loadGallery(item: MerchantProduct) {
  const request = galleryRequest
  galleryBase.value = item.image_ids ?? []
  gallery.value = galleryBase.value.map(id => ({ id, url: '' }))
  await Promise.allSettled(galleryBase.value.map(async id => {
    const blob = await merchantApi.imageBlob(item.id, id)
    const row = request === galleryRequest ? gallery.value.find(photo => photo.id === id) : undefined
    if (row) row.url = URL.createObjectURL(blob)
  }))
}

async function showProductDialog() {
  await nextTick()
  const dialog = productDialog.value
  if (dialog && !dialog.open) {
    dialog.showModal()
    productNameInput.value?.focus()
  }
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
  clearGallery()
  form.value = blankForm()
  void showProductDialog()
}

function openEdit(item: MerchantProduct) {
  editingId.value = item.id
  formError.value = ''
  clearGallery()
  form.value = {
    store_id: item.store_id, category_id: item.category_id, sku: item.sku, name: item.name,
    description: item.description, unit: item.unit, price: item.price, list_price: item.list_price,
    stock_quantity: item.stock_quantity, origin_place: item.origin_place,
    is_presale: Boolean(item.is_presale),
    solar_term: item.solar_term ?? null,
    presale_ship_date: item.presale_ship_date ?? null,
    presale_limit: item.presale_limit ?? null,
  }
  history.value = []
  void loadGallery(item)
  void merchantApi.reviewEvents(item.id).then((result) => { if (editingId.value === item.id) history.value = result }).catch(() => {})
  void showProductDialog()
}

function selectImages(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  imageError.value = ''
  if (files.some(file => !validCatalogImage(file))) {
    imageError.value = '请选择不超过 8 MB 的 JPG、PNG 或 WebP 图片。'
    return
  }
  if (gallery.value.length + files.length > GALLERY_LIMIT) {
    imageError.value = `相册最多可放 ${GALLERY_LIMIT} 张，请减少本次选择的图片。`
    return
  }
  gallery.value.push(...files.map(file => ({ id: '', url: URL.createObjectURL(file), file })))
}

function movePhoto(from: number, to: number) {
  if (saving.value || from === to || to < 0 || to >= gallery.value.length) return
  const [row] = gallery.value.splice(from, 1)
  if (row) gallery.value.splice(to, 0, row)
  imageError.value = ''
}

function removePhoto(index: number) {
  if (saving.value || (galleryBase.value.length && gallery.value.length === 1)) return
  const [row] = gallery.value.splice(index, 1)
  if (row?.url) URL.revokeObjectURL(row.url)
  imageError.value = ''
}

async function save() {
  if (saving.value) return
  formError.value = ''
  if (!form.value.store_id || !form.value.category_id) { formError.value = '请选择店铺和商品分类。'; return }
  if (!form.value.name.trim() || !form.value.sku.trim()) { formError.value = '商品名称和 SKU 不能为空。'; return }
  saving.value = true
  let detailsSaved = false
  try {
    const data: ProductCreate = {
      ...form.value, sku: form.value.sku.trim(), name: form.value.name.trim(),
      unit: form.value.unit.trim(), list_price: form.value.list_price === '' ? null : form.value.list_price,
      origin_place: form.value.origin_place?.trim() || null,
      description: form.value.description?.trim() || null,
      is_presale: Boolean(form.value.is_presale),
      solar_term: form.value.is_presale ? (form.value.solar_term?.trim() || '时令鲜采') : null,
      presale_ship_date: form.value.is_presale && form.value.presale_ship_date ? form.value.presale_ship_date : null,
      presale_limit: form.value.is_presale && form.value.presale_limit ? Number(form.value.presale_limit) : null,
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
    detailsSaved = true
    const order = gallery.value.map(row => row.id || 'new')
    if (order.join(',') !== galleryBase.value.join(',')) {
      await merchantApi.saveGallery(productId, galleryBase.value, order, gallery.value.flatMap(row => row.file ? [row.file] : []))
    }
    notice.value = '商品资料已保存。需要通过平台审核后才能上架。'
    productDialog.value?.close()
    await load()
  } catch (reason) {
    const message = reason instanceof Error ? reason.message : '保存失败，请重试。'
    formError.value = detailsSaved ? '商品资料已保存，相册未保存。' + message : message
    if (detailsSaved) await load()
  }
  finally { saving.value = false }
}

function actionLabel(item: MerchantProduct) {
  if (item.status === 'on_sale') return '下架'
  if (item.review_status === 'approved') return '上架'
  if (item.review_status === 'pending') return '审核中'
  return item.review_status === 'rejected' ? '重新提交' : '提交审核'
}

async function handleAction(item: MerchantProduct) {
  if (busyId.value || item.review_status === 'pending') return
  const action = actionLabel(item)
  if (action === '提交审核' || action === '重新提交') {
    const accepted = await confirmDialog.value?.ask({
      title: action, description: `「${item.name}」提交后将在审核期间暂停编辑。`, action,
    })
    if (!accepted) return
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
  if (busyId.value || item.status === 'on_sale' || item.review_status === 'pending') return
  const accepted = await confirmDialog.value?.ask({
    title: '删除商品', description: `确定删除「${item.name}」吗？库存流水会保留。`,
    action: '删除商品', destructive: true,
  })
  if (!accepted) return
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
onUnmounted(() => { clearGallery(); for (const url of Object.values(imagePreviews.value)) URL.revokeObjectURL(url) })
</script>

<template>
  <main class="page-flow product-workspace">
    <div class="page-heading">
      <div><h1>商品管理</h1><p>管理商品资料、审核进度和上架状态</p></div>
      <div class="product-heading-actions">
        <button type="button" class="outline-button" :disabled="loading" @click="load"><AppIcon name="refresh" :size="16" />刷新</button>
        <button class="primary-button" type="button" :disabled="loading || !stores.length" @click="openCreate"><AppIcon name="plus" :size="17" />新增商品</button>
      </div>
    </div>
    <div v-if="merchantSession.profile && merchantSession.profile.qualification_status !== 'approved'" class="qualification-callout">
      <strong>请先完成商家资质认证</strong><p>可先建档和维护库存，资质通过后才能提交商品审核。<RouterLink to="/qualification" class="text-link">前往资质认证 →</RouterLink></p>
    </div>
    <div v-if="error" class="alert-error" role="alert"><AppIcon name="info" :size="19" /><span>{{ error }}</span><button @click="load">重试</button></div>
    <div v-if="notice" class="success-notice" role="status"><AppIcon name="check" :size="18" />{{ notice }}</div>
    <div class="status-strip product-status-navigation">
        <div class="status-strip-group" role="group" aria-label="商品展示状态筛选">
          <button v-for="status in productStatuses" :key="status.key" type="button"
            :aria-pressed="selectedStatus === status.key" @click="selectedStatus = status.key">
            {{ status.label }} <small v-if="!loading">{{ statusCounts[status.key] }}</small>
          </button>
        </div>
    </div>
    <section class="panel listing-panel" aria-label="商品列表">
      <div class="filter-bar product-filters">
        <label class="filter-search"><AppIcon name="search" :size="17" /><input v-model="searchTerm" type="search" aria-label="搜索商品名称或 SKU" placeholder="搜索商品名称或 SKU" /></label>
        <label class="select-wrap"><span class="sr-only">商品分类</span><select v-model="selectedCategory"><option value="">全部分类</option><option v-for="category in categories" :key="category.id" :value="category.id">{{ category.name }}</option></select></label>
        <label class="select-wrap"><span class="sr-only">审核状态</span><select v-model="selectedReview"><option value="all">全部审核状态</option><option value="unsubmitted">未提交</option><option value="pending">审核中</option><option value="approved">已通过</option><option value="rejected">已驳回</option></select></label>
        <button v-if="hasFilters && (loading || visible.length)" class="outline-button reset-filters" type="button" @click="resetFilters">重置筛选</button>
      </div>
      <div class="table-scroller" :aria-busy="loading">
        <table class="data-table product-table" role="table" aria-label="店铺商品">
          <thead><tr role="row"><th scope="col">商品信息</th><th scope="col">分类</th><th scope="col">售价</th><th scope="col">库存</th><th scope="col">展示状态</th><th scope="col">审核状态</th><th scope="col">操作</th></tr></thead>
          <tbody role="rowgroup">
            <tr v-if="loading || !visible.length" class="list-state-row">
              <td colspan="7">
                <div v-if="loading" class="skeleton-stack" role="status" aria-label="正在加载商品">
                  <div class="skeleton-row" style="height: 46px; width: 100%" />
                  <div class="skeleton-row" style="height: 46px; width: 95%" />
                  <div class="skeleton-row" style="height: 46px; width: 92%" />
                  <div class="skeleton-row" style="height: 46px; width: 86%" />
                </div>
                <div v-else class="workspace-list-state">
                  <AppIcon class="list-state-icon" name="package" :size="21" />
                  <strong>{{ error ? '商品暂不可用' : hasFilters ? '暂无符合筛选条件的商品' : '店铺暂无商品' }}</strong>
                  <button v-if="hasFilters && !error" class="outline-button" type="button" @click="resetFilters">重置筛选</button>
                  <button v-else-if="!error && stores.length" class="primary-button" type="button" @click="openCreate">新增商品</button>
                </div>
              </td>
            </tr>
            <tr v-for="item in loading ? [] : visible" :key="item.id" class="product-row" role="row">
              <td class="product-identification" role="cell">
                <div class="table-product">
                  <ProductVisual :name="item.name" :image-url="imagePreviews[item.id] || (item.image_url?.startsWith('/api/v1/products/') ? null : item.image_url)" />
                  <div>
                    <div class="product-name-line">
                      <strong>{{ item.name }}</strong>
                      <span v-if="item.specs && item.specs.length" class="sku-count-badge">{{ item.specs.length }} 规格</span>
                      <span v-if="item.is_presale" class="presale-badge">{{ item.solar_term || '节气' }}预售</span>
                    </div>
                    <small>{{ storeNames.get(item.store_id) }} · {{ item.sku }}</small>
                  </div>
                </div>
              </td>
              <td class="product-category" role="cell"><span class="category-chip">{{ categoryNames.get(item.category_id) || '未分类' }}</span></td>
              <td class="product-price" role="cell"><strong class="table-price">{{ money(item.price) }}</strong><small class="product-unit">{{ item.unit }}</small></td>
              <td class="product-stock" role="cell"><span class="mobile-label" aria-hidden="true">库存 </span>{{ item.stock_quantity }} 件
                <small v-if="item.stock_quantity <= 10" class="low-stock">{{ item.stock_quantity === 0 ? '缺货' : '库存偏低' }}</small>
              </td>
              <td class="product-state" role="cell"><span class="workflow-status" :class="{ approved: item.status === 'on_sale' }">{{ item.status === 'on_sale' ? '在售' : item.status === 'draft' ? '草稿' : '已下架' }}</span></td>
              <td class="product-review" role="cell"><span class="workflow-status" :class="item.review_status">{{ reviewLabels[item.review_status] }}</span><small v-if="item.review_status === 'rejected' && item.review_note" class="review-note">{{ item.review_note }}</small></td>
              <td class="product-actions" role="cell"><div class="row-actions">
                <button type="button" :disabled="!!busyId || item.review_status === 'pending'" @click="openEdit(item)">编辑</button>
                <button type="button" :disabled="!!busyId || item.review_status === 'pending'" @click="specsProduct = item">多规格</button>
                <RouterLink class="text-link" :to="{ name: 'product-batches', params: { id: item.id } }">产地批次</RouterLink>
                <button type="button" :disabled="!!busyId || item.review_status === 'pending'" @click="handleAction(item)">{{ actionLabel(item) }}</button>
                <button type="button" class="action-danger" :disabled="!!busyId || item.status === 'on_sale' || item.review_status === 'pending'" @click="remove(item)">删除</button>
              </div></td>
            </tr>
          </tbody>
        </table>
      </div>
      <footer v-if="!loading && filtered.length" class="table-footer">
        <span role="status">共 {{ filtered.length }} 件 · 第 {{ page }} / {{ pageCount }} 页</span>
        <div class="page-actions"><button type="button" :disabled="page <= 1" @click="page--">上一页</button><button type="button" :disabled="page >= pageCount" @click="page++">下一页</button></div>
      </footer>
    </section>

    <ProductSpecsModal :product="specsProduct" @close="specsProduct = null" @updated="load" />
    <dialog ref="productDialog" class="product-drawer" aria-labelledby="product-modal-title"
      @cancel="saving && $event.preventDefault()" @close="clearGallery">
      <form class="drawer-form" @submit.prevent="save">
        <header class="modal-heading">
          <h2 id="product-modal-title">{{ editingId ? '编辑商品' : '新增商品' }}</h2>
          <button type="button" class="modal-close" aria-label="关闭" :disabled="saving" @click="productDialog?.close()"><AppIcon name="close" :size="18" /></button>
        </header>

        <div class="drawer-content">
          <fieldset class="drawer-section" :disabled="saving">
            <legend>基础资料</legend>
            <div class="form-grid">
              <label class="form-field"><span>商品名称 *</span><input ref="productNameInput" v-model="form.name" maxlength="150" required placeholder="例如：现摘小白菜" /></label>
              <label class="form-field"><span>SKU 编号 *</span><input v-model="form.sku" maxlength="64" required placeholder="例如：QH-BOKCHOY-500G" /></label>
              <label class="form-field"><span>所属店铺 *</span><select v-model="form.store_id" :disabled="!!editingId" required><option value="" disabled>请选择店铺</option><option v-for="store in stores" :key="store.id" :value="store.id">{{ store.name }}</option></select></label>
              <label class="form-field"><span>商品分类 *</span><select v-model="form.category_id" required><option v-for="category in categories" :key="category.id" :value="category.id">{{ category.name }}</option></select></label>
            </div>
          </fieldset>

          <fieldset class="drawer-section" :disabled="saving">
            <legend>售价与规格</legend>
            <div class="form-grid">
              <label class="form-field"><span>销售价格（元）*</span><input v-model="form.price" type="number" min="0.01" step="0.01" required /></label>
              <label class="form-field"><span>划线价格（元）</span><input v-model="form.list_price" type="number" min="0" step="0.01" placeholder="选填" /></label>
              <label class="form-field"><span>销售规格 *</span><input v-model="form.unit" maxlength="32" required placeholder="例如：500g" /></label>
              <label v-if="!editingId" class="form-field"><span>初始库存（件）</span><input v-model.number="form.stock_quantity" type="number" min="0" step="1" /></label>
            </div>
          </fieldset>

          <fieldset class="drawer-section" :disabled="saving">
            <legend>应季节气预售（仅调整预售计划不触发重审）</legend>
            <div class="form-grid">
              <label class="presale-toggle form-field--wide">
                <input v-model="form.is_presale" type="checkbox" />
                <span>开启节气预售与尝鲜日历展示</span>
              </label>
              <template v-if="form.is_presale">
                <label class="form-field">
                  <span>所属节气</span>
                  <input v-model="form.solar_term" maxlength="32" placeholder="如：冬至、小寒、立春" />
                </label>
                <label class="form-field">
                  <span>预计现摘发货日</span>
                  <input v-model="form.presale_ship_date" type="date" />
                </label>
                <label class="form-field">
                  <span>预售限量份数</span>
                  <input v-model.number="form.presale_limit" type="number" min="1" max="100000" placeholder="如：100" />
                </label>
              </template>
            </div>
          </fieldset>

          <fieldset class="drawer-section" :disabled="saving">
            <legend>图片与产地</legend>
            <div class="form-grid">
              <label class="form-field form-field--wide"><span>产地</span><input v-model="form.origin_place" maxlength="150" placeholder="例如：重庆渝北" /></label>
              <div class="upload-field form-field--wide">
                <div class="gallery-heading">
                  <strong>商品相册</strong><span>{{ gallery.length }} / {{ GALLERY_LIMIT }} 张</span>
                </div>
                <ul v-if="gallery.length" class="gallery-list" aria-label="相册顺序">
                  <li v-for="(photo, index) in gallery" :key="photo.id || photo.url" class="gallery-row">
                    <img v-if="photo.url" :src="photo.url" :alt="'商品图 ' + (index + 1)" />
                    <div v-else class="gallery-placeholder"><AppIcon name="image" :size="19" /></div>
                    <div class="gallery-meta">
                      <strong>{{ index === 0 ? '主图' : '商品图 ' + (index + 1) }}</strong>
                      <div class="gallery-actions">
                        <button v-if="index" type="button" class="text-link" @click="movePhoto(index, 0)">设为主图</button>
                        <button v-if="index > 1" type="button" class="text-link" @click="movePhoto(index, index - 1)">前移</button>
                        <button v-if="index < gallery.length - 1" type="button" class="text-link" @click="movePhoto(index, index + 1)">后移</button>
                        <button type="button" class="text-link gallery-remove" :disabled="galleryBase.length > 0 && gallery.length === 1" @click="removePhoto(index)">移除</button>
                      </div>
                    </div>
                  </li>
                </ul>
                <div class="upload-control">
                  <label v-if="gallery.length < GALLERY_LIMIT" class="file-picker">
                    <input class="sr-only" type="file" :accept="IMAGE_ACCEPT" multiple
                      aria-label="选择商品图片" aria-describedby="product-image-hint" @change="selectImages" />
                    <span class="outline-button">添加图片</span>
                  </label>
                  <span id="product-image-hint" class="upload-hint">JPG、PNG 或 WebP，每张不超过 8 MB。</span>
                </div>
                <p v-if="imageError" class="upload-error" role="alert">{{ imageError }}</p>
                <p v-if="editingId && galleryBase.length && gallery.length === 1" class="upload-hint">更换唯一一张主图时，请先添加新图。</p>
              </div>
              <label class="form-field form-field--wide"><span>商品介绍</span><textarea v-model="form.description" rows="3" maxlength="5000" placeholder="介绍产地、口感与配送特色" /></label>
            </div>
          </fieldset>

          <div v-if="history.length" class="product-audit-history">
            <strong>商品操作历史</strong>
            <p v-for="event in history" :key="event.id">{{ new Date(event.created_at).toLocaleString('zh-CN') }} · {{ eventLabels[event.action] || event.action }}<span v-if="event.note"> · {{ event.note }}</span></p>
          </div>
        </div>

        <footer class="drawer-footer">
          <p v-if="formError" class="alert-error" role="alert">{{ formError }}</p>
          <div class="drawer-footer-content">
            <small>{{ editingId ? '修改已审核的商品资料可能需要重新审核。' : '保存为草稿，提交审核通过后可上架。' }}</small>
            <div class="modal-actions">
              <button class="outline-button" type="button" :disabled="saving" @click="productDialog?.close()">取消</button>
              <button class="primary-button" type="submit" :disabled="saving">{{ saving ? '保存中…' : '保存商品' }}</button>
            </div>
          </div>
        </footer>
      </form>
    </dialog>
    <ActionConfirmDialog ref="confirmDialog" />
  </main>
</template>

<style scoped>
.product-workspace .product-status-navigation { margin-bottom: -7px; }
.product-status-navigation .status-strip-group { padding-inline: 0; gap: 17px; }
.product-status-navigation .status-strip-group button { padding-inline: 10px; }
.product-workspace .listing-panel .product-filters { padding-block: 14px; align-items: center; }
.product-workspace .listing-panel .product-table thead th { background: #f8f8fa; }

.product-heading-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
.product-filters { margin: 13px 16px; }
.product-filters .filter-search { flex: 0 1 305px; }
.reset-filters { white-space: nowrap; }
.listing-panel .data-table th, .listing-panel .data-table td { padding: 9px 10px; }
.product-table .row-actions { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: center; }
.product-name-line { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.sku-count-badge { display: inline-flex; align-items: center; padding: 1px 7px; border-radius: 999px; background: #fff1f2; border: 1px solid #fecdd3; color: #dc2430; font-size: 11px; font-weight: 600; white-space: nowrap; }
.presale-badge { display: inline-flex; align-items: center; padding: 1px 7px; border-radius: 999px; background: #fef3c7; border: 1px solid #fde68a; color: #92400e; font-size: 11px; font-weight: 600; white-space: nowrap; }
.presale-toggle { display: flex; align-items: center; gap: 8px; font-size: 13px; font-weight: 600; color: #1f2937; cursor: pointer; }
.presale-toggle input { width: 16px; height: 16px; accent-color: #dc2430; }
.product-identification .table-product :deep(.product-visual) { width: 42px; height: 42px; border-radius: 7px; }
.product-identification .table-product :deep(.product-visual span) { font-size: 24px; }
.product-identification .table-product > div:last-child { min-width: 0; }
.product-identification .table-product :is(strong, small) { white-space: normal; overflow-wrap: anywhere; }
.product-category .category-chip { background: #f3f4f7; color: #525460; }
.product-price, .product-stock { font-variant-numeric: tabular-nums; }
.product-unit { display: block; margin-top: 2px; font-size: 11px; color: var(--muted); }
.low-stock { display: inline-block; margin-left: 6px; border-radius: 999px; padding: 2px 7px; color: #b45309; background: #fff6e5; font-size: 11px; font-weight: 650; }
.mobile-label { display: none; }
.product-drawer {
  position: fixed;
  inset: 0 0 0 auto;
  margin: 0;
  padding: 0;
  width: min(100%, 550px);
  height: 100dvh;
  max-width: none;
  max-height: none;
  border: 0;
  border-left: 1px solid var(--border);
  background: #fff;
  color: var(--ink);
  overflow: hidden;
}
.product-drawer::backdrop { background: #1415198c; }
.drawer-form { display: flex; flex-direction: column; height: 100%; }
.drawer-form .modal-heading { padding: 15px 22px; background: #fff; }
.drawer-form .modal-close { display: grid; place-items: center; border-radius: 6px; }
.drawer-content { min-height: 0; flex: 1; overflow-y: auto; overscroll-behavior: contain; padding: 17px 22px 22px; background: #f5f5f7; }
.drawer-section { min-width: 0; margin: 0 0 13px; padding: 5px 14px 15px; border: 1px solid var(--border); border-radius: 12px; background: #ffffff; }
.drawer-section legend { padding: 0 6px; font-size: 14px; font-weight: 740; }
.drawer-section .form-grid { gap: 12px; }
.drawer-section .form-field { gap: 5px; }
.drawer-section .form-field span { font-size: 12px; }
.drawer-section .form-field :is(input, select) { min-height: 38px; padding: 7px 10px; }
.upload-field { min-width: 0; padding: 10px 12px; border: 1px dashed #f7c6ca; border-radius: 10px; background: #fff9fa; }
.upload-control { display: flex; align-items: center; gap: 8px; min-width: 0; }
.file-picker { position: relative; flex: none; }
.file-picker .outline-button { cursor: pointer; }
.file-picker:focus-within .outline-button { outline: 2px solid var(--focus); outline-offset: 2px; }
.file-picker:has(input:disabled) .outline-button { opacity: .55; cursor: not-allowed; }
.upload-hint { display: flex; align-items: center; gap: 5px; margin-top: 6px; color: var(--muted); font-size: 12px; }
.upload-hint svg { flex: none; }
.upload-error { margin: 6px 0 0; color: #9b3535; font-size: 12px; }
.gallery-heading { display: flex; justify-content: space-between; align-items: center; gap: 9px; font-size: 13px; margin-bottom: 8px; }
.gallery-heading span { color: var(--muted); font-size: 12px; }
.gallery-list { list-style: none; margin: 0 0 8px; padding: 0; display: grid; gap: 5px; }
.gallery-row { display: flex; align-items: center; gap: 9px; padding: 5px; border-radius: 6px; background: #fff; border: 1px solid var(--border); }
.gallery-row :is(img, .gallery-placeholder) { width: 56px; height: 45px; flex: none; object-fit: cover; border-radius: 4px; background: var(--merchant-accent-soft); }
.gallery-placeholder { display: grid; place-items: center; }
.gallery-meta { min-width: 0; font-size: 12px; }
.gallery-actions { display: flex; flex-wrap: wrap; gap: 3px 9px; margin-top: 4px; }
.gallery-actions button { margin: 0; padding: 0; background: none; border: none; }
.gallery-actions .gallery-remove { color: #944b41; }
.gallery-actions button:disabled { opacity: .55; }
.product-audit-history { padding: 12px 16px; border-radius: 10px; background: #f8f8fa; color: var(--ink); }
.product-audit-history p { margin: 5px 0 0; font-size: 12px; }
.drawer-footer { flex: none; padding: 10px 22px max(10px, env(safe-area-inset-bottom)); border-top: 1px solid var(--border); background: #fff; }
.drawer-footer-content { display: flex; flex-wrap: wrap; align-items: center; gap: 7px 12px; }
.drawer-footer small { color: var(--muted); font-size: 12px; }
.drawer-footer .modal-actions { margin: 0 0 0 auto; }
.drawer-footer .alert-error { margin: 0 0 8px; overflow-wrap: anywhere; }
.review-note { display: block; max-width: 160px; color: #b15a40; overflow-wrap: anywhere; margin-top: 4px; }
@media (max-width: 900px) {
  .product-filters .filter-search { flex-basis: 100%; }
  .product-filters { margin-inline: 11px; }
  .product-filters .select-wrap { flex: 1; min-width: 0; }
  .product-filters select { width: 100%; padding-right: 16px; max-width: none; }
  .product-table, .product-table tbody, .product-table .list-state-row, .product-table .list-state-row td { display: block; }
  .product-table { white-space: normal; }
  .product-table tbody { padding: 0 11px; }
  .product-table thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .product-table .product-row {
    display: grid;
    grid-template-columns: repeat(3,minmax(0,1fr));
    align-items: center;
    gap: 3px 7px;
    padding: 9px 10px 5px;
    margin-bottom: 8px;
    border: 1px solid var(--border);
    border-radius: 8px;
  }
  .product-table .product-row td { padding: 1px 0; border: 0; min-width: 0; }
  .product-table .product-identification { grid-column: 1 / -1; grid-row: 1; }
  .product-table .table-product { min-width: 0; margin-bottom: 3px; }
  .product-table .product-price { grid-column: 1; grid-row: 2; }
  .product-table .product-stock { grid-column: 2 / -1; grid-row: 2; justify-self: end; }
  .product-table .product-category { grid-column: 1; grid-row: 3; }
  .product-table .product-state { grid-column: 2; grid-row: 3; }
  .product-table .product-review { grid-column: 3; grid-row: 3; justify-self: end; }
  .product-table .product-actions { grid-column: 1 / -1; border-top: 1px solid var(--border); margin-top: 4px; }
  .product-actions .row-actions { min-width: 0; flex-wrap: wrap; justify-content: flex-end; }
  .product-actions .row-actions button { min-height: 34px; padding-inline: 9px; }
  .mobile-label { display: inline; color: var(--muted); }
  .product-unit { display: inline; margin-left: 5px; }
}
@media (max-width: 550px) {
  .status-strip-group { gap: 8px; padding-inline: 10px; }
  .drawer-form .modal-heading, .drawer-content, .drawer-footer { padding-inline: 13px; }
  .drawer-section { padding-inline: 10px; }
  .drawer-section .form-grid { grid-template-columns: 1fr; }
}
</style>
