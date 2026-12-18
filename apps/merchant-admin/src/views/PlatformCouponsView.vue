<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { catalogApi, type Category, type Store } from '../api/catalog'
import { request } from '../api/qualification'

type CouponKind = 'reduction' | 'discount' | 'new' | 'shop'
type ScopeType = 'all' | 'store' | 'category'

interface Campaign {
  id: string
  title: string
  coupon_kind: CouponKind
  scope_type: ScopeType
  store_id: string | null
  store_name: string | null
  category_id: string | null
  category_name: string | null
  minimum_cents: number
  discount_cents: number
  discount_bps: number | null
  max_discount_cents: number | null
  new_user_only: boolean
  starts_at: string
  ends_at: string
  remaining: number
}

const path = '/coupon-campaigns'
const kindLabels: Record<CouponKind, string> = {
  reduction: '满减券',
  discount: '折扣券',
  new: '新人首单券',
  shop: '店铺券',
}

const form = ref({
  title: '',
  coupon_kind: 'reduction' as CouponKind,
  scope_type: 'all' as ScopeType,
  store_id: '',
  category_id: '',
  minimum: '',
  discount: '',
  rate: '8.5',
  max_discount: '',
  new_user_only: false,
  quantity: 100,
  start: '',
  end: '',
})

const filterKind = ref<CouponKind | ''>('')
const categories = ref<Category[]>([])
const stores = ref<Store[]>([])
const items = ref<Campaign[]>([])
const busy = ref(false), more = ref(false), message = ref(''), error = ref('')
let previousForm = '', requestId = ''

const isDiscount = computed(() => form.value.coupon_kind === 'discount')
const fen = (input: string) => /^\d+(?:\.\d{1,2})?$/.test(input.trim()) ? Math.round(Number(input) * 100) : -1
const bps = (input: string) => {
  const value = Number(input.trim())
  if (!Number.isFinite(value) || value < 0.1 || value > 9.9) return -1
  return Math.round(value * 1000)
}
const beijing = (date: string) => new Date(date).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })

watch(() => form.value.coupon_kind, (kind) => {
  if (kind === 'shop') {
    form.value.scope_type = 'store'
    form.value.category_id = ''
  } else if (kind === 'new') {
    form.value.new_user_only = true
  }
})

watch(() => form.value.scope_type, (scope) => {
  if (scope !== 'store') form.value.store_id = ''
  if (scope !== 'category') form.value.category_id = ''
})

function benefitText(row: Campaign): string {
  const min = (row.minimum_cents / 100).toFixed(2)
  if (row.discount_bps) {
    const rate = (row.discount_bps / 1000).toFixed(1)
    const cap = ((row.max_discount_cents ?? 0) / 100).toFixed(2)
    return `满 ¥${min} 享 ${rate} 折（最高减 ¥${cap}）`
  }
  if (row.minimum_cents === 0) {
    return `无门槛立减 ¥${(row.discount_cents / 100).toFixed(2)}`
  }
  return `满 ¥${min} 减 ¥${(row.discount_cents / 100).toFixed(2)}`
}

function scopeText(row: Campaign): string {
  if (row.scope_type === 'store') return '店铺：' + (row.store_name || row.store_id || '指定店铺')
  if (row.scope_type === 'category') return '品类：' + (row.category_name || row.category_id || '指定品类')
  return '全场通用'
}

async function load(append = false) {
  try {
    const query = new URLSearchParams({ offset: String(append ? items.value.length : 0) })
    if (filterKind.value) query.set('kind', filterKind.value)
    const page = await request<{ items: Campaign[]; has_more: boolean }>(`${path}?${query}`, 'platform')
    items.value = append ? [...items.value, ...page.items] : page.items
    more.value = page.has_more
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '活动读取失败' }
}

async function publish() {
  if (busy.value) return
  const v = form.value
  const minimum_cents = fen(v.minimum)
  const discount_bps = isDiscount.value ? bps(v.rate) : null
  const max_discount_cents = isDiscount.value ? fen(v.max_discount) : null
  const discount_cents = isDiscount.value ? 0 : fen(v.discount)
  const scope_type: ScopeType = v.coupon_kind === 'shop' ? 'store' : v.scope_type
  const payload = {
    title: v.title.trim(),
    coupon_kind: v.coupon_kind,
    scope_type,
    store_id: scope_type === 'store' ? v.store_id || null : null,
    category_id: scope_type === 'category' ? v.category_id || null : null,
    minimum_cents,
    discount_cents,
    discount_bps,
    max_discount_cents,
    new_user_only: v.coupon_kind === 'new' ? true : v.new_user_only,
    quantity_limit: Number(v.quantity),
    starts_at: v.start + ':00+08:00',
    ends_at: v.end + ':00+08:00',
  }
  message.value = ''
  if (payload.title.length < 2 || minimum_cents < 0 || (!isDiscount.value && minimum_cents === 1)
      || (isDiscount.value && minimum_cents < 2) || !Number.isInteger(payload.quantity_limit)
      || payload.quantity_limit < 1 || !v.start || v.start >= v.end) {
    error.value = '请核对活动名称、门槛（0 表示无门槛）、张数和有效期间。'
    return
  }
  if (isDiscount.value) {
    if (!discount_bps || discount_bps < 100 || !max_discount_cents || max_discount_cents < 1) {
      error.value = '折扣券请填写 0.1–9.9 折率及最高减免上限。'
      return
    }
  } else if (discount_cents < 1 || (minimum_cents > 0 && minimum_cents <= discount_cents)) {
    error.value = '满减金额须大于 0；填写满额门槛时须小于门槛金额（填 0 为无门槛礼券）。'
    return
  }
  if (scope_type === 'store' && !payload.store_id) { error.value = '请选择适用店铺。'; return }
  if (scope_type === 'category' && !payload.category_id) { error.value = '请选择适用品类。'; return }

  const signature = JSON.stringify(payload)
  if (signature !== previousForm || !requestId) { requestId = crypto.randomUUID(); previousForm = signature }
  busy.value = true
  error.value = ''
  try {
    const published = await request<Campaign>(path, 'platform', {
      method: 'POST',
      body: JSON.stringify({ ...payload, request_id: requestId }),
    })
    form.value.title = ''
    requestId = ''
    message.value = '已发布「' + published.title + '」'
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '活动发布失败' }
  finally { busy.value = false }
}

onMounted(async () => {
  const [cats, shopPage] = await Promise.allSettled([catalogApi.categories(), catalogApi.stores()])
  if (cats.status === 'fulfilled') categories.value = cats.value
  if (shopPage.status === 'fulfilled') stores.value = shopPage.value.items
  await load()
})
</script>

<template>
  <main class="campaign-page">
    <section class="panel campaign-panel">
      <h1>平台优惠券</h1>
      <p class="hint">支持发布全场满减券、折扣券、新人首单券、品类专享券及指定店铺券。</p>
      <form class="campaign-form" @submit.prevent="publish">
        <label class="wide">活动名称 <input v-model="form.title" maxlength="80" placeholder="如：生鲜蔬果 8.5 折券" required /></label>
        <label>券类型
          <select v-model="form.coupon_kind">
            <option value="reduction">满减券</option>
            <option value="discount">折扣券</option>
            <option value="new">新人首单券</option>
            <option value="shop">店铺券</option>
          </select>
        </label>
        <label>适用范围
          <select v-model="form.scope_type" :disabled="form.coupon_kind === 'shop'">
            <option value="all">全场通用</option>
            <option value="category">指定品类</option>
            <option value="store">指定店铺</option>
          </select>
        </label>
        <label v-if="form.scope_type === 'category'" class="wide">适用品类
          <select v-model="form.category_id" required>
            <option value="">请选择品类</option>
            <option v-for="cat in categories" :key="cat.id" :value="cat.id">{{ cat.name }}</option>
          </select>
        </label>
        <label v-if="form.scope_type === 'store'" class="wide">适用店铺
          <select v-model="form.store_id" required>
            <option value="">请选择店铺</option>
            <option v-for="shop in stores" :key="shop.id" :value="shop.id">{{ shop.name }}</option>
          </select>
        </label>
        <label>最低商品金额（元） <input v-model="form.minimum" inputmode="decimal" placeholder="如 99" required /></label>
        <label v-if="!isDiscount">优惠金额（元） <input v-model="form.discount" inputmode="decimal" placeholder="如 15" required /></label>
        <template v-else>
          <label>折扣比例（折，0.1–9.9） <input v-model="form.rate" inputmode="decimal" placeholder="如 8.5" required /></label>
          <label>最高减免上限（元） <input v-model="form.max_discount" inputmode="decimal" placeholder="如 50" required /></label>
        </template>
        <label>发放张数 <input v-model.number="form.quantity" type="number" min="1" max="100000" required /></label>
        <div class="wide date-pair">
          <label>开始时间（北京时间） <input v-model="form.start" type="datetime-local" required /></label>
          <label>结束时间（北京时间） <input v-model="form.end" type="datetime-local" required /></label>
        </div>
        <label class="wide checkbox-row">
          <input v-model="form.new_user_only" type="checkbox" :disabled="form.coupon_kind === 'new'" />
          <span>仅限无已支付历史订单的新人首单领取与使用</span>
        </label>
        <div class="wide"><button class="primary-button" type="submit" :disabled="busy">{{ busy ? '正在发布…' : '发布优惠券活动' }}</button></div>
      </form>
      <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
      <p v-if="message" class="success-notice" role="status">{{ message }}</p>
    </section>

    <section class="panel campaign-panel">
      <div class="list-head">
        <h2>已发布活动</h2>
        <div class="kind-filters">
          <button type="button" :class="['chip', { active: filterKind === '' }]" @click="filterKind = ''; load()">全部</button>
          <button v-for="(label, key) in kindLabels" :key="key" type="button"
            :class="['chip', { active: filterKind === key }]" @click="filterKind = key; load()">{{ label }}</button>
        </div>
      </div>
      <p v-if="!items.length" class="hint">暂无活动</p>
      <article v-for="row in items" :key="row.id">
        <div class="row-top">
          <h3>{{ row.title }}</h3>
          <span class="tag">{{ kindLabels[row.coupon_kind] || row.coupon_kind }}</span>
          <span class="tag tag-muted">{{ scopeText(row) }}</span>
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
.campaign-form { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:14px; max-width:760px; }
@media (max-width: 680px) { .campaign-form { grid-template-columns: 1fr; } }
.campaign-form label { display:grid; gap:7px; font-size:13px; }
.campaign-form label.checkbox-row { display:flex; align-items:center; gap:8px; }
.campaign-form label.checkbox-row input { width:auto; }
.wide { grid-column:1 / -1; }
.date-pair { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:14px; }
@media (max-width: 680px) { .date-pair { grid-template-columns: 1fr; } }
input, select { width:100%; padding:9px 12px; border:1px solid #ececf1; border-radius:8px; background:#fff; }
.list-head { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:10px; margin-bottom:8px; }
.list-head h2 { margin:0; }
.kind-filters { display:flex; flex-wrap:wrap; gap:6px; }
.chip { padding:5px 11px; border:1px solid #ececf1; border-radius:999px; background:#fff; color:#4a4a55; font-size:12px; cursor:pointer; }
.chip.active { background:#dc2430; border-color:#dc2430; color:#fff; }
.row-top { display:flex; align-items:center; flex-wrap:wrap; gap:8px; }
.row-top h3 { margin:0; font-size:15px; }
.tag { padding:2px 8px; border-radius:999px; background:#f8f8fa; color:#dc2430; font-size:11px; font-weight:600; }
.tag-muted { background:#f1f3f1; color:#666666; }
.tag-accent { background:#fff2e8; color:#b85210; }
article { padding:14px 0; border-bottom:1px solid #ececf1; }
article p { margin:6px 0; }
</style>
