<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { merchantApi, merchantSession, type MerchantCouponCampaign } from '../api/merchant'

const form = ref({
  store_id: '',
  title: '',
  mode: 'reduction' as 'reduction' | 'discount',
  minimum: '',
  discount: '',
  rate: '9.0',
  max_discount: '',
  new_user_only: false,
  quantity: 100,
  start: '',
  end: '',
})

const items = ref<MerchantCouponCampaign[]>([])
const busy = ref(false), more = ref(false), message = ref(''), error = ref('')
let previousForm = '', requestId = ''

const stores = computed(() => merchantSession.profile?.stores || [])
const isDiscount = computed(() => form.value.mode === 'discount')
const fen = (input: string) => /^\d+(?:\.\d{1,2})?$/.test(input.trim()) ? Math.round(Number(input) * 100) : -1
const bps = (input: string) => {
  const value = Number(input.trim())
  if (!Number.isFinite(value) || value < 0.1 || value > 9.9) return -1
  return Math.round(value * 1000)
}
const beijing = (date: string) => new Date(date).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })

function benefitText(row: MerchantCouponCampaign): string {
  const min = (row.minimum_cents / 100).toFixed(2)
  if (row.discount_bps) {
    return `满 ¥${min} 享 ${(row.discount_bps / 1000).toFixed(1)} 折（最高减 ¥${((row.max_discount_cents ?? 0) / 100).toFixed(2)}）`
  }
  return `满 ¥${min} 减 ¥${(row.discount_cents / 100).toFixed(2)}`
}

async function load(append = false) {
  try {
    const page = await merchantApi.coupons(append ? items.value.length : 0)
    items.value = append ? [...items.value, ...page.items] : page.items
    more.value = page.has_more
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '店铺券读取失败' }
}

async function publish() {
  if (busy.value) return
  const v = form.value
  const minimum_cents = fen(v.minimum)
  const discount_bps = isDiscount.value ? bps(v.rate) : null
  const max_discount_cents = isDiscount.value ? fen(v.max_discount) : null
  const discount_cents = isDiscount.value ? 0 : fen(v.discount)
  message.value = ''
  if (!v.store_id) { error.value = '请先选择要发券的店铺。'; return }
  if (v.title.trim().length < 2 || minimum_cents < 2 || !Number.isInteger(Number(v.quantity))
      || Number(v.quantity) < 1 || !v.start || v.start >= v.end) {
    error.value = '请核对活动名称、门槛、张数和有效期间。'
    return
  }
  if (isDiscount.value) {
    if (!discount_bps || !max_discount_cents || max_discount_cents < 1) {
      error.value = '折扣券请填写 0.1–9.9 折率及最高减免上限。'
      return
    }
  } else if (discount_cents < 1 || minimum_cents <= discount_cents) {
    error.value = '满减金额须大于 0 且小于门槛金额。'
    return
  }

  const payload = {
    store_id: v.store_id,
    title: v.title.trim(),
    minimum_cents,
    discount_cents,
    discount_bps,
    max_discount_cents,
    new_user_only: v.new_user_only,
    quantity_limit: Number(v.quantity),
    starts_at: v.start + ':00+08:00',
    ends_at: v.end + ':00+08:00',
  }
  const signature = JSON.stringify(payload)
  if (signature !== previousForm || !requestId) { requestId = crypto.randomUUID(); previousForm = signature }
  busy.value = true
  error.value = ''
  try {
    const published = await merchantApi.createCoupon({ ...payload, request_id: requestId })
    form.value.title = ''
    requestId = ''
    message.value = '已发布店铺券「' + published.title + '」'
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '店铺券发布失败' }
  finally { busy.value = false }
}

onMounted(async () => {
  if (!merchantSession.profile) {
    try { merchantSession.profile = await merchantApi.me() } catch { /* handled by global session */ }
  }
  if (!form.value.store_id && stores.value[0]) form.value.store_id = stores.value[0].id
  await load()
})
</script>

<template>
  <main class="campaign-page">
    <section class="panel campaign-panel">
      <h1>店铺优惠券</h1>
      <p class="hint">发布仅限本店商品使用的满减券或折扣券，消费者可在领券中心与店铺页领取。</p>
      <form class="campaign-form" @submit.prevent="publish">
        <label>适用店铺
          <select v-model="form.store_id" required>
            <option value="">请选择店铺</option>
            <option v-for="shop in stores" :key="shop.id" :value="shop.id">{{ shop.name }}</option>
          </select>
        </label>
        <label>优惠方式
          <select v-model="form.mode">
            <option value="reduction">满减优惠</option>
            <option value="discount">折扣优惠</option>
          </select>
        </label>
        <label class="wide">优惠券名称 <input v-model="form.title" maxlength="80" placeholder="如：青禾农场满89减15" required /></label>
        <label>最低商品金额（元） <input v-model="form.minimum" inputmode="decimal" placeholder="如 89" required /></label>
        <label v-if="!isDiscount">立减金额（元） <input v-model="form.discount" inputmode="decimal" placeholder="如 15" required /></label>
        <template v-else>
          <label>折扣比例（折，0.1–9.9） <input v-model="form.rate" inputmode="decimal" placeholder="如 8.8" required /></label>
          <label>最高减免上限（元） <input v-model="form.max_discount" inputmode="decimal" placeholder="如 30" required /></label>
        </template>
        <label>发放张数 <input v-model.number="form.quantity" type="number" min="1" max="100000" required /></label>
        <div class="wide date-pair">
          <label>开始时间（北京时间） <input v-model="form.start" type="datetime-local" required /></label>
          <label>结束时间（北京时间） <input v-model="form.end" type="datetime-local" required /></label>
        </div>
        <label class="wide checkbox-row">
          <input v-model="form.new_user_only" type="checkbox" />
          <span>仅限平台新人首单使用</span>
        </label>
        <div class="wide"><button class="primary-button" type="submit" :disabled="busy">{{ busy ? '正在发布…' : '发布店铺券' }}</button></div>
      </form>
      <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
      <p v-if="message" class="success-notice" role="status">{{ message }}</p>
    </section>

    <section class="panel campaign-panel">
      <h2>本店已发布优惠券</h2>
      <p v-if="!items.length" class="hint">暂无店铺优惠券</p>
      <article v-for="row in items" :key="row.id">
        <div class="row-top">
          <h3>{{ row.title }}</h3>
          <span class="tag">{{ row.store_name || '本店通用' }}</span>
          <span v-if="row.new_user_only" class="tag tag-accent">新人专享</span>
        </div>
        <p>{{ benefitText(row) }} · 剩余 {{ row.remaining }} 张</p>
        <small>{{ beijing(row.starts_at) }} 至 {{ beijing(row.ends_at) }}</small>
      </article>
      <button v-if="more" class="outline-button" type="button" @click="load(true)">加载更多</button>
    </section>
  </main>
</template>

<style scoped>
.campaign-page { display:grid; gap:18px; }
.campaign-panel { padding:20px; }
.hint { margin:6px 0 14px; color:var(--muted,#666666); font-size:13px; }
.campaign-form { display:grid; grid-template-columns:repeat(auto-fit,minmax(230px,1fr)); gap:14px; max-width:760px; }
.campaign-form label { display:grid; gap:7px; font-size:13px; }
.campaign-form label.checkbox-row { display:flex; align-items:center; gap:8px; }
.campaign-form label.checkbox-row input { width:auto; }
.wide { grid-column:1 / -1; }
.date-pair { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:14px; }
@media (max-width: 680px) { .date-pair { grid-template-columns: 1fr; } }
input, select { width:100%; padding:9px 12px; border:1px solid #ececf1; border-radius:8px; background:#fff; }
.row-top { display:flex; align-items:center; flex-wrap:wrap; gap:8px; }
.row-top h3 { margin:0; font-size:15px; }
.tag { padding:2px 8px; border-radius:999px; background:#f8f8fa; color:#dc2430; font-size:11px; font-weight:600; }
.tag-accent { background:#fff2e8; color:#b85210; }
article { padding:14px 0; border-bottom:1px solid #ececf1; }
article p { margin:6px 0; }
</style>
