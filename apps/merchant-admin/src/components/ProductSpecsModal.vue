<script setup lang="ts">
import { ref, watch } from 'vue'
import ActionConfirmDialog from './ActionConfirmDialog.vue'
import { merchantApi, type MerchantProduct } from '../api/merchant'
import type { ProductSpec } from '../api/catalog'
import { pushToast } from '../utils/toast'

const props = defineProps<{ product: MerchantProduct | null }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'updated'): void }>()

const confirmDialog = ref<InstanceType<typeof ActionConfirmDialog> | null>(null)
const specs = ref<ProductSpec[]>([])
const loading = ref(false)
const saving = ref(false)
const actionBusyId = ref('')
const form = ref({
  label: '',
  sku: '',
  unit: '份',
  price: '',
  list_price: '',
  stock_quantity: 20,
  is_default: false,
})

async function loadSpecs() {
  if (!props.product) return
  loading.value = true
  try {
    specs.value = await merchantApi.productSpecs(props.product.id)
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '加载规格失败', 'error')
  } finally {
    loading.value = false
  }
}

async function addSpec() {
  if (!props.product || saving.value) return
  saving.value = true
  try {
    await merchantApi.createProductSpec(props.product.id, {
      label: form.value.label.trim(),
      sku: form.value.sku.trim(),
      unit: form.value.unit.trim() || '份',
      price: form.value.price.trim(),
      list_price: form.value.list_price.trim() ? form.value.list_price.trim() : null,
      stock_quantity: Math.max(0, Number(form.value.stock_quantity) || 0),
      sort_order: specs.value.length,
      is_default: specs.value.length === 0 ? true : form.value.is_default,
      is_active: true,
    })
    form.value = { label: '', sku: '', unit: '份', price: '', list_price: '', stock_quantity: 20, is_default: false }
    pushToast('已新增商品规格并同步最低售价与总库存', 'success')
    await loadSpecs()
    emit('updated')
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '新增规格失败', 'error')
  } finally {
    saving.value = false
  }
}

async function setDefault(spec: ProductSpec) {
  if (!props.product || spec.is_default || actionBusyId.value) return
  actionBusyId.value = spec.id
  try {
    await merchantApi.updateProductSpec(props.product.id, spec.id, { is_default: true })
    pushToast(`已将「${spec.label}」设为默认规格`, 'success')
    await loadSpecs()
    emit('updated')
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '设置默认规格失败', 'error')
  } finally {
    actionBusyId.value = ''
  }
}

async function toggleActive(spec: ProductSpec) {
  if (!props.product || actionBusyId.value) return
  actionBusyId.value = spec.id
  try {
    await merchantApi.updateProductSpec(props.product.id, spec.id, { is_active: !spec.is_active })
    pushToast(`已${spec.is_active ? '停用' : '启用'}规格「${spec.label}」`, 'success')
    await loadSpecs()
    emit('updated')
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '更新失败', 'error')
  } finally {
    actionBusyId.value = ''
  }
}

async function removeSpec(spec: ProductSpec) {
  if (!props.product || actionBusyId.value) return
  const accepted = await confirmDialog.value?.ask({
    title: '删除商品规格',
    description: `确定删除规格「${spec.label}（${spec.sku}）」吗？删除后主商品售价与总库存将重新同步。`,
    action: '确认删除',
    destructive: true,
  })
  if (!accepted) return
  actionBusyId.value = spec.id
  try {
    await merchantApi.deleteProductSpec(props.product.id, spec.id)
    pushToast(`已删除规格「${spec.label}」`, 'success')
    await loadSpecs()
    emit('updated')
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '删除失败', 'error')
  } finally {
    actionBusyId.value = ''
  }
}

watch(() => props.product?.id, (id) => {
  if (id) void loadSpecs()
  else specs.value = []
}, { immediate: true })
</script>

<template>
  <div v-if="product" class="spec-backdrop" @click.self="emit('close')">
    <section class="spec-modal">
      <header class="spec-head">
        <div>
          <h2>多规格 SKU 管理 · {{ product.name }}</h2>
          <p>支持设置自用装、家庭装、礼盒装等规格；主商品将自动同步最低起售价与总库存。</p>
        </div>
        <button type="button" class="close-btn" @click="emit('close')">✕</button>
      </header>

      <form class="spec-form" @submit.prevent="addSpec">
        <label class="spec-field"><span>规格名称</span><input v-model="form.label" placeholder="如 5斤 节令礼盒装" required maxlength="60" /></label>
        <label class="spec-field"><span>规格 SKU</span><input v-model="form.sku" placeholder="如 CORN-GIFT5" required maxlength="64" /></label>
        <label class="spec-field"><span>计价单位</span><input v-model="form.unit" placeholder="如 礼盒" required maxlength="32" /></label>
        <label class="spec-field"><span>售价（元）</span><input v-model="form.price" placeholder="如 98.00" required pattern="[0-9]{1,8}([.][0-9]{1,2})?" /></label>
        <label class="spec-field"><span>划线价（选填）</span><input v-model="form.list_price" placeholder="如 128.00" pattern="[0-9]{0,8}([.][0-9]{1,2})?" /></label>
        <label class="spec-field"><span>库存数量</span><input v-model.number="form.stock_quantity" type="number" min="0" placeholder="20" required /></label>
        <div class="spec-submit">
          <button type="submit" class="primary-button" :disabled="saving">{{ saving ? '保存中…' : '+ 添加规格' }}</button>
        </div>
      </form>

      <div v-if="loading" class="spec-empty">正在读取规格…</div>
      <div v-else-if="!specs.length" class="spec-empty">暂未配置多规格，当前按单品规格售卖。</div>
      <table v-else class="spec-table">
        <thead>
          <tr><th>规格名称</th><th>SKU / 单位</th><th>售价 / 划线价</th><th>库存</th><th>状态</th><th>操作</th></tr>
        </thead>
        <tbody>
          <tr v-for="s in specs" :key="s.id">
            <td><strong>{{ s.label }}</strong> <span v-if="s.is_default" class="def-badge">默认</span></td>
            <td>{{ s.sku }} · {{ s.unit }}</td>
            <td><strong>¥{{ Number(s.price).toFixed(2) }}</strong> <small v-if="s.list_price" class="old">¥{{ Number(s.list_price).toFixed(2) }}</small></td>
            <td>{{ s.stock_quantity }}</td>
            <td class="spec-status">{{ s.is_active ? '在售' : '已停用' }}</td>
            <td class="ops">
              <button v-if="!s.is_default" type="button" class="text-link" :disabled="actionBusyId === s.id" @click="setDefault(s)">设为默认</button>
              <button type="button" class="text-link" :disabled="actionBusyId === s.id" @click="toggleActive(s)">{{ s.is_active ? '停用' : '启用' }}</button>
              <button type="button" class="text-link danger" :disabled="actionBusyId === s.id" @click="removeSpec(s)">删除</button>
            </td>
          </tr>
        </tbody>
      </table>
      <ActionConfirmDialog ref="confirmDialog" />
    </section>
  </div>
</template>

<style scoped>
.spec-backdrop { position: fixed; inset: 0; z-index: 60; background: rgba(15, 23, 42, 0.45); display: flex; align-items: center; justify-content: center; padding: 20px; }
.spec-modal { width: 100%; max-width: 780px; max-height: 85vh; overflow-y: auto; background: #fff; border-radius: 16px; padding: 20px 22px; box-shadow: 0 24px 60px rgba(0, 0, 0, 0.22); }
.spec-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 14px; }
.spec-head h2 { margin: 0 0 4px; font-size: 18px; }
.spec-head p { margin: 0; font-size: 13px; color: #6b7280; }
.close-btn { border: none; background: #f3f4f6; width: 32px; height: 32px; border-radius: 999px; cursor: pointer; font-size: 15px; }
.spec-form { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px 12px; align-items: end; margin-bottom: 16px; padding: 12px; border-radius: 12px; background: #f8fafc; border: 1px solid #e5e7eb; }
.spec-field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: #4b5563; }
.spec-field input { height: 36px; box-sizing: border-box; border: 1px solid #d1d5db; border-radius: 8px; padding: 0 10px; font-size: 13px; background: #fff; }
.spec-submit { grid-column: 1 / -1; display: flex; justify-content: flex-end; }
.spec-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.spec-table th, .spec-table td { text-align: left; padding: 10px 8px; border-bottom: 1px solid #f1f3f5; vertical-align: middle; }
.spec-table th { font-size: 12px; color: #6b7280; background: #fafafa; white-space: nowrap; }
.spec-status { white-space: nowrap; }
.def-badge { display: inline-block; white-space: nowrap; font-size: 11px; background: #fff1f2; color: #dc2430; padding: 1px 6px; border-radius: 999px; margin-left: 4px; }
.old { color: #9ca3af; text-decoration: line-through; margin-left: 4px; }
.ops { display: flex; gap: 10px; white-space: nowrap; }
.text-link.danger { color: #dc2626; }
.spec-empty { padding: 24px; text-align: center; color: #9ca3af; font-size: 13px; }
</style>
