<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { merchantApi } from '../api/merchant'
import {
  liveDate, wechatMappingLabels, type LiveProduct, type WechatShopBinding,
  type WechatShopConnection, type WechatShopProduct, type WechatShopProductPage,
} from '../api/live'

const props = defineProps<{ storeId: string; product: LiveProduct; connection: WechatShopConnection | null }>()
const emit = defineEmits<{
  close: []
  updated: [binding: WechatShopBinding | null]
  refreshConnection: []
}>()

const dialog = ref<HTMLDialogElement | null>(null)
const page = ref<WechatShopProductPage | null>(null)
const cursors = ref<(string | null)[]>([null])
const selected = ref<WechatShopProduct | null>(null)
const searchId = ref('')
const skuId = ref('')
const busy = ref(false)
const error = ref('')
const connected = computed(() => props.connection?.status === 'connected')
const canRecheck = computed(() => connected.value && props.product.wechat_shop?.shop_appid === props.connection?.shop_appid)
const missingSelectedSku = computed(() => !!skuId.value && !selected.value?.skus.some(sku => sku.id === skuId.value))
const canSave = computed(() => !!selected.value && (!skuId.value || selected.value.skus.some(sku => sku.id === skuId.value && sku.on_sale)))

async function run(task: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await task()
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '微信小店操作暂不可用'
    emit('refreshConnection')
  } finally {
    busy.value = false
  }
}

function select(product: WechatShopProduct | null) {
  selected.value = product
  const current = props.product.wechat_shop
  skuId.value = product?.id === current?.shop_product_id && current?.shop_appid === props.connection?.shop_appid
    ? current?.shop_sku_id ?? ''
    : ''
}

async function load(next: (string | null)[]) {
  await run(async () => {
    page.value = await merchantApi.wechatShopProducts(props.storeId, next.at(-1) ?? null)
    cursors.value = next
    if (!selected.value) {
      select(page.value.items.find(item => item.id === props.product.wechat_shop?.shop_product_id) ?? null)
    }
  })
}

async function lookup() {
  if (!searchId.value) return
  await run(async () => select(await merchantApi.wechatShopProduct(props.storeId, searchId.value)))
}

function finish(binding: WechatShopBinding | null) {
  emit('updated', binding)
  dialog.value?.close()
}

async function save() {
  const appid = props.connection?.shop_appid
  const product = selected.value
  if (!connected.value || !appid || !product || !canSave.value) return
  await run(async () => finish(await merchantApi.saveWechatShopBinding(props.product.id, {
    shop_appid: appid, shop_product_id: product.id, shop_sku_id: skuId.value || null,
  })))
}

async function recheck() {
  await run(async () => finish(await merchantApi.recheckWechatShopBinding(props.product.id)))
}

async function remove() {
  await run(async () => {
    await merchantApi.removeWechatShopBinding(props.product.id)
    finish(null)
  })
}

onMounted(() => {
  dialog.value?.showModal()
  if (connected.value) void load([null])
})
</script>

<template>
  <dialog ref="dialog" class="binding-dialog" aria-labelledby="binding-title"
    @cancel="busy && $event.preventDefault()" @close="emit('close')">
    <form @submit.prevent="save">
      <header class="dialog-heading">
        <div><h2 id="binding-title">微信小店商品绑定</h2><small>{{ product.name }}</small></div>
        <button type="button" class="outline-button" :disabled="busy" @click="dialog?.close()">关闭</button>
      </header>
      <div v-if="product.wechat_shop" class="saved-binding">
        <strong>{{ wechatMappingLabels[product.wechat_shop.verification_status] }}</strong>
        <span>商品 {{ product.wechat_shop.shop_product_id }}<template v-if="product.wechat_shop.shop_sku_id"> · 规格 {{ product.wechat_shop.shop_sku_id }}</template></span>
        <small v-if="product.wechat_shop.checked_at">上次核验 {{ liveDate(product.wechat_shop.checked_at) }}</small>
      </div>
      <fieldset v-if="connected" :disabled="busy">
        <div class="shop-name">{{ connection?.shop_name || '微信小店' }} <code>{{ connection?.shop_appid }}</code></div>
        <label>选择微信小店商品
          <select :value="page?.items.some(item => item.id === selected?.id) ? selected?.id : ''"
            @change="select(page?.items.find(item => item.id === ($event.target as HTMLSelectElement).value) ?? null)">
            <option value="">{{ busy ? '正在读取…' : page?.items.length ? '请选择上架商品' : '本页暂无上架商品' }}</option>
            <option v-for="item in page?.items" :key="item.id" :value="item.id">{{ item.title }} · {{ item.id }}</option>
          </select>
        </label>
        <div class="controls">
          <button v-if="!page" type="button" class="outline-button" @click="load([null])">读取商品列表</button>
          <button v-if="cursors.length > 1" type="button" class="outline-button" @click="load(cursors.slice(0, -1))">上一页</button>
          <button v-if="page?.next_key" type="button" class="outline-button" @click="load([...cursors, page.next_key])">下一页</button>
        </div>
        <div class="controls">
          <label class="lookup">按商品 ID 查找 <input v-model.trim="searchId" maxlength="64" @keydown.enter.prevent="lookup" /></label>
          <button type="button" class="outline-button" :disabled="!searchId" @click="lookup">查找</button>
        </div>
        <div v-if="selected" class="chosen-product">
          <strong>{{ selected.title }}</strong> <code>{{ selected.id }}</code>
          <label>微信小店规格
            <select v-model="skuId">
              <option value="">按整个商品绑定</option>
              <option v-if="missingSelectedSku" :value="skuId" disabled>{{ skuId }} · 此规格已不存在</option>
              <option v-for="sku in selected.skus" :key="sku.id" :value="sku.id" :disabled="!sku.on_sale">
                {{ sku.label }}{{ sku.label === sku.id ? '' : ' · ' + sku.id }}{{ sku.on_sale ? '' : ' · 已下架' }}
              </option>
            </select>
          </label>
        </div>
      </fieldset>
      <p v-else class="hint">请先在场次编辑页验证微信小店连接。</p>
      <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
      <div class="controls actions">
        <button v-if="product.wechat_shop" type="button" class="outline-button" :disabled="busy" @click="remove">解除绑定</button>
        <button v-if="canRecheck" type="button" class="outline-button" :disabled="busy" @click="recheck">重新核验原绑定</button>
        <button v-if="connected" type="submit" class="primary-button" :disabled="busy || !canSave">保存并核验</button>
      </div>
    </form>
  </dialog>
</template>

<style scoped>
.binding-dialog { width:min(590px,calc(100% - 30px)); max-height:calc(100% - 30px); overflow:auto;
  border:1px solid var(--border); border-radius:14px; padding:20px; color:var(--ink); }
.binding-dialog::backdrop { background:#1415198c; }
.dialog-heading,.controls { display:flex; flex-wrap:wrap; align-items:end; gap:8px; }
.dialog-heading { justify-content:space-between; align-items:start; margin-bottom:15px; }
h2 { font-size:18px; margin:0; }
small,.hint { color:var(--muted); }
fieldset { border:0; padding:0; margin:0; min-width:0; display:grid; gap:10px; }
label,.saved-binding { display:grid; gap:5px; font-size:13px; min-width:0; }
input,select { width:100%; min-width:0; color:var(--ink); font:inherit; border:1px solid var(--border);
  border-radius:8px; padding:8px 10px; background:#fff; }
.lookup { flex:1; }
.shop-name,.chosen-product,.hint { font-size:13px; }
.shop-name code,.chosen-product code { color:var(--muted); overflow-wrap:anywhere; }
.chosen-product label { margin-top:8px; }
.saved-binding { border:1px solid var(--border); border-radius:8px; padding:10px 12px; margin-bottom:12px;
  background:var(--surface-soft,#f8f8fa); }
.actions { justify-content:flex-end; margin-top:15px; }
</style>
