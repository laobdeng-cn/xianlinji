<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { merchantApi, type MerchantProduct, type Movement } from '../api/merchant'
import type { ProductSpec } from '../api/catalog'
import AppIcon from '../components/AppIcon.vue'
import ProductVisual from '../components/ProductVisual.vue'

const products = ref<MerchantProduct[]>([])
const loading = ref(true)
const error = ref('')
const adjustmentError = ref('')
const notice = ref('')
const keyword = ref('')
const selectedId = ref('')
const direction = ref<'in' | 'out'>('in')
const quantity = ref(1)
const reason = ref('')
const saving = ref(false)
const movements = ref<Movement[]>([])
const loadingMovements = ref(false)
const movementsError = ref('')
const specs = ref<ProductSpec[]>([])
const loadingSpecs = ref(false)
const selectedSpecId = ref('')
const pendingRequestId = ref('')
let movementRequest = 0
let specRequest = 0

const filtered = computed(() => {
  const query = keyword.value.trim().toLowerCase()
  return products.value.filter(product => product.name.toLowerCase().includes(query) || product.sku.toLowerCase().includes(query))
})
const selected = computed(() => products.value.find((product) => product.id === selectedId.value) ?? null)
const activeSpecs = computed(() => specs.value.filter(s => s.is_active))
const selectedSpec = computed(() => activeSpecs.value.find(s => s.id === selectedSpecId.value) ?? null)

watch([selectedId, selectedSpecId, direction, quantity, reason], () => { pendingRequestId.value = ''; adjustmentError.value = '' })
watch(selectedId, (id) => {
  movements.value = []
  specs.value = []
  selectedSpecId.value = ''
  void loadMovements(id)
  void loadSpecs(id)
})

async function loadSpecs(id = selectedId.value) {
  const request = ++specRequest
  loadingSpecs.value = Boolean(id)
  if (!id) return
  try {
    const list = await merchantApi.productSpecs(id)
    if (request === specRequest) {
      specs.value = list
      const active = list.filter(s => s.is_active)
      if (active.length && !active.some(s => s.id === selectedSpecId.value)) {
        selectedSpecId.value = (active.find(s => s.is_default) ?? active[0])!.id
      }
    }
  } catch {
    if (request === specRequest) specs.value = []
  } finally {
    if (request === specRequest) loadingSpecs.value = false
  }
}

async function loadMovements(id = selectedId.value) {
  const request = ++movementRequest
  movementsError.value = ''
  loadingMovements.value = Boolean(id)
  if (!id) return
  try {
    const result = await merchantApi.movements(id)
    if (request === movementRequest) movements.value = result.items
  } catch (reason) {
    if (request === movementRequest) movementsError.value = reason instanceof Error ? reason.message : '库存流水加载失败。'
  } finally {
    if (request === movementRequest) loadingMovements.value = false
  }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    products.value = (await merchantApi.products()).items
    if (products.value.some(item => item.id === selectedId.value)) {
      void loadMovements()
      void loadSpecs()
    } else {
      selectedId.value = products.value[0]?.id || ''
    }
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '无法加载库存数据。' }
  finally { loading.value = false }
}

async function saveMovement() {
  if (!selected.value || saving.value || loading.value || loadingSpecs.value) return
  if (!Number.isInteger(quantity.value) || quantity.value <= 0) { adjustmentError.value = '请输入大于 0 的整数数量。'; return }
  if (reason.value.trim().length < 3) { adjustmentError.value = '请填写至少 3 个字符的调整原因。'; return }
  if (activeSpecs.value.length > 0 && !selectedSpec.value) {
    adjustmentError.value = '该商品已启用多规格，请先选择要调整的具体规格。'
    return
  }
  const availableStock = selectedSpec.value ? selectedSpec.value.stock_quantity : selected.value.stock_quantity
  if (direction.value === 'out' && quantity.value > availableStock) {
    adjustmentError.value = selectedSpec.value
      ? `规格【${selectedSpec.value.label}】出库数量不能超过当前库存（${availableStock} 件）。`
      : '出库数量不能超过当前库存。'
    return
  }
  saving.value = true
  adjustmentError.value = ''
  notice.value = ''
  const itemId = selected.value.id
  const specId = selectedSpec.value?.id
  if (!pendingRequestId.value) pendingRequestId.value = crypto.randomUUID()
  try {
    const movement = await merchantApi.adjustStock(itemId, {
      request_id: pendingRequestId.value,
      ...(specId ? { spec_id: specId } : {}),
      delta: direction.value === 'in' ? quantity.value : -quantity.value,
      reason: reason.value.trim(),
    })
    const item = products.value.find((product) => product.id === itemId)
    if (item) item.stock_quantity = movement.quantity_after
    notice.value = selectedSpec.value
      ? `规格【${selectedSpec.value.label}】已调整，商品总库存更新为 ${movement.quantity_after} 件。`
      : `库存已更新为 ${movement.quantity_after} 件。`
    pendingRequestId.value = ''
    reason.value = ''
    quantity.value = 1
    void loadMovements(itemId)
    if (specId) void loadSpecs(itemId)
  } catch (cause) { adjustmentError.value = cause instanceof Error ? cause.message : '库存调整失败，可重试。' }
  finally { saving.value = false }
}

onMounted(load)
</script>

<template>
  <div class="page-flow inventory-page">
    <header class="page-heading">
      <div><h1>库存管理</h1><p>查看商品余量，登记入库与出库。</p></div>
      <button class="outline-button" type="button" :disabled="loading || saving" @click="load"><AppIcon name="refresh" :size="16" />刷新库存</button>
    </header>
    <div v-if="error" class="alert-error" role="alert"><AppIcon name="info" :size="18" /><span>{{ error }}</span></div>
    <div v-if="notice" class="success-notice" role="status"><AppIcon name="check" :size="18" />{{ notice }}</div>
    <div class="inventory-layout">
      <section class="panel stock-catalog" aria-labelledby="stock-catalog-title">
        <header class="panel-header"><h3 id="stock-catalog-title">商品库存 <small v-if="!loading">{{ filtered.length }} 件商品</small></h3></header>
        <label class="filter-search inventory-filter"><AppIcon name="search" :size="17" /><input v-model="keyword" type="search" aria-label="搜索库存商品" placeholder="搜索商品名称或 SKU" /></label>
        <div v-if="loading" class="state-placeholder">正在加载库存…</div>
        <div v-else-if="!filtered.length" class="state-placeholder">暂无符合条件的商品。</div>
        <div v-else class="stock-catalog-list">
          <div class="stock-list-head"><span>商品信息</span><span>当前库存</span><span>库存状态</span></div>
          <button v-for="item in filtered" :key="item.id" class="inventory-product" type="button"
            :aria-pressed="item.id === selectedId" :disabled="saving" @click="selectedId = item.id">
            <ProductVisual :name="item.name" :image-url="item.image_url" />
            <span class="inventory-product-name"><strong>{{ item.name }}</strong><small>SKU {{ item.sku }}</small></span>
            <span class="inventory-product-quantity" :class="{ 'stock-low': item.stock_quantity <= 10 }">
              <strong>{{ item.stock_quantity }}</strong><small>件</small>
            </span>
            <span class="stock-chip" :class="{ low: item.stock_quantity <= 10 }">{{ item.stock_quantity === 0 ? '缺货' : item.stock_quantity <= 10 ? '偏低' : '充足' }}</span>
          </button>
        </div>
      </section>

      <div class="inventory-main">
        <section class="panel inventory-adjust-panel" aria-labelledby="stock-adjust-title">
          <header class="panel-header"><h3 id="stock-adjust-title">库存调整</h3></header>
          <div v-if="selected" class="inventory-adjust-body">
            <div class="stock-summary">
              <div><strong>{{ selected.name }}</strong><small>{{ selected.unit }} · {{ selected.sku }}</small></div>
              <div class="stock-summary-current"><span>当前库存</span><strong>{{ selected.stock_quantity }} <small>件</small></strong></div>
            </div>
            <div class="inventory-direction" role="group" aria-label="库存调整类型">
              <button type="button" :class="{ selected: direction === 'in' }" :aria-pressed="direction === 'in'" :disabled="saving" @click="direction = 'in'">＋ 入库</button>
              <button type="button" :class="{ selected: direction === 'out' }" :aria-pressed="direction === 'out'" :disabled="saving" @click="direction = 'out'">－ 出库</button>
            </div>
            <form @submit.prevent="saveMovement">
              <div v-if="activeSpecs.length" class="form-field" style="margin-bottom: 12px;">
                <span>调整规格 *（多规格商品按 SKU 核算并自动汇总总库存）</span>
                <select v-model="selectedSpecId" required :disabled="saving || loadingSpecs">
                  <option v-for="sp in activeSpecs" :key="sp.id" :value="sp.id">
                    {{ sp.label }}（当前库存 {{ sp.stock_quantity }} {{ sp.unit }}）
                  </option>
                </select>
              </div>
              <div class="form-grid">
                <label class="form-field"><span>变动数量 *</span><input v-model.number="quantity" type="number" min="1" step="1" required :disabled="saving" /></label>
                <label class="form-field"><span>调整原因 *</span><input v-model="reason" maxlength="160" required placeholder="例如：今日采收入库" :disabled="saving" /></label>
              </div>
              <p v-if="adjustmentError" class="alert-error" role="alert">{{ adjustmentError }}</p>
              <button class="primary-button inventory-submit" type="submit" :disabled="saving || loading">{{ saving ? '提交中…' : '确认库存调整' }}</button>
            </form>
          </div>
          <div v-else class="state-placeholder">请选择需要调整的商品。</div>
        </section>
        <section class="panel" aria-labelledby="stock-history-title">
          <header class="panel-header"><h3 id="stock-history-title">库存流水</h3><small v-if="selected" class="stock-history-product">{{ selected.name }}</small></header>
          <div v-if="loadingMovements" class="state-placeholder" role="status">正在加载流水…</div>
          <div v-else-if="movementsError" class="workspace-list-state" role="alert">
            <strong>流水加载失败</strong><p>{{ movementsError }}</p>
            <button class="outline-button" type="button" @click="loadMovements()">重新加载</button>
          </div>
          <div v-else-if="!movements.length" class="state-placeholder">{{ selected ? '该商品暂无库存调整记录。' : '请选择商品查看库存流水。' }}</div>
          <div v-else class="table-scroller">
            <table class="data-table stock-ledger"><thead><tr><th>时间</th><th>类型</th><th>变动</th><th>原因</th></tr></thead>
              <tbody>
                <tr v-for="movement in movements" :key="movement.id">
                  <td>{{ new Date(movement.created_at).toLocaleString('zh-CN') }}</td>
                  <td><span class="stock-chip" :class="{ low: movement.delta < 0 }">{{ movement.delta > 0 ? '入库' : '出库' }}</span></td>
                  <td><strong>{{ movement.delta > 0 ? '+' : '' }}{{ movement.delta }}</strong><small>{{ movement.quantity_before }} → {{ movement.quantity_after }} 件</small></td>
                  <td>{{ movement.reason }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  </div>
</template>

<style scoped>
.stock-list-head { display:grid; grid-template-columns:minmax(0,1fr) 76px 56px; gap:8px; padding:10px 10px; font-size:12px; font-weight:650; color:#666666; background:#f8f8fa; border-radius:8px; }
.stock-list-head :not(:first-child) { text-align:center; }
.stock-catalog-list .inventory-product { grid-template-columns:auto minmax(0,1fr) 76px 56px; }
.stock-chip { justify-self:center; padding:3px 8px; border-radius:999px; color:#15803d; background:#ebf9f1; font-size:11px; font-weight:700; white-space:nowrap; }
.stock-chip.low { color:#b45309; background:#fff6e5; }
.stock-ledger { min-width:330px; }
.stock-ledger td small { display:block; color:var(--muted); }

.stock-catalog-list { padding: 0 12px 12px; }
.stock-catalog-list .inventory-product {
  width: 100%;
  margin: 0 0 5px;
  padding: 7px 9px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: #fff;
  color: var(--ink);
  text-align: left;
}
.stock-catalog-list .inventory-product:hover { background: #f8f8fa; }
.stock-catalog-list .inventory-product[aria-pressed="true"] { border-color: #d8dae3; background: var(--merchant-accent-soft); }
.inventory-product-name strong, .inventory-product-quantity strong { color: var(--ink); }
.inventory-product-name small, .inventory-product-quantity small { color: var(--muted); }
.inventory-product-quantity.stock-low strong { color: #904919; }
.inventory-adjust-body .stock-summary { background: #f8f8fa; border: 1px solid #ececf1; border-radius: 12px; }
.stock-summary div :is(strong, small, span) { color: var(--ink); }
.inventory-direction button { background: #fff; border-color: var(--border); color: var(--ink); border-radius: 6px; }
.inventory-direction button.selected { background: var(--merchant-accent-soft); border-color: #d8dae3; color: var(--merchant-accent); }
.stock-history-product { color: var(--muted); text-align: right; overflow-wrap: anywhere; }
.inventory-adjust-body .alert-error { margin: 10px 0 0; }
</style>
