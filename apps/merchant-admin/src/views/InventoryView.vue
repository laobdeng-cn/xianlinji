<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { merchantApi, type MerchantProduct, type Movement } from '../api/merchant'
import AppIcon from '../components/AppIcon.vue'
import ProductVisual from '../components/ProductVisual.vue'

const products = ref<MerchantProduct[]>([])
const loading = ref(true)
const error = ref('')
const notice = ref('')
const keyword = ref('')
const selectedId = ref('')
const direction = ref<'in' | 'out'>('in')
const quantity = ref(1)
const reason = ref('')
const saving = ref(false)
const movements = ref<Movement[]>([])
const loadingMovements = ref(false)
const pendingRequestId = ref('')

const filtered = computed(() => products.value.filter((product) => product.name.includes(keyword.value.trim())))
const selected = computed(() => products.value.find((product) => product.id === selectedId.value) ?? null)

watch([selectedId, direction, quantity, reason], () => { pendingRequestId.value = ''; error.value = '' })
watch(selectedId, async (id) => {
  movements.value = []
  if (!id) return
  loadingMovements.value = true
  try { movements.value = (await merchantApi.movements(id)).items }
  catch (reason) { error.value = reason instanceof Error ? reason.message : '库存流水加载失败。' }
  finally { loadingMovements.value = false }
})

async function load() {
  loading.value = true
  error.value = ''
  try {
    products.value = (await merchantApi.products()).items
    if (!products.value.some((item) => item.id === selectedId.value)) selectedId.value = products.value[0]?.id || ''
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '无法加载库存数据。' }
  finally { loading.value = false }
}

async function saveMovement() {
  if (!selected.value) return
  if (!Number.isInteger(quantity.value) || quantity.value <= 0) { error.value = '请输入大于 0 的整数数量。'; return }
  if (reason.value.trim().length < 3) { error.value = '请填写至少 3 个字符的调整原因。'; return }
  if (direction.value === 'out' && quantity.value > selected.value.stock_quantity) { error.value = '出库数量不能超过当前库存。'; return }
  saving.value = true
  error.value = ''
  notice.value = ''
  const itemId = selected.value.id
  if (!pendingRequestId.value) pendingRequestId.value = crypto.randomUUID()
  try {
    const movement = await merchantApi.adjustStock(itemId, { request_id: pendingRequestId.value, delta: direction.value === 'in' ? quantity.value : -quantity.value, reason: reason.value.trim() })
    const item = products.value.find((product) => product.id === itemId)
    if (item) item.stock_quantity = movement.quantity_after
    movements.value = (await merchantApi.movements(itemId)).items
    notice.value = `库存已更新为 ${movement.quantity_after} 件，流水已记录。`
    pendingRequestId.value = ''
    reason.value = ''
    quantity.value = 1
  } catch (cause) { error.value = cause instanceof Error ? cause.message : '库存调整失败，可重试。' }
  finally { saving.value = false }
}

onMounted(load)
</script>

<template>
  <div class="page-flow"><div class="page-heading"><div><span class="eyebrow">INVENTORY · 库存中心</span><h1>库存管理</h1><p>查看商品余量，记录每一笔入库与出库。</p></div><button class="outline-button" type="button" @click="load"><AppIcon name="refresh" :size="17" />刷新库存</button></div>
    <div class="page-explainer"><AppIcon name="info" :size="19" /><span>库存调整使用独立的管理接口，记录操作原因和前后数量；重复请求不会再次扣减。实际售卖订单扣库将在订单系统上线后接入。</span></div>
    <div v-if="error" class="alert-error"><AppIcon name="info" :size="18" /><span>{{ error }}</span></div>
    <div v-if="notice" class="success-notice"><AppIcon name="check" :size="18" />{{ notice }}</div>
    <div class="inventory-layout"><section class="panel"><div class="panel-header"><div><span class="section-kicker">PRODUCT STOCK</span><h3>商品库存 <small>{{ products.length }} 件商品</small></h3></div></div><label class="filter-search inventory-filter"><AppIcon name="search" :size="18" /><input v-model="keyword" type="search" placeholder="搜索商品名称" /></label><div v-if="loading" class="state-placeholder">正在加载库存...</div><div v-else-if="filtered.length === 0" class="state-placeholder">暂无符合条件的商品。</div><div v-for="item in filtered" v-else :key="item.id" class="inventory-product" :class="{ 'inventory-product--active': item.id === selectedId }" role="button" tabindex="0" @click="selectedId = item.id" @keydown.enter="selectedId = item.id"><ProductVisual :name="item.name" :image-url="item.image_url" /><div class="inventory-product-name"><strong>{{ item.name }}</strong><small>SKU {{ item.sku }}</small></div><div class="inventory-product-quantity" :class="{ 'stock-low': item.stock_quantity <= 10 }"><strong>{{ item.stock_quantity }}</strong><small>件</small></div></div></section>
      <div class="inventory-main"><section class="panel inventory-adjust-panel"><div class="panel-header"><div><span class="section-kicker">STOCK ADJUSTMENT</span><h3>库存调整</h3></div></div><div v-if="selected" class="inventory-adjust-body"><div class="stock-summary"><div><span>正在调整</span><strong>{{ selected.name }}</strong><small>{{ selected.unit }} · {{ selected.sku }}</small></div><div class="stock-summary-current"><span>当前库存</span><strong>{{ selected.stock_quantity }} <small>件</small></strong></div></div><div class="inventory-direction"><button type="button" :class="{ selected: direction === 'in' }" @click="direction = 'in'">＋ 入库</button><button type="button" :class="{ selected: direction === 'out' }" @click="direction = 'out'">－ 出库</button></div><form @submit.prevent="saveMovement"><div class="form-grid"><label class="form-field"><span>变动数量 *</span><input v-model.number="quantity" type="number" min="1" step="1" required /></label><label class="form-field"><span>调整原因 *</span><input v-model="reason" maxlength="160" required placeholder="例如：今日采收入库" /></label></div><button class="primary-button inventory-submit" type="submit" :disabled="saving">{{ saving ? '提交中...' : '确认库存调整' }}<AppIcon name="arrow" :size="17" /></button></form></div><div v-else class="state-placeholder">请选择左侧商品。</div></section>
      <section class="panel"><div class="panel-header"><div><span class="section-kicker">STOCK HISTORY</span><h3>库存流水</h3></div></div><div v-if="loadingMovements" class="state-placeholder">正在加载流水...</div><div v-else-if="!movements.length" class="state-placeholder">暂无库存调整记录。</div><div v-else class="movement-list"><div v-for="movement in movements" :key="movement.id" class="movement-row"><span class="movement-sign" :class="movement.delta > 0 ? 'movement-sign--in' : 'movement-sign--out'">{{ movement.delta > 0 ? '+' : '−' }}</span><div><strong>{{ movement.reason }}</strong><small>{{ new Date(movement.created_at).toLocaleString('zh-CN') }} · {{ movement.quantity_before }} → {{ movement.quantity_after }} 件</small></div><b :class="movement.delta > 0 ? 'stock-normal' : 'stock-low'">{{ movement.delta > 0 ? '+' : '' }}{{ movement.delta }}</b></div></div></section></div>
    </div><p class="page-footnote">每笔库存变更均写入数据库的 inventory_movements 审计表；请勿在生产环境直接修改商品库存字段。</p>
  </div>
</template>
