<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import ActionConfirmDialog from '../components/ActionConfirmDialog.vue'
import {
  p1RetentionApi,
  type Product,
  type RedemptionCard,
  type RedemptionCardStatus,
  type RedemptionCardSummary,
  type Store,
  type StoredValueTier,
  type SubscriptionPlan,
} from '../api/p1Retention'
import { pushToast } from '../utils/toast'

type TabKey = 'tiers' | 'plans' | 'cards'

const tab = ref<TabKey>('tiers')
const loading = ref(false)
const saving = ref(false)
const confirmDialog = ref<InstanceType<typeof ActionConfirmDialog> | null>(null)

const tiers = ref<StoredValueTier[]>([])
const plans = ref<SubscriptionPlan[]>([])
const cards = ref<RedemptionCard[]>([])
const cardSummary = ref<RedemptionCardSummary>({ total: 0, unused: 0, redeemed: 0 })
const stores = ref<Store[]>([])
const products = ref<Product[]>([])
const latestGeneratedCodes = ref<string[]>([])

const cardStatusFilter = ref<'all' | RedemptionCardStatus>('all')
const cardKeyword = ref('')

// P1-1: Stored-value tier form & edit modal
const tierForm = ref({
  title: '',
  pay_yuan: '500',
  bonus_yuan: '40',
  perk_note: '',
  sort_order: 0,
  is_active: true,
})

const editingTier = ref<{
  id: string
  title: string
  pay_yuan: string
  bonus_yuan: string
  perk_note: string
  sort_order: number
} | null>(null)

// P1-2: Subscription plan form & edit modal
const planForm = ref({
  store_id: '',
  product_id: '',
  title: '',
  subtitle: '',
  cadence_days: 7,
  total_cycles: 4,
  price_yuan: '198',
  unit_desc: '',
  image_url: '',
  sort_order: 0,
  is_active: true,
})

const editingPlan = ref<{
  id: string
  title: string
  subtitle: string
  price_yuan: string
} | null>(null)

// P1-3: Redemption card batch form
const cardForm = ref({
  batch_name: '',
  product_id: '',
  product_spec_id: '',
  quantity: 1,
  count: 5,
  expires_days: 180,
})

const cardStatusMeta: Record<RedemptionCardStatus, { label: string; cls: string }> = {
  unused: { label: '待兑换', cls: 'ok' },
  redeemed: { label: '已兑换', cls: 'info' },
  voided: { label: '已作废', cls: 'muted' },
  expired: { label: '已过期', cls: 'danger' },
}

const tierPreview = computed(() => {
  const pay = toCents(tierForm.value.pay_yuan)
  const bonus = toCents(tierForm.value.bonus_yuan)
  if (pay <= 0) return '请输入大于 0 的实付金额'
  return `实付 ¥${(pay / 100).toFixed(2)} + 赠 ¥${(Math.max(0, bonus) / 100).toFixed(2)} = 到账 ¥${((pay + Math.max(0, bonus)) / 100).toFixed(2)}`
})

const planProducts = computed(() => {
  if (!planForm.value.store_id) return products.value
  return products.value.filter(p => p.store_id === planForm.value.store_id)
})

const planPerCyclePreview = computed(() => {
  const price = toCents(planForm.value.price_yuan)
  const cycles = Math.max(1, Math.floor(Number(planForm.value.total_cycles) || 1))
  if (price <= 0) return '—'
  return `¥${(Math.floor(price / cycles) / 100).toFixed(2)}`
})

const selectedCardProduct = computed(() =>
  products.value.find(p => p.id === cardForm.value.product_id) ?? null,
)

const selectedCardSpecs = computed(() =>
  (selectedCardProduct.value?.specs ?? []).filter(s => s.is_active),
)

const voidedOrExpiredCount = computed(() =>
  cards.value.filter(c => c.status === 'voided' || c.status === 'expired').length,
)

const filteredCards = computed(() => {
  const q = cardKeyword.value.trim().toUpperCase()
  return cards.value.filter(c => {
    if (cardStatusFilter.value !== 'all' && c.status !== cardStatusFilter.value) return false
    if (!q) return true
    return (
      c.card_code.toUpperCase().includes(q) ||
      c.batch_name.toUpperCase().includes(q) ||
      c.product_name.toUpperCase().includes(q) ||
      (c.recipient_name || '').toUpperCase().includes(q)
    )
  })
})

function toCents(raw: string | number): number {
  const n = Number(raw)
  if (!Number.isFinite(n)) return 0
  return Math.round(n * 100)
}

function fmtTime(iso: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const parts = new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).formatToParts(d)
  const get = (type: string) => parts.find(p => p.type === type)?.value || ''
  return `${get('year')}-${get('month')}-${get('day')} ${get('hour')}:${get('minute')}`
}

function fmtDate(iso: string | null): string {
  return fmtTime(iso).slice(0, 10)
}

async function copyText(text: string, label = '提货卡号') {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text)
    } else {
      const area = document.createElement('textarea')
      area.value = text
      area.setAttribute('readonly', '')
      area.style.position = 'fixed'
      area.style.opacity = '0'
      document.body.appendChild(area)
      area.select()
      const ok = document.execCommand('copy')
      document.body.removeChild(area)
      if (!ok) throw new Error('浏览器拒绝复制')
    }
    pushToast(`已复制${label}`, 'success')
  } catch {
    pushToast(`复制失败，请手动选中复制：${text}`, 'error')
  }
}

function onPlanStoreChange() {
  if (!planProducts.value.some(p => p.id === planForm.value.product_id)) {
    planForm.value.product_id = ''
  }
}

function onCardProductChange() {
  const defaultSpec = selectedCardSpecs.value.find(s => s.is_default) ?? selectedCardSpecs.value[0]
  cardForm.value.product_spec_id = defaultSpec ? defaultSpec.id : ''
}

async function loadAll() {
  loading.value = true
  try {
    const [tierRes, planRes, cardRes, storeRes, prodRes] = await Promise.all([
      p1RetentionApi.listTiers(),
      p1RetentionApi.listPlans(),
      p1RetentionApi.listCards(),
      p1RetentionApi.listStores().catch(() => ({ items: [] as Store[], total: 0, limit: 100, offset: 0 })),
      p1RetentionApi.listProducts().catch(() => ({ items: [] as Product[], total: 0, limit: 100, offset: 0 })),
    ])
    tiers.value = tierRes.items
    plans.value = planRes.items
    cards.value = cardRes.items
    cardSummary.value = cardRes.summary
    stores.value = storeRes.items
    products.value = prodRes.items

    if (!planForm.value.store_id && stores.value.length > 0) {
      planForm.value.store_id = stores.value[0]!.id
    }
    if (!cardForm.value.product_id && products.value.length > 0) {
      cardForm.value.product_id = products.value[0]!.id
      onCardProductChange()
    }
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '加载储值/周期购/提货卡数据失败', 'error')
  } finally {
    loading.value = false
  }
}

// ---------- P1-1 Handlers ----------
async function createTier() {
  if (saving.value) return
  const title = tierForm.value.title.trim()
  const payCents = toCents(tierForm.value.pay_yuan)
  const bonusCents = toCents(tierForm.value.bonus_yuan)
  if (!title) {
    pushToast('请填写储值档位名称', 'error')
    return
  }
  if (payCents <= 0) {
    pushToast('实付金额须大于 0 元', 'error')
    return
  }
  if (bonusCents < 0) {
    pushToast('赠送金额不能为负数', 'error')
    return
  }
  saving.value = true
  try {
    await p1RetentionApi.createTier({
      title,
      pay_cents: payCents,
      bonus_cents: bonusCents,
      perk_note: tierForm.value.perk_note.trim(),
      sort_order: Math.max(0, Math.min(1000, Number(tierForm.value.sort_order) || 0)),
      is_active: tierForm.value.is_active,
    })
    tierForm.value.title = ''
    tierForm.value.perk_note = ''
    pushToast('已新增储值卡档位', 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '新增储值档位失败', 'error')
  } finally {
    saving.value = false
  }
}

function openEditTier(row: StoredValueTier) {
  editingTier.value = {
    id: row.id,
    title: row.title,
    pay_yuan: row.pay_yuan,
    bonus_yuan: row.bonus_yuan,
    perk_note: row.perk_note || '',
    sort_order: row.sort_order,
  }
}

async function saveEditTier() {
  if (!editingTier.value || saving.value) return
  const payCents = toCents(editingTier.value.pay_yuan)
  const bonusCents = toCents(editingTier.value.bonus_yuan)
  if (!editingTier.value.title.trim() || payCents <= 0 || bonusCents < 0) {
    pushToast('请检查档位名称与金额输入', 'error')
    return
  }
  saving.value = true
  try {
    await p1RetentionApi.patchTier(editingTier.value.id, {
      title: editingTier.value.title.trim(),
      pay_cents: payCents,
      bonus_cents: bonusCents,
      perk_note: editingTier.value.perk_note.trim(),
      sort_order: Math.max(0, Math.min(1000, Number(editingTier.value.sort_order) || 0)),
    })
    editingTier.value = null
    pushToast('已更新储值卡档位', 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '更新储值档位失败', 'error')
  } finally {
    saving.value = false
  }
}

async function toggleTierActive(row: StoredValueTier) {
  const nextActive = !row.is_active
  const accepted = await confirmDialog.value?.ask({
    title: nextActive ? '启用储值档位' : '停用储值档位',
    description: nextActive
      ? `确定重新启用「${row.title}」吗？启用后会员可在储值页选择该档位充值。`
      : `确定停用「${row.title}」吗？停用后前端将隐藏该档位，已入账余额不受影响。`,
    action: nextActive ? '确认启用' : '确认停用',
    destructive: !nextActive,
  })
  if (!accepted) return
  try {
    await p1RetentionApi.patchTier(row.id, { is_active: nextActive })
    pushToast(`已${nextActive ? '启用' : '停用'}「${row.title}」`, 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '操作失败', 'error')
  }
}

// ---------- P1-2 Handlers ----------
async function createPlan() {
  if (saving.value) return
  const title = planForm.value.title.trim()
  const priceCents = toCents(planForm.value.price_yuan)
  if (!planForm.value.store_id) {
    pushToast('请选择所属店铺', 'error')
    return
  }
  if (!title) {
    pushToast('请填写周期购套餐标题', 'error')
    return
  }
  if (priceCents <= 0) {
    pushToast('套餐总价须大于 0 元', 'error')
    return
  }
  saving.value = true
  try {
    await p1RetentionApi.createPlan({
      store_id: planForm.value.store_id,
      product_id: planForm.value.product_id || null,
      title,
      subtitle: planForm.value.subtitle.trim(),
      cadence_days: Math.max(1, Math.min(90, Math.floor(Number(planForm.value.cadence_days) || 7))),
      total_cycles: Math.max(1, Math.min(52, Math.floor(Number(planForm.value.total_cycles) || 4))),
      price_cents: priceCents,
      unit_desc: planForm.value.unit_desc.trim(),
      image_url: planForm.value.image_url.trim() || null,
      sort_order: Math.max(0, Math.min(1000, Number(planForm.value.sort_order) || 0)),
      is_active: planForm.value.is_active,
    })
    planForm.value.title = ''
    planForm.value.subtitle = ''
    planForm.value.unit_desc = ''
    planForm.value.image_url = ''
    pushToast('已新增周期购套餐', 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '新增周期购套餐失败', 'error')
  } finally {
    saving.value = false
  }
}

function openEditPlan(row: SubscriptionPlan) {
  editingPlan.value = {
    id: row.id,
    title: row.title,
    subtitle: row.subtitle || '',
    price_yuan: row.price_yuan,
  }
}

async function saveEditPlan() {
  if (!editingPlan.value || saving.value) return
  const priceCents = toCents(editingPlan.value.price_yuan)
  if (!editingPlan.value.title.trim() || priceCents <= 0) {
    pushToast('请检查套餐标题和总价', 'error')
    return
  }
  saving.value = true
  try {
    await p1RetentionApi.patchPlan(editingPlan.value.id, {
      title: editingPlan.value.title.trim(),
      subtitle: editingPlan.value.subtitle.trim(),
      price_cents: priceCents,
    })
    editingPlan.value = null
    pushToast('已更新周期购套餐', 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '更新周期购套餐失败', 'error')
  } finally {
    saving.value = false
  }
}

async function togglePlanActive(row: SubscriptionPlan) {
  const nextActive = !row.is_active
  const accepted = await confirmDialog.value?.ask({
    title: nextActive ? '上线周期购套餐' : '下线周期购套餐',
    description: nextActive
      ? `确定上线「${row.title}」吗？上线后私域会员可立即订阅。`
      : `确定下线「${row.title}」吗？已开通该套餐的会员仍可正常顺延或暂停。`,
    action: nextActive ? '确认上线' : '确认下线',
    destructive: !nextActive,
  })
  if (!accepted) return
  try {
    await p1RetentionApi.patchPlan(row.id, { is_active: nextActive })
    pushToast(`已${nextActive ? '上线' : '下线'}「${row.title}」`, 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '操作失败', 'error')
  }
}

// ---------- P1-3 Handlers ----------
async function generateBatchCards() {
  if (saving.value) return
  const batchName = cardForm.value.batch_name.trim()
  if (!batchName) {
    pushToast('请填写提货卡批次名称', 'error')
    return
  }
  if (!cardForm.value.product_id) {
    pushToast('请选择可兑换商品', 'error')
    return
  }
  saving.value = true
  try {
    const res = await p1RetentionApi.batchGenerateCards({
      batch_name: batchName,
      product_id: cardForm.value.product_id,
      product_spec_id: cardForm.value.product_spec_id || null,
      quantity: Math.max(1, Math.min(20, Math.floor(Number(cardForm.value.quantity) || 1))),
      count: Math.max(1, Math.min(50, Math.floor(Number(cardForm.value.count) || 1))),
      expires_days: Math.max(7, Math.min(1095, Math.floor(Number(cardForm.value.expires_days) || 180))),
    })
    latestGeneratedCodes.value = res.items.map(item => item.card_code)
    cardForm.value.batch_name = ''
    pushToast(`成功生成 ${res.items.length} 张企业电子提货卡`, 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '批量生成提货卡失败', 'error')
  } finally {
    saving.value = false
  }
}

async function voidCard(row: RedemptionCard) {
  const accepted = await confirmDialog.value?.ask({
    title: '作废提货卡',
    description: `确定作废提货卡 ${row.card_code}（批次：${row.batch_name}）吗？作废后不可恢复，客户将无法兑换。`,
    action: '确认作废',
    destructive: true,
  })
  if (!accepted) return
  try {
    await p1RetentionApi.voidCard(row.id)
    pushToast(`已作废提货卡 ${row.card_code}`, 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '作废提货卡失败', 'error')
  }
}

onMounted(loadAll)
</script>

<template>
  <section class="page-stack">
    <header class="page-head">
      <div class="head-copy">
        <h1>储值周期与企业提货卡</h1>
        <p class="muted">统一配置会员储值档位与赠金规则、贡耕周期购套餐及 B2B2C 企业电子提货卡批次，兑换即自动激活私域会员。</p>
      </div>
      <button type="button" class="btn-secondary" :disabled="loading" @click="loadAll">
        {{ loading ? '刷新中…' : '刷新数据' }}
      </button>
    </header>

    <div class="tab-bar" role="tablist" aria-label="留存与企业权益模块">
      <button type="button" role="tab" class="tab-btn" :aria-selected="tab === 'tiers'" :class="{ active: tab === 'tiers' }" @click="tab = 'tiers'">
        储值卡档位（{{ tiers.length }}）
      </button>
      <button type="button" role="tab" class="tab-btn" :aria-selected="tab === 'plans'" :class="{ active: tab === 'plans' }" @click="tab = 'plans'">
        周期购套餐（{{ plans.length }}）
      </button>
      <button type="button" role="tab" class="tab-btn" :aria-selected="tab === 'cards'" :class="{ active: tab === 'cards' }" @click="tab = 'cards'">
        企业电子提货卡（{{ cardSummary.total }}）
      </button>
    </div>

    <!-- Tab 1: Stored-value wallet tiers -->
    <template v-if="tab === 'tiers'">
      <section class="panel">
        <div class="panel-head">
          <h2>新增储值卡档位</h2>
          <span class="preview-chip">{{ tierPreview }}</span>
        </div>
        <form class="form-grid" @submit.prevent="createTier">
          <label class="field">
            <span>档位名称</span>
            <input v-model="tierForm.title" maxlength="80" required placeholder="如 ¥500 尊享储值卡" />
          </label>
          <label class="field">
            <span>实付金额（元）</span>
            <input v-model="tierForm.pay_yuan" type="number" min="0.01" max="1000000" step="0.01" required />
          </label>
          <label class="field">
            <span>赠送金额（元）</span>
            <input v-model="tierForm.bonus_yuan" type="number" min="0" max="500000" step="0.01" />
          </label>
          <label class="field">
            <span>权益说明（选填）</span>
            <input v-model="tierForm.perk_note" maxlength="160" placeholder="如 赠 ¥40 储值金，周期购可用" />
          </label>
          <label class="field">
            <span>排序权重（越小越靠前）</span>
            <input v-model.number="tierForm.sort_order" type="number" min="0" max="1000" />
          </label>
          <label class="field">
            <span>初始状态</span>
            <select v-model="tierForm.is_active">
              <option :value="true">立即启用</option>
              <option :value="false">暂不启用</option>
            </select>
          </label>
          <div class="form-actions">
            <button type="submit" class="btn-primary" :disabled="saving">{{ saving ? '提交中…' : '+ 新增储值档位' }}</button>
          </div>
        </form>
      </section>

      <section class="panel">
        <div class="panel-head">
          <h2>储值卡档位列表</h2>
          <span class="muted">启用中的档位将在小程序会员储值页实时展示</span>
        </div>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>档位名称 / 权益说明</th>
                <th class="num">实付金额</th>
                <th class="num">赠金</th>
                <th class="num">总到账</th>
                <th class="center">排序</th>
                <th class="center">状态</th>
                <th class="right">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!tiers.length">
                <td colspan="7" class="empty-cell">暂未配置储值档位，请在上方表单创建。</td>
              </tr>
              <tr v-for="row in tiers" :key="row.id">
                <td>
                  <strong class="cell-title">{{ row.title }}</strong>
                  <div v-if="row.perk_note" class="cell-sub">{{ row.perk_note }}</div>
                </td>
                <td class="num">¥{{ row.pay_yuan }}</td>
                <td class="num accent-text">{{ row.bonus_cents > 0 ? `+¥${row.bonus_yuan}` : '—' }}</td>
                <td class="num"><strong>¥{{ row.total_yuan }}</strong></td>
                <td class="center">#{{ row.sort_order }}</td>
                <td class="center">
                  <span class="status-pill" :class="row.is_active ? 'ok' : 'muted'">{{ row.is_active ? '启用中' : '已停用' }}</span>
                </td>
                <td class="right">
                  <div class="row-actions">
                    <button type="button" class="btn-link" @click="openEditTier(row)">编辑</button>
                    <button type="button" class="btn-link" :class="{ danger: row.is_active }" @click="toggleTierActive(row)">
                      {{ row.is_active ? '停用' : '启用' }}
                    </button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>

    <!-- Tab 2: Seasonal subscription plans -->
    <template v-else-if="tab === 'plans'">
      <section class="panel">
        <div class="panel-head">
          <h2>新增周期购套餐</h2>
          <span class="preview-chip">折合每期：{{ planPerCyclePreview }}</span>
        </div>
        <form class="form-grid" @submit.prevent="createPlan">
          <label class="field">
            <span>所属店铺</span>
            <select v-model="planForm.store_id" required @change="onPlanStoreChange">
              <option value="" disabled>请选择店铺</option>
              <option v-for="store in stores" :key="store.id" :value="store.id">{{ store.name }}</option>
            </select>
          </label>
          <label class="field">
            <span>关联商品（选填）</span>
            <select v-model="planForm.product_id">
              <option value="">不绑定单一商品</option>
              <option v-for="prod in planProducts" :key="prod.id" :value="prod.id">{{ prod.name }}（¥{{ prod.price }}）</option>
            </select>
          </label>
          <label class="field">
            <span>套餐标题</span>
            <input v-model="planForm.title" maxlength="100" required placeholder="如 每周高山鲜蔬包" />
          </label>
          <label class="field">
            <span>副标题（选填）</span>
            <input v-model="planForm.subtitle" maxlength="180" placeholder="如 清晨现采，冷链直达" />
          </label>
          <label class="field">
            <span>配送间隔（天）</span>
            <input v-model.number="planForm.cadence_days" type="number" min="1" max="90" required />
          </label>
          <label class="field">
            <span>总配送期数</span>
            <input v-model.number="planForm.total_cycles" type="number" min="1" max="52" required />
          </label>
          <label class="field">
            <span>套餐总价（元）</span>
            <input v-model="planForm.price_yuan" type="number" min="0.01" max="1000000" step="0.01" required />
          </label>
          <label class="field">
            <span>份量说明（选填）</span>
            <input v-model="planForm.unit_desc" maxlength="120" placeholder="如 约5斤/期，含6种应季蔬果" />
          </label>
          <label class="field">
            <span>封面图链接（选填）</span>
            <input v-model="planForm.image_url" maxlength="500" placeholder="/static/storefront/sample-farm.jpg" />
          </label>
          <label class="field">
            <span>排序权重（越小越靠前）</span>
            <input v-model.number="planForm.sort_order" type="number" min="0" max="1000" />
          </label>
          <div class="form-actions">
            <button type="submit" class="btn-primary" :disabled="saving || !stores.length">{{ saving ? '提交中…' : '+ 新增周期购套餐' }}</button>
          </div>
        </form>
      </section>

      <section class="panel">
        <div class="panel-head">
          <h2>周期购套餐列表</h2>
          <span class="muted">支持会员用储值余额一键开通，并随时顺延一期或暂停/恢复</span>
        </div>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>套餐标题 / 份量</th>
                <th>所属店铺</th>
                <th class="center">配送节奏</th>
                <th class="num">套餐价 / 每期</th>
                <th class="center">状态</th>
                <th class="right">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!plans.length">
                <td colspan="6" class="empty-cell">暂未配置周期购套餐，请在上方表单创建。</td>
              </tr>
              <tr v-for="row in plans" :key="row.id">
                <td>
                  <strong class="cell-title">{{ row.title }}</strong>
                  <div v-if="row.subtitle || row.unit_desc" class="cell-sub">
                    {{ [row.subtitle, row.unit_desc].filter(Boolean).join(' · ') }}
                  </div>
                </td>
                <td>{{ row.store_name }}</td>
                <td class="center nowrap">每 {{ row.cadence_days }} 天 · {{ row.total_cycles }} 期</td>
                <td class="num">
                  <strong>¥{{ row.price_yuan }}</strong>
                  <div class="cell-sub">约 ¥{{ row.per_cycle_yuan }}/期</div>
                </td>
                <td class="center">
                  <span class="status-pill" :class="row.is_active ? 'ok' : 'muted'">{{ row.is_active ? '销售中' : '已下线' }}</span>
                </td>
                <td class="right">
                  <div class="row-actions">
                    <button type="button" class="btn-link" @click="openEditPlan(row)">编辑</button>
                    <button type="button" class="btn-link" :class="{ danger: row.is_active }" @click="togglePlanActive(row)">
                      {{ row.is_active ? '下线' : '上线' }}
                    </button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>

    <!-- Tab 3: Corporate B2B2C electronic redemption cards -->
    <template v-else>
      <div class="kpi-grid">
        <article class="kpi-card">
          <span class="kpi-label">总卡数</span>
          <strong class="kpi-value">{{ cardSummary.total }}</strong>
        </article>
        <article class="kpi-card kpi-ok">
          <span class="kpi-label">待兑换</span>
          <strong class="kpi-value">{{ cardSummary.unused }}</strong>
        </article>
        <article class="kpi-card kpi-info">
          <span class="kpi-label">已兑换</span>
          <strong class="kpi-value">{{ cardSummary.redeemed }}</strong>
        </article>
        <article class="kpi-card">
          <span class="kpi-label">已作废 / 已过期</span>
          <strong class="kpi-value">{{ voidedOrExpiredCount }}</strong>
        </article>
      </div>

      <section class="panel">
        <div class="panel-head">
          <h2>批量生成企业电子提货卡</h2>
          <span class="muted">单次最多生成 50 张；非会员兑换时将 0 元填址并自动激活私域会员</span>
        </div>
        <form class="form-grid" @submit.prevent="generateBatchCards">
          <label class="field">
            <span>批次名称</span>
            <input v-model="cardForm.batch_name" maxlength="100" required placeholder="如 2026冬至企业客户答谢" />
          </label>
          <label class="field">
            <span>兑换商品</span>
            <select v-model="cardForm.product_id" required @change="onCardProductChange">
              <option value="" disabled>请选择商品</option>
              <option v-for="prod in products" :key="prod.id" :value="prod.id">
                {{ prod.name }}（库存 {{ prod.stock_quantity }}）
              </option>
            </select>
          </label>
          <label class="field">
            <span>{{ selectedCardSpecs.length ? '商品规格 *（多规格必选）' : '商品规格（无多规格）' }}</span>
            <select v-model="cardForm.product_spec_id" :required="selectedCardSpecs.length > 0" :disabled="!selectedCardSpecs.length">
              <option value="" :disabled="selectedCardSpecs.length > 0">{{ selectedCardSpecs.length ? '请选择具体规格' : '该商品暂无多规格' }}</option>
              <option v-for="spec in selectedCardSpecs" :key="spec.id" :value="spec.id">
                {{ spec.label }}（库存 {{ spec.stock_quantity }}）
              </option>
            </select>
          </label>
          <label class="field">
            <span>单卡兑换份数</span>
            <input v-model.number="cardForm.quantity" type="number" min="1" max="20" required />
          </label>
          <label class="field">
            <span>生成张数</span>
            <input v-model.number="cardForm.count" type="number" min="1" max="50" required />
          </label>
          <label class="field">
            <span>有效天数</span>
            <input v-model.number="cardForm.expires_days" type="number" min="7" max="1095" required />
          </label>
          <div class="form-actions">
            <button type="submit" class="btn-primary" :disabled="saving || !products.length">{{ saving ? '生成中…' : '+ 批量生成提货卡' }}</button>
          </div>
        </form>

        <div v-if="latestGeneratedCodes.length" class="latest-batch">
          <div class="latest-head">
            <strong>本批新生成卡号（{{ latestGeneratedCodes.length }} 张）</strong>
            <button type="button" class="btn-link" @click="copyText(latestGeneratedCodes.join('\n'), '全部卡号')">
              一键复制本批全部卡号
            </button>
          </div>
          <div class="code-chips">
            <button v-for="code in latestGeneratedCodes" :key="code" type="button" class="code-chip" @click="copyText(code)">
              {{ code }}
            </button>
          </div>
        </div>
      </section>

      <section class="panel">
        <div class="panel-head">
          <h2>电子提货卡台账（展示最近 100 张）</h2>
          <div class="filter-bar">
            <input v-model="cardKeyword" class="filter-input" placeholder="搜卡号 / 批次 / 商品 / 收件人" />
            <select v-model="cardStatusFilter" class="filter-select" aria-label="筛选提货卡状态">
              <option value="all">全部状态</option>
              <option value="unused">待兑换</option>
              <option value="redeemed">已兑换</option>
              <option value="voided">已作废</option>
              <option value="expired">已过期</option>
            </select>
          </div>
        </div>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>提货卡号</th>
                <th>批次名称</th>
                <th>兑换商品 / 规格</th>
                <th class="center">状态</th>
                <th class="center">有效期至</th>
                <th>兑换信息</th>
                <th class="right">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!filteredCards.length">
                <td colspan="7" class="empty-cell">{{ cards.length ? '当前筛选条件下无匹配提货卡。' : '暂无提货卡记录，请在上方批量生成。' }}</td>
              </tr>
              <tr v-for="row in filteredCards" :key="row.id">
                <td>
                  <div class="code-cell">
                    <span class="mono-code">{{ row.card_code }}</span>
                    <button type="button" class="copy-mini" @click="copyText(row.card_code)">复制</button>
                  </div>
                </td>
                <td>{{ row.batch_name }}</td>
                <td>
                  <strong class="cell-title">{{ row.product_name }}</strong>
                  <div class="cell-sub">{{ row.spec_label || '标准装' }} × {{ row.quantity }}</div>
                </td>
                <td class="center">
                  <span class="status-pill" :class="cardStatusMeta[row.status].cls">
                    {{ cardStatusMeta[row.status].label }}
                  </span>
                </td>
                <td class="center nowrap">{{ fmtDate(row.expires_at) }}</td>
                <td class="redeem-cell">
                  <template v-if="row.status === 'redeemed'">
                    <div class="cell-title">
                      {{ row.recipient_name || '已填址' }}
                      <span v-if="row.membership_auto_granted" class="auto-badge">已自动入会</span>
                    </div>
                    <div class="cell-sub redeem-sub">{{ row.recipient_address || '' }} · {{ fmtTime(row.redeemed_at) }}</div>
                  </template>
                  <span v-else class="muted">—</span>
                </td>
                <td class="right">
                  <div class="row-actions">
                    <button v-if="row.status === 'unused'" type="button" class="btn-link danger" @click="voidCard(row)">作废</button>
                    <span v-else class="muted">—</span>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>

    <!-- Edit Stored-value Tier Modal -->
    <div v-if="editingTier" class="edit-backdrop" @click.self="editingTier = null">
      <section class="edit-modal" role="dialog" aria-modal="true" aria-label="编辑储值卡档位">
        <header class="edit-head">
          <h3>编辑储值卡档位</h3>
          <button type="button" class="btn-secondary" @click="editingTier = null">关闭</button>
        </header>
        <form class="form-grid" @submit.prevent="saveEditTier">
          <label class="field">
            <span>档位名称</span>
            <input v-model="editingTier.title" maxlength="80" required />
          </label>
          <label class="field">
            <span>实付金额（元）</span>
            <input v-model="editingTier.pay_yuan" type="number" min="0.01" max="1000000" step="0.01" required />
          </label>
          <label class="field">
            <span>赠送金额（元）</span>
            <input v-model="editingTier.bonus_yuan" type="number" min="0" max="500000" step="0.01" />
          </label>
          <label class="field">
            <span>权益说明</span>
            <input v-model="editingTier.perk_note" maxlength="160" />
          </label>
          <label class="field">
            <span>排序权重</span>
            <input v-model.number="editingTier.sort_order" type="number" min="0" max="1000" />
          </label>
          <div class="form-actions">
            <button type="submit" class="btn-primary" :disabled="saving">{{ saving ? '保存中…' : '保存修改' }}</button>
          </div>
        </form>
      </section>
    </div>

    <!-- Edit Subscription Plan Modal -->
    <div v-if="editingPlan" class="edit-backdrop" @click.self="editingPlan = null">
      <section class="edit-modal" role="dialog" aria-modal="true" aria-label="编辑周期购套餐">
        <header class="edit-head">
          <h3>编辑周期购套餐</h3>
          <button type="button" class="btn-secondary" @click="editingPlan = null">关闭</button>
        </header>
        <form class="form-grid" @submit.prevent="saveEditPlan">
          <label class="field">
            <span>套餐标题</span>
            <input v-model="editingPlan.title" maxlength="100" required />
          </label>
          <label class="field">
            <span>副标题</span>
            <input v-model="editingPlan.subtitle" maxlength="180" />
          </label>
          <label class="field">
            <span>套餐总价（元）</span>
            <input v-model="editingPlan.price_yuan" type="number" min="0.01" max="1000000" step="0.01" required />
          </label>
          <div class="form-actions">
            <button type="submit" class="btn-primary" :disabled="saving">{{ saving ? '保存中…' : '保存修改' }}</button>
          </div>
        </form>
      </section>
    </div>

    <ActionConfirmDialog ref="confirmDialog" />
  </section>
</template>

<style scoped>
.page-stack { display: flex; flex-direction: column; gap: 18px; min-width: 0; max-width: 100%; }
.page-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
.head-copy { min-width: 0; flex: 1 1 320px; }
.page-head h1 { margin: 0 0 6px; font-size: 22px; }
.muted { color: var(--muted, #6b7280); margin: 0; font-size: 13px; }
.tab-bar { display: flex; gap: 8px; flex-wrap: wrap; }
.tab-btn { height: 38px; padding: 0 16px; border-radius: 999px; border: 1px solid #e5e7eb; background: #fff; color: #374151; font-size: 13px; font-weight: 600; cursor: pointer; white-space: nowrap; }
.tab-btn.active { background: #dc2430; border-color: #dc2430; color: #fff; }
.panel { background: #fff; border: 1px solid #eceef2; border-radius: 16px; padding: 18px 20px; min-width: 0; }
.panel-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 14px; flex-wrap: wrap; }
.panel-head h2 { margin: 0; font-size: 16px; }
.preview-chip { display: inline-flex; align-items: center; padding: 4px 10px; border-radius: 999px; background: #fef2f2; color: #b91c1c; font-size: 12px; font-weight: 600; }

.form-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; align-items: end; }
.field { display: flex; flex-direction: column; gap: 6px; font-size: 12px; color: #4b5563; min-width: 0; }
.field input,
.field select,
.filter-input,
.filter-select {
  width: 100%;
  height: 38px;
  box-sizing: border-box;
  border: 1px solid #d1d5db;
  border-radius: 8px;
  padding: 0 10px;
  font-size: 13px;
  line-height: 36px;
  background: #fff;
  color: #111827;
}
.field select,
.filter-select {
  padding-top: 0;
  padding-bottom: 0;
}
.field input:focus,
.field select:focus,
.filter-input:focus,
.filter-select:focus { outline: none; border-color: #dc2430; box-shadow: 0 0 0 2px rgba(220, 36, 48, 0.12); }
.field select:disabled { background: #f9fafb; color: #9ca3af; cursor: not-allowed; }
.form-actions { display: flex; align-items: flex-end; min-height: 38px; }

.kpi-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.kpi-card { background: #fff; border: 1px solid #eceef2; border-radius: 14px; padding: 14px 16px; display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.kpi-card.kpi-ok { border-color: #bbf7d0; background: #f0fdf4; }
.kpi-card.kpi-info { border-color: #bfdbfe; background: #eff6ff; }
.kpi-label { font-size: 12px; color: #6b7280; }
.kpi-value { font-size: 24px; line-height: 1.1; color: #111827; font-variant-numeric: tabular-nums; }

.latest-batch { margin-top: 14px; padding: 12px 14px; border: 1px dashed #fca5a5; border-radius: 12px; background: #fff7f7; }
.latest-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 8px; font-size: 13px; flex-wrap: wrap; }
.code-chips { display: flex; flex-wrap: wrap; gap: 8px; }
.code-chip { border: 1px solid #fecaca; background: #fff; color: #991b1b; border-radius: 8px; padding: 4px 10px; font-family: ui-monospace, SFMono-Regular, monospace; font-size: 12px; font-weight: 600; cursor: pointer; }
.code-chip:hover { background: #fef2f2; }

.filter-bar { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.filter-input { width: 230px; }
.filter-select { width: 126px; }

.table-scroll { width: 100%; overflow-x: auto; }
.data-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.data-table th,
.data-table td { padding: 11px 8px; border-bottom: 1px solid #f1f3f5; vertical-align: middle; text-align: left; }
.data-table td { white-space: normal; overflow-wrap: anywhere; }
.data-table th { font-size: 12px; font-weight: 600; color: #6b7280; background: #fafbfc; white-space: nowrap; }
.data-table th.num, .data-table td.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.data-table th.center, .data-table td.center { text-align: center; }
.data-table th.right, .data-table td.right { text-align: right; white-space: nowrap; }
.cell-title { display: inline-flex; align-items: center; gap: 6px; font-weight: 600; color: #111827; flex-wrap: wrap; }
.cell-sub { font-size: 12px; color: #6b7280; margin-top: 2px; line-height: 1.4; }
.redeem-cell { max-width: 190px; }
.redeem-sub { word-break: break-word; overflow-wrap: anywhere; }
.accent-text { color: #dc2430; font-weight: 600; }
.nowrap { white-space: nowrap; }

.code-cell { display: inline-flex; align-items: center; gap: 8px; white-space: nowrap; }
.mono-code { font-family: ui-monospace, SFMono-Regular, monospace; font-size: 12px; font-weight: 600; color: #111827; background: #f3f4f6; padding: 3px 7px; border-radius: 6px; }
.copy-mini { border: 1px solid #e5e7eb; background: #fff; color: #374151; border-radius: 6px; height: 24px; padding: 0 8px; font-size: 11px; font-weight: 600; cursor: pointer; }
.copy-mini:hover { border-color: #dc2430; color: #dc2430; }
.auto-badge { display: inline-block; padding: 1px 6px; border-radius: 999px; background: #fef3c7; color: #92400e; font-size: 11px; font-weight: 600; }

.status-pill { display: inline-flex; align-items: center; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; white-space: nowrap; }
.status-pill.ok { background: #ecfdf3; color: #15803d; }
.status-pill.info { background: #eff6ff; color: #1d4ed8; }
.status-pill.danger { background: #fef2f2; color: #b91c1c; }
.status-pill.muted { background: #f3f4f6; color: #6b7280; }

.row-actions { display: inline-flex; gap: 12px; align-items: center; white-space: nowrap; }
.btn-primary { height: 38px; padding: 0 18px; border: none; border-radius: 9px; background: #dc2430; color: #fff; font-size: 13px; font-weight: 600; cursor: pointer; white-space: nowrap; }
.btn-primary:disabled { opacity: 0.6; cursor: not-allowed; }
.btn-secondary { height: 36px; padding: 0 14px; border: 1px solid #d1d5db; border-radius: 9px; background: #fff; color: #374151; font-size: 13px; font-weight: 600; cursor: pointer; white-space: nowrap; }
.btn-link { border: none; background: transparent; color: #2563eb; cursor: pointer; font-size: 13px; padding: 0; font-weight: 500; white-space: nowrap; }
.btn-link.danger { color: #dc2626; }
.empty-cell { text-align: center !important; color: #9ca3af; padding: 28px 16px !important; }

.edit-backdrop { position: fixed; inset: 0; z-index: 70; background: rgba(15, 23, 42, 0.45); display: flex; align-items: center; justify-content: center; padding: 20px; }
.edit-modal { width: 100%; max-width: 720px; background: #fff; border-radius: 16px; padding: 20px 22px; box-shadow: 0 24px 60px rgba(0, 0, 0, 0.22); }
.edit-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
.edit-head h3 { margin: 0; font-size: 17px; }

@media (max-width: 1080px) {
  .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 640px) {
  .kpi-grid { grid-template-columns: 1fr; }
  .filter-input { width: 100%; }
  .filter-select { width: 100%; }
}
</style>
