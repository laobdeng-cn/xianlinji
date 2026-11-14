<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, RouterLink } from 'vue-router'
import { catalogApi, money, type Category } from '../api/catalog'
import { merchantApi, merchantSession, type MerchantProduct, type MerchantStore, type ProductCreate, type ProductStatus } from '../api/merchant'
import AppIcon from '../components/AppIcon.vue'
import ProductVisual from '../components/ProductVisual.vue'

const route = useRoute()
const loading = ref(true)
const error = ref('')
const notice = ref('')
const products = ref<MerchantProduct[]>([])
const categories = ref<Category[]>([])
const stores = ref<MerchantStore[]>([])
const searchTerm = ref(typeof route.query.q === 'string' ? route.query.q : '')
const selectedCategory = ref('')
const selectedStatus = ref('all')
const page = ref(1)
const pageSize = 8
const categoryNames = computed(() => new Map(categories.value.map((category) => [category.id, category.name])))
const storeNames = computed(() => new Map(stores.value.map((store) => [store.id, store.name])))
const filtered = computed(() => products.value.filter((item) => {
  if (searchTerm.value.trim() && !item.name.toLowerCase().includes(searchTerm.value.trim().toLowerCase())) return false
  if (selectedCategory.value && item.category_id !== selectedCategory.value) return false
  if (selectedStatus.value !== 'all' && item.status !== selectedStatus.value) return false
  return true
}))
const pageCount = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize)))
const visible = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
watch([searchTerm, selectedCategory, selectedStatus], () => { page.value = 1 })
watch(() => route.query.q, (query) => { searchTerm.value = typeof query === 'string' ? query : '' })

const modalOpen = ref(false)
const editingId = ref('')
const saving = ref(false)
const formError = ref('')
const busyId = ref('')

const blankForm = (): ProductCreate => ({
  store_id: stores.value[0]?.id || '', category_id: categories.value[0]?.id || '',
  sku: '', name: '', description: null, unit: '500g', price: '0.00', list_price: null,
  stock_quantity: 0, origin_place: null, image_url: null, status: 'draft',
})
const form = ref<ProductCreate>(blankForm())

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [productData, categoryData, profile] = await Promise.all([
      merchantApi.products(), catalogApi.categories(), merchantApi.me(),
    ])
    products.value = productData.items
    categories.value = categoryData
    stores.value = profile.stores
    merchantSession.profile = profile
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '无法加载商家商品。' }
  finally { loading.value = false }
}

function openCreate() {
  editingId.value = ''
  formError.value = ''
  form.value = blankForm()
  modalOpen.value = true
  void nextTick(() => document.getElementById('product-name')?.focus())
}

function openEdit(item: MerchantProduct) {
  editingId.value = item.id
  formError.value = ''
  form.value = {
    store_id: item.store_id, category_id: item.category_id, sku: item.sku,
    name: item.name, description: item.description, unit: item.unit,
    price: item.price, list_price: item.list_price, stock_quantity: item.stock_quantity,
    origin_place: item.origin_place, image_url: item.image_url, status: item.status,
  }
  modalOpen.value = true
  void nextTick(() => document.getElementById('product-name')?.focus())
}

async function save() {
  formError.value = ''
  if (!form.value.store_id || !form.value.category_id) { formError.value = '请先选择店铺和商品分类。'; return }
  if (!form.value.name.trim() || !form.value.sku.trim()) { formError.value = '商品名称和 SKU 不能为空。'; return }
  saving.value = true
  try {
    const data: ProductCreate = {
      ...form.value, sku: form.value.sku.trim(), name: form.value.name.trim(), unit: form.value.unit.trim(),
      list_price: form.value.list_price === '' ? null : form.value.list_price,
      origin_place: form.value.origin_place?.trim() || null,
      description: form.value.description?.trim() || null,
      image_url: form.value.image_url?.trim() || null,
    }
    if (editingId.value) {
      const { store_id: _storeId, stock_quantity: _stock, ...changes } = data
      await merchantApi.updateProduct(editingId.value, changes)
      notice.value = '商品信息已更新。'
    } else {
      await merchantApi.createProduct(data)
      notice.value = '新商品已创建，可在列表中查看。'
    }
    modalOpen.value = false
    await load()
  } catch (reason) { formError.value = reason instanceof Error ? reason.message : '保存失败，请重试。' }
  finally { saving.value = false }
}

async function toggleStatus(item: MerchantProduct) {
  busyId.value = item.id
  error.value = ''
  try {
    const next: ProductStatus = item.status === 'on_sale' ? 'off_sale' : 'on_sale'
    await merchantApi.updateProduct(item.id, { status: next })
    notice.value = next === 'on_sale' ? '商品已上架。' : '商品已下架。'
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '状态修改失败。' }
  finally { busyId.value = '' }
}

async function remove(item: MerchantProduct) {
  if (!window.confirm(`确定删除「${item.name}」吗？\n删除后商品不再显示，库存记录将被保留。`)) return
  busyId.value = item.id
  error.value = ''
  try {
    await merchantApi.deleteProduct(item.id)
    notice.value = '商品已删除（历史记录仍保留）。'
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '删除失败。' }
  finally { busyId.value = '' }
}

onMounted(load)
</script>

<template>
  <div class="page-flow"><div class="page-heading"><div><span class="eyebrow">PRODUCTS · 商品中心</span><h1>商品管理</h1><p>管理商品资料、上架状态与售价，库存调整前往库存中心。</p></div><button class="primary-button" type="button" :disabled="loading || !stores.length" @click="openCreate">＋ 新增商品</button></div>
    <div v-if="merchantSession.profile && merchantSession.profile.qualification_status !== 'approved'" class="qualification-callout"><strong>资质审核完成后方可上架</strong><p>你可以先添加草稿商品、维护库存。<RouterLink to="/qualification" class="text-link">立即申请商家资质认证 →</RouterLink></p></div>
    <div v-if="error" class="alert-error"><AppIcon name="info" :size="19" /><span>{{ error }}</span><button @click="load">重试</button></div><div v-if="notice" class="success-notice"><AppIcon name="check" :size="18" />{{ notice }}</div>
    <section class="panel listing-panel"><div class="listing-header"><div><span class="section-kicker">PRODUCT CATALOG</span><h3>商品列表 <span class="count-label">{{ loading ? '…' : products.length }}</span></h3></div><button class="outline-button" type="button" :disabled="loading" @click="load"><AppIcon name="refresh" :size="17" />刷新数据</button></div>
      <div class="filter-bar"><label class="filter-search"><AppIcon name="search" :size="18" /><input v-model="searchTerm" type="search" placeholder="搜索商品名称" /></label><label class="select-wrap"><span class="sr-only">商品分类</span><select v-model="selectedCategory"><option value="">全部商品分类</option><option v-for="category in categories" :key="category.id" :value="category.id">{{ category.name }}</option></select></label><label class="select-wrap"><span class="sr-only">商品状态</span><select v-model="selectedStatus"><option value="all">全部商品状态</option><option value="draft">草稿</option><option value="on_sale">在售</option><option value="off_sale">已下架</option></select></label></div>
      <div class="table-scroller"><table class="data-table"><thead><tr><th>商品信息</th><th>所属分类</th><th>售价</th><th>库存</th><th>状态</th><th>操作</th></tr></thead><tbody><tr v-for="item in visible" :key="item.id"><td><div class="table-product"><ProductVisual :name="item.name" :image-url="item.image_url" /><div><strong>{{ item.name }}</strong><small>{{ storeNames.get(item.store_id) }} · {{ item.sku }}</small></div></div></td><td><span class="category-chip">{{ categoryNames.get(item.category_id) || '未分类' }}</span></td><td><strong class="table-price">{{ money(item.price) }}</strong><small v-if="item.list_price" class="list-price">{{ money(item.list_price) }}</small></td><td><span :class="item.stock_quantity <= 10 ? 'stock-low' : 'stock-normal'">{{ item.stock_quantity }} 件</span></td><td><span class="status-pill" :class="{ 'status-pill--muted': item.status !== 'on_sale' }"><span />{{ item.status === 'on_sale' ? '在售' : item.status === 'draft' ? '草稿' : '已下架' }}</span></td><td><div class="row-actions"><button :disabled="busyId === item.id" @click="openEdit(item)">编辑</button><button :disabled="busyId === item.id" @click="toggleStatus(item)">{{ item.status === 'on_sale' ? '下架' : '上架' }}</button><button :disabled="busyId === item.id || item.status === 'on_sale'" class="action-danger" :title="item.status === 'on_sale' ? '先下架再删除' : '删除商品'" @click="remove(item)">删除</button></div></td></tr><tr v-if="loading"><td colspan="6" class="table-empty">正在加载商家商品...</td></tr><tr v-else-if="visible.length === 0"><td colspan="6" class="table-empty">暂无符合条件的商品。</td></tr></tbody></table></div>
      <div class="table-footer"><span>共 {{ filtered.length }} 件 · 第 {{ page }} / {{ pageCount }} 页</span><div class="page-actions"><button :disabled="page <= 1" @click="page--">上一页</button><button :disabled="page >= pageCount" @click="page++">下一页</button></div></div>
    </section><p class="page-footnote">商品删除为软删除，可保留历史库存流水；库存变化仅能通过 <RouterLink to="/inventory" class="text-link">库存管理</RouterLink> 操作。</p>

    <div v-if="modalOpen" class="modal-backdrop" role="presentation" @click.self="modalOpen = false"><section class="product-modal" role="dialog" aria-modal="true" aria-labelledby="product-modal-title"><div class="modal-heading"><div><span class="section-kicker">MERCHANT PRODUCT</span><h2 id="product-modal-title">{{ editingId ? '编辑商品' : '新增商品' }}</h2></div><button type="button" class="modal-close" aria-label="关闭" @click="modalOpen = false">✕</button></div><form class="product-form" @submit.prevent="save"><div class="form-grid"><label class="form-field"><span>所属店铺 *</span><select v-model="form.store_id" :disabled="!!editingId" required><option value="" disabled>请选择店铺</option><option v-for="store in stores" :key="store.id" :value="store.id">{{ store.name }}</option></select></label><label class="form-field"><span>商品分类 *</span><select v-model="form.category_id" required><option v-for="category in categories" :key="category.id" :value="category.id">{{ category.name }}</option></select></label><label class="form-field"><span>商品名称 *</span><input id="product-name" v-model="form.name" maxlength="150" required placeholder="例如：有机小白菜" /></label><label class="form-field"><span>SKU 编号 *</span><input v-model="form.sku" maxlength="64" required placeholder="例如：QH-BOKCHOY-500G" /></label><label class="form-field"><span>销售价格（元）*</span><input v-model="form.price" type="number" min="0" step="0.01" required /></label><label class="form-field"><span>划线价格（元）</span><input v-model="form.list_price" type="number" min="0" step="0.01" placeholder="选填" /></label><label class="form-field"><span>销售规格 *</span><input v-model="form.unit" maxlength="32" required placeholder="例如：500g" /></label><label class="form-field"><span>商品状态</span><select v-model="form.status"><option value="draft">草稿</option><option value="on_sale">在售</option><option value="off_sale">已下架</option></select></label><label v-if="!editingId" class="form-field"><span>初始库存（件）</span><input v-model.number="form.stock_quantity" type="number" min="0" step="1" /></label><label class="form-field"><span>产地</span><input v-model="form.origin_place" maxlength="150" placeholder="例如：重庆渝北" /></label><label class="form-field form-field--wide"><span>图片 URL</span><input v-model="form.image_url" placeholder="可选：HTTPS 商品图片地址" /></label><label class="form-field form-field--wide"><span>商品介绍</span><textarea v-model="form.description" rows="3" maxlength="5000" placeholder="介绍产地、口感与配送特色" /></label></div><div v-if="editingId" class="form-tip"><AppIcon name="info" :size="17" />编辑时不允许直接改库存，请使用库存管理记录流水。</div><p v-if="formError" class="login-error" role="alert">{{ formError }}</p><div class="modal-actions"><button class="outline-button" type="button" @click="modalOpen = false">取消</button><button class="primary-button" type="submit" :disabled="saving">{{ saving ? '保存中...' : '保存商品' }}</button></div></form></section></div>
  </div>
</template>
