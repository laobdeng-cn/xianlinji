<script setup lang="ts">
import { ref, watch } from 'vue'
import { merchantApi } from '../api/merchant'
import type { ShippingProvider } from '../api/shipping'

const props = defineProps<{ official: boolean; disabled: boolean }>()
const name = defineModel<string>('carrier', { required: true })
const code = defineModel<string>('providerCode', { required: true })
const tracking = defineModel<string>('tracking', { required: true })
const providers = ref<ShippingProvider[]>([])
const loading = ref(false)
const error = ref('')

async function load() {
  if (!props.official || loading.value) return
  loading.value = true
  error.value = ''
  try {
    const result = await merchantApi.shippingProviders()
    if (!result.enabled) throw new Error('微信发货同步设置已改变，请刷新订单。')
    providers.value = result.items
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '快递公司列表读取失败'
  } finally {
    loading.value = false
  }
}

watch(() => props.official, load, { immediate: true })

function changeCarrier() {
  name.value = providers.value.find(item => item.code === code.value)?.name ?? ''
}
</script>

<template>
  <label v-if="official">
    物流公司
    <select v-model="code" required :disabled="loading || disabled || !providers.length" @change="changeCarrier">
      <option value="">{{ loading ? '正在读取微信快递公司…' : '请选择微信快递公司' }}</option>
      <option v-for="item in providers" :key="item.code" :value="item.code">{{ item.name }}</option>
    </select>
  </label>
  <label v-else>物流公司 <input v-model="name" required maxlength="80" placeholder="例如 顺丰速运" :disabled="disabled" /></label>
  <label>运单号 <input v-model="tracking" required maxlength="100" placeholder="4–100 位字母、数字或横线" :disabled="disabled" /></label>
  <div v-if="official && error" class="provider-error" role="alert">
    {{ error }} <button class="outline-button" type="button" :disabled="disabled" @click="load">重试</button>
  </div>
</template>

<style scoped>
label { display:grid; gap:7px; font-size:13px; min-width:min(100%, 180px); }
input,select { min-width:0; min-height:38px; border:1px solid var(--border,#ececf1); border-radius:7px; padding:8px; background:#fff; color:inherit; }
.provider-error { color:#94432d; font-size:13px; }
</style>
