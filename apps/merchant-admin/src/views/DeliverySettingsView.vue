<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import ActionConfirmDialog from '../components/ActionConfirmDialog.vue'
import {
  deliveryWindowLabel, merchantApi, merchantSession, type DeliverySlot, type MerchantDelivery, type MerchantStore,
} from '../api/merchant'
import { pushToast } from '../utils/toast'

const confirmDialog = ref<InstanceType<typeof ActionConfirmDialog> | null>(null)

const stores = ref<MerchantStore[]>([])
const storeId = ref('')
const settings = ref<MerchantDelivery | null>(null)
const loading = ref(true)
const saving = ref(false)
const error = ref('')
const notice = ref('')
const rule = reactive({
  enabled: false,
  province: '',
  city: '',
  districts: '',
  fee: '0.00',
  free_shipping_threshold: '',
  express_enabled: false,
  express_fee: '12.00',
  express_free_threshold: '',
})
const slot = reactive({ start: '', end: '', capacity: 20 })

function showError(reason: unknown) {
  error.value = reason instanceof Error ? reason.message : '配送设置暂时不可用，请稍后重试。'
}

async function load() {
  loading.value = true
  settings.value = null
  error.value = ''
  notice.value = ''
  try {
    if (!stores.value.length) {
      const profile = await merchantApi.me()
      merchantSession.profile = profile
      stores.value = profile.stores
      storeId.value = stores.value[0]?.id ?? ''
    }
    const store = stores.value.find(item => item.id === storeId.value)
    if (!store) return
    const data = await merchantApi.delivery(store.id)
    const saved = data.rule
    Object.assign(rule, {
      enabled: saved?.enabled ?? false,
      province: saved?.province ?? store.province ?? '',
      city: saved?.city ?? store.city ?? '',
      districts: saved?.districts.join('\n') ?? store.district ?? '',
      fee: saved?.fee ?? '0.00',
      free_shipping_threshold: saved?.free_shipping_threshold ?? '',
      express_enabled: saved?.express_enabled ?? false,
      express_fee: saved?.express_fee ?? '12.00',
      express_free_threshold: saved?.express_free_threshold ?? '',
    })
    Object.assign(slot, { start: '', end: '', capacity: 20 })
    settings.value = data
  } catch (reason) {
    showError(reason)
  } finally {
    loading.value = false
  }
}

async function saveRule() {
  const current = settings.value
  if (saving.value || !current) return
  const districts = rule.districts.split(/[\n,，、]+/).map(value => value.trim()).filter(Boolean)
  error.value = ''
  notice.value = ''
  if (!districts.length) {
    error.value = '请填写至少一个可配送区县。'
    return
  }
  if (current.rule === null && !rule.enabled) {
    const ok = await confirmDialog.value?.ask({
      title: '确认保存为暂停接单',
      description: '保存为暂停接单后，本店将停止接收新订单。是否继续？',
      action: '确认暂停',
      destructive: true,
    })
    if (!ok) return
  }
  saving.value = true
  try {
    current.rule = await merchantApi.saveDeliveryRule(storeId.value, {
      enabled: rule.enabled,
      province: rule.province,
      city: rule.city,
      districts,
      fee: rule.fee,
      free_shipping_threshold: rule.free_shipping_threshold.trim() ? rule.free_shipping_threshold.trim() : null,
      express_enabled: rule.express_enabled,
      express_fee: rule.express_fee.trim() || '0.00',
      express_free_threshold: rule.express_free_threshold.trim() ? rule.express_free_threshold.trim() : null,
    })
    notice.value = '已保存配送规则。'
    pushToast(notice.value, 'success')
  } catch (reason) {
    showError(reason)
  } finally {
    saving.value = false
  }
}

async function addSlot() {
  const current = settings.value
  if (saving.value || !current || !slot.start || !slot.end) return
  saving.value = true
  error.value = ''
  notice.value = ''
  try {
    const created = await merchantApi.createDeliverySlot(storeId.value, {
      starts_at: slot.start + ':00+08:00',
      ends_at: slot.end + ':00+08:00',
      capacity: slot.capacity,
    })
    current.slots = [...current.slots, created].sort((left, right) =>
      Date.parse(left.starts_at) - Date.parse(right.starts_at))
    Object.assign(slot, { start: '', end: '', capacity: 20 })
    notice.value = '已新增配送时段。'
  } catch (reason) {
    showError(reason)
  } finally {
    saving.value = false
  }
}

async function toggleSlot(item: DeliverySlot) {
  const current = settings.value
  if (saving.value || !current) return
  if (item.enabled && item.booked > 0) {
    const ok = await confirmDialog.value?.ask({
      title: '停用配送时段',
      description: '停用后这个时段将停止接单，已预约订单仍需正常配送。是否继续？',
      action: '确认停用',
      destructive: true,
    })
    if (!ok) return
  }
  saving.value = true
  error.value = ''
  notice.value = ''
  try {
    const updated = await merchantApi.setDeliverySlotEnabled(storeId.value, item.id, !item.enabled)
    current.slots = current.slots.map(value => value.id === item.id ? updated : value)
    notice.value = updated.enabled ? '已恢复该时段接单。' : '已停止该时段接单。'
    pushToast(notice.value, 'success')
  } catch (reason) {
    showError(reason)
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page-flow">
    <ActionConfirmDialog ref="confirmDialog" />
    <header class="page-heading">
      <div><h1>配送设置</h1><p>配置本地配送范围、每单配送费和时段接单上限</p></div>
      <RouterLink class="outline-button" to="/fulfillment">查看配送订单</RouterLink>
    </header>
    <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
    <p v-if="notice" class="delivery-notice" role="status">{{ notice }}</p>
    <div v-if="stores.length" class="delivery-toolbar">
      <label>当前店铺 <select v-model="storeId" :disabled="loading || saving" @change="load">
        <option v-for="store in stores" :key="store.id" :value="store.id">{{ store.name }}</option>
      </select></label>
      <button class="outline-button" type="button" :disabled="loading || saving" @click="load">刷新</button>
    </div>
    <div v-if="loading" class="panel state-placeholder">正在加载配送设置…</div>
    <div v-else-if="!settings" class="panel state-placeholder">
      <button v-if="error" type="button" class="outline-button" @click="load">重新加载</button>
      <span v-else>当前账号暂无店铺</span>
    </div>
    <div v-else class="delivery-workspace">
      <section class="panel delivery-panel">
        <div class="delivery-header"><h2>配送规则与服务范围</h2><strong>{{ settings.rule ? (settings.rule.enabled ? '接单中' : '暂停接单') : '待配置' }}</strong></div>
        <form @submit.prevent="saveRule">
          <fieldset :disabled="saving">
            <div class="field-grid">
              <label>省份 <input v-model.trim="rule.province" required maxlength="80" /></label>
              <label>城市 <input v-model.trim="rule.city" required maxlength="80" /></label>
              <label>同城配送费（元） <input v-model="rule.fee" type="text" inputmode="decimal" required pattern="[0-9]{1,8}([.][0-9]{1,2})?" /></label>
              <label>同城满额包邮门槛（元，留空不包邮） <input v-model="rule.free_shipping_threshold" type="text" inputmode="decimal" placeholder="如 99.00" pattern="[0-9]{0,8}([.][0-9]{1,2})?" /></label>
              <label>配送区县 <textarea v-model="rule.districts" required rows="2" placeholder="按收货地址中的区县全称填写，每行一个" /></label>
            </div>
            <label class="enabled-control"><input v-model="rule.enabled" type="checkbox" /> 接收同城预约配送订单</label>
            <hr class="delivery-divider" />
            <label class="enabled-control"><input v-model="rule.express_enabled" type="checkbox" /> 同时支持全国冷链快递（超出同城范围自动切换）</label>
            <div v-if="rule.express_enabled" class="field-grid" style="margin-top: 12px;">
              <label>全国快递基础运费（元） <input v-model="rule.express_fee" type="text" inputmode="decimal" required pattern="[0-9]{1,8}([.][0-9]{1,2})?" /></label>
              <label>全国快递满额包邮门槛（元，留空不包邮） <input v-model="rule.express_free_threshold" type="text" inputmode="decimal" placeholder="如 168.00" pattern="[0-9]{0,8}([.][0-9]{1,2})?" /></label>
            </div>
            <p class="delivery-note">同城地址优先匹配同城预约配送并按同城包邮门槛计费；开启全国快递后，异地地址自动走全国冷链快递且无需预约时段。</p>
            <button type="submit" class="primary-button">保存配送规则</button>
          </fieldset>
        </form>
      </section>
      <section class="panel delivery-panel">
        <div class="delivery-header"><h2>配送时段</h2><span>北京时间</span></div>
        <p v-if="!settings.rule" class="delivery-note">保存配送规则后即可新增时段。</p>
        <form v-else @submit.prevent="addSlot">
          <fieldset :disabled="saving">
            <div class="field-grid">
              <label>开始时间 <input v-model="slot.start" type="datetime-local" required /></label>
              <label>结束时间 <input v-model="slot.end" type="datetime-local" required /></label>
              <label>接单上限 <input v-model.number="slot.capacity" type="number" required min="1" max="10000" /></label>
            </div>
            <p class="delivery-note">距开始至少 15 分钟时可接单。待支付订单也占用名额。</p>
            <button type="submit" class="primary-button">新增时段</button>
          </fieldset>
        </form>
        <div class="table-scroller" v-if="settings.slots.length">
          <table class="data-table slot-table">
            <thead><tr><th>配送时间</th><th>已预约 / 上限</th><th>状态</th><th>操作</th></tr></thead>
            <tbody><tr v-for="item in settings.slots" :key="item.id">
              <td>{{ deliveryWindowLabel(item) }}</td><td>{{ item.booked }} / {{ item.capacity }}</td>
              <td><span class="workflow-status" :class="{ approved: item.enabled }">{{ item.enabled ? '已启用' : '已停用' }}</span></td>
              <td><button class="outline-button" type="button" :disabled="saving" @click="toggleSlot(item)">{{ item.enabled ? '停用' : '启用' }}</button></td>
            </tr></tbody>
          </table>
        </div>
        <p v-else-if="settings.rule" class="delivery-note">当前没有尚未结束的配送时段。</p>
      </section>
    </div>
  </div>
</template>

<style scoped>
.delivery-toolbar,.delivery-header { display:flex; align-items:center; justify-content:space-between; gap:16px; flex-wrap:wrap; }
.delivery-toolbar label { display:flex; align-items:center; gap:10px; }
.delivery-workspace { display:grid; grid-template-columns:minmax(285px,.95fr) minmax(0,1.25fr); gap:14px; align-items:start; }
.delivery-panel { padding:18px; }
.delivery-header { margin-bottom:16px; }
.delivery-header h2 { font-size:18px; margin:0; }
.delivery-header strong { color:var(--green); font-size:13px; }
.delivery-header span,.delivery-note { color:var(--muted); font-size:13px; line-height:1.55; }
fieldset { margin:0; padding:0; border:0; min-width:0; }
.field-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,215px),1fr)); gap:16px; }
.field-grid label { display:grid; align-content:start; gap:6px; font-weight:600; font-size:13px; }
.field-grid input,.field-grid textarea,select { background:var(--surface,#fff); border:1px solid var(--border); border-radius:8px; padding:8px 10px; color:var(--ink); font:inherit; min-width:0; }
.enabled-control { display:flex; align-items:center; gap:7px; margin-top:16px; font-size:14px; }
.delivery-notice { color:var(--green); }
.slot-table { margin-top:18px; min-width:400px; }
@media(max-width:960px) { .delivery-workspace { grid-template-columns:minmax(0,1fr); } }
</style>
